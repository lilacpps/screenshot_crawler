from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image

from screenshot_crawler.catalog.models import Work
from screenshot_crawler.maintenance.volume_builder.frontmatter import (
    cleanup_material,
    confirm_bookwalker_mapping,
    confirm_local_mapping,
    load_frontmatter_state,
    load_material,
    material_page_path,
    material_status,
    prepare_local_material,
    save_frontmatter_mapping,
)
from screenshot_crawler.maintenance.volume_builder.inventory import (
    FinalizationCancelled,
    FinalizationError,
    InputInventory,
)


def _inventory() -> InputInventory:
    work = Work(7, "work/frontmatter", "Test Work", "Author", "genre", "created", "updated")
    return InputInventory(work, (), (), "revision", "layout", (), ())


def _pages(directory: Path, count: int, *, start: int = 0) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    for index in range(count):
        image = Image.new("RGB", (8, 8), (index + start, 20, 30))
        image.save(directory / f"source-{index + 1:02d}.png")


def test_local_material_is_immutable_and_can_append(tmp_path: Path) -> None:
    inventory = _inventory()
    source = tmp_path / "authorized"
    _pages(source, 15)
    management = tmp_path / "management"

    first = prepare_local_material(
        management, inventory, 1, source, authorization_basis="written permission 2026-12-06",
        requested_count=10,
    )
    assert first["status"] == "limit_reached"
    assert len(first["pages"]) == 10
    token = load_frontmatter_state(management, inventory)[1]
    second = prepare_local_material(
        management, inventory, 1, source, authorization_basis="written permission 2026-12-06",
        requested_count=15, expected_token=token,
    )
    assert second["generation"] != first["generation"]
    assert len(load_material(management, inventory.work.work_key, 1)["pages"]) == 15
    assert first["generation"] != second["generation"]
    assert material_page_path(management, inventory.work.work_key, 1, 1).name == "page-0001.png"


def test_changed_prefix_requires_reapproval_and_keeps_old_generation(tmp_path: Path) -> None:
    inventory = _inventory()
    source = tmp_path / "authorized"
    _pages(source, 3)
    management = tmp_path / "management"
    first = prepare_local_material(
        management, inventory, 1, source, authorization_basis="permission",
        requested_count=3,
    )
    Image.new("RGB", (8, 8), (255, 1, 1)).save(source / "source-01.png")
    with pytest.raises(FinalizationError, match="reapprove"):
        prepare_local_material(
            management, inventory, 1, source, authorization_basis="permission",
            requested_count=3,
        )
    assert load_material(management, inventory.work.work_key, 1)["generation"] == first["generation"]


def test_cas_and_explicit_cleanup(tmp_path: Path) -> None:
    inventory = _inventory()
    source = tmp_path / "authorized"
    _pages(source, 1)
    management = tmp_path / "management"
    first = prepare_local_material(
        management, inventory, 1, source, authorization_basis="permission",
    )
    token = load_frontmatter_state(management, inventory)[1]
    save_frontmatter_mapping(
        management, inventory, {1: confirm_local_mapping(
            volume=1, source_label="local archive", confirmation_note="operator verified",
        )}, token,
    )
    stale = load_material(management, inventory.work.work_key, 1, allow_stale=True)
    assert stale["stale"] is True
    token = load_frontmatter_state(management, inventory)[1]
    with pytest.raises(FinalizationError, match="現在参照中"):
        cleanup_material(management, inventory, 1, first["generation"], expected_token=token)
    token = load_frontmatter_state(management, inventory)[1]
    cleanup_material(
        management, inventory, 1, first["generation"], expected_token=token,
        invalidate_current=True,
    )
    assert material_status(management, inventory.work.work_key, 1)["status"] == "not_prepared"


def test_mapping_requires_explicit_evidence_and_keeps_blocked_state() -> None:
    with pytest.raises(FinalizationError):
        confirm_bookwalker_mapping(
            volume=1, product_id="id", url="https://bookwalker.jp/de/id/", title="Title",
            confirmation_note="",
        )
    blocked = confirm_local_mapping(
        volume=1, source_label="authorized archive", confirmation_note="permission record A",
    )
    assert blocked["status"] == "local_only"


def test_preparation_rejects_invalid_format_and_keeps_previous_on_cancel(tmp_path):
    source, root, inventory = tmp_path / "authorized", tmp_path / "management", _inventory()
    _pages(source, 3)
    previous = prepare_local_material(root, inventory, 1, source, authorization_basis="consent",
                                      requested_count=1)
    token = load_frontmatter_state(root, inventory)[1]
    repeated = prepare_local_material(root, inventory, 1, source, authorization_basis="consent",
                                      requested_count=1, expected_token=token)
    assert repeated["skipped"] and repeated["generation"] == previous["generation"]
    with pytest.raises(FinalizationError, match="許諾"):
        prepare_local_material(root, inventory, 1, source, authorization_basis="")
    with pytest.raises(FinalizationError, match="コピー"):
        prepare_local_material(root, inventory, 1, source, authorization_basis="consent",
                               volume_mode="copy")
    with pytest.raises(FinalizationError, match="管理領域"):
        prepare_local_material(root, inventory, 1, tmp_path, authorization_basis="consent")
    mislabeled = source / "bad.jpg"
    mislabeled.write_bytes((source / "source-01.png").read_bytes())
    with pytest.raises(FinalizationError, match="宣言された形式"):
        prepare_local_material(root, inventory, 1, source, authorization_basis="consent",
                               ordered_files=[mislabeled])
    def cancel():
        raise FinalizationCancelled("cancelled")

    with pytest.raises(FinalizationCancelled):
        prepare_local_material(root, inventory, 1, source, authorization_basis="consent",
                               expected_token=token, check=cancel)
    assert load_material(root, inventory.work.work_key, 1)["generation"] == previous["generation"]


def test_bookwalker_candidates_never_treat_listing_position_as_volume():
    from screenshot_crawler.maintenance.volume_builder.frontmatter_reference import SeriesReference
    from screenshot_crawler.site_adapters.bookwalker.discovery import BookWalkerListedProduct

    products = (BookWalkerListedProduct("three", "", "Test Work 3"),
                BookWalkerListedProduct("one", "", "Test Work"),
                BookWalkerListedProduct("special", "", "Test Work 2", True))
    reference = SeriesReference("", "Test Work", "digest", products, False)
    assert [entry.external_id for entry in reference.candidates(1)] == ["one"]
    assert reference.candidates(2) == ()
    assert [entry.external_id for entry in reference.candidates(3)] == ["three"]
