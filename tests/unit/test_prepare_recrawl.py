import hashlib
import sqlite3
import zipfile
from pathlib import Path

import pytest

from screenshot_crawler.catalog import (
    ArtifactInput,
    CatalogService,
    ItemInput,
    SourceInput,
    SourceTargetInput,
    WorkInput,
)
from screenshot_crawler.maintenance import recrawl as prepare_recrawl
from screenshot_crawler.maintenance.recrawl_apply import (
    RecrawlPaths,
    apply_selected,
    decisions,
    preview_recrawl,
    recover_recrawl,
    recrawl_history,
    save_decisions,
    undo_recrawl,
)
from screenshot_crawler.maintenance.work_deletion_gate import check_work_deletion_gate
from scripts import prepare_recrawl as recrawl_cli


def _write_zip(path: Path, names: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name in names:
            archive.writestr(name, b"synthetic page")


def _add_completed_archive(
    catalog: CatalogService,
    root: Path,
    *,
    site: str = "comicdays",
    work_title: str = "宇宙兄弟",
    work_key: str = "work-1",
    item_title: str = "第101話",
    archive_name: str = "101.zip",
    archive_entries: list[str] | None = None,
    create_file: bool = True,
    raw_bytes: bytes | None = None,
    assigned: bool = True,
):
    watchlist_path = catalog.path.parent / "watchlist.yaml"
    if not watchlist_path.exists():
        watchlist_path.write_text("targets: []\n", encoding="utf-8")
    work = catalog.create_work(WorkInput(work_key=work_key, title=work_title))
    item = catalog.create_item(
        ItemInput(item_title=item_title, order_label=item_title), work_id=work.id
    )
    source = catalog.create_source(
        SourceInput(site=site, external_id=f"{site}-{item.id}", access_mode="free"),
        item_id=item.id,
    )
    target = catalog.create_source_target(
        SourceTargetInput(backend="web", locator=f"https://example.invalid/{item.id}"),
        source_id=source.id,
    )
    if not assigned:
        with sqlite3.connect(catalog.path) as connection:
            connection.execute("UPDATE sources SET acquisition_enabled = 0 WHERE id = ?", (source.id,))
    archive_path = root / "library" / work_title / archive_name
    if create_file:
        _write_zip(archive_path, archive_entries or ["page-0001.jpg"])
        if raw_bytes is not None:
            archive_path.write_bytes(raw_bytes)
    run = catalog.create_crawl_run(
        item_id=item.id,
        source_id=source.id,
        target_id=target.id,
        access_strategy="direct",
        started_at="2026-10-06T00:00:00+09:00",
    )
    catalog.mark_crawl_run_succeeded(run.id, page_count=len(archive_entries or ["page-0001.jpg"]))
    artifact = catalog.create_artifact(
        ArtifactInput(
            kind="archive",
            format="zip",
            sha256=hashlib.sha256(archive_path.read_bytes()).hexdigest() if create_file else "a" * 64,
            byte_size=archive_path.stat().st_size if create_file else 0,
            storage_backend="filesystem",
            locator=archive_path.as_posix(),
            state="present",
        ),
        item_id=item.id,
        crawl_run_id=run.id,
    )
    catalog.mark_item_completed(item.id)
    return work, item, source, target, run, artifact, archive_path


@pytest.mark.parametrize(
    ("site", "entries", "expected"),
    [
        ("bookwalker", ["page-0001.JPG", "page-0002.jpeg"], "PREFERRED_ONLY"),
        ("bookwalker", ["page-0001.png", "page-0002.jpg"], "PREFERRED_ONLY"),
        ("bookwalker", ["page-0002.JPEG", "page-0001.PNG"], "PREFERRED_ONLY"),
        ("bookwalker", ["page-0001.png", "legacy.jpg"], "FALLBACK_INCLUDED"),
        ("bookwalker", ["page-0001.jpg", "page-0002.png"], "PREFERRED_ONLY"),
        ("bookwalker", ["page-0001.png", "page-0002.jpg", "page-0003.png"], "PREFERRED_ONLY"),
        ("bookwalker", ["page-0008.PNG", "page-0001.png", "page-0004.PNG", "page-0002.JPEG", "page-0003.jpg", "page-0005.png", "page-0006.jpg", "page-0007.png"], "FALLBACK_INCLUDED"),
        ("bookwalker", ["page-0001.jpg", "page-0002.png", "page-0003.jpg", "page-0004.jpg", "page-0005.jpg", "page-0006.jpg", "page-0007.jpg"], "FALLBACK_INCLUDED"),
        *[
            (
                "bookwalker",
                [f"page-{n:04d}.{'png' if n == png_page else 'jpg'}" for n in range(1, 18)],
                "FALLBACK_INCLUDED",
            )
            for png_page in range(1, 13)
        ],
        ("bookwalker", [f"page-{n:04d}.{'png' if n == 13 else 'jpg'}" for n in range(1, 18)], "PREFERRED_ONLY"),
        ("bookwalker", ["page-0001.png"], "FALLBACK_INCLUDED"),
        ("bookwalker", ["page-0001.png", "page-0001.jpg", "page-0002.jpeg"], "FALLBACK_INCLUDED"),
        ("bookwalker", ["001.png", "002.jpg"], "FALLBACK_INCLUDED"),
        ("bookwalker", ["page-0001.jpg", "002.jpg", "page-0003.png"], "FALLBACK_INCLUDED"),
        ("bookwalker", ["page-0001.jpg", "page-0002.png", "page-0002.jpg"], "FALLBACK_INCLUDED"),
        ("bookwalker", ["page-0001.jpg", "page-0002.png", "page-0002.PNG"], "BROKEN"),
        ("bookwalker", ["page-0001.jpg", "page-0002.png", "page-00003.jpg"], "FALLBACK_INCLUDED"),
        ("bookwalker", ["page-0000.png", "page-0001.jpg"], "FALLBACK_INCLUDED"),
        ("bookwalker", ["page-0001.jpg", "page-9999.png", "page-10000.jpg", "page-10001.jpg", "page-10002.jpg", "page-10003.jpg", "page-10004.jpg"], "FALLBACK_INCLUDED"),
        ("bookwalker", ["page-0001.webp", "page-0002.jpg"], "FALLBACK_INCLUDED"),
        ("bookwalker", ["page-0001.webp"], "FALLBACK_INCLUDED"),
        ("bookwalker", ["page-0001.webp", "page-0002.gif"], "UNEXPECTED_FORMAT"),
        ("comicdays", ["001.JPG", "002.jpeg"], "PREFERRED_ONLY"),
        ("comicdays", ["001.png"], "FALLBACK_INCLUDED"),
        ("comicdays", ["001.jpg", "002.PNG"], "FALLBACK_INCLUDED"),
        ("jumpplus", ["page-0001.JPG", "page-0002.jpeg"], "PREFERRED_ONLY"),
        ("jumpplus", ["page-0001.png"], "FALLBACK_INCLUDED"),
        ("jumpplus", ["page-0001.png", "page-0002.jpg", "page-0003.png"], "FALLBACK_INCLUDED"),
        ("jumpplus", ["page-0001.jpg", "page-0002.webp"], "UNEXPECTED_FORMAT"),
        ("ebookjapan", ["page-0001.WEBP", "page-0002.webp"], "PREFERRED_ONLY"),
        ("ebookjapan", ["page-0001.png"], "FALLBACK_INCLUDED"),
        ("ebookjapan", ["page-0001.png", "page-0002.webp"], "FALLBACK_INCLUDED"),
        ("ebookjapan", ["page-0001.webp", "page-0002.png"], "FALLBACK_INCLUDED"),
        ("ebookjapan", ["page-0001.webp", "page-0002.jpg"], "UNEXPECTED_FORMAT"),
        ("mangaone", ["001.WEBP"], "PREFERRED_ONLY"),
        ("mangaone", ["001.webp", "002.png"], "FALLBACK_INCLUDED"),
        ("piccoma", ["001.WEBP", "002.webp"], "PREFERRED_ONLY"),
        ("piccoma", ["001.png"], "FALLBACK_INCLUDED"),
        ("piccoma", ["001.webp", "002.PNG"], "FALLBACK_INCLUDED"),
        ("piccoma", ["001.jpg"], "UNEXPECTED_FORMAT"),
        *[(site, entries, expected)
          for site in ("championcross", "mangapark")
          for entries, expected in (
              (["001.WEBP"], "PREFERRED_ONLY"),
              (["001.png"], "FALLBACK_INCLUDED"),
              (["001.webp", "002.PNG"], "FALLBACK_INCLUDED"),
              (["001.jpg"], "UNEXPECTED_FORMAT"),
          )],
        ("kadocomi", ["001.webp"], "PREFERRED_ONLY"),
        ("kadocomi", ["001.png"], "UNEXPECTED_FORMAT"),
        ("zeblack", ["001.jpg", "002.webp"], "PREFERRED_ONLY"),
        ("zeblack", ["001.png", "002.jpeg"], "FALLBACK_INCLUDED"),
        ("hanayume", ["001.WEBP"], "PREFERRED_ONLY"),
        ("hanayume", ["001.PNG"], "FALLBACK_INCLUDED"),
        ("hanayume", ["001.webp", "002.png"], "FALLBACK_INCLUDED"),
        ("younganimal", ["001.WEBP"], "PREFERRED_ONLY"),
        ("younganimal", ["001.PNG"], "FALLBACK_INCLUDED"),
        ("younganimal", ["001.webp", "002.png"], "FALLBACK_INCLUDED"),
        ("younganimal", ["001.jpg"], "UNEXPECTED_FORMAT"),
        ("yanmaga", ["001.WEBP"], "PREFERRED_ONLY"),
        ("yanmaga", ["001.PNG"], "FALLBACK_INCLUDED"),
        ("yanmaga", ["001.webp", "002.png"], "FALLBACK_INCLUDED"),
        ("yanmaga", ["001.jpg"], "UNEXPECTED_FORMAT"),
        ("herosweb", ["001.WEBP"], "PREFERRED_ONLY"),
        ("herosweb", ["001.PNG"], "FALLBACK_INCLUDED"),
        ("herosweb", ["001.webp", "002.png"], "FALLBACK_INCLUDED"),
        ("herosweb", ["001.jpg"], "UNEXPECTED_FORMAT"),
        ("magapoke", ["001.jpeg"], "PREFERRED_ONLY"),
    ],
)
def test_site_archive_policies_classify_synthetic_zip(
    tmp_path: Path, site: str, entries: list[str], expected: str
) -> None:
    path = tmp_path / "archive.zip"
    _write_zip(path, entries)

    inspection = prepare_recrawl.inspect_archive(
        path, prepare_recrawl.archive_policy_for_site(site)
    )

    assert inspection.classification.value == expected


def test_every_registered_capture_site_has_an_explicit_archive_policy():
    from screenshot_crawler.cli import _batch_adapter_registry, _registry

    capture_sites = set(_registry({}).sites()) | set(_batch_adapter_registry({}).sites())
    assert capture_sites == prepare_recrawl.SITE_ARCHIVE_POLICIES.keys()



@pytest.mark.parametrize(
    ("entries", "preferred", "allowed", "fallback"),
    [
        (["page-0002.jpg", "page-0001.png"], 1, 1, 0),
        (["page-0008.png", "page-0001.png", "page-0004.PNG", "page-0002.jpeg", "page-0003.jpg", "page-0005.png", "page-0006.jpg", "page-0007.png"], 3, 4, 1),
        (["page-0001.png", "page-0002.png", "page-0003.jpg", "page-0004.jpg", "page-0005.jpg", "page-0006.png", "page-0007.jpg", "page-0008.png"], 4, 2, 2),
        ([f"page-{n:04d}.{'png' if n in {10, 11} else 'jpg'}" for n in range(1, 18)], 15, 0, 2),
        ([f"page-{n:04d}.{'png' if n in {1, 10, 13, 17} else 'jpg'}" for n in range(1, 18)][::-1], 13, 2, 2),
        ([f"page-{n:04d}.{'png' if n <= 10 else 'jpg'}" for n in range(1, 18)][::-1], 7, 0, 10),
    ],
)
def test_bookwalker_tail_only_png_counts(
    tmp_path: Path, entries: list[str], preferred: int, allowed: int, fallback: int,
) -> None:
    path = tmp_path / "bookwalker.zip"
    _write_zip(path, entries)

    result = prepare_recrawl.inspect_archive(
        path, prepare_recrawl.archive_policy_for_site("bookwalker")
    )

    assert result.classification is (
        prepare_recrawl.FALLBACK_INCLUDED if fallback else prepare_recrawl.PREFERRED_ONLY
    )
    assert result.preferred_count == preferred
    assert result.fallback_count == fallback
    assert result.allowed_fallback_count == allowed


@pytest.mark.parametrize(
    ("entries", "should_apply"),
    [
        (["page-0001.png", "page-0002.jpg"], False),
        (["page-0001.jpg", "page-0002.png"], False),
        (["page-0001.png", "page-0002.jpg", "page-0003.png", "page-0004.png"], False),
        (["page-0001.png", "page-0002.png", "page-0003.jpg", "page-0004.jpg", "page-0005.jpg", "page-0006.png", "page-0007.jpg", "page-0008.png"], True),
        *[
            (
                [f"page-{n:04d}.{'png' if n == png_page else 'jpg'}" for n in range(1, 18)],
                True,
            )
            for png_page in range(1, 13)
        ],
        ([f"page-{n:04d}.{'png' if n == 13 else 'jpg'}" for n in range(1, 18)], False),
        (["page-0001.png"], True),
    ],
)
def test_bookwalker_scan_apply_only_targets_problematic_png(
    tmp_path: Path, entries: list[str], should_apply: bool
) -> None:
    catalog = CatalogService(tmp_path / "catalog.sqlite")
    _work, item, _source, _target, _run, artifact, path = _add_completed_archive(
        catalog, tmp_path, site="bookwalker", archive_entries=entries
    )

    report = prepare_recrawl.scan_catalog(catalog, site="bookwalker")
    assert len(report.recrawl_results(ignore_missing=False)) == int(should_apply)
    applied = prepare_recrawl.apply_scan_results(
        catalog,
        report,
        library_dir=tmp_path / "library",
        backup_root=tmp_path / "backup",
        timestamp="run",
    )
    assert applied.failed == 0
    assert applied.archives_moved == int(should_apply)
    assert applied.items_returned_pending == int(should_apply)
    assert catalog.get_item(item.id).status == ("pending" if should_apply else "completed")
    if should_apply:
        assert not path.exists()
        assert catalog.get_artifact(artifact.id).locator != path.as_posix()
    else:
        assert path.exists()
        assert catalog.get_artifact(artifact.id).locator == path.as_posix()


def test_unexpected_empty_broken_and_missing_archives(tmp_path: Path) -> None:
    policy = prepare_recrawl.archive_policy_for_site("comicdays")
    unexpected = tmp_path / "unexpected.zip"
    _write_zip(unexpected, ["001.gif"])
    empty = tmp_path / "empty.zip"
    _write_zip(empty, [])
    broken = tmp_path / "broken.zip"
    broken.write_bytes(b"not a zip")

    assert prepare_recrawl.inspect_archive(unexpected, policy).classification.value == "UNEXPECTED_FORMAT"
    assert prepare_recrawl.inspect_archive(empty, policy).classification.value == "UNEXPECTED_FORMAT"
    broken_result = prepare_recrawl.inspect_archive(broken, policy)
    assert broken_result.classification.value == "BROKEN"
    assert "BadZipFile" in (broken_result.reason or "")
    assert prepare_recrawl.inspect_archive(tmp_path / "missing.zip", policy).classification.value == "MISSING"


def test_os_metadata_does_not_affect_page_format(tmp_path: Path) -> None:
    path = tmp_path / "metadata.zip"
    _write_zip(path, ["001.jpg", "__MACOSX/._001.jpg", "Thumbs.db", ".DS_Store"])

    result = prepare_recrawl.inspect_archive(
        path, prepare_recrawl.archive_policy_for_site("comicdays")
    )

    assert result.classification is prepare_recrawl.PREFERRED_ONLY
    assert result.preferred_count == 1


@pytest.mark.parametrize("force", [False, True])
def test_ambiguous_artifact_is_classified_and_not_applied(tmp_path: Path, force: bool) -> None:
    catalog = CatalogService(tmp_path / "catalog.sqlite")
    _work, item, _source, _target, run, artifact, first = _add_completed_archive(
        catalog, tmp_path, archive_name="one.zip"
    )
    second = tmp_path / "library" / "宇宙兄弟" / "two.zip"
    _write_zip(second, ["page-0001.jpg"])
    catalog.create_artifact(
        ArtifactInput(
            kind="archive",
            format="zip",
            sha256="b" * 64,
            byte_size=second.stat().st_size,
            storage_backend="filesystem",
            locator=second.as_posix(),
            state="present",
        ),
        item_id=item.id,
        crawl_run_id=run.id,
    )

    report = prepare_recrawl.scan_catalog(
        catalog, site="comicdays", work="宇宙兄弟", item_ids=[item.id] if force else None, force=force,
    )
    assert report.results[0].classification is prepare_recrawl.AMBIGUOUS_ARTIFACT
    applied = prepare_recrawl.apply_scan_results(
        catalog,
        report,
        library_dir=tmp_path / "library",
        backup_root=tmp_path / "backup",
        timestamp="run",
    )

    assert applied.skipped_ambiguous == 1
    assert applied.failed == 0
    assert first.exists() and second.exists()
    assert catalog.get_item(item.id).status == "completed"
    assert catalog.get_artifact(artifact.id).locator == first.as_posix()


@pytest.mark.parametrize(("site", "extension"), [
    ("comicdays", "jpg"), ("herosweb", "webp"),
    *((site, "webp") for site in ("piccoma", "championcross", "mangapark")),
])
def test_default_output_shows_only_problems_and_show_all_adds_preferred(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], site: str, extension: str,
) -> None:
    catalog = CatalogService(tmp_path / "catalog.sqlite")
    _add_completed_archive(catalog, tmp_path, site=site, archive_name="preferred.zip",
                           archive_entries=[f"page-0001.{extension}"])
    _add_completed_archive(
        catalog,
        tmp_path,
        site=site,
        work_key="work-2",
        item_title="第102話",
        archive_name="fallback.zip",
        archive_entries=["page-0001.png"],
    )

    assert recrawl_cli.main(["--site", site, "--catalog", str(catalog.path)]) == 0
    output = capsys.readouterr().out
    assert "FALLBACK_INCLUDED" in output
    assert "preferred.zip" not in output
    assert "PREFERRED_ONLY: 1" in output
    assert "FALLBACK_INCLUDED: 1" in output

    assert recrawl_cli.main(
        ["--site", site, "--catalog", str(catalog.path), "--show-all"]
    ) == 0
    output = capsys.readouterr().out
    assert "preferred.zip" in output


def test_scan_evidence_and_unknown_policy_are_read_only(tmp_path):
    catalog = CatalogService(tmp_path / "catalog.sqlite")
    work, item, source, _, run, artifact, archive = _add_completed_archive(
        catalog, tmp_path, site="unknown-site", archive_entries=["page-0001.png", "page-0002.webp"],
    )
    _add_completed_archive(
        catalog, tmp_path, work_key="outside", archive_name="outside.zip", assigned=False,
    )
    watchlist = tmp_path / "watchlist.yaml"
    stored = [path.read_bytes() for path in (catalog.path, watchlist, archive)]
    report = prepare_recrawl.scan_catalog(catalog, work_key=work.work_key)
    result, = report.results
    assert result.classification is prepare_recrawl.ArchiveClassification.UNKNOWN
    assert (result.item.id, result.source.id, result.run.id, result.artifact.id) == (
        item.id, source.id, run.id, artifact.id,
    )
    assert result.sha256 == hashlib.sha256(stored[-1]).hexdigest()
    assert result.inspection.extension_counts == ((".png", 1), (".webp", 1))
    assert result.inspection.page_count == 2
    assert result.scope_revision and result.policy_revision
    assert [path.read_bytes() for path in (catalog.path, watchlist, archive)] == stored
    assert not prepare_recrawl.scan_catalog(catalog, work_key="outside").results
    archive.write_bytes(b"unrelated content")
    result, = prepare_recrawl.scan_catalog(catalog, work_key=work.work_key).results
    assert result.classification is prepare_recrawl.AMBIGUOUS_ARTIFACT


def test_scan_reports_unsafe_members_without_extracting_files(tmp_path):
    path = tmp_path / "unsafe.zip"
    _write_zip(path, ["../outside.jpg"])
    assert prepare_recrawl.inspect_archive(
        path, prepare_recrawl.archive_policy_for_site("comicdays"),
    ).classification is prepare_recrawl.BROKEN
    assert not (tmp_path.parent / "outside.jpg").exists()


def _recrawl_paths(tmp_path, catalog):
    return RecrawlPaths(
        catalog.path, tmp_path / "watchlist.yaml", tmp_path / "library",
        tmp_path / "backup", tmp_path / "crawl-status", tmp_path / "management",
    )


@pytest.mark.parametrize("interrupted_at", ["file_moved", "catalog_committed"])
def test_prepare_restart_recovers_catalog_and_files(tmp_path, interrupted_at):
    catalog = CatalogService(tmp_path / "catalog.sqlite")
    work, item, _, _, _, artifact, archive = _add_completed_archive(
        catalog, tmp_path, archive_entries=["page-0001.png"],
    )
    paths = _recrawl_paths(tmp_path, catalog)
    before_item = catalog.get_item(item.id)
    before_artifact = catalog.get_artifact(artifact.id)
    archived_bytes = archive.read_bytes()
    row, = prepare_recrawl.scan_catalog(catalog, work_key=work.work_key).results
    preview = preview_recrawl(paths, (row,))

    def interrupt(stage):
        if stage == interrupted_at:
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        apply_selected(paths, preview, checkpoint=interrupt)
    assert paths.journal.is_file()
    assert "recrawl_recovery_required" in check_work_deletion_gate(catalog.path)
    assert not archive.exists()
    if interrupted_at == "catalog_committed":
        assert recover_recrawl(paths, work.work_key) == "committed"
        assert catalog.get_item(item.id).status == "pending"
        operation, = recrawl_history(paths, work.work_key)
        assert undo_recrawl(paths, work.work_key, operation["operation"]) == "committed"
    else:
        assert recover_recrawl(paths, work.work_key) == "rolled_back"
        assert not recrawl_history(paths, work.work_key)
    assert archive.read_bytes() == archived_bytes
    assert catalog.get_item(item.id) == before_item
    assert catalog.get_artifact(artifact.id) == before_artifact
    assert not check_work_deletion_gate(catalog.path)


def test_quality_decision_survives_pure_rename_and_rejects_changed_bytes(tmp_path):
    catalog = CatalogService(tmp_path / "catalog.sqlite")
    work, item, _, _, _, artifact, archive = _add_completed_archive(
        catalog, tmp_path, archive_entries=["page-0001.png"],
    )
    paths = _recrawl_paths(tmp_path, catalog)
    report = prepare_recrawl.scan_catalog(catalog, work_key=work.work_key)
    save_decisions(paths, work.work_key, report.results, "accept")
    assert decisions(paths, work.work_key, report) == {item.id: "accept"}
    renamed = archive.rename(archive.with_name("renumbered.zip"))
    catalog.update_artifact_locators({artifact.id: (artifact.locator, renamed.as_posix())})
    report = prepare_recrawl.scan_catalog(catalog, work_key=work.work_key)
    assert decisions(paths, work.work_key, report) == {item.id: "accept"}
    preview = preview_recrawl(paths, report.results)
    renamed.write_bytes(b"outside writer")
    with pytest.raises(prepare_recrawl.PrepareRecrawlError, match="入力ZIPが変わりました"):
        apply_selected(paths, preview)
    fresh = prepare_recrawl.scan_catalog(catalog, work_key=work.work_key)
    assert not decisions(paths, work.work_key, fresh)
    assert catalog.get_item(item.id).status == "completed"


def test_site_work_and_work_only_scopes_are_exact(tmp_path: Path) -> None:
    catalog = CatalogService(tmp_path / "catalog.sqlite")
    _add_completed_archive(catalog, tmp_path, site="comicdays", work_key="comic", archive_name="comic.zip")
    _add_completed_archive(
        catalog,
        tmp_path,
        site="mangaone",
        work_key="manga",
        archive_name="manga.zip",
        archive_entries=["page-0001.webp"],
    )
    _add_completed_archive(
        catalog,
        tmp_path,
        site="comicdays",
        work_title="別作品",
        work_key="other",
        archive_name="other.zip",
        archive_entries=["page-0001.png"],
    )

    site_report = prepare_recrawl.scan_catalog(catalog, site="comicdays", work="宇宙兄弟")
    assert [result.item.item_title for result in site_report.results] == ["第101話"]
    work_report = prepare_recrawl.scan_catalog(catalog, work="宇宙兄弟")
    assert len(work_report.results) == 2
    assert {result.site for result in work_report.results} == {"comicdays", "mangaone"}


def test_no_scope_is_cli_error() -> None:
    assert recrawl_cli.main([]) == 1


@pytest.mark.parametrize("force", [False, True])
@pytest.mark.parametrize("preferred", [False, True])
def test_explicit_item_ids_limit_inspection_and_apply(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
    force: bool, preferred: bool,
) -> None:
    catalog = CatalogService(tmp_path / "catalog.sqlite")
    entries = ["page-0001.png", "page-0002.jpg"] if preferred else ["page-0001.png"]
    records = [
        _add_completed_archive(
            catalog, tmp_path, site="bookwalker", work_key=f"work-{index}",
            archive_name=f"{index}.zip", archive_entries=entries,
        ) for index in range(3)
    ]
    chosen = [records[0][1].id, records[1][1].id]
    inspected = []
    original_inspect = prepare_recrawl.inspect_archive

    def track_inspection(path, policy):
        inspected.append(Path(path))
        return original_inspect(path, policy)

    monkeypatch.setattr(prepare_recrawl, "inspect_archive", track_inspection)
    report = prepare_recrawl.scan_catalog(catalog, item_ids=[*chosen, chosen[0]], force=force)
    assert report.selected_item_ids == tuple(chosen)
    assert report.scanned_completed_items == 2
    assert inspected == [records[0][6], records[1][6]]
    assert len(report.recrawl_results(ignore_missing=False)) == (2 if force or not preferred else 0)
    before = {record[1].id: record[6].read_bytes() for record in records}
    args = ["--catalog", str(catalog.path), "--item-id", str(chosen[1]),
            "--item-id", str(chosen[0]), "--item-id", str(chosen[0])]
    if force:
        args.append("--force")
    assert recrawl_cli.main(args) == 0
    output = capsys.readouterr().out
    assert "Dry-run only." in output
    if preferred and force:
        assert "PREFERRED_ONLY (explicit recrawl)" in output
        assert "recrawl candidates: 2" in output
    assert all(record[6].read_bytes() == before[record[1].id] for record in records)
    assert all(catalog.get_item(record[1].id).status == "completed" for record in records)
    args.extend(["--apply", "--library-dir", str(tmp_path / "library"),
                 "--backup-root", str(tmp_path / "backup")])
    assert recrawl_cli.main(args) == 0
    should_apply = force or not preferred
    for index, record in enumerate(records):
        item, source, run, artifact, path = record[1], record[2], record[4], record[5], record[6]
        changed = should_apply and index < 2
        assert catalog.get_item(item.id).status == ("pending" if changed else "completed")
        updated = catalog.get_artifact(artifact.id)
        assert updated.state == "present"
        assert Path(updated.locator).read_bytes() == before[item.id]
        assert path.exists() is not changed
        assert catalog.get_source(source.id) == source
        assert catalog.get_crawl_run(run.id).status == "succeeded"


@pytest.mark.parametrize("invalid", ["unknown", "pending", "site", "work"])
def test_invalid_explicit_item_scope_prevents_all_apply(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], invalid: str,
) -> None:
    catalog = CatalogService(tmp_path / "catalog.sqlite")
    record = _add_completed_archive(catalog, tmp_path, archive_entries=["page-0001.png"])
    item, path = record[1], record[6]
    args = ["--catalog", str(catalog.path), "--item-id", str(item.id), "--force", "--apply"]
    if invalid == "unknown":
        args.extend(["--item-id", "999999"])
    elif invalid == "pending":
        catalog.mark_item_pending(item.id)
    elif invalid == "site":
        args.extend(["--site", "bookwalker"])
    else:
        args.extend(["--work", "other work"])
    before = path.read_bytes()
    assert recrawl_cli.main(args) == 1
    assert "not completed items in the selected acquisition scope" in capsys.readouterr().err
    assert path.read_bytes() == before
    assert catalog.get_item(item.id).status == ("pending" if invalid == "pending" else "completed")


@pytest.mark.parametrize("value", ["0", "-1", "invalid"])
def test_invalid_item_id_is_cli_error(value: str) -> None:
    with pytest.raises(SystemExit) as exc:
        recrawl_cli.main(["--item-id", value])
    assert exc.value.code == 2


def test_force_without_item_scope_is_rejected_before_opening_catalog(tmp_path: Path) -> None:
    path = tmp_path / "must-not-create.sqlite"
    assert recrawl_cli.main(["--site", "bookwalker", "--force", "--catalog", str(path)]) == 1
    assert not path.exists()


@pytest.mark.parametrize("site", ["comicdays", "ebookjapan", "hanayume", "younganimal", "yanmaga", "herosweb"])
def test_fallback_apply_moves_archive_updates_locator_and_pending(tmp_path: Path, site: str) -> None:
    catalog = CatalogService(tmp_path / "catalog.sqlite")
    _work, item, _source, _target, _run, artifact, archive_path = _add_completed_archive(
        catalog,
        tmp_path,
        site=site,
        archive_entries=["page-0001.jpg" if site == "comicdays" else "page-0001.webp", "page-0002.png"],
    )
    original = archive_path.read_bytes()
    source_before = catalog.get_source(_source.id)
    run_before = catalog.get_crawl_run(_run.id)
    report = prepare_recrawl.scan_catalog(catalog, site=site)
    assert report.results[0].classification is prepare_recrawl.FALLBACK_INCLUDED
    applied = prepare_recrawl.apply_scan_results(
        catalog,
        report,
        library_dir=tmp_path / "library",
        backup_root=tmp_path / "backup",
        timestamp="run",
    )

    backup = tmp_path / "backup" / "run" / "宇宙兄弟" / "101.zip"
    assert applied.archives_moved == 1
    assert applied.items_returned_pending == 1
    assert not archive_path.exists() and backup.exists()
    assert backup.read_bytes() == original
    updated = catalog.get_artifact(artifact.id)
    assert updated.locator == backup.as_posix()
    assert updated.state == "present"
    assert catalog.get_item(item.id).status == "pending"
    assert catalog.get_source(_source.id) == source_before
    assert catalog.get_crawl_run(_run.id) == run_before


def test_broken_apply_moves_zip_and_returns_item_to_pending(tmp_path: Path) -> None:
    catalog = CatalogService(tmp_path / "catalog.sqlite")
    _work, item, _source, _target, _run, artifact, _archive_path = _add_completed_archive(
        catalog, tmp_path, archive_name="broken.zip", raw_bytes=b"broken",
    )
    report = prepare_recrawl.scan_catalog(catalog, site="comicdays")
    assert report.results[0].classification is prepare_recrawl.BROKEN
    applied = prepare_recrawl.apply_scan_results(
        catalog,
        report,
        library_dir=tmp_path / "library",
        backup_root=tmp_path / "backup",
        timestamp="run",
    )

    assert applied.archives_moved == 1
    assert catalog.get_item(item.id).status == "pending"
    assert catalog.get_artifact(artifact.id).state == "present"


def test_missing_default_marks_artifact_missing_and_pending(tmp_path: Path) -> None:
    catalog = CatalogService(tmp_path / "catalog.sqlite")
    _work, item, _source, _target, _run, artifact, archive_path = _add_completed_archive(
        catalog, tmp_path, archive_name="missing.zip"
    )
    archive_path.unlink()
    report = prepare_recrawl.scan_catalog(catalog, site="comicdays")
    applied = prepare_recrawl.apply_scan_results(
        catalog, report, timestamp="run", library_dir=tmp_path / "library",
        backup_root=tmp_path / "backup",
    )

    assert report.results[0].classification is prepare_recrawl.MISSING
    assert applied.artifacts_marked_missing == 1
    assert applied.items_returned_pending == 1
    assert catalog.get_artifact(artifact.id).state == "missing"
    assert catalog.get_item(item.id).status == "pending"


@pytest.mark.parametrize(("site", "extension"), [
    ("comicdays", "jpg"), ("ebookjapan", "webp"), ("herosweb", "webp"),
    *((site, "webp") for site in ("piccoma", "championcross", "mangapark")),
])
def test_preferred_apply_is_unchanged(tmp_path: Path, site: str, extension: str) -> None:
    catalog = CatalogService(tmp_path / "catalog.sqlite")
    _work, item, _source, _target, _run, artifact, archive_path = _add_completed_archive(
        catalog, tmp_path, site=site, archive_entries=[f"page-0001.{extension}"]
    )
    report = prepare_recrawl.scan_catalog(catalog, site=site)
    assert report.results[0].classification is prepare_recrawl.PREFERRED_ONLY
    applied = prepare_recrawl.apply_scan_results(catalog, report, timestamp="run")

    assert applied.archives_moved == 0
    assert archive_path.exists()
    assert catalog.get_artifact(artifact.id).locator == archive_path.as_posix()
    assert catalog.get_item(item.id).status == "completed"


def test_backup_collision_never_overwrites_or_updates_catalog(tmp_path: Path) -> None:
    catalog = CatalogService(tmp_path / "catalog.sqlite")
    _work, item, _source, _target, _run, artifact, archive_path = _add_completed_archive(
        catalog, tmp_path, archive_entries=["page-0001.png"]
    )
    collision = tmp_path / "backup" / "run" / "宇宙兄弟" / "101.zip"
    collision.parent.mkdir(parents=True)
    collision.write_bytes(b"keep")
    report = prepare_recrawl.scan_catalog(catalog, site="comicdays")
    applied = prepare_recrawl.apply_scan_results(
        catalog,
        report,
        library_dir=tmp_path / "library",
        backup_root=tmp_path / "backup",
        timestamp="run",
    )

    assert applied.failed == 1
    assert collision.read_bytes() == b"keep"
    assert archive_path.exists()
    assert catalog.get_artifact(artifact.id).locator == archive_path.as_posix()
    assert catalog.get_item(item.id).status == "completed"


@pytest.mark.parametrize("force", [False, True])
def test_ignore_missing_excludes_problem_recrawl_and_apply_changes(tmp_path: Path, force: bool) -> None:
    catalog = CatalogService(tmp_path / "catalog.sqlite")
    _work, item, _source, _target, _run, artifact, archive_path = _add_completed_archive(
        catalog, tmp_path, archive_name="missing.zip"
    )
    archive_path.unlink()
    report = prepare_recrawl.scan_catalog(
        catalog, site="comicdays", item_ids=[item.id] if force else None, force=force,
    )
    assert len(report.problem_results(ignore_missing=True)) == 0
    assert len(report.recrawl_results(ignore_missing=True)) == 0
    applied = prepare_recrawl.apply_scan_results(
        catalog, report, ignore_missing=True, timestamp="run"
    )

    assert applied.archives_moved == 0
    assert applied.artifacts_marked_missing == 0
    assert applied.items_returned_pending == 0
    assert catalog.get_artifact(artifact.id).state == "present"
    assert catalog.get_item(item.id).status == "completed"


def test_ignore_missing_show_all_marks_item_ignored_and_summary_count(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    catalog = CatalogService(tmp_path / "catalog.sqlite")
    _add_completed_archive(catalog, tmp_path, archive_name="missing.zip")[6].unlink()

    assert recrawl_cli.main(
        [
            "--site",
            "comicdays",
            "--catalog",
            str(catalog.path),
            "--ignore-missing",
            "--show-all",
        ]
    ) == 0
    output = capsys.readouterr().out
    assert "MISSING (ignored)" in output
    assert "ignored missing: 1" in output
    assert "problems: 0" in output
    assert "recrawl candidates: 0" in output


def test_unsupported_explicit_site_fails_closed(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code = recrawl_cli.main(
        ["--site", "unknown-site", "--catalog", str(tmp_path / "missing.sqlite")]
    )
    assert code == 1
    assert "unsupported archive policy for site=unknown-site" in capsys.readouterr().err
