import hashlib
import json
from collections import Counter
from datetime import datetime
from pathlib import Path

import pytest

from screenshot_crawler.batch import BatchPlanner, BatchPlanningError
from screenshot_crawler.catalog import (
    ArtifactInput,
    CatalogService,
    ItemInput,
    SourceInput,
    SourceTargetInput,
    Work,
    WorkInput,
)
from screenshot_crawler.catalog.service import JST
from screenshot_crawler.core.packaging import archive_stem
from screenshot_crawler.site_policies import (
    BookWalkerSitePolicy,
    MagapokeSitePolicy,
    MangaOneSitePolicy,
    SitePolicyError,
    SitePolicyRegistry,
    ZeblackSitePolicy,
)
from screenshot_crawler.site_policies.base import PolicyDecision, SitePolicy
from screenshot_crawler.watchlist.reconcile import ScopeReconciler
from screenshot_crawler.watchlist.service import WatchlistService
from tests.helpers.acquisition_scope import synchronized_legacy_watchlist

NOW = datetime(2026, 9, 17, 15, 0, tzinfo=JST)


def make_registry() -> SitePolicyRegistry:
    registry = SitePolicyRegistry()
    registry.register("mangaone", MangaOneSitePolicy)
    return registry


def make_magapoke_registry() -> SitePolicyRegistry:
    registry = SitePolicyRegistry()
    registry.register("magapoke", MagapokeSitePolicy)
    return registry


def test_access_resource_contract_is_policy_owned() -> None:
    assert MagapokeSitePolicy().supported_access_resources() == (
        "work_ticket",
        "premium_ticket",
    )
    assert MagapokeSitePolicy().ordered_access_resource_passes() == (
        "work_ticket",
        "premium_ticket",
    )
    assert MagapokeSitePolicy().additional_access_resource_passes() == (
        "premium_ticket",
    )
    assert MangaOneSitePolicy().supported_access_resources() == ()
    assert BookWalkerSitePolicy().ordered_access_resource_passes() == ()


def test_display_position_order_keeps_work_key_blocks_and_unknowns_stable(
    tmp_path: Path,
) -> None:
    class DisplayPositionPolicy(SitePolicy):
        site = "display-position-test"

        def batch_ordering(self):
            return "display_position"

        def evaluate(self, source, *, now, quota_available):
            del now, quota_available
            if source.site != self.site:
                return PolicyDecision(False, None, "wrong_site")
            if not source.available:
                return PolicyDecision(False, None, "unavailable")
            if source.access_mode == "quota":
                return PolicyDecision(
                    True,
                    "quota",
                    "test_quota_candidate",
                    consumes_quota=True,
                    quota_resource="test_resource",
                )
            return PolicyDecision(True, "direct", "test_direct_candidate")

    catalog = CatalogService(tmp_path / "catalog.sqlite")
    first_work = catalog.create_work(WorkInput(work_key="work-first", title="First"))
    second_work = catalog.create_work(WorkInput(work_key="work-second", title="Second"))
    watchlist = WatchlistService(tmp_path / "watchlist.yaml")
    watchlist.add(
        key="key-b",
        work_key=first_work.work_key,
        site="display-position-test",
        url="https://example.invalid/first/b",
        label="Key B",
        archive_order=2,
    )
    watchlist.add(
        key="key-a",
        work_key=first_work.work_key,
        site="display-position-test",
        url="https://example.invalid/first/a",
        label="Key A",
        archive_order=1,
    )
    watchlist.add(
        key="key-c",
        work_key=second_work.work_key,
        site="display-position-test",
        url="https://example.invalid/second/c",
        label="Key C",
    )
    watchlist.add(
        key="key-d",
        work_key=second_work.work_key,
        site="display-position-test",
        url="https://example.invalid/second/d",
        label="Key D",
    )

    def add_candidate(
        work: Work,
        *,
        key: str | None,
        label: str,
        position: int | None,
    ) -> None:
        item = catalog.create_item(
            ItemInput(item_title=label, order_label=label), work_id=work.id
        )
        source = catalog.create_source(
            SourceInput(
                site="display-position-test",
                external_id=label,
                discovery_key=key,
                access_mode="owned",
                available=True,
                display_position=position,
            ),
            item_id=item.id,
        )
        catalog.create_source_target(
            SourceTargetInput(
                backend="web", locator=f"https://example.invalid/source/{label}"
            ),
            source_id=source.id,
        )

    # A NULL key first appears before key-b and keeps that group position.
    add_candidate(first_work, key=None, label="first-null-4", position=4)
    add_candidate(first_work, key="key-b", label="b-4", position=4)
    add_candidate(first_work, key=None, label="first-null-2", position=2)
    # key-b first appears before key-a, while archive_order and display_position
    # would otherwise put key-a first and interleave their positions.
    add_candidate(first_work, key="key-a", label="a-1", position=1)
    add_candidate(first_work, key="key-b", label="b-2", position=2)
    add_candidate(first_work, key="key-a", label="a-3", position=3)
    # Position ties are stable. Here NULL first appears between key-c and key-d;
    # its position stays in the middle even when another NULL source follows.
    add_candidate(second_work, key="key-c", label="c-16", position=16)
    add_candidate(second_work, key="key-c", label="c-1-first", position=1)
    add_candidate(second_work, key="key-c", label="c-1-second", position=1)
    add_candidate(second_work, key=None, label="middle-null-unknown-first", position=None)
    add_candidate(second_work, key="key-d", label="d-1", position=1)
    add_candidate(second_work, key=None, label="middle-null-1", position=1)
    add_candidate(second_work, key=None, label="middle-null-unknown-second", position=None)

    policies = SitePolicyRegistry()
    policies.register("display-position-test", DisplayPositionPolicy)
    planner = BatchPlanner(
        catalog,
        policies,
        watchlist=watchlist,
        library_dir=tmp_path / "Books",
    )
    plan = planner.plan(site="display-position-test", now=NOW)

    assert [candidate.metadata["order"] for candidate in plan.candidates] == [
        "first-null-2",
        "first-null-4",
        "b-2",
        "b-4",
        "a-1",
        "a-3",
        "c-1-first",
        "c-1-second",
        "c-16",
        "middle-null-1",
        "middle-null-unknown-first",
        "middle-null-unknown-second",
        "d-1",
    ]


def test_display_position_order_preserves_direct_quota_slots_and_quota_selection(
    tmp_path: Path,
) -> None:
    class OneQuotaDisplayPositionPolicy(SitePolicy):
        site = "display-position-quota-test"

        def batch_ordering(self):
            return "display_position"

        def available_quota(self, sources, now):
            del sources, now
            return 1

        def evaluate(self, source, *, now, quota_available):
            del now, quota_available
            if source.access_mode == "quota":
                return PolicyDecision(
                    True,
                    "quota",
                    "test_quota_candidate",
                    consumes_quota=True,
                    quota_resource="test_resource",
                )
            return PolicyDecision(True, "direct", "test_direct_candidate")

    catalog = CatalogService(tmp_path / "catalog.sqlite")
    work = catalog.create_work(WorkInput(work_key="pool-work", title="Pool"))
    watchlist = WatchlistService(tmp_path / "watchlist.yaml")
    watchlist.add(
        key="pool-key",
        work_key=work.work_key,
        site="display-position-quota-test",
        url="https://example.invalid/pool",
        label="Pool",
    )
    for label, position, access_mode in (
        ("direct-4", 4, "owned"),
        ("quota-3", 3, "quota"),
        ("direct-2", 2, "owned"),
        ("quota-1", 1, "quota"),
    ):
        item = catalog.create_item(
            ItemInput(item_title=label, order_key=f"{position:02d}", order_label=label),
            work_id=work.id,
        )
        source = catalog.create_source(
            SourceInput(
                site="display-position-quota-test",
                external_id=label,
                discovery_key="pool-key",
                access_mode=access_mode,
                available=True,
                display_position=position,
            ),
            item_id=item.id,
        )
        catalog.create_source_target(
            SourceTargetInput(
                backend="web", locator=f"https://example.invalid/pool/{label}"
            ),
            source_id=source.id,
        )

    policies = SitePolicyRegistry()
    policies.register("display-position-quota-test", OneQuotaDisplayPositionPolicy)
    planner = BatchPlanner(
        catalog,
        policies,
        watchlist=watchlist,
        library_dir=tmp_path / "Books",
    )
    plan = planner.plan(site="display-position-quota-test", now=NOW)

    assert [candidate.metadata["order"] for candidate in plan.candidates] == [
        "direct-2",
        "direct-4",
        "quota-1",
    ]
    assert [candidate.access_strategy for candidate in plan.candidates] == [
        "direct",
        "direct",
        "quota",
    ]
    assert sum(candidate.consumes_quota for candidate in plan.candidates) == 1
    assert plan.quota_available == 1
    assert plan.quota_remaining == 0
    assert [(entry.reason, entry.source_id) for entry in plan.skipped] == [
        ("quota_exhausted", 2)
    ]


def test_planner_rejects_unsupported_explicit_resource(tmp_path: Path) -> None:
    service = CatalogService(tmp_path / "catalog.sqlite")

    with pytest.raises(BatchPlanningError, match="Unsupported access resource"):
        BatchPlanner(service, make_registry()).plan(
            site="mangaone",
            now=NOW,
            quota_resource="premium_ticket",
        )


@pytest.mark.parametrize(
    ("policy", "resource"),
    [
        (MagapokeSitePolicy(), "unknown_resource"),
        (MangaOneSitePolicy(), "premium_ticket"),
        (BookWalkerSitePolicy(), "work_ticket"),
    ],
)
def test_unsupported_access_resource_is_explicitly_rejected(
    policy: object,
    resource: str,
) -> None:
    with pytest.raises(SitePolicyError, match="Unsupported access resource for site"):
        policy.validate_access_resource(resource)  # type: ignore[attr-defined]


def add_source(
    service: CatalogService,
    *,
    item: ItemInput,
    external_id: str,
    access_mode: str = "quota",
    free_until: str | None = None,
    available: bool = True,
    discovery_key: str | None = None,
    quota_started_at: str | None = None,
    access_granted_until: str | None = None,
    display_position: int | None = None,
    work: WorkInput | Work | None = None,
):
    if isinstance(work, Work):
        catalog_item = service.create_item(item, work_id=work.id)
    else:
        catalog_item = add_item(
            service,
            item,
            work=work or WorkInput(
                work_key=f"work-{external_id}",
                title=item.item_title or external_id,
            ),
        )
    source = service.create_source(
        SourceInput(
            site="mangaone",
            external_id=external_id,
            discovery_key=discovery_key,
            access_mode=access_mode,
            free_until=free_until,
            available=available,
            quota_started_at=quota_started_at,
            access_granted_until=access_granted_until,
            display_position=display_position,
        ),
        item_id=catalog_item.id,
    )
    service.create_source_target(
        SourceTargetInput(
            backend="web",
            locator=f"https://manga-one.example/chapter/{external_id}",
        ),
        source_id=source.id,
    )
    return catalog_item, source


def add_item(
    service: CatalogService,
    item: ItemInput,
    *,
    work: WorkInput | None = None,
):
    work = work or WorkInput(
        work_key=f"work-item-{item.item_title or 'default'}",
        title=item.item_title or "Test work",
    )
    catalog_work = service.create_work(work)
    return service.create_item(item, work_id=catalog_work.id)


def plan_for(service: CatalogService, *, now: datetime = NOW):
    watchlist = synchronized_legacy_watchlist(service)
    return BatchPlanner(service, make_registry(), watchlist=watchlist).plan(
        site="mangaone", now=now
    )


def magapoke_plan_for(service: CatalogService, *, now: datetime = NOW):
    watchlist = synchronized_legacy_watchlist(service)
    return BatchPlanner(service, make_magapoke_registry(), watchlist=watchlist).plan(
        site="magapoke", now=now
    )


def test_grant_only_plan_skips_output_occupancy_but_capture_plan_does_not(
    tmp_path: Path,
) -> None:
    service = CatalogService(tmp_path / "catalog.sqlite")
    work = service.create_work(WorkInput(work_key="grant-output", title="Grant output"))
    item, source = add_magapoke_source(
        service,
        work=work,
        order_label="Episode 1",
        external_id="grant-output-1",
    )
    service.update_source_external_state(
        "magapoke", source.external_id, access_mode="quota"
    )
    watchlist = synchronized_legacy_watchlist(service)
    library_dir = tmp_path / "Books"
    planner = BatchPlanner(
        service,
        make_magapoke_registry(),
        watchlist=watchlist,
        library_dir=library_dir,
    )
    initial = planner.plan(
        site="magapoke",
        now=NOW,
        quota_resource="work_ticket",
        output_mode="grant_only",
    )
    candidate = next(value for value in initial.candidates if value.source_id == source.id)
    stem, title, genre, _order, _author = archive_stem(candidate.metadata)
    archive_path = library_dir / genre / title / f"{stem}.zip"
    status_path = tmp_path / "crawl-status" / genre / title / f"{stem}.json"
    archive_path.parent.mkdir(parents=True)
    status_path.parent.mkdir(parents=True)
    archive_path.write_bytes(b"occupied ZIP")
    status_path.write_bytes(b"occupied status")

    grant_plan = planner.plan(
        site="magapoke",
        now=NOW,
        quota_resource="work_ticket",
        output_mode="grant_only",
    )
    assert [value.source_id for value in grant_plan.candidates] == [source.id]
    with pytest.raises(BatchPlanningError, match="Candidate output already exists"):
        planner.plan(site="magapoke", now=NOW, quota_resource="work_ticket")
    assert archive_path.read_bytes() == b"occupied ZIP"
    assert status_path.read_bytes() == b"occupied status"
    assert service.get_item(item.id).status == "pending"


def test_deferred_normal_plan_only_checks_immediate_capture_candidates(
    tmp_path: Path,
) -> None:
    service = CatalogService(tmp_path / "catalog.sqlite")
    work = service.create_work(WorkInput(work_key="zeblack-output", title="Zeblack"))
    candidates = []
    for label, access_mode in (("Episode 1", "free"), ("Episode 2", "quota")):
        item = service.create_item(
            ItemInput(item_title=label, order_label=label), work_id=work.id
        )
        source = service.create_source(
            SourceInput(
                site="zeblack",
                external_id=f"zeblack-{label}",
                access_mode=access_mode,
            ),
            item_id=item.id,
        )
        service.create_source_target(
            SourceTargetInput(
                backend="web", locator=f"https://example.invalid/{label}"
            ),
            source_id=source.id,
        )
        candidates.append(source)
    watchlist = synchronized_legacy_watchlist(service)
    library_dir = tmp_path / "Books"
    policies = SitePolicyRegistry()
    policies.register("zeblack", ZeblackSitePolicy)
    planner = BatchPlanner(
        service,
        policies,
        watchlist=watchlist,
        library_dir=library_dir,
    )
    plan = planner.plan(site="zeblack", now=NOW)
    assert {value.source_id for value in plan.candidates} == {
        value.id for value in candidates
    }
    quota_candidate = next(
        value for value in plan.candidates if value.consumes_quota
    )
    stem, title, genre, _order, _author = archive_stem(quota_candidate.metadata)
    archive_path = library_dir / genre / title / f"{stem}.zip"
    archive_path.parent.mkdir(parents=True)
    archive_path.write_bytes(b"grant-pool occupancy")

    replanned = planner.plan(site="zeblack", now=NOW)
    assert {value.source_id for value in replanned.candidates} == {
        value.id for value in candidates
    }
    assert archive_path.read_bytes() == b"grant-pool occupancy"


def add_magapoke_source(
    service: CatalogService,
    *,
    work,
    order_label: str,
    external_id: str,
    status: str = "pending",
    display_position: int | None = None,
):
    item = service.create_item(
        ItemInput(item_title=order_label, order_label=order_label, status=status),
        work_id=work.id,
    )
    source = service.create_source(
        SourceInput(
            site="magapoke",
            external_id=external_id,
            access_mode="free",
            display_position=display_position,
        ),
        item_id=item.id,
    )
    service.create_source_target(
        SourceTargetInput(
            backend="web", locator=f"https://magapoke.example/episode/{external_id}"
        ),
        source_id=source.id,
    )
    return item, source


def test_pending_only_and_basic_access_modes(tmp_path: Path) -> None:
    service = CatalogService(tmp_path / "catalog.sqlite")
    add_source(service, item=ItemInput(item_title="free"), external_id="free", access_mode="free")
    completed, _ = add_source(
        service,
        item=ItemInput(item_title="completed", status="completed"),
        external_id="completed",
        access_mode="free",
    )
    skipped, _ = add_source(
        service,
        item=ItemInput(item_title="skipped", status="skipped"),
        external_id="skipped",
        access_mode="free",
    )
    external, _ = add_source(
        service,
        item=ItemInput(item_title="external", status="external"),
        external_id="external",
        access_mode="free",
    )
    add_source(
        service,
        item=ItemInput(item_title="unavailable"),
        external_id="unavailable",
        access_mode="owned",
        available=False,
    )
    add_source(service, item=ItemInput(item_title="paid"), external_id="paid", access_mode="paid")
    add_source(
        service,
        item=ItemInput(item_title="unknown"),
        external_id="unknown",
        access_mode="unknown",
    )

    plan = plan_for(service)

    assert [(candidate.item_id, candidate.access_strategy) for candidate in plan.candidates] == [
        (1, "direct")
    ]
    reasons = Counter(skipped.reason for skipped in plan.skipped)
    assert reasons == Counter(
        {"completed": 1, "skipped": 1, "external": 1, "unavailable": 1, "paid": 1, "unknown": 1}
    )
    assert completed.id == 2
    assert skipped.status == "skipped"
    assert external.status == "external"


def test_site_scoped_plan_ignores_other_site_and_orphan_items(tmp_path: Path) -> None:
    service = CatalogService(tmp_path / "catalog.sqlite")
    mangaone_item, _ = add_source(
        service,
        item=ItemInput(item_title="mangaone"),
        external_id="mangaone",
        access_mode="free",
    )
    bookwalker_item = add_item(service, ItemInput(item_title="bookwalker"))
    service.create_source(
        SourceInput(site="bookwalker", external_id="bookwalker"),
        item_id=bookwalker_item.id,
    )
    orphan_item = add_item(service, ItemInput(item_title="orphan"))

    plan = plan_for(service)

    planned_item_ids = {candidate.item_id for candidate in plan.candidates}
    skipped_item_ids = {skipped.item_id for skipped in plan.skipped}
    assert planned_item_ids == {mangaone_item.id}
    assert bookwalker_item.id not in planned_item_ids | skipped_item_ids
    assert orphan_item.id not in planned_item_ids | skipped_item_ids
    assert all(skipped.reason != "no_source" for skipped in plan.skipped)


def test_source_priority_and_metadata_mapping(tmp_path: Path) -> None:
    service = CatalogService(tmp_path / "catalog.sqlite")
    item = add_item(
        service,
        ItemInput(
            order_key="80",
            order_label="第80話-後編",
        ),
        work=WorkInput(
            work_key="work-a",
            title="作品A",
            author="作者A",
            genre="漫画",
        ),
    )
    quota = service.create_source(
        SourceInput(
            site="mangaone",
            external_id="quota",
            access_mode="quota",
        ),
        item_id=item.id,
    )
    service.create_source_target(
        SourceTargetInput(backend="web", locator="https://example.invalid/quota"),
        source_id=quota.id,
    )
    owned = service.create_source(
        SourceInput(
            site="mangaone",
            external_id="owned",
            access_mode="owned",
        ),
        item_id=item.id,
    )
    service.create_source_target(
        SourceTargetInput(backend="web", locator="https://example.invalid/owned"),
        source_id=owned.id,
    )
    free_late = service.create_source(
        SourceInput(
            site="mangaone",
            external_id="free-late",
            access_mode="free",
            free_until="2026-09-17T20:00:00+09:00",
        ),
        item_id=item.id,
    )
    service.create_source_target(
        SourceTargetInput(backend="web", locator="https://example.invalid/free-late"),
        source_id=free_late.id,
    )
    nearest = service.create_source(
        SourceInput(
            site="mangaone",
            external_id="free-nearest",
            access_mode="free",
            free_until="2026-09-17T16:00:00+09:00",
        ),
        item_id=item.id,
    )
    service.create_source_target(
        SourceTargetInput(backend="web", locator="https://example.invalid/free-nearest"),
        source_id=nearest.id,
    )

    plan = plan_for(service)

    assert len(plan.candidates) == 1
    candidate = plan.candidates[0]
    assert candidate.source_id == nearest.id
    assert candidate.source_id != owned.id
    assert candidate.access_mode == "free"
    assert candidate.access_strategy == "direct"
    assert candidate.metadata == {
        "title": "作品A",
        "author": "作者A",
        "order": "第80話-後編",
        "genre": "漫画",
    }


def test_batch_metadata_uses_source_display_position_for_archive_order(
    tmp_path: Path,
) -> None:
    service = CatalogService(tmp_path / "catalog.sqlite")
    item, _ = add_source(
        service,
        item=ItemInput(order_label="番外編"),
        external_id="positioned",
        access_mode="free",
        display_position=3,
        work=WorkInput(
            work_key="positioned-work",
            title="作品A",
            author="作者A",
            genre="漫画",
        ),
    )

    candidate = plan_for(service).candidates[0]

    assert candidate.item_id == item.id
    assert candidate.metadata == {
        "title": "作品A",
        "author": "作者A",
        "order": "番外編",
        "genre": "漫画",
    }
    assert candidate.artifact_prefix == "003"


@pytest.mark.parametrize(
    "history_issue",
    ["wrong_status", "malformed_status", "multiple_latest_artifacts"],
)
def test_existing_legacy_archive_does_not_add_batch_plan_warnings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, history_issue: str,
) -> None:
    service = CatalogService(tmp_path / "catalog.sqlite")
    item, source = add_source(
        service,
        item=ItemInput(item_title="legacy episode"),
        external_id="legacy-episode",
        access_mode="free",
    )
    candidate = plan_for(service).candidates[0]
    _stem, title, genre, _order, _author = archive_stem(candidate.metadata)
    archive_path = tmp_path / "Books" / genre / title / "legacy-name.zip"
    archive_path.parent.mkdir(parents=True)
    archive_bytes = b"existing legacy archive"
    archive_path.write_bytes(archive_bytes)
    target = service.list_source_targets(source_id=source.id)[0]
    run = service.create_crawl_run(
        item_id=item.id,
        source_id=source.id,
        target_id=target.id,
        access_strategy="direct",
        started_at=NOW,
    )
    service.finalize_successful_crawl(
        run.id,
        artifact=ArtifactInput(
            kind="archive",
            format="zip",
            sha256=hashlib.sha256(archive_bytes).hexdigest(),
            byte_size=len(archive_bytes),
            storage_backend="filesystem",
            locator=archive_path.as_posix(),
            state="present",
        ),
        page_count=1,
        stop_reason="end",
        finished_at=NOW,
    )
    service.mark_item_pending(item.id)
    if history_issue == "multiple_latest_artifacts":
        second_archive = archive_path.with_name("second-legacy-name.zip")
        second_archive.write_bytes(b"second historical archive")
        service.create_artifact(
            ArtifactInput(
                kind="archive",
                format="zip",
                sha256="1" * 64,
                byte_size=len(b"second historical archive"),
                storage_backend="filesystem",
                locator=second_archive.as_posix(),
                state="present",
            ),
            item_id=item.id,
            crawl_run_id=run.id,
        )
    status_path = (
        tmp_path / "crawl-status" / genre / title / "legacy-name.json"
    )
    if history_issue != "multiple_latest_artifacts":
        status_path.parent.mkdir(parents=True)
        status_path.write_text(
            "{" if history_issue == "malformed_status" else json.dumps(
                {"archive_path": (tmp_path / "wrong.zip").as_posix()}
            ),
            encoding="utf-8",
        )

    def forbidden_history_scan(*_args, **_kwargs):
        pytest.fail("Batch must not inspect historical archives")

    monkeypatch.setattr(service, "read_work_archive_artifacts", forbidden_history_scan)
    plan = plan_for(service)

    assert [candidate.source_id for candidate in plan.candidates] == [source.id]
    assert plan.warnings == []
    assert archive_path.read_bytes() == archive_bytes
    assert service.get_item(item.id).status == "pending"

@pytest.mark.parametrize("output_mode", ["capture", "grant_only"])
def test_planning_without_candidates_never_reads_historical_archives(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, output_mode: str,
) -> None:
    service = CatalogService(tmp_path / "catalog.sqlite")
    item, _source = add_source(
        service, item=ItemInput(item_title="completed"), external_id="completed",
        access_mode="free",
    )
    watchlist = synchronized_legacy_watchlist(service)
    service.mark_item_completed(item.id)

    def forbidden_history_scan(*_args, **_kwargs):
        pytest.fail("Empty Batch must not inspect historical archives")

    monkeypatch.setattr(service, "read_work_archive_artifacts", forbidden_history_scan)
    planner = BatchPlanner(service, make_registry(), watchlist=watchlist)
    assert not planner.plan(site="mangaone", now=NOW, output_mode=output_mode).candidates


def test_position_resolves_repeated_label_without_disambiguator(tmp_path: Path) -> None:
    service = CatalogService(tmp_path / "catalog.sqlite")
    work = service.create_work(WorkInput(work_key="positioned-work", title="作品A"))
    first_item, first_source = add_source(
        service,
        item=ItemInput(order_label="おまけ"),
        external_id="first",
        access_mode="free",
        display_position=1,
        work=work,
    )
    second_item, second_source = add_source(
        service,
        item=ItemInput(order_label="おまけ"),
        external_id="second",
        access_mode="free",
        display_position=2,
        work=work,
    )

    candidates = {candidate.source_id: candidate for candidate in plan_for(service).candidates}

    assert candidates[first_source.id].item_id == first_item.id
    assert candidates[second_source.id].item_id == second_item.id
    assert candidates[first_source.id].metadata["order"] == "おまけ"
    assert candidates[second_source.id].metadata["order"] == "おまけ"
    assert candidates[first_source.id].artifact_prefix == "001"
    assert candidates[second_source.id].artifact_prefix == "002"
    assert candidates[first_source.id].artifact_disambiguator is None
    assert candidates[second_source.id].artifact_disambiguator is None


def test_position_prefix_is_separate_when_order_label_is_missing(tmp_path: Path) -> None:
    service = CatalogService(tmp_path / "catalog.sqlite")
    item, source = add_source(
        service,
        item=ItemInput(order_label=None),
        external_id="label-less",
        access_mode="free",
        display_position=3,
        work=WorkInput(work_key="label-less-work", title="作品A"),
    )

    candidate = plan_for(service).candidates[0]

    assert candidate.item_id == item.id
    assert candidate.source_id == source.id
    assert candidate.artifact_prefix == "003"
    assert "order" not in candidate.metadata


def test_null_position_collision_gets_generic_artifact_disambiguator(tmp_path: Path) -> None:
    service = CatalogService(tmp_path / "catalog.sqlite")
    work = service.create_work(WorkInput(work_key="mangaone-work", title="作品A"))
    first_item, first_source = add_source(
        service,
        item=ItemInput(item_title="おまけ", order_label="おまけ"),
        external_id="214131",
        access_mode="free",
        work=work,
    )
    second_item, second_source = add_source(
        service,
        item=ItemInput(item_title="おまけ", order_label="おまけ"),
        external_id="214987",
        access_mode="free",
        work=work,
    )

    plan = plan_for(service)
    candidates = {candidate.source_id: candidate for candidate in plan.candidates}

    assert candidates[first_source.id].artifact_disambiguator == "mangaone-214131"
    assert candidates[second_source.id].artifact_disambiguator == "mangaone-214987"
    assert candidates[first_source.id].metadata["order"] == "おまけ"
    assert candidates[second_source.id].metadata["order"] == "おまけ"
    assert candidates[first_source.id].artifact_prefix is None
    assert candidates[second_source.id].artifact_prefix is None
    assert candidates[first_source.id].item_id == first_item.id
    assert candidates[second_source.id].item_id == second_item.id


def test_magapoke_positioned_repeated_labels_keep_normal_filename(tmp_path: Path) -> None:
    service = CatalogService(tmp_path / "catalog.sqlite")
    work = service.create_work(WorkInput(work_key="magapoke-work", title="作品A"))
    _, first_source = add_magapoke_source(
        service,
        work=work,
        order_label="番外編",
        external_id="1",
        display_position=1,
    )
    _, second_source = add_magapoke_source(
        service,
        work=work,
        order_label="番外編",
        external_id="2",
        display_position=2,
    )

    candidates = {candidate.source_id: candidate for candidate in magapoke_plan_for(service).candidates}

    assert candidates[first_source.id].metadata["order"] == "番外編"
    assert candidates[second_source.id].metadata["order"] == "番外編"
    assert candidates[first_source.id].artifact_prefix == "001"
    assert candidates[second_source.id].artifact_prefix == "002"
    assert candidates[first_source.id].artifact_disambiguator is None
    assert candidates[second_source.id].artifact_disambiguator is None


def test_magapoke_batch_orders_each_work_old_to_new_without_reversing_discovery(
    tmp_path: Path,
) -> None:
    service = CatalogService(tmp_path / "catalog.sqlite")
    work_a = service.create_work(WorkInput(work_key="work-a", title="作品A"))
    work_b = service.create_work(WorkInput(work_key="work-b", title="作品B"))
    rows = (
        (work_a, "new", "2026-09-22T00:00:00+09:00"),
        (work_b, "b-old", "2026-09-20T00:00:00+09:00"),
        (work_a, "old", "2026-09-20T00:00:00+09:00"),
        (work_a, "unknown-date", None),
        (work_b, "b-new", "2026-09-22T00:00:00+09:00"),
    )
    for work, external_id, published_at in rows:
        item = service.create_item(
            ItemInput(item_title=external_id, order_label=external_id), work_id=work.id
        )
        source = service.create_source(
            SourceInput(
                site="magapoke",
                external_id=external_id,
                access_mode="free",
                published_at=published_at,
            ),
            item_id=item.id,
        )
        service.create_source_target(
            SourceTargetInput(
                backend="web", locator=f"https://magapoke.example/{external_id}"
            ),
            source_id=source.id,
        )

    plan = magapoke_plan_for(service)

    assert [candidate.metadata["order"] for candidate in plan.candidates] == [
        "old",
        "new",
        "unknown-date",
        "b-old",
        "b-new",
    ]


def test_magapoke_pending_collision_disambiguates_every_item(tmp_path: Path) -> None:
    service = CatalogService(tmp_path / "catalog.sqlite")
    work = service.create_work(WorkInput(work_key="magapoke-work", title="作品A"))
    _, first_source = add_magapoke_source(
        service, work=work, order_label="【番外編(1)】", external_id="100"
    )
    _, second_source = add_magapoke_source(
        service, work=work, order_label="【番外編(1)】", external_id="200"
    )

    candidates = {candidate.source_id: candidate for candidate in magapoke_plan_for(service).candidates}

    assert candidates[first_source.id].artifact_disambiguator == "magapoke-100"
    assert candidates[second_source.id].artifact_disambiguator == "magapoke-200"


def test_magapoke_completed_item_participates_in_collision_detection(tmp_path: Path) -> None:
    service = CatalogService(tmp_path / "catalog.sqlite")
    work = service.create_work(WorkInput(work_key="magapoke-work", title="作品A"))
    completed_item, _ = add_magapoke_source(
        service,
        work=work,
        order_label="【単行本宣伝話】",
        external_id="100",
        status="completed",
    )
    _, pending_source = add_magapoke_source(
        service,
        work=work,
        order_label="【単行本宣伝話】",
        external_id="200",
    )

    plan = magapoke_plan_for(service)

    assert completed_item.id not in {candidate.item_id for candidate in plan.candidates}
    assert plan.candidates[0].source_id == pending_source.id
    assert plan.candidates[0].artifact_disambiguator == "magapoke-200"


def test_magapoke_sanitized_archive_stem_collision_disambiguates_items(
    tmp_path: Path,
) -> None:
    service = CatalogService(tmp_path / "catalog.sqlite")
    work = service.create_work(WorkInput(work_key="magapoke-work", title="作品A"))
    _, first_source = add_magapoke_source(
        service,
        work=work,
        order_label="番外/編",
        external_id="100",
        display_position=3,
    )
    _, second_source = add_magapoke_source(
        service,
        work=work,
        order_label="番外編",
        external_id="200",
        display_position=3,
    )

    candidates = {candidate.source_id: candidate for candidate in magapoke_plan_for(service).candidates}

    assert candidates[first_source.id].artifact_disambiguator == "magapoke-100"
    assert candidates[second_source.id].artifact_disambiguator == "magapoke-200"


def test_same_position_same_label_collision_gets_generic_suffix(tmp_path: Path) -> None:
    service = CatalogService(tmp_path / "catalog.sqlite")
    work = service.create_work(WorkInput(work_key="same-position-work", title="作品A"))
    _, first_source = add_source(
        service,
        item=ItemInput(order_label="番外編"),
        external_id="first",
        access_mode="free",
        display_position=3,
        work=work,
    )
    _, second_source = add_source(
        service,
        item=ItemInput(order_label="番外編"),
        external_id="second",
        access_mode="free",
        display_position=3,
        work=work,
    )

    candidates = {candidate.source_id: candidate for candidate in plan_for(service).candidates}

    assert candidates[first_source.id].metadata["order"] == "番外編"
    assert candidates[second_source.id].metadata["order"] == "番外編"
    assert candidates[first_source.id].artifact_prefix == "003"
    assert candidates[second_source.id].artifact_prefix == "003"
    assert candidates[first_source.id].artifact_disambiguator == "mangaone-first"
    assert candidates[second_source.id].artifact_disambiguator == "mangaone-second"


def test_same_item_multiple_sources_are_not_a_collision(tmp_path: Path) -> None:
    service = CatalogService(tmp_path / "catalog.sqlite")
    work = service.create_work(WorkInput(work_key="multi-source-work", title="作品A"))
    item = service.create_item(ItemInput(order_label="おまけ"), work_id=work.id)
    first_source = service.create_source(
        SourceInput(site="mangaone", external_id="first", access_mode="free"),
        item_id=item.id,
    )
    second_source = service.create_source(
        SourceInput(site="mangaone", external_id="second", access_mode="free"),
        item_id=item.id,
    )
    for source in (first_source, second_source):
        service.create_source_target(
            SourceTargetInput(
                backend="web", locator=f"https://manga-one.example/{source.external_id}"
            ),
            source_id=source.id,
        )

    candidates = plan_for(service).candidates

    assert len(candidates) == 1
    assert candidates[0].artifact_disambiguator is None


def test_mangaone_numeric_order_has_no_artifact_disambiguator(tmp_path: Path) -> None:
    service = CatalogService(tmp_path / "catalog.sqlite")
    _, source = add_source(
        service,
        item=ItemInput(item_title="第80話", order_key="80", order_label="第80話"),
        external_id="214131",
        access_mode="free",
    )

    candidate = plan_for(service).candidates[0]

    assert candidate.source_id == source.id
    assert candidate.artifact_disambiguator is None


def test_non_mangaone_candidate_has_no_artifact_disambiguator(tmp_path: Path) -> None:
    service = CatalogService(tmp_path / "catalog.sqlite")
    work = service.create_work(WorkInput(work_key="book", title="作品"))
    item = service.create_item(ItemInput(item_title="第01巻", order_key="01"), work_id=work.id)
    source = service.create_source(
        SourceInput(site="bookwalker", external_id="book-1", access_mode="owned"),
        item_id=item.id,
    )
    service.create_source_target(
        SourceTargetInput(backend="web", locator="https://example.invalid/book-1"),
        source_id=source.id,
    )

    registry = SitePolicyRegistry()
    registry.register("bookwalker", BookWalkerSitePolicy)
    watchlist = synchronized_legacy_watchlist(service)
    plan = BatchPlanner(service, registry, watchlist=watchlist).plan(
        site="bookwalker", now=NOW
    )

    assert plan.candidates[0].artifact_disambiguator is None


def test_planner_selects_enabled_web_target_and_skips_other_backends(
    tmp_path: Path,
) -> None:
    service = CatalogService(tmp_path / "catalog.sqlite")

    no_target_item = add_item(service, ItemInput(item_title="no target"))
    no_target_source = service.create_source(
        SourceInput(site="mangaone", external_id="no-target", access_mode="free"),
        item_id=no_target_item.id,
    )
    disabled_item = add_item(service, ItemInput(item_title="disabled"))
    disabled_source = service.create_source(
        SourceInput(site="mangaone", external_id="disabled", access_mode="free"),
        item_id=disabled_item.id,
    )
    service.create_source_target(
        SourceTargetInput(backend="web", locator="https://example.invalid/disabled", enabled=False),
        source_id=disabled_source.id,
    )
    android_item = add_item(service, ItemInput(item_title="android only"))
    android_source = service.create_source(
        SourceInput(site="mangaone", external_id="android", access_mode="free"),
        item_id=android_item.id,
    )
    service.create_source_target(
        SourceTargetInput(backend="android", locator="episode_android"),
        source_id=android_source.id,
    )
    selected_item, selected_source = add_source(
        service,
        item=ItemInput(item_title="selected"),
        external_id="selected",
        access_mode="free",
    )
    selected_target = service.find_source_target(selected_source.id, "web")
    assert selected_target is not None
    direct_target = service.create_source_target(
        SourceTargetInput(
            backend="web",
            target_key="direct",
            locator="https://example.invalid/direct",
            priority=50,
        ),
        source_id=selected_source.id,
    )

    plan = plan_for(service)

    assert len(plan.candidates) == 1
    candidate = plan.candidates[0]
    assert (candidate.item_id, candidate.source_id) == (selected_item.id, selected_source.id)
    assert candidate.target_id == direct_target.id
    assert candidate.backend == "web"
    assert candidate.target_key == "direct"
    assert candidate.locator.endswith("/direct")
    assert Counter(skipped.reason for skipped in plan.skipped) == Counter(
        {"no enabled web target": 3}
    )
    assert {skipped.source_id for skipped in plan.skipped} == {
        no_target_source.id,
        disabled_source.id,
        android_source.id,
    }


def test_quota_is_reserved_in_memory_only(tmp_path: Path) -> None:
    service = CatalogService(tmp_path / "catalog.sqlite")
    for index in range(5):
        add_source(
            service,
            item=ItemInput(item_title=f"quota-{index}"),
            external_id=f"quota-{index}",
        )

    watchlist = synchronized_legacy_watchlist(service)
    before = service.read_items_and_sources(site="mangaone")
    before_bytes = service.path.read_bytes()
    plan = BatchPlanner(service, make_registry(), watchlist=watchlist).plan(
        site="mangaone", now=NOW
    )
    after = service.read_items_and_sources(site="mangaone")

    assert len(plan.candidates) == 4
    assert plan.quota_count == 4
    assert plan.quota_remaining == 0
    assert sum(item.consumes_quota for item in plan.candidates) == 4
    assert all(item.quota_resource is None for item in plan.candidates)
    assert all(item.quota_commit_mode == "before_run" for item in plan.candidates)
    assert [skipped.reason for skipped in plan.skipped] == ["quota_exhausted"]
    assert before == after
    assert service.path.read_bytes() == before_bytes


@pytest.mark.parametrize("exclude_oldest", [False, True])
def test_new_quota_is_allocated_to_oldest_episode_first(tmp_path: Path, exclude_oldest: bool) -> None:
    service = CatalogService(tmp_path / "catalog.sqlite")
    work = service.create_work(WorkInput(work_key="quota-work", title="Quota work"))
    for index in range(2):
        add_source(
            service,
            item=ItemInput(item_title=f"used-{index}", status="completed"),
            external_id=f"used-{index}",
            quota_started_at="2026-09-17T14:00:00+09:00",
            work=work,
        )
    inserted_order = ["05", "04", "03", "02", "01"]
    items = {
        order: add_source(
            service,
            item=ItemInput(item_title=f"第{order}話", order_key=order),
            external_id=f"episode-{order}",
                discovery_key="episodes",
                work=work,
        )[0]
        for order in inserted_order
    }

    watchlist = synchronized_legacy_watchlist(service)
    plan = BatchPlanner(service, make_registry(), watchlist=watchlist).plan(
        site="mangaone", now=NOW, excluded_item_ids={items["01"].id} if exclude_oldest else (),
    )

    assert plan.quota_available == 2
    planned_ids = [candidate.item_id for candidate in plan.candidates]
    expected_order = ("02", "03") if exclude_oldest else ("01", "02")
    assert planned_ids == [items[order].id for order in expected_order]
    assert Counter(skipped.reason for skipped in plan.skipped) == Counter(
        {"completed": 2, "quota_exhausted": 2 if exclude_oldest else 3}
    )
    assert service.get_item(items["01"].id).status == "pending"


def test_new_quota_is_allocated_by_discovery_group_then_item_order(tmp_path: Path) -> None:
    service = CatalogService(tmp_path / "catalog.sqlite")
    for index in range(2):
        add_source(
            service,
            item=ItemInput(item_title=f"used-{index}", status="completed"),
            external_id=f"used-{index}",
            quota_started_at="2026-09-17T14:00:00+09:00",
        )

    works = {
        group: service.create_work(WorkInput(work_key=f"group-{group}", title=group))
        for group in ("A", "B")
    }
    for group, order in [("A", "03"), ("B", "01"), ("A", "01"), ("B", "02")]:
        add_source(
            service,
            item=ItemInput(item_title=f"{group}-{order}", order_key=order),
            external_id=f"{group}-{order}",
            discovery_key=group,
            work=works[group],
        )

    plan = plan_for(service)

    assert [
        service.get_item(candidate.item_id).item_title
        for candidate in plan.candidates
    ] == ["A-01", "A-03"]
    assert sum(skipped.reason == "quota_exhausted" for skipped in plan.skipped) == 2


def test_new_item_is_kept_in_its_existing_discovery_group(tmp_path: Path) -> None:
    service = CatalogService(tmp_path / "catalog.sqlite")
    add_source(
        service,
        item=ItemInput(item_title="used", status="completed"),
        external_id="used",
        quota_started_at="2026-09-17T14:00:00+09:00",
    )
    work_a = service.create_work(WorkInput(work_key="group-A", title="A"))
    work_b = service.create_work(WorkInput(work_key="group-B", title="B"))
    for group, order in [("A", "01"), ("A", "02"), ("B", "01"), ("B", "02"), ("A", "03")]:
        add_source(
            service,
            item=ItemInput(item_title=f"{group}-{order}", order_key=order),
            external_id=f"{group}-{order}",
            discovery_key=group,
            work=work_a if group == "A" else work_b,
        )

    plan = plan_for(service)

    assert [
        service.get_item(candidate.item_id).item_title
        for candidate in plan.candidates
    ] == ["A-01", "A-02", "A-03"]


def test_null_discovery_key_can_use_last_flags_in_a_managed_work(tmp_path: Path) -> None:
    service = CatalogService(tmp_path / "catalog.sqlite")
    work = service.create_work(WorkInput(work_key="null-key-work", title="Work"))
    add_source(
        service,
        item=ItemInput(item_title="used", status="completed"),
        external_id="used",
        quota_started_at="2026-09-17T14:00:00+09:00",
        work=work,
    )
    add_source(
        service,
        item=ItemInput(item_title="null-old", order_key="01"),
        external_id="null-old",
        work=work,
    )
    add_source(
        service,
        item=ItemInput(item_title="explicit", order_key="99"),
        external_id="explicit",
        discovery_key="A",
        work=work,
    )

    watchlist = WatchlistService(tmp_path / "watchlist.yaml")
    watchlist.add(
        key="A",
        work_key=work.work_key,
        site="mangaone",
        url="https://example.invalid/listing/A",
        label="A",
    )
    reconciler = ScopeReconciler(watchlist, service)
    assert not reconciler.preview(work.work_key).ready
    plan = BatchPlanner(service, make_registry(), watchlist=watchlist).plan(
        site="mangaone", now=NOW
    )
    assert {candidate.external_id for candidate in plan.candidates} == {"null-old", "explicit"}
    assert plan.quota_available == 3


def test_numeric_episode_order_is_not_lexicographic(tmp_path: Path) -> None:
    service = CatalogService(tmp_path / "catalog.sqlite")
    work = service.create_work(WorkInput(work_key="numeric-work", title="Numeric"))
    for order in ["11", "1", "10", "9", "2"]:
        add_source(
            service,
            item=ItemInput(item_title=f"第{order}話", order_key=order),
            external_id=f"episode-{order}",
            discovery_key="episodes",
            work=work,
        )

    plan = plan_for(service)

    assert [service.get_item(candidate.item_id).order_key for candidate in plan.candidates] == [
        "1",
        "2",
        "9",
        "10",
    ]


def test_episode_parts_are_ordered_before_next_episode(tmp_path: Path) -> None:
    service = CatalogService(tmp_path / "catalog.sqlite")
    work = service.create_work(WorkInput(work_key="part-work", title="Parts"))
    for order in ["13", "12-後編", "12-前編", "11"]:
        add_source(
            service,
            item=ItemInput(item_title=order, order_key=order),
            external_id=f"episode-{order}",
            discovery_key="episodes",
            work=work,
        )

    plan = plan_for(service)

    assert [service.get_item(candidate.item_id).order_key for candidate in plan.candidates] == [
        "11",
        "12-前編",
        "12-後編",
        "13",
    ]


def test_quota_window_counts_only_current_window(tmp_path: Path) -> None:
    service = CatalogService(tmp_path / "catalog.sqlite")
    for index, started_at in enumerate(
        ("2026-09-17T10:00:00+09:00", "2026-09-17T14:59:00+09:00")
    ):
        add_source(
            service,
            item=ItemInput(item_title=f"used-{index}", status="completed"),
            external_id=f"used-{index}",
            quota_started_at=started_at,
        )
    add_source(
        service,
        item=ItemInput(item_title="previous-window", status="completed"),
        external_id="previous-window",
        quota_started_at="2026-09-17T08:59:00+09:00",
    )
    for index in range(3):
        add_source(
            service,
            item=ItemInput(item_title=f"candidate-{index}"),
            external_id=f"candidate-{index}",
        )

    plan = plan_for(service)

    assert len(plan.candidates) == 2
    assert plan.quota_available == 2
    assert plan.quota_remaining == 0
    assert Counter(skipped.reason for skipped in plan.skipped)["quota_exhausted"] == 1


def test_reset_boundaries_and_active_or_expired_grant(tmp_path: Path) -> None:
    policy = MangaOneSitePolicy()
    assert policy.access_grant_until(NOW) == datetime(2026, 9, 18, 15, 0, tzinfo=JST)
    morning_start, morning_end = policy.quota_window(
        datetime(2026, 9, 17, 9, 0, tzinfo=JST)
    )
    evening_start, evening_end = policy.quota_window(
        datetime(2026, 9, 17, 21, 0, tzinfo=JST)
    )
    assert (morning_start.hour, morning_end.hour) == (9, 21)
    assert (evening_start.hour, evening_end.hour) == (21, 9)
    assert evening_end.date() == datetime(2026, 9, 18, tzinfo=JST).date()

    service = CatalogService(tmp_path / "catalog.sqlite")
    active, _ = add_source(
        service,
        item=ItemInput(item_title="active"),
        external_id="active",
        access_granted_until="2026-09-17T16:00:00+09:00",
    )
    expired, _ = add_source(
        service,
        item=ItemInput(item_title="expired"),
        external_id="expired",
        access_granted_until="2026-09-17T15:00:00+09:00",
    )

    plan = plan_for(service)

    by_item = {candidate.item_id: candidate for candidate in plan.candidates}
    assert by_item[active.id].access_strategy == "direct"
    assert by_item[active.id].consumes_quota is False
    assert by_item[expired.id].access_strategy == "quota"
    assert by_item[expired.id].consumes_quota is True


def test_active_grant_does_not_consume_slot_before_older_quota(tmp_path: Path) -> None:
    service = CatalogService(tmp_path / "catalog.sqlite")
    for index in range(3):
        add_source(
            service,
            item=ItemInput(item_title=f"used-{index}", status="completed"),
            external_id=f"used-{index}",
            quota_started_at="2026-09-17T14:00:00+09:00",
        )
    active, _ = add_source(
        service,
        item=ItemInput(item_title="第01話", order_key="01"),
        external_id="active-old",
        access_granted_until="2026-09-17T16:00:00+09:00",
    )
    next_item, _ = add_source(
        service,
        item=ItemInput(item_title="第02話", order_key="02"),
        external_id="next-old",
    )
    exhausted, _ = add_source(
        service,
        item=ItemInput(item_title="第03話", order_key="03"),
        external_id="later",
    )

    plan = plan_for(service)
    by_item = {candidate.item_id: candidate for candidate in plan.candidates}

    assert by_item[active.id].access_strategy == "direct"
    assert by_item[active.id].consumes_quota is False
    assert by_item[next_item.id].access_strategy == "quota"
    assert by_item[next_item.id].consumes_quota is True
    assert exhausted.id not in by_item
    assert plan.quota_available == 1
    assert plan.quota_remaining == 0
    assert sum(skipped.reason == "quota_exhausted" for skipped in plan.skipped) == 1


def test_mixed_access_keeps_direct_behavior_and_allocates_old_quota(tmp_path: Path) -> None:
    service = CatalogService(tmp_path / "catalog.sqlite")
    work = service.create_work(WorkInput(work_key="mixed-work", title="Mixed"))
    records = {}
    for order, access_mode in [
        ("05", "quota"),
        ("04", "owned"),
        ("03", "quota"),
        ("02", "free"),
        ("01", "quota"),
    ]:
        records[order] = add_source(
            service,
            item=ItemInput(item_title=f"第{order}話", order_key=order),
            external_id=f"mixed-{order}",
            access_mode=access_mode,
                discovery_key="mixed",
                work=work,
        )[0]
    for index in range(2):
        add_source(
            service,
            item=ItemInput(item_title=f"used-{index}", status="completed"),
            external_id=f"mixed-used-{index}",
            quota_started_at="2026-09-17T14:00:00+09:00",
                discovery_key="mixed",
                work=work,
        )

    plan = plan_for(service)
    by_item = {candidate.item_id: candidate for candidate in plan.candidates}

    assert by_item[records["02"].id].access_strategy == "direct"
    assert by_item[records["04"].id].access_strategy == "direct"
    assert [
        service.get_item(candidate.item_id).order_key
        for candidate in plan.candidates
        if candidate.consumes_quota
    ] == ["01", "03"]
    assert records["05"].id not in by_item


def test_unknown_order_formats_have_stable_fallback(tmp_path: Path) -> None:
    service = CatalogService(tmp_path / "catalog.sqlite")
    for key, label in [(None, "第?話"), ("mystery", "特別編"), ("02", "第02話")]:
        add_source(
            service,
            item=ItemInput(item_title=label, order_key=key, order_label=label),
            external_id=f"unknown-{key or 'none'}",
        )

    first = plan_for(service)
    second = plan_for(service)

    assert [(candidate.item_id, candidate.source_id) for candidate in first.candidates] == [
        (candidate.item_id, candidate.source_id) for candidate in second.candidates
    ]
    assert first.quota_count == 3
    assert first.quota_remaining == 1




def test_quota_window_before_morning_uses_previous_evening(tmp_path: Path) -> None:
    policy = MangaOneSitePolicy()
    now = datetime(2026, 9, 17, 8, 0, tzinfo=JST)

    start, end = policy.quota_window(now)

    assert start == datetime(2026, 9, 16, 21, 0, tzinfo=JST)
    assert end == datetime(2026, 9, 17, 9, 0, tzinfo=JST)

    service = CatalogService(tmp_path / "catalog.sqlite")
    for index, started_at in enumerate(
        (
            "2026-09-16T20:59:00+09:00",
            "2026-09-16T21:00:00+09:00",
            "2026-09-17T07:59:00+09:00",
            "2026-09-17T09:00:00+09:00",
        )
    ):
        add_source(
            service,
            item=ItemInput(item_title=f"usage-{index}", status="completed"),
            external_id=f"usage-{index}",
            quota_started_at=started_at,
        )

    _, sources = service.read_items_and_sources(site="mangaone")

    assert policy.available_quota(sources, now) == 2


def test_quota_usage_uses_reset_boundaries(tmp_path: Path) -> None:
    service = CatalogService(tmp_path / "catalog.sqlite")
    for index in range(4):
        add_source(
            service,
            item=ItemInput(item_title=f"morning-{index}", status="completed"),
            external_id=f"morning-{index}",
            quota_started_at="2026-09-17T09:00:00+09:00",
        )
    _, sources = service.read_items_and_sources(site="mangaone")
    policy = MangaOneSitePolicy()

    assert policy.available_quota(sources, datetime(2026, 9, 17, 9, 0, tzinfo=JST)) == 0
    assert policy.available_quota(sources, datetime(2026, 9, 17, 21, 0, tzinfo=JST)) == 4


def test_naive_now_and_unknown_policy_fail_safely(tmp_path: Path) -> None:
    service = CatalogService(tmp_path / "catalog.sqlite")
    add_source(service, item=ItemInput(item_title="A"), external_id="a")

    with pytest.raises(BatchPlanningError, match="timezone-aware"):
        plan_for(service, now=datetime.fromisoformat("2026-09-17T15:00:00"))
    with pytest.raises(BatchPlanningError, match="No Site Policy"):
        BatchPlanner(service, make_registry()).plan(site="bookwalker", now=NOW)


def test_missing_catalog_is_not_created_by_planning(tmp_path: Path) -> None:
    catalog_path = tmp_path / "missing.sqlite"

    with pytest.raises(BatchPlanningError, match="not found"):
        BatchPlanner(CatalogService(catalog_path), make_registry()).plan(
            site="mangaone", now=NOW
        )

    assert not catalog_path.exists()
