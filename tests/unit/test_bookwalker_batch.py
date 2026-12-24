from datetime import datetime
from pathlib import Path
from zipfile import ZipFile

import pytest

import screenshot_crawler.maintenance.bookwalker_quota as quota_repair
import scripts.restore_bookwalker_quota as restore
from screenshot_crawler.batch import BatchCandidate, BatchExecutionError, BatchExecutor
from screenshot_crawler.catalog import (
    CatalogService,
    ItemInput,
    SourceInput,
    SourceTargetInput,
    WorkInput,
)
from screenshot_crawler.catalog.service import JST
from screenshot_crawler.core.models import RunConfig
from screenshot_crawler.core.packaging import PackageResult
from screenshot_crawler.core.runner import RunResult
from screenshot_crawler.core.state import PageState
from screenshot_crawler.site_adapters.registry import AdapterRegistry
from screenshot_crawler.site_policies import BookWalkerSitePolicy, SitePolicyRegistry
from tests.helpers.acquisition_scope import synchronized_legacy_watchlist

NOW = datetime(2026, 9, 19, 12, 0, tzinfo=JST)


class FakeAdapter:
    def get_output_metadata(self) -> dict[str, str]:
        return {"title": "BookWalker volume"}


class FakeRunner:
    calls = 0
    fail = False

    def __init__(self, _config: RunConfig) -> None:
        pass

    async def run(self, _page: object, _adapter: FakeAdapter) -> RunResult:
        type(self).calls += 1
        if self.fail:
            raise RuntimeError("crawler failed")
        return RunResult(pages=(), stop_state=PageState.END, stop_reason="end")


def make_candidate(service: CatalogService, *, order: str = "01", access_mode: str = "quota") -> BatchCandidate:
    work = service.create_work(WorkInput(work_key=f"bookwalker-{order}", title="BookWalker volume"))
    item = service.create_item(
        ItemInput(order_key=order, order_label=order), work_id=work.id
    )
    source = service.create_source(
        SourceInput(
            site="bookwalker",
            external_id=f"book-{order}",
            access_mode=access_mode,
            available=True,
        ),
        item_id=item.id,
    )
    target = service.create_source_target(
        SourceTargetInput(backend="web", locator=f"https://bookwalker.example/de{order}/"),
        source_id=source.id,
    )
    return BatchCandidate(
        item_id=item.id,
        source_id=source.id,
        target_id=target.id,
        site="bookwalker",
        backend=target.backend,
        target_key=target.target_key,
        locator=target.locator,
        access_strategy="quota" if access_mode == "quota" else "direct",
        metadata={"title": "BookWalker volume", "order": order},
        access_mode=access_mode,
        consumes_quota=access_mode == "quota",
        external_id=source.external_id,
        work_id=work.id,
    )


def test_bookwalker_candidate_keeps_site_quota_defaults(tmp_path: Path) -> None:
    service = CatalogService(tmp_path / "catalog.sqlite")
    candidate = make_candidate(service)
    assert candidate.consumes_quota is True
    assert candidate.quota_resource is None
    assert candidate.quota_scope == "site"
    assert candidate.quota_commit_mode == "before_run"


def make_executor(service: CatalogService, *, fail: bool = False) -> BatchExecutor:
    policies = SitePolicyRegistry()
    policies.register("bookwalker", BookWalkerSitePolicy)
    adapters = AdapterRegistry()
    adapters.register("bookwalker", FakeAdapter)
    FakeRunner.calls = 0
    FakeRunner.fail = fail

    def package_function(
        output_dir: Path,
        _metadata: dict[str, str],
        *,
        library_dir: str | Path,
        explicit_metadata: dict[str, str],
    ) -> PackageResult:
        archive_path = Path(library_dir) / "archive.zip"
        archive_path.parent.mkdir(parents=True, exist_ok=True)
        with ZipFile(archive_path, "w") as archive:
            archive.writestr("archive.txt", "test archive")
        return PackageResult(
            archive_path=archive_path,
            title=explicit_metadata["title"],
            genre=None,
            volume=explicit_metadata["order"],
            author=None,
            status_path=output_dir / "status.json",
        )

    return BatchExecutor(
        service,
        policies,
        adapters,
        watchlist=synchronized_legacy_watchlist(service),
        runner_factory=FakeRunner,
        package_function=package_function,
        library_dir=service.path.parent / "Books",
    )


@pytest.mark.parametrize("access_mode", ["quota", "free"])
async def test_bookwalker_records_quota_only_for_consuming_crawl(tmp_path: Path, access_mode: str) -> None:
    service = CatalogService(tmp_path / "catalog.sqlite")
    candidate = make_candidate(service, access_mode=access_mode)
    observed: list[tuple[str | None, str | None]] = []

    class ObservingRunner(FakeRunner):
        async def run(self, page: object, adapter: FakeAdapter) -> RunResult:
            source = service.get_source(candidate.source_id)
            observed.append((source.quota_started_at, source.access_granted_until))
            return await super().run(page, adapter)

    executor = make_executor(service)
    executor.runner_factory = ObservingRunner
    result = await executor.execute_candidate(
        object(), candidate, output_root=tmp_path / "batch", library_dir=tmp_path / "Books", now=NOW
    )

    source = service.get_source(candidate.source_id)
    expected_start = NOW.isoformat() if access_mode == "quota" else None
    assert observed == [(expected_start, None)]
    assert source.quota_started_at == expected_start
    assert source.access_granted_until is None
    assert service.get_item(candidate.item_id).status == "completed"
    assert result.stop_reason == "end"


async def test_bookwalker_failure_does_not_refund_and_same_window_retry_is_rejected(
    tmp_path: Path,
) -> None:
    service = CatalogService(tmp_path / "catalog.sqlite")
    candidate = make_candidate(service)
    executor = make_executor(service, fail=True)

    with pytest.raises(BatchExecutionError, match="crawler failed"):
        await executor.execute_candidate(object(), candidate, now=NOW)

    assert service.get_item(candidate.item_id).status == "pending"
    assert service.get_source(candidate.source_id).quota_started_at == NOW.isoformat()
    assert service.get_source(candidate.source_id).access_granted_until is None
    assert FakeRunner.calls == 1

    executor.runner_factory = FakeRunner
    FakeRunner.fail = False
    with pytest.raises(BatchExecutionError, match="stale batch candidate"):
        await executor.execute_candidate(object(), candidate, now=NOW)
    assert FakeRunner.calls == 1


async def test_bookwalker_quota_can_retry_after_next_window(tmp_path: Path) -> None:
    service = CatalogService(tmp_path / "catalog.sqlite")
    candidate = make_candidate(service)
    executor = make_executor(service, fail=True)

    with pytest.raises(BatchExecutionError):
        await executor.execute_candidate(object(), candidate, now=NOW)

    FakeRunner.fail = False
    next_window = datetime(2026, 9, 20, 5, 0, tzinfo=JST)
    result = await executor.execute_candidate(
        object(), candidate, output_root=tmp_path / "batch", library_dir=tmp_path / "Books", now=next_window
    )

    assert result.stop_reason == "end"
    assert service.get_item(candidate.item_id).status == "completed"
    assert service.get_source(candidate.source_id).quota_started_at == next_window.isoformat()


@pytest.mark.parametrize("first_failed", [True, False])
async def test_manual_restore_allows_retry_or_next_book_but_not_automatic_retry(
    tmp_path: Path, monkeypatch, first_failed: bool,
) -> None:
    service = CatalogService(tmp_path / "catalog.sqlite")
    first = make_candidate(service)
    following = first if first_failed else make_candidate(service, order="02")
    executor = make_executor(service, fail=first_failed)
    options = {"output_root": tmp_path / "batch", "now": NOW}
    if first_failed:
        with pytest.raises(BatchExecutionError, match="crawler failed"):
            await executor.execute_candidate(object(), first, **options)
    else:
        await executor.execute_candidate(object(), first, **options)
    first_run = service.list_crawl_runs(source_id=first.source_id)[0]
    first_item = service.get_item(first.item_id)

    monkeypatch.setattr(quota_repair, "now_jst", lambda: NOW)
    assert restore.main(["--catalog", str(service.path), "--apply"]) == 0
    assert service.get_crawl_run(first_run.id) == first_run
    assert service.get_item(first.item_id) == first_item

    # Consume the restored slot even when the following entry fails again.
    FakeRunner.fail = True
    with pytest.raises(BatchExecutionError, match="crawler failed"):
        await executor.execute_candidate(object(), following, **options)
    assert FakeRunner.calls == 2
    with pytest.raises(BatchExecutionError, match="stale batch candidate"):
        await executor.execute_candidate(object(), following, **options)
    assert FakeRunner.calls == 2
