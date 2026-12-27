import asyncio
import builtins
import json
import sqlite3
import sys
from contextlib import asynccontextmanager, nullcontext
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import ClassVar

import pytest

from screenshot_crawler import cli
from screenshot_crawler.catalog import (
    ArtifactInput,
    CatalogService,
    ItemInput,
    SourceInput,
    SourceTargetInput,
    WorkInput,
)
from screenshot_crawler.catalog.service import JST
from screenshot_crawler.cli import _parser
from screenshot_crawler.core.errors import PageChangeTimeoutError, UnknownPageStateError
from screenshot_crawler.core.state import PageState
from screenshot_crawler.discovery.models import (
    DiscoveredItem,
    DiscoveredRecord,
    DiscoveredSource,
    DiscoveryResult,
)
from screenshot_crawler.discovery.service import DiscoveryIncompleteError
from screenshot_crawler.maintenance.work_deletion import WorkDeletionPreviewService
from screenshot_crawler.site_adapters.base import AccessAttemptObservation, SiteAdapter
from screenshot_crawler.site_policies.comicdays import ComicDaysSitePolicy
from screenshot_crawler.watchlist.models import WatchlistTarget
from screenshot_crawler.watchlist.service import WatchlistError, WatchlistService
from tests.helpers.acquisition_scope import synchronized_legacy_planner


async def _no_cli_pacing_wait(_seconds: float) -> None:
    return


@pytest.fixture(autouse=True)
def _fake_discovery_waits(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    if "discover" in request.node.name:
        monkeypatch.setattr("screenshot_crawler.discovery.pacing.asyncio.sleep", _no_cli_pacing_wait)


def test_crawl_uses_cdp_options() -> None:
    args = _parser().parse_args(
        [
            "crawl",
            "--site",
            "mangaone",
            "--url",
            "https://manga-one.com/manga/2379/chapter/214131",
            "--cdp-endpoint",
            "http://127.0.0.1:9333",
        ]
    )

    assert args.cdp_endpoint == "http://127.0.0.1:9333"
    assert args.access_strategy == "auto"
    assert args.title is None
    assert args.author is None
    assert args.order is None
    assert args.genre is None
    assert args.env_file == Path(".env")
    assert not hasattr(args, "auth_state")
    assert not hasattr(args, "auth_required")
    assert not hasattr(args, "headed")


def test_work_delete_parser_supports_direct_preview_and_recovery_compatibility() -> None:
    preview = _parser().parse_args([
        "work", "delete", "--work-key", "sample", "--dry-run", "--json",
    ])
    assert preview.work_action == "delete"
    assert preview.delete_action is None
    assert preview.work_key == "sample"
    assert preview.dry_run and preview.json

    recover = _parser().parse_args([
        "work", "delete", "recover", "--operation-id", "op", "--dry-run", "--json",
    ])
    assert recover.delete_action == "recover"
    assert recover.operation_id == "op"
    assert recover.dry_run and recover.json


@pytest.mark.parametrize("selector", ["--work-key", "--key"])
def test_work_delete_cli_json_dry_run_isolated(tmp_path: Path, monkeypatch, capsys, selector) -> None:
    catalog_path = tmp_path / "catalog.sqlite"
    watchlist_path = tmp_path / "watchlist.yaml"
    management_path = tmp_path / "management.sqlite"
    catalog = CatalogService(catalog_path)
    catalog.create_work(WorkInput(work_key="cli-work", title="CLI fixture"))
    WatchlistService(watchlist_path).add(
        key="cli-key", work_key="cli-work", site="piccoma",
        url="https://example.invalid/cli", label="CLI fixture",
    )
    with sqlite3.connect(management_path) as connection:
        connection.execute(
            "CREATE TABLE jobs(job_id TEXT, state TEXT, selected_keys_json TEXT)"
        )
    WorkDeletionPreviewService().bind_management_stores(catalog_path, [management_path])
    monkeypatch.chdir(tmp_path)
    value = "cli-key" if selector == "--key" else "cli-work"
    monkeypatch.setattr(sys, "argv", [
        "screenshot-crawler", "work", "delete", selector, value,
        "--catalog", str(catalog_path), "--watchlist", str(watchlist_path),
        "--management", str(management_path), "--dry-run", "--json",
        "--history-root", str(tmp_path / "historical-zips"),
        "--reimport-backup-root", str(tmp_path / "recrawl-archives"),
    ])
    cli.main()
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "DRY_RUN"
    assert payload["work_key"] == "cli-work"
    assert payload["target_key"] == ("cli-key" if selector == "--key" else None)
    assert payload["target_site"] == ("piccoma" if selector == "--key" else None)
    assert payload["counts"]["items"] == 0
    assert next(row[1] for row in payload["root_identities"] if row[0] == "history") == str(tmp_path / "historical-zips")
    assert next(row[1] for row in payload["root_identities"] if row[0] == "reimport-backup") == str(tmp_path / "recrawl-archives")
    assert not (tmp_path / "output" / "trash").exists()


def test_work_delete_cli_json_apply_isolated(tmp_path: Path, monkeypatch, capsys) -> None:
    catalog_path = tmp_path / "catalog.sqlite"
    watchlist_path = tmp_path / "watchlist.yaml"
    management_path = tmp_path / "management.sqlite"
    catalog = CatalogService(catalog_path)
    catalog.create_work(WorkInput(work_key="cli-apply", title="CLI apply fixture"))
    watchlist_path.write_text("targets: []\narchived_work_keys: []\n", encoding="utf-8")
    with sqlite3.connect(management_path) as connection:
        connection.execute(
            "CREATE TABLE jobs(job_id TEXT, state TEXT, selected_keys_json TEXT)"
        )
    WorkDeletionPreviewService().bind_management_stores(catalog_path, [management_path])
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", [
        "screenshot-crawler", "work", "delete", "--work-key", "cli-apply",
        "--catalog", str(catalog_path), "--watchlist", str(watchlist_path),
        "--management", str(management_path), "--apply", "--json",
    ])
    cli.main()
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "DONE"
    assert payload["operation_id"]
    assert payload["applied"] is True
    assert CatalogService(catalog_path).find_work("cli-apply") is None


def test_episode_list_parser_accepts_read_only_options() -> None:
    args = _parser().parse_args(
        [
            "episode-list",
            "--url",
            "https://shonenjumpplus.com/episode/13933686331679642476",
            "--contains",
            "117",
            "--contains",
            "150",
            "--env-file",
            "custom.env",
            "--cdp-endpoint",
            "http://127.0.0.1:9333",
            "--keep-open",
        ]
    )

    assert args.command == "episode-list"
    assert args.contains == ["117", "150"]
    assert args.env_file == Path("custom.env")
    assert args.cdp_endpoint == "http://127.0.0.1:9333"
    assert args.keep_open


@pytest.mark.parametrize(
    ("url", "expected_site"),
    [
        (
            "https://zebrack-comic.shueisha.co.jp/title/21356/chapter/list",
            "zeblack",
        ),
        (
            "https://shonenjumpplus.com/episode/13933686331679642476",
            "jumpplus",
        ),
    ],
)
def test_episode_list_site_detection_reuses_strict_adapter_parsers(
    url: str, expected_site: str
) -> None:
    assert cli._episode_list_site(url) == expected_site


def test_episode_list_site_detection_rejects_unsupported_url() -> None:
    with pytest.raises(cli.EpisodeListError, match="Unsupported episode-list URL"):
        cli._episode_list_site("https://example.test/episodes/1")


def _episode_record(
    *, order_key: str | None, order_label: str | None, episode_id: str
) -> DiscoveredRecord:
    return DiscoveredRecord(
        item=DiscoveredItem(order_key=order_key, order_label=order_label),
        source=DiscoveredSource(
            external_id=episode_id,
            url=f"https://example.test/episode/{episode_id}",
        ),
    )


def test_episode_list_filter_is_order_preserving_or_substring_and_includes_specials() -> None:
    records = [
        _episode_record(order_key="150", order_label="第150話", episode_id="150"),
        _episode_record(order_key="117", order_label="第117話", episode_id="117"),
        _episode_record(order_key="17", order_label="第17話", episode_id="17"),
        _episode_record(order_key=None, order_label="特別収録", episode_id="special"),
    ]

    assert cli._filter_episode_records(records, []) == records
    assert [record.source.external_id for record in cli._filter_episode_records(records, ["17"])] == [
        "117",
        "17",
    ]
    assert [
        record.source.external_id
        for record in cli._filter_episode_records(records, ["150", "特別"])
    ] == ["150", "special"]
    assert cli._filter_episode_records(records, ["missing"]) == []


def test_episode_list_format_preserves_title_and_marks_missing_order_key() -> None:
    record = _episode_record(
        order_key=None,
        order_label="番外編 特別収録",
        episode_id="special",
    )

    assert cli._format_episode_record(record) == (
        "-\t番外編 特別収録\thttps://example.test/episode/special"
    )


@pytest.mark.asyncio
async def test_episode_list_uses_adapter_directly_and_closes_shared_session(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    records = [
        _episode_record(order_key="150", order_label="第150話", episode_id="150"),
        _episode_record(order_key="117", order_label="第117話", episode_id="117"),
    ]
    events: list[str] = []

    class FakeAdapter:
        async def iter_records(self, page, target, mode):
            assert page == "page"
            assert target == cli._episode_list_target("zeblack", "https://example.test")
            assert mode == "full"
            for record in records:
                yield record

    class FakeSession:
        @classmethod
        async def connect(cls, endpoint: str):
            events.append(f"connect:{endpoint}")
            return cls()

        async def new_page(self):
            events.append("new_page")
            return "page"

        async def close_page(self, page):
            events.append(f"close_page:{page}")

        async def close(self):
            events.append("close")

    monkeypatch.setattr(cli, "_episode_list_site", lambda _url: "zeblack")
    monkeypatch.setattr(cli, "_episode_list_adapter", lambda _site: FakeAdapter())
    monkeypatch.setattr(cli, "BrowserSession", FakeSession)

    args = _parser().parse_args(
        [
            "episode-list",
            "--url",
            "https://example.test",
            "--contains",
            "117",
            "--cdp-endpoint",
            "http://127.0.0.1:9333",
        ]
    )
    await cli._run_episode_list(args)

    assert capsys.readouterr().out.splitlines() == [
        "117\t第117話\thttps://example.test/episode/117"
    ]
    assert events == [
        "connect:http://127.0.0.1:9333",
        "new_page",
        "close_page:page",
        "close",
    ]


def test_main_returns_nonzero_for_unsupported_episode_list_url(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(
        sys,
        "argv",
        ["screenshot-crawler", "episode-list", "--url", "https://example.test/episodes/1"],
    )

    with pytest.raises(SystemExit) as exc_info:
        cli.main()

    assert exc_info.value.code == 2
    assert "Unsupported episode-list URL" in capsys.readouterr().err


def test_batch_grant_only_accepts_explicit_resource_and_all_shape() -> None:
    args = _parser().parse_args(
        ["batch", "run", "--site", "magapoke", "--grant-only", "work_ticket"]
    )
    assert args.grant_only == "work_ticket"
    all_args = _parser().parse_args(
        ["batch", "run", "--site", "magapoke", "--grant-only", "all"]
    )
    assert all_args.grant_only == "all"


def test_piccoma_auto_tickets_cli_option_is_removed_but_worker_consent_remains() -> None:
    default = _parser().parse_args(["batch", "run", "--site", "piccoma"])
    assert getattr(default, "allow_quota_access", False) is False
    with pytest.raises(SystemExit):
        _parser().parse_args(
            ["batch", "run", "--site", "piccoma", "--piccoma-auto-tickets"]
        )
    with pytest.raises(SystemExit):
        _parser().parse_args(
            ["batch", "plan", "--site", "piccoma", "--piccoma-auto-tickets"]
        )
    assert cli._validate_piccoma_auto_ticket_request(
        SimpleNamespace(site="piccoma", allow_quota_access=True, grant_only=None)
    ) is True
    with pytest.raises(cli.BatchPlanningError, match="only for Piccoma"):
        cli._validate_piccoma_auto_ticket_request(
            SimpleNamespace(site="mangaone", allow_quota_access=True, grant_only=None)
        )
    with pytest.raises(cli.BatchPlanningError, match="cannot authorize grant-only"):
        cli._validate_piccoma_auto_ticket_request(
            SimpleNamespace(site="piccoma", allow_quota_access=True, grant_only="all")
        )


@pytest.mark.parametrize("stop", [None, "cooperative", "during-close"])
async def test_piccoma_batch_run_persists_attempt_through_metrics_sink(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys, stop: str | None,
) -> None:
    candidate = SimpleNamespace(
        item_id=1,
        work_id=7,
        site="piccoma",
        source_id=2,
        target_id=3,
        discovery_key=None,
        metadata={"order": "episode-1"},
        access_mode="quota",
        access_strategy="quota",
        quota_resource="piccoma_ticket_auto",
        consumes_quota=True,
        locator="https://piccoma.com/web/viewer/23222/896199",
    )
    candidates = [candidate]
    if stop == "cooperative":
        candidates.append(SimpleNamespace(**{
            **vars(candidate), "work_id": 8, "item_id": 4, "source_id": 5, "target_id": 6,
        }))
    plan = SimpleNamespace(
        candidates=candidates,
        skipped=[],
        warnings=[],
        direct_count=0,
        quota_count=len(candidates),
        quota_available=None,
        quota_remaining=None,
    )
    received_options: dict[str, object] = {}
    completed = False

    class FakePolicy:
        def resolve_batch_quota_per_work(self) -> bool:
            return True

        def defer_quota_access_to_grant_phase(self) -> bool:
            return False

        def additional_access_resource_passes(self) -> tuple[str, ...]:
            return ()

    class FakePlanner:
        def __init__(self, *_args: object, **_kwargs: object) -> None:
            pass

        def plan(self, *, site: str, allow_quota_access: bool = False) -> object:
            assert site == "piccoma"
            assert allow_quota_access is False
            return plan

    class FakeSession:
        @classmethod
        async def connect(cls, _endpoint: str) -> "FakeSession":
            return cls()

        async def new_page(self) -> object:
            return object()

        async def close_page(self, _page: object) -> None:
            return None

        async def close(self) -> None:
            if stop == "during-close":
                raise asyncio.CancelledError

    class FakeExecutor:
        def __init__(self, *_args: object, **kwargs: object) -> None:
            received_options.update(kwargs)
            self.runtime_settings = None
            self.access_event_sink = None

        async def resolve_access_resource_candidates(self, _page, pool, resource):
            assert pool == [candidate]
            assert resource == "piccoma_ticket_auto"
            return SimpleNamespace(selected_source_ids=(2,), skipped_source_reasons=())

        async def execute_candidate(
            self, _page: object, _candidate: object, **kwargs: object
        ) -> object:
            nonlocal completed
            assert kwargs.get("allow_quota_access", False) is False
            sink = received_options["access_attempt_sink"]
            assert callable(sink)
            sink(
                AccessAttemptObservation(
                    site="piccoma",
                    external_id="23222:896199",
                    resource="piccoma_ticket_auto",
                    resource_kind="zero_plus",
                    status="attempting",
                    observed_at=datetime.now(UTC),
                )
            )
            completed = True
            return SimpleNamespace(archive_path=Path("synthetic.zip"))

    monkeypatch.setattr(cli, "WatchlistService", lambda *_args: object())
    monkeypatch.setattr(
        cli,
        "_batch_policy_registry",
        lambda: SimpleNamespace(create=lambda _site: FakePolicy()),
    )
    monkeypatch.setattr(cli, "BatchPlanner", FakePlanner)
    monkeypatch.setattr(
        cli,
        "load_runtime_settings",
        lambda *_args: SimpleNamespace(
            for_site=lambda _site: SimpleNamespace(inter_candidate_delay_ms=0)
        ),
    )
    monkeypatch.setattr(cli, "_require_selected_scope_sync", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(cli, "BrowserSession", FakeSession)
    monkeypatch.setattr(cli, "BatchExecutor", FakeExecutor)
    monkeypatch.setattr(cli, "_batch_adapter_registry", lambda _values: object())
    monkeypatch.setattr(cli, "read_env_file", lambda _path: {})
    monkeypatch.setattr(cli, "resolve_cdp_endpoint", lambda **_kwargs: "http://test.invalid:9222")

    metrics_root = tmp_path / "metrics"
    args = _parser().parse_args(
        [
            "batch", "run", "--site", "piccoma",
            "--catalog", str(tmp_path / "catalog.sqlite"),
            "--watchlist", str(tmp_path / "watchlist.yaml"),
        ]
    )
    args.metrics_root = metrics_root
    emitted = []
    args.event_sink = lambda name, **fields: emitted.append((name, fields))
    args.cancel_check = lambda: completed and stop == "cooperative"
    if stop:
        with pytest.raises(cli.BatchInterruptedError):
            await cli._run_batch_run_locked(args, object())
    else:
        await cli._run_batch_run_locked(args, object())
    (finished,) = (fields for name, fields in emitted if name == "batch_finished")
    assert finished["result"] == ("cancelled" if stop else "succeeded")

    assert "executing: direct + work-stock-selected quota" in capsys.readouterr().out
    assert callable(received_options["access_attempt_sink"])
    metric_files = list(metrics_root.glob("*.jsonl"))
    assert len(metric_files) == 1
    events = [json.loads(line) for line in metric_files[0].read_text(encoding="utf-8").splitlines()]
    summary = next(event for event in events if event["type"] == "batch_summary")
    assert summary["candidates_completed"] == 1
    assert summary["candidates_failed"] == 0
    assert summary["stop_reason"] == ("interrupted" if stop else None)
    attempt = next(event for event in events if event["type"] == "access_attempt")
    assert attempt["event"] == "attempting"
    assert attempt["item_id"] == 1
    assert attempt["source_id"] == 2
    assert attempt["target_id"] == 3
    assert attempt["resource_kind"] == "zero_plus"


def test_deferred_resource_contract_is_candidate_owned() -> None:
    assert cli._single_deferred_quota_resource(
        [SimpleNamespace(quota_resource="resource_x")]
    ) == "resource_x"

    with pytest.raises(cli.BatchPlanningError, match="exactly one access resource"):
        cli._single_deferred_quota_resource(
            [
                SimpleNamespace(quota_resource="resource_x"),
                SimpleNamespace(quota_resource="resource_y"),
            ]
        )
    with pytest.raises(cli.BatchPlanningError, match="exactly one access resource"):
        cli._single_deferred_quota_resource(
            [SimpleNamespace(quota_resource=None)]
        )


def test_deferred_batch_plan_prints_pool_summary_without_candidate_details(
    capsys: pytest.CaptureFixture[str],
) -> None:
    immediate = SimpleNamespace(
        item_id=1,
        source_id=11,
        metadata={"order": "#1"},
        access_mode="free",
        access_strategy="direct",
        consumes_quota=False,
        locator="https://example.invalid/direct",
    )
    deferred = [
        SimpleNamespace(
            item_id=index,
            source_id=index,
            metadata={"order": f"#{index}"},
            access_mode="quota",
            access_strategy="quota",
            consumes_quota=True,
            quota_resource="resource_x",
            locator=f"https://example.invalid/deferred/{index}",
        )
        for index in range(2, 102)
    ]
    plan = SimpleNamespace(
        candidates=[immediate, *deferred],
        skipped=[],
        quota_remaining=None,
        quota_count=len(deferred),
    )

    cli._print_batch_plan(plan, site="zeblack", defer_quota=True)

    output = capsys.readouterr().out
    assert "  eligible: 101" in output
    assert "  direct: 1" in output
    assert "  deferred: 100 resource=resource_x" in output
    assert "Deferred access-resource pool:" in output
    assert "  candidates: 100" in output
    assert "  availability: checked during batch run" in output
    assert "item=1 source=11" in output
    assert "item=2 source=2" not in output
    assert "deferred/101" not in output


def test_batch_adapter_registry_scopes_bookwalker_credentials() -> None:
    registry = cli._batch_adapter_registry(
        {
            "BOOKWALKER_EMAIL": "reader@example.test",
            "BOOKWALKER_PASSWORD": "password-not-logged",
        }
    )

    adapter = registry.create("bookwalker")
    assert adapter._auto_login_email == "reader@example.test"  # type: ignore[attr-defined]
    assert adapter._auto_login_password == "password-not-logged"  # type: ignore[attr-defined]


@pytest.mark.asyncio
async def test_crawl_disconnects_browser_before_packaging(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events: list[str] = []
    run_configs: list[object] = []

    class FakeAdapter:
        def get_output_metadata(self) -> dict[str, str]:
            return {"title": "Test"}

    class FakeRegistry:
        def create(self, _site: str) -> FakeAdapter:
            return FakeAdapter()

    class FakeSession:
        @classmethod
        async def connect(cls, _endpoint: str) -> "FakeSession":
            return cls()

        async def new_page(self) -> object:
            return object()

        async def close_page(self, _page: object) -> None:
            events.append("close_page")

        async def close(self) -> None:
            events.append("close_session")

    class FakeRunner:
        def __init__(self, config: object) -> None:
            run_configs.append(config)

        async def run(self, _page: object, _adapter: FakeAdapter) -> object:
            events.append("crawl")
            return SimpleNamespace(
                pages=(object(),),
                stop_reason="next_content",
                stop_state=PageState.NEXT_CONTENT,
            )

    def fake_package(*_args: object, **_kwargs: object) -> object:
        events.append("package")
        return SimpleNamespace(
            archive_path=tmp_path / "archive.zip",
            status_path=tmp_path / "status.json",
        )

    monkeypatch.setattr(cli, "_registry", lambda _values=None: FakeRegistry())
    monkeypatch.setattr(cli, "BrowserSession", FakeSession)
    monkeypatch.setattr(cli, "CrawlerRunner", FakeRunner)
    monkeypatch.setattr(cli, "package_crawl_output", fake_package)

    crawler_config = tmp_path / "crawler.yaml"
    crawler_config.write_text(
        "sites:\n  piccoma:\n    page_turn_delay_ms: 200\n",
        encoding="utf-8",
    )
    args = _parser().parse_args(
        [
            "crawl",
            "--site",
            "piccoma",
            "--url",
            "https://piccoma.com/web/viewer/28600/1910027",
            "--output-dir",
            str(tmp_path / "crawl"),
            "--crawler-config",
            str(crawler_config),
            "--cdp-endpoint",
            "http://127.0.0.1:9222",
        ]
    )
    await cli._run_crawl(args)

    assert events == ["crawl", "close_page", "close_session", "package"]
    assert run_configs[0].site == "piccoma"
    assert run_configs[0].page_turn_delay_ms == 200


def test_discover_parser_accepts_watchlist_catalog_and_mode() -> None:
    args = _parser().parse_args(
        [
            "discover",
            "--key",
            "juou-to-yakusou",
            "--mode",
            "incremental",
            "--watchlist",
            "custom.yaml",
            "--catalog",
            "custom.sqlite",
            "--crawler-config",
            "custom-runtime.yaml",
            "--cdp-endpoint",
            "http://127.0.0.1:9333",
        ]
    )

    assert args.key == "juou-to-yakusou"
    assert not args.all
    assert args.mode == "incremental"
    assert args.watchlist == Path("custom.yaml")
    assert args.catalog == Path("custom.sqlite")
    assert args.crawler_config == Path("custom-runtime.yaml")
    assert args.cdp_endpoint == "http://127.0.0.1:9333"
    assert args.env_file == Path(".env")
    assert not args.keep_open


def test_discover_parser_accepts_site() -> None:
    args = _parser().parse_args(
        ["discover", "--site", "mangaone", "--mode", "incremental"]
    )

    assert args.site == "mangaone"
    assert args.key is None
    assert not args.all
    assert args.mode == "incremental"


@pytest.mark.parametrize("mode", ["incremental", "full"])
def test_discover_parser_accepts_all(mode: str) -> None:
    args = _parser().parse_args(["discover", "--all", "--mode", mode])

    assert args.all
    assert args.key is None
    assert args.mode == mode


@pytest.mark.parametrize(
    "argv",
    [
        ["discover", "--mode", "incremental"],
        ["discover", "--key", "foo", "--all", "--mode", "incremental"],
        ["discover", "--site", "mangaone", "--all", "--mode", "incremental"],
        ["discover", "--key", "foo", "--site", "mangaone", "--mode", "incremental"],
    ],
)
def test_discover_parser_requires_one_target_selector(argv: list[str]) -> None:
    with pytest.raises(SystemExit):
        _parser().parse_args(argv)


def test_main_returns_nonzero_for_discover_all_failure(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    async def fail(_args: object) -> None:
        raise cli.DiscoveryAllError([("B", "failure for B")], total=3)

    monkeypatch.setattr(cli, "_run_discover", fail)
    monkeypatch.setattr(
        sys,
        "argv",
        ["screenshot-crawler", "discover", "--all", "--mode", "incremental"],
    )

    with pytest.raises(SystemExit) as exc_info:
        cli.main()

    assert exc_info.value.code == 2
    assert "Error: Discovery failed for 1 of 3 targets" in capsys.readouterr().err


@pytest.mark.parametrize("selector", [["--all"], ["--site", "mangaone"]])
def test_main_rejects_multi_target_discover_keep_open(
    monkeypatch: pytest.MonkeyPatch,
    selector: list[str],
) -> None:
    monkeypatch.setattr(
        sys,
        "argv",
        ["screenshot-crawler", "discover", *selector, "--mode", "incremental", "--keep-open"],
    )

    with pytest.raises(SystemExit) as exc_info:
        cli.main()

    assert exc_info.value.code == 2


def test_crawl_accepts_access_strategy_and_output_metadata() -> None:
    args = _parser().parse_args(
        [
            "crawl",
            "--site",
            "bookwalker",
            "--url",
            "https://bookwalker.jp/",
            "--access-strategy",
            "quota",
            "--title",
            "作品A",
            "--author",
            "作者A",
            "--order",
            "第12巻",
            "--genre",
            "漫画",
        ]
    )

    assert args.access_strategy == "quota"
    assert (args.title, args.author, args.order, args.genre) == (
        "作品A",
        "作者A",
        "第12巻",
        "漫画",
    )


@pytest.mark.parametrize("option", ["--auth-state", "--auth-required", "--headed"])
def test_crawl_rejects_non_cdp_browser_options(option: str) -> None:
    with pytest.raises(SystemExit):
        _parser().parse_args(
            [
                "crawl",
                "--site",
                "mangaone",
                "--url",
                "https://manga-one.com/",
                option,
            ]
        )


def test_watch_parser_accepts_watchlist_override_before_or_after_action() -> None:
    before = _parser().parse_args(
        ["watch", "--watchlist", "custom.yaml", "list"]
    )
    after = _parser().parse_args(
        ["watch", "list", "--watchlist", "custom.yaml"]
    )

    assert before.watchlist == Path("custom.yaml")
    assert after.watchlist == Path("custom.yaml")


def test_catalog_export_parser_accepts_defaults_and_overrides() -> None:
    defaults = _parser().parse_args(["catalog", "export"])
    custom = _parser().parse_args(
        [
            "catalog", "export", "--catalog", "custom.sqlite",
            "--output-dir", "output/export",
        ]
    )

    assert defaults.command == "catalog"
    assert defaults.catalog_action == "export"
    assert defaults.catalog == Path("catalog.sqlite")
    assert defaults.output_dir == Path("catalog-export")
    assert custom.catalog == Path("custom.sqlite")
    assert custom.output_dir == Path("output/export")


def test_catalog_item_status_parser_accepts_read_and_transition_forms() -> None:
    read = _parser().parse_args(["catalog", "item-status", "13745"])
    completed = _parser().parse_args(
        ["catalog", "item-status", "13745", "completed", "--catalog", "custom.sqlite"]
    )
    pending = _parser().parse_args(["catalog", "item-status", "13745", "pending"])
    skipped = _parser().parse_args(["catalog", "item-status", "13745", "skipped"])
    external = _parser().parse_args(["catalog", "item-status", "13745", "external"])

    assert read.item_id == 13745
    assert read.status is None
    assert read.catalog == Path("catalog.sqlite")
    assert completed.status == "completed"
    assert completed.catalog == Path("custom.sqlite")
    assert pending.status == "pending"
    assert skipped.status == "skipped"
    assert external.status == "external"


@pytest.mark.parametrize("status", ["other"])
def test_catalog_item_status_parser_rejects_unsupported_status(status: str) -> None:
    with pytest.raises(SystemExit) as error:
        _parser().parse_args(["catalog", "item-status", "13745", status])

    assert error.value.code == 2


def test_catalog_item_note_parser_accepts_set_clear_and_read_forms() -> None:
    read = _parser().parse_args(["catalog", "item-note", "13745"])
    set_note = _parser().parse_args(["catalog", "item-note", "13745", "text"])
    clear = _parser().parse_args(["catalog", "item-note", "13745", "--clear"])

    assert read.note is None and read.clear is False
    assert set_note.note == "text" and set_note.clear is False
    assert clear.note is None and clear.clear is True


def test_catalog_item_note_cli_sets_and_clears_without_creating_history(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    catalog_path = tmp_path / "catalog.sqlite"
    service = CatalogService(catalog_path)
    work = service.create_work(WorkInput(work_key="manual-note", title="Manual note"))
    item = service.create_item(ItemInput(), work_id=work.id)
    completed = service.mark_item_completed(
        item.id, completed_at="2026-09-17T12:00:00+09:00"
    )

    monkeypatch.setattr(
        sys,
        "argv",
        ["screenshot-crawler", "catalog", "item-note", str(item.id),
         "already archived manually", "--catalog", str(catalog_path)],
    )
    cli.main()
    assert capsys.readouterr().out.strip() == (
        f"item={item.id} note=already archived manually"
    )
    updated = service.get_item(item.id)
    assert updated.status == completed.status
    assert updated.completed_at == completed.completed_at
    assert service.list_crawl_runs(item_id=item.id) == []
    assert service.list_artifacts(item_id=item.id) == []

    monkeypatch.setattr(
        sys,
        "argv",
        ["screenshot-crawler", "catalog", "item-note", str(item.id), "--clear",
         "--catalog", str(catalog_path)],
    )
    cli.main()
    assert capsys.readouterr().out.strip() == f"item={item.id} note=None"
    cleared = service.get_item(item.id)
    assert cleared.note is None
    assert cleared.status == completed.status
    assert cleared.completed_at == completed.completed_at


def test_catalog_item_status_cli_updates_batch_eligibility(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    catalog_path = tmp_path / "catalog.sqlite"
    service = CatalogService(catalog_path)
    work = service.create_work(WorkInput(work_key="manual-status", title="Manual status"))
    item = service.create_item(ItemInput(item_title="Chapter 1"), work_id=work.id)
    source = service.create_source(
        SourceInput(site="mangaone", external_id="chapter-1", access_mode="free"),
        item_id=item.id,
    )
    service.create_source_target(
        SourceTargetInput(backend="web", locator="https://example.test/chapter/1"),
        source_id=source.id,
    )
    planner = synchronized_legacy_planner(service, cli._batch_policy_registry())

    monkeypatch.setattr(
        sys,
        "argv",
        ["screenshot-crawler", "catalog", "item-status", str(item.id), "completed",
         "--catalog", str(catalog_path)],
    )
    cli.main()
    completed_output = capsys.readouterr().out.strip()
    completed = service.get_item(item.id)
    assert completed_output.startswith(f"item={item.id} status=completed completed_at=")
    assert completed.completed_at is not None
    assert "+09:00" in completed.completed_at
    completed_at = datetime.fromisoformat(completed.completed_at)
    assert completed_at.utcoffset() is not None
    cli.main()
    repeated_completed_output = capsys.readouterr().out.strip()
    assert repeated_completed_output.startswith(
        f"item={item.id} status=completed completed_at="
    )
    assert service.get_item(item.id).completed_at is not None
    completed_plan = planner.plan(site="mangaone")
    assert all(candidate.item_id != item.id for candidate in completed_plan.candidates)
    assert any(
        skipped.item_id == item.id and skipped.reason == "completed"
        for skipped in completed_plan.skipped
    )
    assert service.list_crawl_runs(item_id=item.id) == []
    assert service.list_artifacts(item_id=item.id) == []

    monkeypatch.setattr(
        sys,
        "argv",
        ["screenshot-crawler", "catalog", "item-status", str(item.id), "pending",
         "--catalog", str(catalog_path)],
    )
    cli.main()
    assert capsys.readouterr().out.strip() == (
        f"item={item.id} status=pending completed_at=None"
    )
    pending = service.get_item(item.id)
    assert pending.status == "pending"
    assert pending.completed_at is None
    monkeypatch.setattr(
        sys,
        "argv",
        ["screenshot-crawler", "catalog", "item-status", str(item.id), "pending",
         "--catalog", str(catalog_path)],
    )
    cli.main()
    assert capsys.readouterr().out.strip() == (
        f"item={item.id} status=pending completed_at=None"
    )
    pending_plan = planner.plan(site="mangaone")
    assert [candidate.item_id for candidate in pending_plan.candidates] == [item.id]


def test_catalog_item_status_cli_displays_current_state(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    catalog_path = tmp_path / "catalog.sqlite"
    service = CatalogService(catalog_path)
    work = service.create_work(WorkInput(work_key="status-display", title="Status display"))
    item = service.create_item(ItemInput(), work_id=work.id)
    monkeypatch.setattr(
        sys,
        "argv",
        ["screenshot-crawler", "catalog", "item-status", str(item.id),
         "--catalog", str(catalog_path)],
    )

    cli.main()

    assert capsys.readouterr().out.strip() == (
        f"item={item.id} status=pending completed_at=None"
    )


def test_catalog_item_status_cli_missing_item_exits_nonzero(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(
        sys,
        "argv",
        ["screenshot-crawler", "catalog", "item-status", "123", "--catalog",
         str(tmp_path / "catalog.sqlite")],
    )

    with pytest.raises(SystemExit) as error:
        cli.main()

    assert error.value.code == 2
    assert "Catalog item not found: 123" in capsys.readouterr().err


def test_catalog_backup_parser_accepts_default_and_optional_output() -> None:
    defaults = _parser().parse_args(["catalog", "backup"])
    custom = _parser().parse_args(
        ["catalog", "backup", "--catalog", "custom.sqlite", "--output", "backup.sqlite"]
    )

    assert defaults.catalog_action == "backup"
    assert defaults.catalog == Path("catalog.sqlite")
    assert defaults.output is None
    assert custom.catalog == Path("custom.sqlite")
    assert custom.output == Path("backup.sqlite")


def test_catalog_migrate_parser_accepts_defaults_and_backup_dir() -> None:
    defaults = _parser().parse_args(["catalog", "migrate"])
    custom = _parser().parse_args(
        ["catalog", "migrate", "--catalog", "custom.sqlite", "--backup-dir", "snapshots"]
    )

    assert defaults.catalog_action == "migrate"
    assert defaults.catalog == Path("catalog.sqlite")
    assert defaults.backup_dir == Path("backup")
    assert custom.catalog == Path("custom.sqlite")
    assert custom.backup_dir == Path("snapshots")


def test_batch_plan_parser_accepts_site_and_catalog() -> None:
    defaults = _parser().parse_args(["batch", "plan", "--site", "mangaone"])
    custom = _parser().parse_args(
        ["batch", "plan", "--site", "mangaone", "--catalog", "custom.sqlite"]
    )

    assert defaults.command == "batch"
    assert defaults.batch_action == "plan"
    assert defaults.site == "mangaone"
    assert defaults.catalog == Path("catalog.sqlite")
    assert custom.catalog == Path("custom.sqlite")


def test_ebookjapan_cli_batch_plan_prints_listing_position_order(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    catalog = CatalogService(tmp_path / "catalog.sqlite")
    work = catalog.create_work(WorkInput(work_key="ebook-order", title="Order"))
    by_position: dict[int, tuple[int, int]] = {}
    for position in (2, 1):
        item = catalog.create_item(
            ItemInput(
                item_title=f"Volume {position}",
                order_label=f"{position}巻",
            ),
            work_id=work.id,
        )
        source = catalog.create_source(
            SourceInput(
                site="ebookjapan",
                external_id=f"A{position:09d}",
                discovery_key="ebook-order-key",
                access_mode="owned",
                available=True,
                display_position=position,
            ),
            item_id=item.id,
        )
        catalog.create_source_target(
            SourceTargetInput(
                backend="web",
                locator=f"https://ebookjapan.yahoo.co.jp/books/{source.external_id}/",
            ),
            source_id=source.id,
        )
        by_position[position] = (item.id, source.id)

    watchlist_path = tmp_path / "watchlist.yaml"
    watchlist = WatchlistService(watchlist_path)
    watchlist.add(
        key="ebook-order-key",
        work_key=work.work_key,
        site="ebookjapan",
        url="https://ebookjapan.yahoo.co.jp/books/all/115888/",
        label="Order",
    )
    args = _parser().parse_args(
        [
            "batch",
            "plan",
            "--site",
            "ebookjapan",
            "--catalog",
            str(catalog.path),
            "--watchlist",
            str(watchlist_path),
            "--library-dir",
            str(tmp_path / "Books"),
        ]
    )

    cli._run_batch_plan(args)

    candidate_lines = [
        line.strip()
        for line in capsys.readouterr().out.splitlines()
        if line.startswith("  item=")
    ]
    assert candidate_lines == [
        (
            f"item={by_position[1][0]} source={by_position[1][1]} 1巻 owned -> direct "
            f"https://ebookjapan.yahoo.co.jp/books/{'A000000001'}/"
        ),
        (
            f"item={by_position[2][0]} source={by_position[2][1]} 2巻 owned -> direct "
            f"https://ebookjapan.yahoo.co.jp/books/{'A000000002'}/"
        ),
    ]


def test_batch_policy_registry_contains_supported_sites() -> None:
    assert cli._batch_policy_registry().sites() == (
        "bookwalker",
        "championcross",
        "comicdays",
        "comicfuz",
        "ebookjapan",
        "hanayume",
        "herosweb",
        "jumpplus",
        "kadocomi",
        "magapoke",
        "mangaone",
        "mangapark",
        "piccoma",
        "yanmaga",
        "younganimal",
        "zeblack",
    )
    policy = cli._batch_policy_registry().create("hanayume")
    assert policy.supported_access_resources() == ("work_ticket", "premium_ticket")
    assert policy.grant_only_supported_access_resources() == ("work_ticket", "premium_ticket")
    grant_only = _parser().parse_args(
        ["batch", "run", "--site", "hanayume", "--grant-only", "work_ticket"]
    )
    assert grant_only.grant_only == "work_ticket"
    assert cli._grant_only_resource_passes(policy) == ("work_ticket", "premium_ticket")
    piccoma_policy = cli._batch_policy_registry().create("piccoma")
    assert piccoma_policy.resolve_batch_quota_per_work() is True
    assert piccoma_policy.supported_access_resources() == (
        "piccoma_ticket_auto", "work_ticket", "binge_ticket"
    )
    assert piccoma_policy.ordered_access_resource_passes() == ("piccoma_ticket_auto",)
    assert piccoma_policy.grant_only_supported_access_resources() == (
        "work_ticket", "binge_ticket",
    )
    assert cli._grant_only_resource_passes(piccoma_policy) == ("work_ticket", "binge_ticket")
    ebookjapan_policy = cli._batch_policy_registry().create("ebookjapan")
    assert ebookjapan_policy.supported_access_resources() == ()
    assert ebookjapan_policy.grant_only_supported_access_resources() == ()
    herosweb_policy = cli._batch_policy_registry().create("herosweb")
    assert herosweb_policy.supported_access_resources() == ()
    assert herosweb_policy.grant_only_supported_access_resources() == ()
    championcross_policy = cli._batch_policy_registry().create("championcross")
    assert championcross_policy.supported_access_resources() == ("work_ticket", "premium_ticket")
    assert championcross_policy.grant_only_supported_access_resources() == (
        "work_ticket", "premium_ticket",
    )
    assert cli._grant_only_resource_passes(championcross_policy) == (
        "work_ticket", "premium_ticket",
    )
    championcross_grant_only = _parser().parse_args(
        ["batch", "run", "--site", "championcross", "--grant-only", "work_ticket"]
    )
    assert championcross_grant_only.grant_only == "work_ticket"
    championcross_premium_grant_only = _parser().parse_args(
        ["batch", "run", "--site", "championcross", "--grant-only", "premium_ticket"]
    )
    assert championcross_premium_grant_only.grant_only == "premium_ticket"
    younganimal_policy = cli._batch_policy_registry().create("younganimal")
    assert younganimal_policy.supported_access_resources() == ("work_ticket", "premium_ticket")
    assert younganimal_policy.grant_only_supported_access_resources() == ("work_ticket", "premium_ticket")
    younganimal_grant_only = _parser().parse_args(
        ["batch", "run", "--site", "younganimal", "--grant-only", "work_ticket"]
    )
    assert younganimal_grant_only.grant_only == "work_ticket"
    assert cli._grant_only_resource_passes(younganimal_policy) == ("work_ticket", "premium_ticket")
    kadocomi_policy = cli._batch_policy_registry().create("kadocomi")
    assert kadocomi_policy.supported_access_resources() == ()
    assert kadocomi_policy.grant_only_supported_access_resources() == ()
    comicfuz_policy = cli._batch_policy_registry().create("comicfuz")
    assert comicfuz_policy.supported_access_resources() == ("work_ticket",)
    assert comicfuz_policy.grant_only_supported_access_resources() == ("work_ticket",)
    assert cli._grant_only_resource_passes(comicfuz_policy) == ("work_ticket",)
    yanmaga_policy = cli._batch_policy_registry().create("yanmaga")
    assert yanmaga_policy.supported_access_resources() == ("work_ticket",)
    assert yanmaga_policy.grant_only_supported_access_resources() == ("work_ticket",)


def test_discovery_and_batch_registries_contain_supported_sites() -> None:
    expected_crawl_sites = (
        "bookwalker",
        "championcross",
        "comicdays",
        "comicfuz",
        "ebookjapan",
        "hanayume",
        "herosweb",
        "jumpplus",
        "kadocomi",
        "magapoke",
        "mangaone",
        "mangapark",
        "piccoma",
        "yanmaga",
        "younganimal",
        "zeblack",
    )
    expected_batch_sites = (
        "bookwalker",
        "championcross",
        "comicdays",
        "comicfuz",
        "ebookjapan",
        "hanayume",
        "herosweb",
        "jumpplus",
        "kadocomi",
        "magapoke",
        "mangaone",
        "mangapark",
        "piccoma",
        "yanmaga",
        "younganimal",
        "zeblack",
    )
    assert cli._registry().sites() == expected_crawl_sites
    batch_adapters = cli._batch_adapter_registry({})
    assert batch_adapters.sites() == expected_batch_sites
    for site in expected_batch_sites:
        assert type(batch_adapters.create(site)).has_readable_current_episode is not SiteAdapter.has_readable_current_episode
    assert cli._discovery_registry().sites() == (
        "bookwalker",
        "championcross",
        "comicdays",
        "comicfuz",
        "ebookjapan",
        "hanayume",
        "herosweb",
        "jumpplus",
        "kadocomi",
        "magapoke",
        "mangaone",
        "mangapark",
        "piccoma",
        "yanmaga",
        "younganimal",
        "zeblack",
    )
    assert "zeblack" in cli._batch_policy_registry().sites()
    assert "comicdays" in cli._batch_policy_registry().sites()
    assert "piccoma" in cli._batch_policy_registry().sites()
    assert "hanayume" in cli._batch_policy_registry().sites()
    assert "herosweb" in cli._batch_policy_registry().sites()
    assert "younganimal" in cli._batch_policy_registry().sites()
    assert "comicfuz" in cli._batch_policy_registry().sites()
    assert "mangapark" in cli._batch_policy_registry().sites()
    assert cli._registry().create("championcross").__class__.__name__ == "ChampioncrossAdapter"
    assert cli._batch_adapter_registry({}).create("championcross").__class__.__name__ == "ChampioncrossAdapter"
    assert cli._discovery_registry().create("championcross").__class__.__name__ == "ChampioncrossDiscoveryAdapter"
    assert cli._batch_policy_registry().create("championcross").__class__.__name__ == "ChampioncrossSitePolicy"
    assert cli._registry().create("mangapark").__class__.__name__ == "MangaParkAdapter"
    assert cli._batch_adapter_registry({}).create("mangapark").__class__.__name__ == "MangaParkAdapter"
    assert cli._discovery_registry().create("mangapark").__class__.__name__ == "MangaParkDiscoveryAdapter"
    assert cli._batch_policy_registry().create("mangapark").__class__.__name__ == "MangaparkSitePolicy"
    assert cli._registry().create("kadocomi").__class__.__name__ == "KadocomiAdapter"
    assert cli._registry().create("yanmaga").__class__.__name__ == "YanmagaAdapter"
    assert cli._registry().create("ebookjapan").__class__.__name__ == "EbookJapanAdapter"
    assert cli._registry().create("herosweb").__class__.__name__ == "HeroswebAdapter"
    assert cli._batch_adapter_registry({}).create("kadocomi").__class__.__name__ == "KadocomiAdapter"
    assert cli._batch_adapter_registry({}).create("yanmaga").__class__.__name__ == "YanmagaAdapter"
    assert cli._batch_adapter_registry({}).create("ebookjapan").__class__.__name__ == "EbookJapanAdapter"
    assert cli._batch_adapter_registry({}).create("herosweb").__class__.__name__ == "HeroswebAdapter"
    # Both adapters must keep the current Kadocomi entry contract when a new site is added.
    kadocomi_url = (
        "https://comic-walker.com/detail/KC_004915_S/episodes/KC_0049150000700021_E"
    )
    for registry in (cli._registry(), cli._batch_adapter_registry({})):
        assert registry.create("kadocomi").resolve_initial_navigation_url(
            kadocomi_url
        ) == kadocomi_url
    ebookjapan_url = "https://ebookjapan.yahoo.co.jp/books/134336/A000083590/"
    for registry in (cli._registry(), cli._batch_adapter_registry({})):
        assert registry.create("ebookjapan").resolve_initial_navigation_url(
            ebookjapan_url
        ) == "https://ebookjapan.yahoo.co.jp/books/all/134336/"
    comicfuz_batch_adapter = cli._batch_adapter_registry(
        {"COMICFUZ_WORK_URL": "https://comic-fuz.com/manga/1970?position=thumbnail"}
    ).create("comicfuz")
    assert comicfuz_batch_adapter.resolve_initial_navigation_url(
        "https://comic-fuz.com/manga/viewer/80641"
    ) == "https://comic-fuz.com/manga/1970?position=thumbnail"
    with pytest.raises(UnknownPageStateError, match="COMICFUZ_WORK_URL"):
        cli._batch_adapter_registry({}).create("comicfuz").resolve_initial_navigation_url(
            "https://comic-fuz.com/manga/viewer/80641"
        )
    manual = cli._parser().parse_args(
        [
            "crawl",
            "--site",
            "kadocomi",
            "--url",
            "https://comic-walker.com/detail/KC_004915_S/episodes/KC_0049150000400011_E",
            "--access-strategy",
            "direct",
        ]
    )
    assert manual.access_strategy == "direct"
    comicfuz_manual = cli._parser().parse_args(
        [
            "crawl",
            "--site",
            "comicfuz",
            "--url",
            "https://comic-fuz.com/manga/viewer/80641",
            "--access-strategy",
            "direct",
        ]
    )
    assert comicfuz_manual.site == "comicfuz"
    assert comicfuz_manual.access_strategy == "direct"
    comicfuz_adapter = cli._registry(
        {"COMICFUZ_WORK_URL": "https://comic-fuz.com/manga/1970?position=thumbnail"}
    ).create("comicfuz")
    assert comicfuz_adapter.resolve_initial_navigation_url(
        "https://comic-fuz.com/manga/viewer/80641"
    ) == "https://comic-fuz.com/manga/1970?position=thumbnail"


def test_younganimal_crawl_registry_keeps_canonical_episode_entry_with_configured_work(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("YOUNGANIMAL_WORK_URL", raising=False)
    registry = cli._registry({"YOUNGANIMAL_WORK_URL": "https://younganimal.com/series/aee4fa742b0fe"})
    adapter = registry.create("younganimal")

    assert adapter.resolve_initial_navigation_url(
        "https://younganimal.com/episodes/55889b8a851cb"
    ) == "https://younganimal.com/episodes/55889b8a851cb"

    with pytest.raises(UnknownPageStateError, match="canonical episode URL"):
        cli._registry({}).create("younganimal").resolve_initial_navigation_url(
            "https://younganimal.com/episodes/55889b8a851cb?unexpected=1"
        )
    with pytest.raises(UnknownPageStateError, match="YOUNGANIMAL_WORK_URL"):
        cli._registry({}).create("younganimal").resolve_initial_navigation_url(
            "https://younganimal.com/episodes/55889b8a851cb"
        )


def test_batch_run_parser_accepts_execution_options() -> None:
    defaults = _parser().parse_args(["batch", "run", "--site", "mangaone"])
    args = _parser().parse_args(
        [
            "batch",
            "run",
            "--site",
            "mangaone",
            "--catalog",
            "custom.sqlite",
            "--output-root",
            "runs",
            "--library-dir",
            "library",
            "--env-file",
            "custom.env",
            "--cdp-endpoint",
            "http://127.0.0.1:9333",
            "--limit",
            "2",
            "--keep-open",
        ]
    )

    assert defaults.output_root == Path("output/batch")
    assert defaults.library_dir == Path("output/Books")
    assert defaults.env_file == Path(".env")
    assert defaults.limit is None
    assert not defaults.keep_open
    assert args.batch_action == "run"
    assert args.site == "mangaone"
    assert args.catalog == Path("custom.sqlite")
    assert args.output_root == Path("runs")
    assert args.library_dir == Path("library")
    assert args.env_file == Path("custom.env")
    assert args.cdp_endpoint == "http://127.0.0.1:9333"
    assert args.limit == 2
    assert args.keep_open


def test_batch_run_parser_rejects_zero_limit() -> None:
    with pytest.raises(SystemExit):
        _parser().parse_args(
            ["batch", "run", "--site", "mangaone", "--limit", "0"]
        )


def test_batch_run_prints_archive_maintenance_warnings_without_candidates(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    warning = "work='series' source=7: existing archive uses an old name"

    class FakePlanner:
        def __init__(self, *_args: object, **_kwargs: object) -> None:
            pass

        def plan(self, *, site: str, quota_resource: str | None = None) -> object:
            assert site == "mangaone"
            assert quota_resource is None
            return SimpleNamespace(
                candidates=[], skipped=[], warnings=[warning],
                direct_count=0, quota_count=0, quota_available=None,
                quota_remaining=None,
            )

    class FakePolicy:
        def defer_quota_access_to_grant_phase(self) -> bool:
            return False

    class FakeMetrics:
        path = Path("metrics.jsonl")

        def record_access_attempt(self, _observation: object) -> None:
            return None

        def record_planned_skips(self, _skipped: object) -> None:
            return None

        def finish(self, *, stop_reason: str) -> None:
            assert stop_reason == "no_candidates"

        def close(self) -> None:
            return None

    monkeypatch.setattr(
        cli,
        "CatalogService",
        lambda *_args: SimpleNamespace(job_lock=lambda: nullcontext()),
    )
    monkeypatch.setattr(cli, "BatchPlanner", FakePlanner)
    monkeypatch.setattr(
        cli,
        "_batch_policy_registry",
        lambda: SimpleNamespace(create=lambda _site: FakePolicy()),
    )
    monkeypatch.setattr(
        cli,
        "load_runtime_settings",
        lambda *_args: SimpleNamespace(for_site=lambda _site: SimpleNamespace()),
    )
    monkeypatch.setattr(cli, "BatchMetricsWriter", lambda *_args, **_kwargs: FakeMetrics())

    args = _parser().parse_args(["batch", "run", "--site", "mangaone"])
    asyncio.run(cli._run_batch_run(args))

    output = capsys.readouterr().out
    assert "Archive maintenance warnings:" in output
    assert warning in output
    assert "planned: 0" in output


def test_batch_plan_magapoke_shows_potential_premium_pass_without_browser(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    calls: list[str | None] = []

    def candidate(strategy: str, index: int) -> SimpleNamespace:
        return SimpleNamespace(
            item_id=index,
            source_id=index,
            metadata={},
            access_mode="quota" if strategy == "quota" else "free",
            access_strategy=strategy,
            locator=f"https://example.invalid/{index}",
        )

    normal = [candidate("direct", index) for index in range(5)] + [
        candidate("quota", 5)
    ]
    premium = [candidate("quota", index) for index in range(135)]

    class FakePlanner:
        def __init__(self, *_args: object, **_kwargs: object) -> None:
            pass

        def plan(self, *, site: str, quota_resource: str | None = None) -> object:
            assert site == "magapoke"
            calls.append(quota_resource)
            return SimpleNamespace(
                candidates=normal if quota_resource is None else premium,
                skipped=[],
                warnings=["work='series' source=7: legacy archive name"],
                direct_count=5 if quota_resource is None else 0,
                quota_count=1 if quota_resource is None else 135,
                quota_remaining=None,
            )

    monkeypatch.setattr(cli, "CatalogService", lambda *_args: SimpleNamespace(job_lock=lambda: nullcontext()))
    monkeypatch.setattr(
        cli,
        "_batch_policy_registry",
        lambda: SimpleNamespace(
            create=lambda _site: SimpleNamespace(
                ordered_access_resource_passes=lambda: (
                    "work_ticket",
                    "premium_ticket",
                )
            )
        ),
    )
    monkeypatch.setattr(cli, "BatchPlanner", FakePlanner)

    args = _parser().parse_args(["batch", "plan", "--site", "magapoke"])
    cli._run_batch_plan(args)

    output = capsys.readouterr().out
    assert calls == [None, "premium_ticket"]
    assert "  eligible: 6" in output
    assert "  direct: 5" in output
    assert "  quota: 1" in output
    assert "Potential resource pass (premium_ticket):" in output
    assert "  candidates: 135" in output
    assert "  availability: checked during batch run" in output
    assert output.count("work='series' source=7: legacy archive name") == 1


@pytest.mark.parametrize("site", ["mangaone", "bookwalker"])
def test_batch_plan_non_magapoke_does_not_show_potential_premium_pass(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    site: str,
) -> None:
    class FakePlanner:
        def __init__(self, *_args: object, **_kwargs: object) -> None:
            pass

        def plan(self, *, site: str, quota_resource: str | None = None) -> object:
            assert quota_resource is None
            return SimpleNamespace(
                candidates=[], skipped=[], direct_count=0, quota_count=0,
                quota_remaining=None,
            )

    monkeypatch.setattr(cli, "CatalogService", lambda *_args: SimpleNamespace(job_lock=lambda: nullcontext()))
    monkeypatch.setattr(
        cli,
        "_batch_policy_registry",
        lambda: SimpleNamespace(
            create=lambda _site: SimpleNamespace(
                ordered_access_resource_passes=lambda: ()
            )
        ),
    )
    monkeypatch.setattr(cli, "BatchPlanner", FakePlanner)

    args = _parser().parse_args(["batch", "plan", "--site", site])
    cli._run_batch_plan(args)

    assert "Potential resource pass" not in capsys.readouterr().out


def test_batch_run_continues_after_work_ticket_unavailable(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(cli.asyncio, "sleep", _no_cli_pacing_wait)
    candidates = [
        SimpleNamespace(
            item_id=1, source_id=11, metadata={}, access_strategy="quota",
            quota_resource="work_ticket",
        ),
        SimpleNamespace(
            item_id=2, source_id=22, metadata={}, access_strategy="direct",
            quota_resource=None,
        ),
    ]
    calls: list[int] = []

    class FakePlanner:
        def __init__(self, *_args: object, **_kwargs: object) -> None:
            pass

        def plan(self, *, site: str, quota_resource: str | None = None) -> object:
            assert site == "magapoke"
            assert quota_resource is None
            return SimpleNamespace(candidates=candidates, skipped=[])

    class FakeSession:
        @classmethod
        async def connect(cls, _endpoint: str) -> "FakeSession":
            return cls()

        async def new_page(self) -> object:
            return object()

        async def close_page(self, _page: object) -> None:
            pass

        async def close(self) -> None:
            pass

    class FakeExecutor:
        def __init__(self, *_args: object, **_kwargs: object) -> None:
            pass

        async def execute_candidate(
            self, _page: object, candidate: object, **_kwargs: object
        ) -> object:
            calls.append(candidate.item_id)
            if candidate.item_id == 1:
                raise cli.AccessResourceUnavailableError("work_ticket_unavailable")
            return SimpleNamespace(archive_path=Path("candidate-b.zip"))

    monkeypatch.setattr(cli, "CatalogService", lambda *_args: SimpleNamespace(job_lock=lambda: nullcontext()))
    monkeypatch.setattr(
        cli,
        "_batch_policy_registry",
        lambda: SimpleNamespace(
            create=lambda _site: SimpleNamespace(additional_quota_resources=lambda: ())
        ),
    )
    monkeypatch.setattr(cli, "BatchPlanner", FakePlanner)
    monkeypatch.setattr(cli, "BrowserSession", FakeSession)
    monkeypatch.setattr(cli, "BatchExecutor", FakeExecutor)
    monkeypatch.setattr(cli, "_registry", lambda: object())
    monkeypatch.setattr(
        cli, "resolve_cdp_endpoint", lambda **_kwargs: "http://example.test:9222"
    )
    monkeypatch.setattr(
        sys,
        "argv",
        ["screenshot-crawler", "batch", "run", "--site", "magapoke"],
    )

    cli.main()

    output = capsys.readouterr()
    assert calls == [1, 2]
    assert "SKIPPED item=1" in output.out
    assert "work_ticket_unavailable" in output.out
    assert "completed: candidate-b.zip" in output.out
    assert "FAILED" not in output.out
    assert "FAILED" not in output.err


@pytest.mark.parametrize("last_ticket_completed", [False, True])
@pytest.mark.parametrize("site_name", ["magapoke", "comicdays"])
def test_batch_run_replans_premium_after_work_pass_and_stops_at_zero_balance(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    last_ticket_completed: bool,
    site_name: str,
) -> None:
    monkeypatch.setattr(cli.asyncio, "sleep", _no_cli_pacing_wait)
    initial = [
        SimpleNamespace(
            item_id=1, source_id=11, metadata={}, access_strategy="direct",
            quota_resource=None,
        ),
        SimpleNamespace(
            item_id=2, source_id=22, metadata={}, access_strategy="quota",
            quota_resource="work_ticket",
        ),
    ]
    premium = [
        SimpleNamespace(
            item_id=item_id, source_id=item_id * 11, metadata={}, access_strategy="quota",
            quota_resource="premium_ticket",
        ) for item_id in range(3, 9003)
    ]
    calls: list[int] = []
    plans: list[str | None] = []
    for c in initial + premium:
        c.site, c.work_id, c.discovery_key = site_name, 1, None
        c.consumes_quota = c.access_strategy == "quota"
    resolutions = []

    class FakePlanner:
        def __init__(self, *_args: object, **_kwargs: object) -> None:
            pass

        def plan(self, *, site: str, quota_resource: str | None = None) -> object:
            assert site == site_name
            plans.append(quota_resource)
            return SimpleNamespace(
                candidates=initial if quota_resource is None else premium,
                skipped=[],
            )

    class FakeSession:
        @classmethod
        async def connect(cls, _endpoint: str) -> "FakeSession":
            return cls()

        async def new_page(self) -> object:
            return object()

        async def close_page(self, _page: object) -> None:
            pass

        async def close(self) -> None:
            pass

    class FakeExecutor:
        def __init__(self, *_args: object, **_kwargs: object) -> None:
            pass

        async def resolve_access_resource_candidates(self, _page, candidates, resource):
            resolutions.append(resource)
            return SimpleNamespace(
                selected_source_ids=tuple(c.source_id for c in candidates[:1]),
                skipped_source_reasons=tuple((c.source_id, "stock_limit") for c in candidates[1:]),
            )

        async def execute_candidate(
            self, _page: object, candidate: object, **_kwargs: object
        ) -> object:
            calls.append(candidate.item_id)
            if candidate.item_id == 3 and not last_ticket_completed:
                raise cli.AccessResourceUnavailableError(
                    "premium_ticket_exhausted", stop_resource_pass=True
                )
            return SimpleNamespace(
                archive_path=Path(f"item-{candidate.item_id}.zip"),
                stop_resource_pass=candidate.item_id == 3,
            )

    monkeypatch.setattr(cli, "CatalogService", lambda *_args: SimpleNamespace(job_lock=lambda: nullcontext()))
    monkeypatch.setattr(
        cli,
        "_batch_policy_registry",
        lambda: SimpleNamespace(
            create=lambda _site: (
                ComicDaysSitePolicy() if site_name == "comicdays" else SimpleNamespace(
                    additional_quota_resources=lambda: ("premium_ticket",)
                )
            )
        ),
    )
    monkeypatch.setattr(cli, "BatchPlanner", FakePlanner)
    monkeypatch.setattr(cli, "BrowserSession", FakeSession)
    monkeypatch.setattr(cli, "BatchExecutor", FakeExecutor)
    monkeypatch.setattr(cli, "_registry", lambda: object())
    monkeypatch.setattr(
        cli, "resolve_cdp_endpoint", lambda **_kwargs: "http://example.test:9222"
    )
    monkeypatch.setattr(
        sys,
        "argv",
        ["screenshot-crawler", "batch", "run", "--site", site_name],
    )

    cli.main()

    output = capsys.readouterr()
    assert plans == [None, "premium_ticket"]
    assert calls == [1, 2, 3]
    assert resolutions == (["premium_ticket"] if site_name == "comicdays" else [])
    if last_ticket_completed:
        assert "completed: item-3.zip" in output.out
        assert "Stopping this resource pass after successful completion." in output.out
    else:
        assert "reason=premium_ticket_exhausted" in output.out
        assert "Stopping this resource pass." in output.out
    assert "item=4" not in output.out
    assert "FAILED" not in output.out


@pytest.mark.parametrize("episode_failure", [False, True])
def test_batch_run_limit_spans_initial_and_premium_phases(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    episode_failure: bool,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(cli.asyncio, "sleep", _no_cli_pacing_wait)
    initial = [
        SimpleNamespace(item_id=1, source_id=11, metadata={}, access_strategy="direct", quota_resource=None),
        SimpleNamespace(item_id=2, source_id=22, metadata={}, access_strategy="quota", quota_resource="work_ticket"),
    ]
    premium = [
        SimpleNamespace(item_id=3, source_id=33, metadata={}, access_strategy="quota", quota_resource="premium_ticket"),
        SimpleNamespace(item_id=4, source_id=44, metadata={}, access_strategy="quota", quota_resource="premium_ticket"),
        SimpleNamespace(item_id=5, source_id=55, metadata={}, access_strategy="quota", quota_resource="premium_ticket"),
    ]
    calls: list[int] = []
    plans: list[str | None] = []

    class FakePlanner:
        def __init__(self, *_args: object, **_kwargs: object) -> None:
            pass

        def plan(self, *, site: str, quota_resource: str | None = None, excluded_item_ids=()) -> object:
            assert site == "magapoke"
            plans.append(quota_resource)
            if quota_resource is not None:
                assert set(excluded_item_ids) == ({1} if episode_failure else set())
            return SimpleNamespace(candidates=initial if quota_resource is None else premium, skipped=[])

    class FakeSession:
        @classmethod
        async def connect(cls, _endpoint: str) -> "FakeSession":
            return cls()

        async def new_page(self) -> object:
            return SimpleNamespace(is_closed=lambda: True)

        async def close_page(self, _page: object) -> None:
            pass

        async def close(self) -> None:
            pass

    class FakeExecutor:
        def __init__(self, *_args: object, **_kwargs: object) -> None:
            pass

        async def execute_candidate(self, _page: object, candidate: object, **_kwargs: object) -> object:
            calls.append(candidate.item_id)
            if candidate.item_id == 1 and episode_failure:
                raise cli.CandidateExecutionError(
                    "viewer timeout", retryable=True, crawl_run_id=len(calls),
                ) from PageChangeTimeoutError("viewer timeout")
            return SimpleNamespace(archive_path=Path(f"item-{candidate.item_id}.zip"))

        def prepare_retry_candidate(self, candidate, _error, **_kwargs):
            return candidate

    monkeypatch.setattr(cli, "CatalogService", lambda *_args: SimpleNamespace(job_lock=lambda: nullcontext()))
    monkeypatch.setattr(
        cli,
        "_batch_policy_registry",
        lambda: SimpleNamespace(
            create=lambda _site: SimpleNamespace(
                additional_quota_resources=lambda: ("premium_ticket",)
            )
        ),
    )
    monkeypatch.setattr(cli, "BatchPlanner", FakePlanner)
    monkeypatch.setattr(cli, "BrowserSession", FakeSession)
    monkeypatch.setattr(cli, "BatchExecutor", FakeExecutor)
    monkeypatch.setattr(cli, "_registry", lambda: object())
    monkeypatch.setattr(
        cli, "resolve_cdp_endpoint", lambda **_kwargs: "http://example.test:9222"
    )
    monkeypatch.setattr(
        sys,
        "argv",
        ["screenshot-crawler", "batch", "run", "--site", "magapoke", "--limit", "3"],
    )

    if episode_failure:
        with pytest.raises(SystemExit) as failure:
            cli.main()
        assert failure.value.code == 2
    else:
        cli.main()

    output = capsys.readouterr()
    assert plans == [None, "premium_ticket"]
    assert calls == ([1, 1, 2, 3] if episode_failure else [1, 2, 3])
    assert "item=4" not in output.out
    assert "item=5" not in output.out
    assert "FAILED" not in output.out
    assert ("FAILED (continuing batch)" in output.err) is episode_failure


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("limit", "phase_a_has_direct", "phase_a_failure"),
    [(None, True, None), (1, True, None), (1, False, None), (3, True, None),
     (None, True, "fatal"), (1, True, "timeout")],
    ids=["unlimited", "limit_one", "phase_a_empty_limit_one", "remaining_slot",
         "direct_failure", "exhausted_retry_fills_limit"],
)
async def test_zeblack_batch_runs_direct_grant_and_post_grant_phases(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    limit: int | None,
    phase_a_has_direct: bool,
    phase_a_failure: str | None,
    capsys: pytest.CaptureFixture[str],
) -> None:
    catalog = CatalogService(tmp_path / "catalog.sqlite")
    work = catalog.create_work(WorkInput(work_key="zeblack-work", title="Zeblack"))
    direct_candidates: list[SimpleNamespace] = []
    for index, access_until in enumerate(
        (
            (None, (datetime.now(JST) + timedelta(hours=1)).isoformat())
            if phase_a_has_direct
            else ()
        ),
        start=1,
    ):
        item = catalog.create_item(ItemInput(order_label=f"#{index}"), work_id=work.id)
        source = catalog.create_source(
            SourceInput(
                site="zeblack",
                external_id=str(index),
                access_mode="free" if index == 1 else "quota",
                access_granted_until=access_until,
            ),
            item_id=item.id,
        )
        target = catalog.create_source_target(
            SourceTargetInput(
                backend="web",
                locator=(
                    "https://zebrack-comic.shueisha.co.jp/title/5123/"
                    f"chapter/{index}/viewer"
                ),
            ),
            source_id=source.id,
        )
        direct_candidates.append(
            SimpleNamespace(
                item_id=item.id,
                source_id=source.id,
                target_id=target.id,
                site="zeblack",
                metadata={"order": f"#{index}"},
                access_strategy="direct",
                access_mode=source.access_mode,
                consumes_quota=False,
                quota_resource=None,
                external_id=source.external_id,
                work_id=work.id,
            )
        )
    quota_item = catalog.create_item(ItemInput(order_label="#3"), work_id=work.id)
    quota_source = catalog.create_source(
        SourceInput(site="zeblack", external_id="3", access_mode="quota"),
        item_id=quota_item.id,
    )
    quota_target = catalog.create_source_target(
        SourceTargetInput(
            backend="web",
            locator="https://zebrack-comic.shueisha.co.jp/title/5123/chapter/3/viewer",
        ),
        source_id=quota_source.id,
    )
    quota_candidate = SimpleNamespace(
        item_id=quota_item.id,
        source_id=quota_source.id,
        target_id=quota_target.id,
        site="zeblack",
        metadata={"order": "#3"},
        access_strategy="quota",
        access_mode="quota",
        consumes_quota=True,
        quota_resource="resource_x",
        external_id="3",
        work_id=work.id,
    )
    post_candidate = SimpleNamespace(
        **{**vars(quota_candidate), "access_strategy": "direct", "consumes_quota": False, "quota_resource": None}
    )
    for planned_candidate in [*direct_candidates, quota_candidate, post_candidate]:
        planned_candidate.discovery_key = "selected-key"
    initial_plan = SimpleNamespace(
        candidates=[*direct_candidates, quota_candidate],
        skipped=[],
        direct_count=len(direct_candidates),
        quota_count=1,
    )
    post_plan = SimpleNamespace(candidates=[post_candidate], skipped=[], direct_count=1, quota_count=0)
    plans: list[str | None] = []
    events: list[str] = []
    status_during_grant: list[str] = []
    resolver_resources: list[str] = []

    async def fake_sleep(seconds: float) -> None:
        events.append(f"sleep:{seconds}")

    class FakePlanner:
        def __init__(self, *_args: object, **_kwargs: object) -> None:
            pass

        def plan(
            self,
            *,
            site: str,
            quota_resource: str | None = None,
            selected_keys: tuple[str, ...] | None = None,
        ) -> object:
            assert site == "zeblack"
            assert selected_keys == ("selected-key",)
            plans.append(quota_resource)
            return initial_plan if len(plans) == 1 else post_plan

    class FakePolicy:
        def defer_quota_access_to_grant_phase(self) -> bool:
            return True

    class FakeMetrics:
        path = tmp_path / "metrics.jsonl"

        def record_access_attempt(self, _observation: object) -> None:
            pass

        def record_planned_skips(self, _skips: object) -> None:
            pass

        def record_local_skip(self, _candidate: object, *, reason: str) -> None:
            events.append(f"skip:{reason}")

        def start_candidate(self, _candidate: object) -> None:
            pass

        def finish_candidate(self, **_kwargs: object) -> None:
            pass

        def schedule_retry(self, _error: BaseException) -> None:
            pass

        def start_retry(self) -> None:
            pass

        def record_access_event(self, _event: object) -> None:
            pass

        def record_grant_result(self, **_kwargs: object) -> None:
            pass

        def finish(self, **_kwargs: object) -> None:
            pass

        def close(self) -> None:
            pass

    class FakeSession:
        @classmethod
        async def connect(cls, _endpoint: str) -> "FakeSession":
            return cls()

        async def new_page(self) -> object:
            return SimpleNamespace(is_closed=lambda: True)

        async def close_page(self, _page: object) -> None:
            pass

        async def close(self) -> None:
            pass

    class FakeExecutor:
        def __init__(self, *_args: object, **_kwargs: object) -> None:
            pass

        def grant_only_skip_reason(self, _candidate: object, **_kwargs: object) -> None:
            return None

        async def resolve_access_resource_candidates(
            self, _page: object, _candidates: object, resource: str
        ) -> object:
            events.append("resolve")
            resolver_resources.append(resource)
            return SimpleNamespace(selected_source_ids=(quota_source.id,), skipped_source_reasons=())

        @asynccontextmanager
        async def prepare_access_resource_candidates(self, page, candidates, resource):
            resolution = await self.resolve_access_resource_candidates(page, candidates, resource)
            yield SimpleNamespace(page=page, resolution=resolution)

        async def execute_candidate(self, _page: object, candidate: object, **_kwargs: object) -> object:
            events.append(f"crawl:{candidate.item_id}")
            if phase_a_failure == "fatal":
                raise cli.CandidateExecutionError("synthetic direct failure")
            if phase_a_failure == "timeout":
                run = catalog.create_crawl_run(
                    item_id=candidate.item_id, source_id=candidate.source_id,
                    target_id=candidate.target_id, access_strategy="direct",
                    started_at=datetime.now(JST),
                )
                catalog.mark_crawl_run_failed(run.id, error_type="TimeoutError")
                raise cli.CandidateExecutionError(
                    "viewer timeout", retryable=True, crawl_run_id=run.id,
                ) from PageChangeTimeoutError("viewer timeout")
            if candidate.item_id == quota_item.id:
                run = catalog.create_crawl_run(
                    item_id=candidate.item_id,
                    source_id=candidate.source_id,
                    target_id=candidate.target_id,
                    access_strategy="direct",
                    started_at=datetime.now(JST),
                )
                catalog.finalize_successful_crawl(
                    run.id,
                    artifact=ArtifactInput(
                        kind="archive",
                        format="zip",
                        sha256="0" * 64,
                        byte_size=1,
                        storage_backend="test",
                        locator="artifact.zip",
                        state="present",
                    ),
                    page_count=1,
                    stop_reason="end",
                )
            else:
                catalog.mark_item_completed(candidate.item_id)
            return SimpleNamespace(archive_path=Path(f"item-{candidate.item_id}.zip"), stop_reason="end")

        def prepare_retry_candidate(self, candidate, error, **_kwargs):
            return candidate if error.retryable else None

        async def execute_grant_only_candidate(
            self, _page: object, candidate: object, **_kwargs: object
        ) -> object:
            assert _kwargs["prepared_access"].page is _page
            events.append("grant")
            status_during_grant.append(catalog.get_item(candidate.item_id).status)
            catalog.record_quota_access(
                candidate.source_id,
                quota_started_at=datetime.now(JST),
                access_granted_until=datetime.now(JST) + timedelta(hours=71),
            )
            return SimpleNamespace(resource="resource_x", resource_consumed=True, stop_reason="entry_confirmed")

    monkeypatch.setattr(cli, "CatalogService", lambda *_args: catalog)
    monkeypatch.setattr(cli, "_batch_policy_registry", lambda: SimpleNamespace(create=lambda _site: FakePolicy()))
    monkeypatch.setattr(cli, "BatchPlanner", FakePlanner)
    monkeypatch.setattr(cli, "BatchMetricsWriter", lambda *_args, **_kwargs: FakeMetrics())
    monkeypatch.setattr(cli, "BrowserSession", FakeSession)
    monkeypatch.setattr(cli, "BatchExecutor", FakeExecutor)
    monkeypatch.setattr(cli, "_require_selected_scope_sync", lambda *args, **kwargs: None)
    monkeypatch.setattr(cli, "_batch_adapter_registry", lambda _values: object())
    monkeypatch.setattr(cli, "resolve_cdp_endpoint", lambda **_kwargs: "http://example.test:9222")
    monkeypatch.setattr(cli.asyncio, "sleep", fake_sleep)
    monkeypatch.setattr(
        cli,
        "load_runtime_settings",
        lambda *_args: SimpleNamespace(
            for_site=lambda _site: SimpleNamespace(inter_candidate_delay_ms=17)
        ),
    )
    argv = [
        "batch",
        "run",
        "--site",
        "zeblack",
        "--key",
        "selected-key",
        "--catalog",
        str(tmp_path / "catalog.sqlite"),
        "--watchlist", str(tmp_path / "missing-watchlist.yaml"),
    ]
    if limit is not None:
        argv.extend(["--limit", str(limit)])
    args = _parser().parse_args(argv)
    if phase_a_failure == "fatal":
        with pytest.raises(cli.CandidateExecutionError, match="synthetic direct failure"):
            await cli._run_batch_run(args)
    elif phase_a_failure == "timeout":
        with pytest.raises(cli.BatchExecutionError, match="Batch finished with 1 failed candidate"):
            await cli._run_batch_run(args)
    else:
        await cli._run_batch_run(args)
    output = capsys.readouterr().out
    assert f"  planned: {len(direct_candidates) + 1}" in output
    expected_direct = len(direct_candidates)
    expected_executing_direct = (
        min(len(direct_candidates), limit)
        if limit is not None
        else len(direct_candidates)
    )
    assert f"  direct: {expected_direct}" in output
    assert "  deferred: 1 resource=resource_x" in output
    assert f"  executing direct: {expected_executing_direct}" in output
    assert "  executing: 2" not in output

    if phase_a_failure == "fatal":
        assert "Grant results:" in output and "stopped" in output
        assert "未実行" in output and "[Catalog" in output
        assert events == [f"crawl:{direct_candidates[0].item_id}"]
        assert catalog.get_item(quota_item.id).status == "pending"
        return
    if phase_a_failure == "timeout":
        first_item_id = direct_candidates[0].item_id
        assert events == [f"crawl:{first_item_id}", "sleep:0.017", f"crawl:{first_item_id}"]
        assert plans == [None]
        assert resolver_resources == []
        assert catalog.get_item(quota_item.id).status == "pending"
        return
    if limit is None or limit > len(direct_candidates):
        expected_events: list[str] = []
        for index, candidate in enumerate(direct_candidates):
            expected_events.append(f"crawl:{candidate.item_id}")
            if index < len(direct_candidates) - 1:
                expected_events.append("sleep:0.017")
        if direct_candidates:
            expected_events.append("sleep:0.017")
        expected_events.extend(
            [
                "resolve",
                "grant",
                "sleep:0.017",
                f"crawl:{quota_item.id}",
            ]
        )
        assert events == expected_events
        assert plans == [None, None]
        assert resolver_resources == ["resource_x"]
        assert status_during_grant == ["pending"]
        assert catalog.get_item(quota_item.id).status == "completed"
        assert catalog.get_source(quota_source.id).quota_started_at is not None
        assert len(catalog.list_artifacts(item_id=quota_item.id)) == 1
        assert catalog.list_crawl_runs(item_id=quota_item.id)[0].status == "succeeded"
    else:
        assert "Grant results:" in output and "limit_reached" in output
        assert "[Catalog" in output
        assert events == [f"crawl:{direct_candidates[0].item_id}"]
        assert plans == [None]
        assert resolver_resources == []
        assert status_during_grant == []
        assert catalog.get_item(quota_item.id).status == "pending"
        assert catalog.get_source(quota_source.id).quota_started_at is None


@pytest.mark.asyncio
async def test_zeblack_grant_only_prints_deferred_pool_before_live_selection(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    candidate = SimpleNamespace(
        item_id=1,
        source_id=11,
        work_id=1,
        site="zeblack",
        metadata={"order": "#1"},
        access_strategy="quota",
        access_mode="quota",
        consumes_quota=True,
        quota_resource="work_ticket",
        external_id="58493",
    )
    events: list[str] = []

    class FakePlanner:
        def __init__(self, *_args: object, **_kwargs: object) -> None:
            pass

        def plan(
            self,
            *,
            site: str,
            quota_resource: str | None = None,
            output_mode: str = "capture",
        ) -> object:
            assert site == "zeblack"
            assert quota_resource == "work_ticket"
            assert output_mode == "grant_only"
            return SimpleNamespace(candidates=[candidate], skipped=[])

    class FakePolicy:
        def validate_grant_only_resource(self, resource: str) -> None:
            assert resource == "work_ticket"

        def defer_quota_access_to_grant_phase(self) -> bool:
            return True

    class FakeMetrics:
        path = tmp_path / "metrics.jsonl"

        def record_access_attempt(self, _observation: object) -> None:
            pass

        def record_grant_result(self, **_kwargs: object) -> None:
            pass

        def record_planned_skips(self, _skips: object) -> None:
            pass

        def record_local_skip(self, _candidate: object, *, reason: str) -> None:
            events.append(f"skip:{reason}")

        def start_candidate(self, _candidate: object) -> None:
            pass

        def finish_candidate(self, **_kwargs: object) -> None:
            pass

        def record_access_event(self, _event: object) -> None:
            pass

        def finish(self, **_kwargs: object) -> None:
            pass

        def close(self) -> None:
            pass

    class FakeSession:
        @classmethod
        async def connect(cls, _endpoint: str) -> "FakeSession":
            return cls()

        async def new_page(self) -> object:
            return object()

        async def close_page(self, _page: object) -> None:
            pass

        async def close(self) -> None:
            pass

    class FakeExecutor:
        def __init__(self, *_args: object, **_kwargs: object) -> None:
            pass

        def grant_only_skip_reason(self, _candidate: object, **_kwargs: object) -> None:
            return None

        @asynccontextmanager
        async def prepare_access_resource_candidates(self, page, candidates, resource):
            resolution = await self.resolve_access_resource_candidates(page, candidates, resource)
            yield SimpleNamespace(page=page, resolution=resolution)

        async def resolve_access_resource_candidates(
            self, _page: object, candidates: object, resource: str
        ) -> object:
            assert list(candidates) == [candidate]
            assert resource == "work_ticket"
            events.append("resolve")
            return SimpleNamespace(
                selected_source_ids=(candidate.source_id,),
                skipped_source_reasons=(),
            )

        async def execute_grant_only_candidate(
            self, _page: object, selected: object, **_kwargs: object
        ) -> object:
            assert selected is candidate
            events.append("grant")
            return SimpleNamespace(
                resource="work_ticket",
                resource_consumed=True,
                stop_reason="entry_confirmed",
            )

    monkeypatch.setattr(
        cli, "CatalogService", lambda *_args: SimpleNamespace(
            get_work=lambda _id: SimpleNamespace(title="作品名", work_key="work"),
            get_source=lambda _id: SimpleNamespace(discovery_key=None),
            job_lock=lambda: nullcontext(),
        )
    )
    monkeypatch.setattr(
        cli,
        "_batch_policy_registry",
        lambda: SimpleNamespace(create=lambda _site: FakePolicy()),
    )
    monkeypatch.setattr(cli, "BatchPlanner", FakePlanner)
    monkeypatch.setattr(cli, "BatchMetricsWriter", lambda *_args, **_kwargs: FakeMetrics())
    monkeypatch.setattr(cli, "BrowserSession", FakeSession)
    monkeypatch.setattr(cli, "BatchExecutor", FakeExecutor)
    monkeypatch.setattr(cli, "_batch_adapter_registry", lambda _values: object())
    monkeypatch.setattr(
        cli, "resolve_cdp_endpoint", lambda **_kwargs: "http://example.test:9222"
    )
    monkeypatch.setattr(
        cli,
        "load_runtime_settings",
        lambda *_args: SimpleNamespace(
            for_site=lambda _site: SimpleNamespace(inter_candidate_delay_ms=0)
        ),
    )

    args = _parser().parse_args(
        [
            "batch",
            "run",
            "--site",
            "zeblack",
            "--grant-only",
            "work_ticket",
            "--catalog",
            str(tmp_path / "catalog.sqlite"),
            "--watchlist",
            str(tmp_path / "absent-watchlist.yaml"),
        ]
    )
    await cli._run_batch_run(args)

    output = capsys.readouterr().out
    assert events == ["resolve", "grant"]
    assert "deferred candidate pool:" in output
    assert "    resource: work_ticket" in output
    assert "    candidates: 1" in output
    assert "    selection: live resolver" in output
    assert "  executing: resolver-selected candidates" in output
    assert "  executing: 1" not in output
    assert "OK  作品名 [Catalog名]" in output
    assert "Grant-only results:" in output


@pytest.mark.asyncio
async def test_explicit_deferred_grant_only_paces_resolver_before_grant(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events: list[str] = []

    async def fake_sleep(seconds: float) -> None:
        events.append(f"sleep:{seconds}")

    class FakeSession:
        async def new_page(self) -> object:
            page = object()
            events.append("new")
            return page

        async def close_page(self, _page: object) -> None:
            events.append("close")

    class FakeExecutor:
        async def resolve_access_resource_candidates(
            self, _page: object, _candidates: object, resource: str
        ) -> object:
            events.append(f"resolve:{resource}")
            return SimpleNamespace(selected_source_ids=(11,), skipped_source_reasons=())

        def grant_only_skip_reason(self, _candidate: object) -> None:
            return None

        async def execute_grant_only_candidate(
            self, _page: object, _candidate: object, **_kwargs: object
        ) -> object:
            events.append("grant")
            return SimpleNamespace(
                resource="resource_x",
                resource_consumed=True,
                stop_reason="entry_confirmed",
            )

    monkeypatch.setattr(cli.asyncio, "sleep", fake_sleep)
    candidate = SimpleNamespace(
        item_id=1,
        source_id=11,
        metadata={},
        access_strategy="quota",
        quota_resource="resource_x",
    )
    session = FakeSession()
    executor = FakeExecutor()
    selected = await cli._resolve_access_resource_candidates(
        session,
        executor,  # type: ignore[arg-type]
        [candidate],
        resource="resource_x",
    )
    assert selected == [candidate]

    args = SimpleNamespace(
        output_root=Path("output/batch"),
        library_dir=Path("output/Books"),
        max_pages=1000,
        max_same_content=3,
        keep_open=False,
    )
    await cli._execute_batch_candidates(
        args,
        session,  # type: ignore[arg-type]
        executor,  # type: ignore[arg-type]
        selected,
        phase="grant-only",
        inter_candidate_delay_ms=17,
        delay_before_first_ms=17,
        grant_only=True,
    )

    assert events == [
        "new",
        "resolve:resource_x",
        "close",
        "sleep:0.017",
        "new",
        "grant",
        "close",
    ]


@pytest.mark.parametrize("grant_only", [None, "work_ticket", "all"])
@pytest.mark.parametrize("last_available", [False, True])
def test_comicdays_cooldown_pass_has_no_resolver_pages_or_pacing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys, grant_only: str | None,
    last_available: bool,
) -> None:
    checked: list[int] = []
    sleeps: list[float] = []
    pages: list[object] = []
    closed: list[object] = []
    executed: list[int] = []
    candidates = [
        SimpleNamespace(
            site="comicdays", work_id=i, item_id=i, source_id=i,
            metadata={}, access_strategy="quota", quota_resource="work_ticket",
            consumes_quota=True, discovery_key=None,
        ) for i in range(1, 5)
    ]

    class Planner:
        def __init__(self, *_args, **_kwargs):
            pass

        def plan(self, *, site, quota_resource=None, **_kwargs):
            assert site == "comicdays"
            return SimpleNamespace(
                candidates=[] if quota_resource == "premium_ticket" else candidates,
                skipped=[],
            )

    class Session:
        @classmethod
        async def connect(cls, _endpoint):
            return cls()

        async def new_page(self):
            assert last_available, "A local cooldown pass must not open Pages"
            page = object()
            pages.append(page)
            return page

        async def close_page(self, page):
            closed.append(page)

        async def close(self):
            pass

    class Executor:
        def __init__(self, *_args, **_kwargs):
            pass

        def resource_state_skip_reason(self, candidate):
            checked.append(candidate.item_id)
            return None if last_available and candidate.item_id == 4 else "work_ticket_cooldown"

        grant_only_skip_reason = resource_state_skip_reason

        async def resolve_access_resource_candidates(self, *_args):
            pytest.fail("Work Tickets must not invoke a stock resolver")

        async def execute_candidate(self, _page, candidate, **_kwargs):
            executed.append(candidate.item_id)
            return SimpleNamespace(
                archive_path=Path("item-4.zip"), resource="work_ticket", resource_consumed=True,
            )

        execute_grant_only_candidate = execute_candidate

    async def sleep(seconds):
        sleeps.append(seconds)

    monkeypatch.setattr(cli.asyncio, "sleep", sleep)
    monkeypatch.setattr(cli, "BatchPlanner", Planner)
    monkeypatch.setattr(cli, "BatchExecutor", Executor)
    monkeypatch.setattr(cli, "BrowserSession", Session)
    monkeypatch.setattr(cli, "_require_selected_scope_sync", lambda *args, **kwargs: None)
    monkeypatch.setattr(cli, "resolve_cdp_endpoint", lambda **kwargs: "http://example.test:9222")
    args = _parser().parse_args([
        "batch", "run", "--site", "comicdays",
        *([] if grant_only is None else ["--grant-only", grant_only]),
    ])
    args.metrics_root = tmp_path / "metrics"
    args.crawler_config = tmp_path / "crawler.yaml"
    args.env_file = tmp_path / ".env"
    args.watchlist = tmp_path / "watchlist.yaml"
    catalog = SimpleNamespace()
    asyncio.run(cli._run_batch_run_locked(args, catalog))

    assert checked == [1, 2, 3, 4]
    assert sleeps == []
    assert executed == ([4] if last_available else [])
    assert len(pages) == int(last_available)
    assert pages == closed
    assert capsys.readouterr().out.count("work_ticket_cooldown") == 4 - int(last_available)


@pytest.mark.parametrize(
    ("site_name", "resource_a", "resource_b"),
    [
        ("magapoke", "resource_a", "resource_b"),
        ("piccoma", "work_ticket", "binge_ticket"),
        ("comicdays", "work_ticket", "premium_ticket"),
    ],
    ids=["generic-resource-order", "piccoma-work-before-binge", "comicdays-work-before-premium"],
)
def test_grant_only_all_uses_policy_order_replans_and_shares_limit(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    site_name: str,
    resource_a: str,
    resource_b: str,
) -> None:
    monkeypatch.setattr(cli.asyncio, "sleep", _no_cli_pacing_wait)
    plans: list[str | None] = []
    executions: list[tuple[str, int]] = []
    resolutions: list[str] = []

    def candidate(resource: str, item_id: int) -> SimpleNamespace:
        return SimpleNamespace(
            item_id=item_id,
            source_id=item_id + 100,
            work_id=1,
            metadata={},
            access_strategy="quota",
            quota_resource=resource,
            discovery_key="selected-key",
        )

    class FakePlanner:
        def __init__(self, *_args: object, **_kwargs: object) -> None:
            pass

        def plan(
            self,
            *,
            site: str,
            quota_resource: str | None = None,
            output_mode: str = "capture",
            selected_keys: tuple[str, ...] | None = None,
        ) -> object:
            assert site == site_name
            assert output_mode == "grant_only"
            assert selected_keys == ("selected-key",)
            plans.append(quota_resource)
            if quota_resource == resource_a:
                candidates = [candidate(resource_a, 1), candidate(resource_a, 2)]
            else:
                assert quota_resource == resource_b
                candidates = [candidate(resource_b, 3), candidate(resource_b, 4)]
            return SimpleNamespace(candidates=candidates, skipped=[])

    class FakeSession:
        @classmethod
        async def connect(cls, _endpoint: str) -> "FakeSession":
            return cls()

        async def new_page(self) -> object:
            return object()

        async def close_page(self, _page: object) -> None:
            pass

        async def close(self) -> None:
            pass

    class FakeExecutor:
        def __init__(self, *_args: object, **_kwargs: object) -> None:
            pass

        def grant_only_skip_reason(self, _candidate: object, **_kwargs: object) -> None:
            return None

        async def resolve_access_resource_candidates(self, _page, candidates, _resource):
            resolutions.append(_resource)
            return SimpleNamespace(
                selected_source_ids=tuple(c.source_id for c in candidates),
                skipped_source_reasons=(),
            )

        async def execute_grant_only_candidate(
            self, _page: object, candidate: object, **_kwargs: object
        ) -> object:
            executions.append((candidate.quota_resource, candidate.item_id))
            return SimpleNamespace(
                resource=candidate.quota_resource,
                resource_consumed=True,
                stop_reason="entry_confirmed",
            )

        async def resolve_access_resource_pools(self, page, pools):
            return {resource: await self.resolve_access_resource_candidates(page, pool, resource)
                    for resource, pool in pools.items()}

    monkeypatch.setattr(cli, "CatalogService", lambda *_args: SimpleNamespace(job_lock=lambda: nullcontext()))
    def create_policy(_site: str) -> object:
        if site_name == "piccoma":
            from screenshot_crawler.site_policies.piccoma import PiccomaSitePolicy

            return PiccomaSitePolicy()
        if site_name == "comicdays":
            return ComicDaysSitePolicy()
        return SimpleNamespace(
            ordered_access_resource_passes=lambda: (resource_a, resource_b),
            grant_only_supported_access_resources=lambda: (resource_a, resource_b),
            validate_grant_only_resource=lambda _resource: None,
        )

    monkeypatch.setattr(
        cli,
        "_batch_policy_registry",
        lambda: SimpleNamespace(create=create_policy),
    )
    monkeypatch.setattr(cli, "BatchPlanner", FakePlanner)
    monkeypatch.setattr(cli, "BrowserSession", FakeSession)
    monkeypatch.setattr(cli, "BatchExecutor", FakeExecutor)
    monkeypatch.setattr(cli, "_require_selected_scope_sync", lambda *args, **kwargs: None)
    monkeypatch.setattr(cli, "_registry", lambda: object())
    monkeypatch.setattr(
        cli, "resolve_cdp_endpoint", lambda **_kwargs: "http://example.test:9222"
    )
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "screenshot-crawler",
            "batch",
            "run",
            "--site",
            site_name,
            "--grant-only",
            "all",
            "--key",
            "selected-key",
            "--limit",
            "3",
        ],
    )

    cli.main()

    output = capsys.readouterr()
    # Preflight before CDP; Work-first only replans the next resource after entry.
    assert plans == ([resource_a, resource_b, resource_b] if site_name == "piccoma"
                     else [resource_a, resource_b, resource_a, resource_b])
    assert executions == [(resource_a, 1), (resource_a, 2), (resource_b, 3)]
    if site_name == "comicdays":
        assert resolutions == [resource_b]
    assert "resource=all" in output.out
    assert "item=4" not in output.out
    assert "FAILED" not in output.out


@pytest.mark.parametrize(
    ("site_name", "resource_a", "resource_b", "outcome"),
    [
        ("magapoke", "resource_a", "resource_b", "exhausted"),
        ("piccoma", "work_ticket", "binge_ticket", "exhausted"),
        ("piccoma", "work_ticket", "binge_ticket", "unknown"),
    ],
    ids=["generic-resources", "piccoma-work-before-binge", "piccoma-unknown-stops"],
)
def test_grant_only_all_advances_after_exhaustion_and_stops_on_unknown(
    monkeypatch: pytest.MonkeyPatch,
    site_name: str,
    resource_a: str,
    resource_b: str,
    outcome: str,
) -> None:
    monkeypatch.setattr(cli.asyncio, "sleep", _no_cli_pacing_wait)
    executions: list[int] = []

    def candidate(resource: str, item_id: int) -> SimpleNamespace:
        return SimpleNamespace(
            item_id=item_id,
            source_id=item_id + 100,
            work_id=1,
            metadata={},
            access_strategy="quota",
            quota_resource=resource,
        )

    class FakePlanner:
        def __init__(self, *_args: object, **_kwargs: object) -> None:
            pass

        def plan(
            self,
            *,
            site: str,
            quota_resource: str | None = None,
            output_mode: str = "capture",
        ) -> object:
            assert site == site_name
            assert output_mode == "grant_only"
            return SimpleNamespace(
                candidates=(
                    [candidate(resource_a, 1)]
                    if quota_resource == resource_a
                    else [candidate(resource_b, 2)]
                ),
                skipped=[],
            )

    class FakeSession:
        @classmethod
        async def connect(cls, _endpoint: str) -> "FakeSession":
            return cls()

        async def new_page(self) -> object:
            return object()

        async def close_page(self, _page: object) -> None:
            pass

        async def close(self) -> None:
            pass

    class FakeExecutor:
        def __init__(self, *_args: object, **_kwargs: object) -> None:
            pass

        def grant_only_skip_reason(self, _candidate: object, **_kwargs: object) -> None:
            return None

        async def resolve_access_resource_candidates(self, _page, candidates, _resource):
            return SimpleNamespace(
                selected_source_ids=tuple(c.source_id for c in candidates),
                skipped_source_reasons=(),
            )

        async def execute_grant_only_candidate(
            self, _page: object, candidate: object, **_kwargs: object
        ) -> object:
            executions.append(candidate.item_id)
            if candidate.item_id == 1:
                if outcome == "unknown":
                    raise UnknownPageStateError("ambiguous grant result")
                raise cli.AccessResourceUnavailableError(
                    "resource_a_exhausted", stop_resource_pass=True
                )
            return SimpleNamespace(
                resource=candidate.quota_resource,
                resource_consumed=True,
                stop_reason="entry_confirmed",
            )

        async def resolve_access_resource_pools(self, page, pools):
            return {resource: await self.resolve_access_resource_candidates(page, pool, resource)
                    for resource, pool in pools.items()}

    monkeypatch.setattr(cli, "CatalogService", lambda *_args: SimpleNamespace(job_lock=lambda: nullcontext()))
    def create_policy(_site: str) -> object:
        if site_name == "piccoma":
            from screenshot_crawler.site_policies.piccoma import PiccomaSitePolicy

            return PiccomaSitePolicy()
        return SimpleNamespace(
            ordered_access_resource_passes=lambda: (resource_a, resource_b),
            grant_only_supported_access_resources=lambda: (resource_a, resource_b),
            validate_grant_only_resource=lambda _resource: None,
        )

    monkeypatch.setattr(
        cli,
        "_batch_policy_registry",
        lambda: SimpleNamespace(create=create_policy),
    )
    monkeypatch.setattr(cli, "BatchPlanner", FakePlanner)
    monkeypatch.setattr(cli, "BrowserSession", FakeSession)
    monkeypatch.setattr(cli, "BatchExecutor", FakeExecutor)
    monkeypatch.setattr(cli, "_registry", lambda: object())
    monkeypatch.setattr(
        cli, "resolve_cdp_endpoint", lambda **_kwargs: "http://example.test:9222"
    )
    monkeypatch.setattr(
        sys,
        "argv",
        ["screenshot-crawler", "batch", "run", "--site", site_name, "--grant-only", "all"],
    )

    if outcome == "unknown":
        with pytest.raises(SystemExit) as exc_info:
            cli.main()
        assert exc_info.value.code == 2
    else:
        cli.main()

    assert executions == ([1] if outcome == "unknown" else [1, 2])


@pytest.mark.parametrize(
    "outcome", ["success", "unavailable", "already_accessible", "unknown", "pass_exhausted", "limit", "snapshot_exhausted"]
)
def test_work_grants_resolve_once_skip_empty_and_bound_attempts(
    outcome: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    sleeps: list[float] = []

    async def no_wait(seconds):
        sleeps.append(seconds)

    monkeypatch.setattr(cli.asyncio, "sleep", no_wait)
    resolved: list[int] = []
    executed: list[int] = []
    pages: list[object] = []
    closed: list[object] = []
    candidates = [
        SimpleNamespace(
            work_id=work, source_id=work * 10 + episode, item_id=work * 10 + episode,
            quota_resource="resource", access_strategy="quota", metadata={},
        )
        for work in (1, 2, 3) for episode in (1, 2, 3, 4)
    ]

    class Session:
        async def new_page(self):
            page = object()
            pages.append(page)
            return page

        async def close_page(self, page):
            closed.append(page)

    class Executor:
        def grant_only_skip_reason(self, _candidate):
            return None

        async def resolve_access_resource_candidates(self, _page, pool, _resource):
            work = pool[0].work_id
            resolved.append(work)
            return SimpleNamespace(
                selected_source_ids=tuple(c.source_id for c in pool[:(0 if work == 1 else 2)]),
                skipped_source_reasons=(),
                stop_resource_pass=outcome == "snapshot_exhausted",
            )

        async def execute_grant_only_candidate(self, _page, candidate, **_kwargs):
            executed.append(candidate.item_id)
            if candidate.work_id == 2:
                if outcome == "unknown":
                    raise UnknownPageStateError("unknown consumption")
                if outcome in {"unavailable", "pass_exhausted"}:
                    raise cli.AccessResourceUnavailableError(
                        "unavailable", stop_resource_pass=outcome == "pass_exhausted"
                    )
                if outcome == "already_accessible":
                    from screenshot_crawler.site_adapters.piccoma.live_access import (
                        PiccomaTicketNoActionError,
                    )

                    raise PiccomaTicketNoActionError(stop_work=False)
            return SimpleNamespace(resource="resource", resource_consumed=True)

    args = SimpleNamespace(
        output_root=tmp_path / "output", library_dir=tmp_path / "Books",
        max_pages=2, max_same_content=2, keep_open=False,
    )
    async def run():
        return await cli._execute_work_grants(
            args, Session(), Executor(), candidates, phase="grant-only:resource",
            attempt_limit=1 if outcome == "limit" else None,
        )

    if outcome == "unknown":
        with pytest.raises(cli.BatchExecutionError, match="unknown consumption"):
            asyncio.run(run())
    else:
        attempts, keep_going = asyncio.run(run())
        assert attempts == len(executed)
        assert keep_going == (outcome not in {"pass_exhausted", "snapshot_exhausted"})
    assert resolved == ([1] if outcome == "snapshot_exhausted" else [1, 2] if outcome in {"unknown", "pass_exhausted", "limit"} else [1, 2, 3])
    assert executed == {
        "success": [21, 22, 31, 32], "unavailable": [21, 31, 32],
        "already_accessible": [21, 22, 31, 32],
        "unknown": [21], "pass_exhausted": [21], "limit": [21], "snapshot_exhausted": [],
    }[outcome]
    assert pages == closed
    assert sleeps[:2] == ([] if outcome == "snapshot_exhausted" else [3.0, 3.0])
    assert len(sleeps) == {
        "success": 6, "already_accessible": 6, "unavailable": 5,
        "unknown": 2, "pass_exhausted": 2, "limit": 2, "snapshot_exhausted": 0,
    }[outcome]


@pytest.mark.parametrize("outcome", [
    "success", "zero", "unavailable", "exhausted", "unknown", "limit", "snapshot_failure", "refresh_exhausted", "snapshot_exhausted",
])
def test_work_first_all_combines_checks_refreshes_after_entry_and_preserves_boundaries(
    outcome: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    sleeps = []

    async def no_wait(seconds):
        sleeps.append(seconds)

    monkeypatch.setattr(cli.asyncio, "sleep", no_wait)
    resources = ("first", "second")
    pages, closed, snapshots, refreshes, executed, skipped = [], [], [], [], [], []
    granted = set()

    def candidate(work, number, resource):
        return SimpleNamespace(
            site="fixture", item_id=work * 10 + number, source_id=work * 10 + number,
            work_id=work, quota_resource=resource, access_strategy="quota", metadata={},
            discovery_key=f"work-{work}", consumes_quota=True,
        )

    def pool(work, resource):
        return [candidate(work, number, resource) for number in (1, 2)
                if work * 10 + number not in granted]

    plans = {resource: SimpleNamespace(
        candidates=[c for work in (1, 2, 3) for c in pool(work, resource)], skipped=[],
    ) for resource in resources}

    def resolution(candidates, resource):
        selected = [c.source_id for c in candidates
                    if outcome not in {"zero", "snapshot_exhausted"} and (resource == "second" or c.source_id % 10 == 1)]
        return SimpleNamespace(
            selected_source_ids=tuple(selected),
            skipped_source_reasons=tuple((c.source_id, "no_stock")
                                         for c in candidates if c.source_id not in selected),
            stop_resource_pass=outcome == "snapshot_exhausted",
        )

    class Session:
        async def new_page(self):
            page = object()
            pages.append(page)
            return page

        async def close_page(self, page):
            closed.append(page)

    class Executor:
        def grant_only_skip_reason(self, _candidate):
            return None

        async def resolve_access_resource_pools(self, _page, pools):
            work = next(iter(pools.values()))[0].work_id
            snapshots.append((work, tuple(pools)))
            if outcome == "snapshot_failure":
                raise cli.BatchExecutionError("snapshot failed")
            return {resource: resolution(candidates, resource) for resource, candidates in pools.items()}

        async def resolve_access_resource_candidates(self, _page, candidates, resource):
            refreshes.append((candidates[0].work_id, resource))
            assert resource == "second"
            # A grant from the earlier resource must be removed by the replan.
            assert not granted.intersection(c.source_id for c in candidates)
            if outcome == "refresh_exhausted":
                return SimpleNamespace(
                    selected_source_ids=(), stop_resource_pass=True,
                    skipped_source_reasons=tuple((c.source_id, "no_stock") for c in candidates),
                )
            return resolution(candidates, resource)

        async def execute_grant_only_candidate(self, _page, candidate, **_kwargs):
            executed.append((candidate.work_id, candidate.quota_resource, candidate.source_id))
            if candidate.quota_resource == "first":
                if outcome == "unknown":
                    raise UnknownPageStateError("unknown consumption")
                if outcome in {"unavailable", "exhausted"}:
                    raise cli.AccessResourceUnavailableError(
                        "no_stock", stop_resource_pass=outcome == "exhausted",
                    )
            granted.add(candidate.source_id)
            return SimpleNamespace(resource=candidate.quota_resource, resource_consumed=True)

    class Planner:
        def plan(self, *, quota_resource, **_kwargs):
            return SimpleNamespace(
                candidates=[c for work in (1, 2, 3) for c in pool(work, quota_resource)],
                skipped=[],
            )

    metrics = SimpleNamespace(
        record_planned_skips=lambda _skips: None,
        record_local_skip=lambda c, **_kwargs: skipped.append((c.source_id, c.quota_resource)),
        start_candidate=lambda _candidate: None, finish_candidate=lambda **_kwargs: None,
    )
    args = SimpleNamespace(
        site="fixture", output_root=tmp_path / "output", library_dir=tmp_path / "Books",
        max_pages=2, max_same_content=2, keep_open=False,
    )

    async def run():
        return await cli._execute_work_resource_grants(
            args, Session(), Executor(), Planner(), plans, inter_candidate_delay_ms=3000,
            metrics=metrics, warning_seen=set(), attempt_limit=1 if outcome == "limit" else None,
        )

    if outcome in {"unknown", "snapshot_failure"}:
        with pytest.raises(cli.BatchExecutionError, match="unknown consumption|snapshot failed"):
            asyncio.run(run())
    else:
        assert asyncio.run(run()) == len(executed)
    assert pages == closed
    assert len(skipped) == len(set(skipped))
    if outcome == "zero":
        assert snapshots == [(work, resources) for work in (1, 2, 3)]
        assert executed == refreshes == []
        assert len(pages) == 3 and sleeps == [3.0, 3.0]
    elif outcome == "snapshot_exhausted":
        assert snapshots == [(1, resources)]
        assert executed == refreshes == []
        assert len(pages) == 1 and sleeps == []
    elif outcome == "refresh_exhausted":
        assert snapshots == [(1, resources), (2, ("first",)), (3, ("first",))]
        assert refreshes == [(1, "second")]
        assert executed == [(work, "first", work * 10 + 1) for work in (1, 2, 3)]
    elif outcome == "success":
        assert executed == [(work, resource, work * 10 + number)
                            for work in (1, 2, 3) for resource, number in zip(resources, (1, 2))]
        assert refreshes == [(work, "second") for work in (1, 2, 3)]
    elif outcome == "exhausted":
        assert snapshots == [(1, resources), (2, ("second",)), (3, ("second",))]
        assert [row for row in executed if row[1] == "first"] == [(1, "first", 11)]
    elif outcome in {"limit", "unknown", "snapshot_failure"}:
        assert snapshots == [(1, resources)]
        assert executed == ([] if outcome == "snapshot_failure" else [(1, "first", 11)])
        assert refreshes == []


@pytest.mark.parametrize(
    "outcome", ["success", "all_zero", "unavailable", "already_accessible", "unknown", "pass_exhausted", "snapshot_exhausted"]
)
def test_normal_batch_resolves_work_stock_once_without_reordering_direct_candidates(
    outcome: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys,
) -> None:
    sleeps: list[float] = []

    async def no_wait(seconds):
        sleeps.append(seconds)

    monkeypatch.setattr(cli.asyncio, "sleep", no_wait)
    resolved: list[int] = []
    executed: list[int] = []
    skipped: list[int] = []
    events: list[tuple[str, dict]] = []
    pages: list[object] = []
    closed: list[object] = []
    candidates = [
        SimpleNamespace(
            site="piccoma", work_id=work, source_id=item, item_id=item,
            discovery_key=None,
            consumes_quota=quota, quota_resource="piccoma_ticket_auto" if quota else None,
            access_strategy="quota" if quota else "direct", metadata={},
        )
        for work, item, quota in (
            (1, 11, True), (1, 12, True), (1, 13, False), (2, 21, True),
            (1, 14, True), (2, 22, True), (2, 23, False), (2, 24, True),
            (1, 15, False), (3, 31, True),
        )
    ]

    class Session:
        async def new_page(self):
            page = object()
            pages.append(page)
            return page

        async def close_page(self, page):
            closed.append(page)

    class Executor:
        def grant_only_skip_reason(self, _candidate):
            pytest.fail("Normal Batch must not validate grant-only resources")

        def resource_state_skip_reason(self, _candidate):
            return None

        async def resolve_access_resource_candidates(self, _page, pool, resource):
            assert resource == "piccoma_ticket_auto"
            assert all(c.consumes_quota for c in pool)
            work = pool[0].work_id
            resolved.append(work)
            unavailable = work == 1 or outcome == "all_zero"
            return SimpleNamespace(
                selected_source_ids=tuple(c.source_id for c in pool if not unavailable),
                skipped_source_reasons=tuple(
                    (c.source_id, "no_stock") for c in pool if unavailable
                ),
                stop_resource_pass=outcome == "snapshot_exhausted",
            )

        async def execute_candidate(self, _page, candidate, **_kwargs):
            executed.append(candidate.item_id)
            if candidate.item_id == 21:
                if outcome == "unknown":
                    raise UnknownPageStateError("unknown consumption")
                if outcome in {"unavailable", "already_accessible", "pass_exhausted"}:
                    from screenshot_crawler.site_adapters.piccoma.live_access import (
                        PiccomaTicketNoActionError,
                    )

                    if outcome == "pass_exhausted":
                        raise cli.AccessResourceUnavailableError("exhausted", stop_resource_pass=True)
                    raise PiccomaTicketNoActionError(stop_work=outcome != "already_accessible")
            return SimpleNamespace(archive_path="fixture.zip")

    metrics = SimpleNamespace(
        record_local_skip=lambda candidate, **_kwargs: skipped.append(candidate.item_id),
        start_candidate=lambda _candidate: None,
        finish_candidate=lambda **_kwargs: None,
    )
    args = SimpleNamespace(
        output_root=tmp_path / "output", library_dir=tmp_path / "Books",
        max_pages=2, max_same_content=2, keep_open=False,
        event_sink=lambda event, **fields: events.append((event, fields)),
    )

    async def run():
        return await cli._execute_batch_candidates(
            args, Session(), Executor(), candidates, phase="default",
            resolve_quota_per_work=True, metrics=metrics,
        )

    if outcome == "unknown":
        with pytest.raises(cli.BatchExecutionError, match="unknown consumption"):
            asyncio.run(run())
    else:
        processed, keep_going = asyncio.run(run())
        assert processed == len(executed)
        assert keep_going == (outcome not in {"pass_exhausted", "snapshot_exhausted"})
    assert executed == {
        "success": [13, 21, 22, 23, 24, 15, 31],
        "all_zero": [13, 23, 15],
        "unavailable": [13, 21, 23, 15, 31],
        "already_accessible": [13, 21, 22, 23, 24, 15, 31],
        "unknown": [13, 21], "pass_exhausted": [13, 21], "snapshot_exhausted": [],
    }[outcome]
    assert resolved == ([1] if outcome == "snapshot_exhausted" else [1, 2] if outcome in {"unknown", "pass_exhausted"} else [1, 2, 3])
    assert skipped == {
        "all_zero": [11, 12, 14, 21, 22, 24, 31],
        "unavailable": [11, 12, 14, 22, 24],
    }.get(outcome, [11, 12, 14])
    assert pages == closed
    assert [
        fields["item_id"] for event, fields in events
        if event == "candidate_finished" and fields.get("result") == "skipped"
        and fields["item_id"] not in executed
    ] == skipped
    assert len(pages) == len(resolved) + len(executed)
    assert sleeps == [3.0] * (len(resolved) + len(executed) - 1)
    output = capsys.readouterr().out
    assert ("Stopping this resource pass: no_stock" if outcome == "snapshot_exhausted"
            else "work=1: quota selected=0 skipped=3") in output
    assert "SKIPPED item=11" not in output


@pytest.mark.parametrize("consumed", [False, None])
def test_grant_result_without_confirmed_consumption_never_confirms_or_advances(
    consumed: bool | None, tmp_path: Path
) -> None:
    events: list[str] = []
    attempts: list[int] = []
    candidate = SimpleNamespace(
        item_id=1, source_id=101, metadata={}, access_strategy="quota",
        quota_resource="resource_a", discovery_key="selected-key", consumes_quota=True,
    )
    second = SimpleNamespace(
        item_id=2, source_id=102, metadata={}, access_strategy="quota",
        quota_resource="resource_a", discovery_key="selected-key", consumes_quota=True,
    )

    class Session:
        async def new_page(self) -> object:
            return object()

        async def close_page(self, _page: object) -> None:
            return None

    class Executor:
        def grant_only_skip_reason(self, _candidate: object, **_kwargs: object) -> None:
            return None

        async def execute_grant_only_candidate(self, _page: object, item: object, **_kwargs: object) -> object:
            attempts.append(item.item_id)
            return SimpleNamespace(resource="resource_a", resource_consumed=consumed)

    args = SimpleNamespace(
        output_root=tmp_path / "output", library_dir=tmp_path / "Books",
        max_pages=2, max_same_content=2, site="magapoke", keep_open=False,
        event_sink=lambda event, **_fields: events.append(event),
    )
    with pytest.raises(cli.BatchExecutionError):
        asyncio.run(
            cli._execute_batch_candidates(
                args, Session(), Executor(), [candidate, second],
                phase="grant", grant_only=True, inter_candidate_delay_ms=0,
            )
        )
    assert attempts == [1]
    assert "grant_confirmed" not in events
    assert "grant_unknown" in events


async def test_batch_candidate_delay_runs_after_close_only_between_site_candidates(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events: list[str] = []

    class FakeSession:
        def __init__(self) -> None:
            self.index = 0

        async def new_page(self) -> object:
            self.index += 1
            page = f"page-{self.index}"
            events.append(f"new:{page}")
            return page

        async def close_page(self, page: object) -> None:
            events.append(f"close:{page}")

    class FakeExecutor:
        async def execute_candidate(
            self, _page: object, candidate: object, **_kwargs: object
        ) -> object:
            events.append(f"execute:{candidate.item_id}")
            return SimpleNamespace(archive_path=Path(f"item-{candidate.item_id}.zip"))

    async def fake_sleep(seconds: float) -> None:
        events.append(f"delay:{seconds}")

    monkeypatch.setattr(cli.asyncio, "sleep", fake_sleep)
    args = SimpleNamespace(
        output_root=Path("output/batch"),
        library_dir=Path("output/Books"),
        max_pages=1000,
        max_same_content=3,
        keep_open=False,
    )
    candidates = [
        SimpleNamespace(
            item_id=1, source_id=11, metadata={}, access_strategy="direct", quota_resource=None
        ),
        SimpleNamespace(
            item_id=2, source_id=22, metadata={}, access_strategy="direct", quota_resource=None
        ),
    ]

    processed, should_continue = await cli._execute_batch_candidates(
        args,
        FakeSession(),
        FakeExecutor(),
        candidates,
        phase="test",
        inter_candidate_delay_ms=17,
    )

    assert (processed, should_continue) == (2, True)
    assert events == [
        "new:page-1",
        "execute:1",
        "close:page-1",
        "delay:0.017",
        "new:page-2",
        "execute:2",
        "close:page-2",
    ]


@pytest.mark.parametrize(
    ("resource_consumed", "expected_note"),
    [
        (True, "リソース消費確認済み（後続処理に失敗）"),
        (None, "リソース消費未確認（自動再試行なし）"),
    ],
)
async def test_candidate_failure_is_recorded_and_batch_stops(
    capsys: pytest.CaptureFixture[str],
    resource_consumed: bool | None,
    expected_note: str,
) -> None:
    events: list[str] = []

    class FakeSession:
        async def new_page(self) -> object:
            page = object()
            events.append("new")
            return page

        async def close_page(self, _page: object) -> None:
            events.append("close")

    class FakeExecutor:
        async def execute_candidate(
            self, _page: object, candidate: object, **_kwargs: object
        ) -> object:
            events.append(f"execute:{candidate.item_id}")
            if candidate.item_id == 1:
                raise cli.CandidateExecutionError(
                    "viewer timeout", resource_consumed=resource_consumed
                )
            return SimpleNamespace(archive_path=Path("item-2.zip"))

    args = SimpleNamespace(
        output_root=Path("output/batch"),
        library_dir=Path("output/Books"),
        max_pages=1000,
        max_same_content=3,
        keep_open=False,
    )
    candidates = [
        SimpleNamespace(
            item_id=1, source_id=11, metadata={}, access_strategy="quota",
            quota_resource="work_ticket", quota_commit_mode="after_observed_consumption",
        ),
        SimpleNamespace(
            item_id=2, source_id=22, metadata={}, access_strategy="quota",
            quota_resource="work_ticket", quota_commit_mode="after_observed_consumption",
        ),
    ]

    with pytest.raises(cli.CandidateExecutionError, match="viewer timeout"):
        await cli._execute_batch_candidates(
            args,
            FakeSession(),
            FakeExecutor(),
            candidates,
            phase="test",
            inter_candidate_delay_ms=0,
        )

    assert events == ["new", "execute:1", "close"]
    assert expected_note in capsys.readouterr().err


async def test_cleanup_cancellation_does_not_replace_candidate_failure(
    capsys: pytest.CaptureFixture[str],
) -> None:
    class FakeSession:
        async def new_page(self) -> object:
            return object()

        async def close_page(self, _page: object) -> None:
            raise asyncio.CancelledError()

    class FakeExecutor:
        async def execute_candidate(
            self, _page: object, _candidate: object, **_kwargs: object
        ) -> object:
            raise cli.CandidateExecutionError("viewer timeout")

    args = SimpleNamespace(
        output_root=Path("output/batch"),
        library_dir=Path("output/Books"),
        max_pages=1000,
        max_same_content=3,
        keep_open=False,
    )
    candidate = SimpleNamespace(
        item_id=1, source_id=11, metadata={}, access_strategy="direct", quota_resource=None
    )

    with pytest.raises(cli.CandidateExecutionError, match="viewer timeout"):
        await cli._execute_batch_candidates(
            args,
            FakeSession(),
            FakeExecutor(),
            [candidate],
            phase="test",
            inter_candidate_delay_ms=0,
        )
    assert "リソース消費" not in capsys.readouterr().err


@pytest.mark.parametrize("outcome", [
    "success", "failure", "failure-at-limit", "unavailable", "cancel",
    "cleanup-failure", "cleanup-open", "fatal", "retry-fatal",
    "retry-cleanup-failure", "retry-cleanup-open", "retry-unrecorded", "retry-unsafe",
    "retry-cancel", "retry-episode-local", "episode-local", "episode-local-cancel", "last-resource",
])
async def test_normal_batch_single_retry_lifecycle(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, outcome: str,
) -> None:
    from screenshot_crawler.batch.metrics import BatchMetricsWriter

    operations = []
    events = []
    cancelled = False
    real_sleep = asyncio.sleep

    class Page(str):
        def is_closed(self):
            return outcome != "cleanup-open" and not (
                self == "page-2" and outcome == "retry-cleanup-open"
            )

    class Session:
        async def new_page(self):
            page = Page(f"page-{len([x for x in operations if x.startswith('new:')]) + 1}")
            operations.append(f"new:{page}")
            return page

        async def close_page(self, page):
            nonlocal cancelled
            operations.append(f"close:{page}")
            if outcome == "cleanup-failure" or (
                page == "page-2" and outcome == "retry-cleanup-failure"
            ):
                raise OSError("page cleanup failed")
            if page == "page-2" and outcome == "retry-cancel":
                cancelled = True

    class Executor:
        async def execute_candidate(self, page, candidate, **kwargs):
            operations.append(f"execute:{page}")
            if (page == "page-1" and outcome == "fatal") or (
                page == "page-2" and outcome == "retry-fatal"
            ):
                raise cli.BatchExecutionError(
                    "fatal", access_stop=cli.AccessStopError(
                        reason="http_429", site="test", url="https://example.invalid",
                    ),
                )
            if page == "page-1":
                if outcome in {"episode-local", "episode-local-cancel"}:
                    if outcome == "episode-local-cancel":
                        asyncio.current_task().cancel()
                        try:
                            await real_sleep(0)
                        except asyncio.CancelledError:
                            pass  # Diagnostic cleanup can preserve the original failure.
                    raise cli.CandidateExecutionError(
                        "episode-local viewer error", unknown_page_state=True, crawl_run_id=11,
                    ) from UnknownPageStateError("Comic DAYS target work identity was missing or ambiguous")
                raise cli.CandidateExecutionError(
                    "first timeout", retryable=True, crawl_run_id=11,
                    diagnostics_dir=tmp_path / "first-diagnostics",
                    resource_consumed=True if outcome == "last-resource" else None,
                    stop_resource_pass=outcome == "last-resource",
                ) from PageChangeTimeoutError("first timeout")
            if page != "page-2" or outcome == "episode-local":
                assert candidate.item_id == 2
                return SimpleNamespace(archive_path=tmp_path / "success.zip")
            if outcome not in {"success", "unavailable"}:
                episode_local = outcome == "retry-episode-local"
                root = UnknownPageStateError if episode_local else TimeoutError
                raise cli.CandidateExecutionError(
                    "different second failure", retryable=outcome not in {"retry-unsafe", "retry-episode-local"},
                    unknown_page_state=episode_local,
                    crawl_run_id=None if outcome == "retry-unrecorded" else 12,
                    diagnostics_dir=tmp_path / "second-diagnostics",
                ) from root("different second failure")
            if outcome == "unavailable":
                raise cli.AccessResourceUnavailableError("no longer available")
            return SimpleNamespace(archive_path=tmp_path / "success.zip")

        def prepare_retry_candidate(self, candidate, error, **kwargs):
            operations.append("revalidate")
            assert error.retryable
            if outcome == "last-resource":
                return SimpleNamespace(**{**vars(candidate), "access_strategy": "direct", "consumes_quota": False})
            return candidate

    async def sleep(seconds):
        nonlocal cancelled
        operations.append(f"sleep:{seconds}")
        if outcome == "cancel":
            cancelled = True

    monkeypatch.setattr(cli.asyncio, "sleep", sleep)
    args = SimpleNamespace(
        output_root=tmp_path / "batch", library_dir=tmp_path / "Books",
        max_pages=100, max_same_content=3, keep_open=False,
        cancel_check=lambda: cancelled,
        event_sink=lambda name, **fields: events.append((name, fields)),
        failed_item_ids=set(),
    )
    first, second = [
        SimpleNamespace(
            item_id=i, source_id=i, target_id=i, site="test", metadata={},
            access_strategy="direct", quota_resource=None,
        ) for i in (1, 2)
    ]
    if outcome == "last-resource":
        first.access_strategy = "quota"
        first.consumes_quota = True
    metrics = BatchMetricsWriter(tmp_path / "metrics", site="test")
    try:
        session, executor = Session(), Executor()
        operation = cli._execute_batch_candidates(
            args, session, executor, [first, second], phase="test", metrics=metrics,
            inter_candidate_delay_ms=17, attempt_limit=1 if outcome == "failure-at-limit" else None,
        )
        if outcome == "episode-local-cancel":
            operation = asyncio.create_task(operation)
        if outcome in {"success", "failure", "retry-episode-local", "episode-local"}:
            assert await operation == (2, True)
        elif outcome in {"failure-at-limit", "last-resource"}:
            assert await operation == (1, outcome == "failure-at-limit")
        else:
            expected = (
                cli.BatchInterruptedError if outcome in {"cancel", "retry-cancel", "episode-local-cancel"}
                else cli.BatchExecutionError
            )
            with pytest.raises(expected):
                await operation
        if outcome == "failure":
            assert await cli._execute_batch_candidates(
                args, session, executor, [first], phase="later", metrics=metrics,
                inter_candidate_delay_ms=17,
            ) == (0, True)
        metrics.finish()
    finally:
        metrics.close()
    records = [json.loads(line) for line in metrics.path.read_text(encoding="utf-8").splitlines()]
    summary = records[-1]
    continued = outcome in {"success", "failure", "retry-episode-local", "episode-local"}
    retried = outcome not in {
        "cancel", "cleanup-failure", "cleanup-open", "fatal", "episode-local", "episode-local-cancel",
    }
    assert summary["candidates_started"] == 1 + continued
    assert summary["candidates_completed"] == (2 if outcome == "success" else int(continued))
    assert summary["candidates_failed"] == (outcome != "success")
    assert summary["retry_count"] == retried
    assert len([x for x in operations if x.startswith("new:")]) == 1 + retried + continued
    assert len([x for x in events if x[0] == "candidate_started"]) == 1 + continued
    assert len([x for x in events if x[0] == "candidate_finished"]) == 1 + continued
    if retried or outcome == "cancel":
        assert operations[:4] == [
            "new:page-1", "execute:page-1", "close:page-1", "revalidate",
        ]
        scheduled = next(x for x in records if x.get("event") == "retry_scheduled")
        assert scheduled["error_type"] == "PageChangeTimeoutError"
        assert scheduled["crawl_run_id"] == 11
    if outcome == "failure":
        result = next(x for x in records if x.get("event") == "result")
        assert result["error_message"] == "different second failure"
        assert result["crawl_run_id"] == 12
        assert result["diagnostics_dir"] == str(tmp_path / "second-diagnostics")
        assert operations[operations.index("close:page-2") + 1:][:2] == ["sleep:0.017", "new:page-3"]
    if outcome == "last-resource":
        result = next(x for x in records if x.get("event") == "result")
        assert result["resource_consumed"] is True
    if outcome == "episode-local":
        result = next(x for x in records if x.get("event") == "result")
        assert result["error_type"] == "UnknownPageStateError"
        assert result["crawl_run_id"] == 11
        assert operations == [
            "new:page-1", "execute:page-1", "close:page-1", "sleep:0.017",
            "new:page-2", "execute:page-2", "close:page-2",
        ]
    failed_and_continued = {
        "failure", "failure-at-limit", "retry-episode-local", "episode-local", "last-resource",
    }
    assert args.failed_item_ids == ({1} if outcome in failed_and_continued else set())


@pytest.mark.parametrize(
    ("resource_consumed", "raw_cancel", "expected_note"),
    [
        (True, False, "リソース消費確認済み（後続処理に失敗）"),
        (None, False, "リソース消費未確認（自動再試行なし）"),
        (None, True, "リソース消費未確認（自動再試行なし）"),
    ],
    ids=("confirmed-wrapper", "unconfirmed-wrapper", "raw-cancellation"),
)
async def test_batch_interruption_does_not_start_next_candidate(
    capsys: pytest.CaptureFixture[str],
    resource_consumed: bool | None,
    raw_cancel: bool,
    expected_note: str,
) -> None:
    events: list[str] = []

    class FakeSession:
        async def new_page(self) -> object:
            events.append("new")
            return object()

        async def close_page(self, _page: object) -> None:
            events.append("close")

    class FakeExecutor:
        async def execute_candidate(
            self, _page: object, candidate: object, **_kwargs: object
        ) -> object:
            events.append(f"execute:{candidate.item_id}")
            if raw_cancel:
                raise asyncio.CancelledError()
            raise cli.BatchInterruptedError(
                "interrupted", resource_consumed=resource_consumed
            )

    args = SimpleNamespace(
        output_root=Path("output/batch"),
        library_dir=Path("output/Books"),
        max_pages=1000,
        max_same_content=3,
        keep_open=False,
    )
    candidates = [
        SimpleNamespace(
            item_id=1, source_id=11, metadata={}, access_strategy="quota",
            quota_resource="work_ticket", quota_commit_mode="after_observed_consumption",
        ),
        SimpleNamespace(
            item_id=2, source_id=22, metadata={}, access_strategy="quota",
            quota_resource="work_ticket", quota_commit_mode="after_observed_consumption",
        ),
    ]

    with pytest.raises(cli.BatchInterruptedError):
        await cli._execute_batch_candidates(
            args,
            FakeSession(),
            FakeExecutor(),
            candidates,
            phase="test",
            inter_candidate_delay_ms=0,
        )

    assert events == ["new", "execute:1", "close"]
    assert expected_note in capsys.readouterr().err


@pytest.mark.asyncio
async def test_unconfirmed_quota_failure_stops_before_later_candidate(
    capsys: pytest.CaptureFixture[str],
) -> None:
    events: list[str] = []

    class FakeSession:
        async def new_page(self) -> object:
            events.append("new")
            return object()

        async def close_page(self, _page: object) -> None:
            events.append("close")

    class FakeExecutor:
        async def execute_candidate(
            self, _page: object, candidate: object, **_kwargs: object
        ) -> object:
            events.append(f"execute:{candidate.item_id}:{candidate.quota_resource}")
            raise cli.CandidateExecutionError(
                "Work Ticket consumption is unknown; replay is forbidden",
                resource_consumed=None,
            )

    args = SimpleNamespace(
        output_root=Path("output/batch"),
        library_dir=Path("output/Books"),
        max_pages=1000,
        max_same_content=3,
        keep_open=False,
    )
    candidates = [
        SimpleNamespace(
            item_id=item_id,
            source_id=item_id + 10,
            work_id=item_id,
            site="championcross",
            metadata={},
            access_strategy="quota",
            consumes_quota=True,
            quota_resource="work_ticket",
            quota_commit_mode="after_observed_consumption",
            local_completion=False,
        )
        for item_id in (1, 2)
    ]

    with pytest.raises(cli.CandidateExecutionError) as caught:
        await cli._execute_batch_candidates(
            args,
            FakeSession(),
            FakeExecutor(),
            candidates,
            phase="work-ticket",
            inter_candidate_delay_ms=0,
        )

    assert caught.value.resource_consumed is None
    assert events == ["new", "execute:1:work_ticket", "close"]
    assert "FAILED (stopping batch)" in capsys.readouterr().err


async def test_batch_empty_candidate_list_has_no_candidate_delay(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    called = False

    async def fake_sleep(_seconds: float) -> None:
        nonlocal called
        called = True

    monkeypatch.setattr(cli.asyncio, "sleep", fake_sleep)
    args = SimpleNamespace(
        output_root=Path("output/batch"),
        library_dir=Path("output/Books"),
        max_pages=1000,
        max_same_content=3,
        keep_open=False,
    )

    assert await cli._execute_batch_candidates(
        args,
        object(),
        object(),
        [],
        phase="test",
        inter_candidate_delay_ms=17,
    ) == (0, True)
    assert called is False


@pytest.mark.asyncio
@pytest.mark.parametrize("grant_only", [False, True])
@pytest.mark.parametrize("stop_reason", ["exhausted", "unknown", "last-ticket"])
async def test_resource_pass_stops_without_opening_remaining_candidates(
    monkeypatch: pytest.MonkeyPatch, grant_only: bool, stop_reason: str,
) -> None:
    events: list[str] = []

    class Session:
        async def new_page(self):
            events.append("open")
            return object()

        async def close_page(self, page):
            events.append("close")

    class Executor:
        def grant_only_skip_reason(self, candidate):
            return None

        async def execute_candidate(self, page, candidate, **kwargs):
            events.append("execute")
            if stop_reason != "last-ticket":
                raise cli.AccessResourceUnavailableError(
                    "premium_ticket_" + stop_reason, stop_resource_pass=True
                )
            return SimpleNamespace(
                archive_path=Path("finished.zip"), resource="premium_ticket",
                resource_consumed=True, stop_resource_pass=True,
            )

        execute_grant_only_candidate = execute_candidate

    async def sleep(seconds):
        events.append("sleep")

    monkeypatch.setattr(cli.asyncio, "sleep", sleep)
    args = SimpleNamespace(
        output_root=Path("output/batch"), library_dir=Path("output/Books"),
        max_pages=1000, max_same_content=3, keep_open=False,
    )
    candidate = SimpleNamespace(
        item_id=1, source_id=1, metadata={}, access_strategy="quota",
        quota_resource="premium_ticket",
    )
    result = await cli._execute_batch_candidates(
        args, Session(), Executor(), [candidate] * 9000,
        phase="premium", grant_only=grant_only,
    )
    assert result == (1, False)
    assert events == ["open", "execute", "close"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "retry_at",
    [None, datetime(2026, 10, 17, 12, 34, tzinfo=JST)],
    ids=["no-retry-time", "retry-time"],
)
async def test_grant_only_local_skip_does_not_open_page_or_delay(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    retry_at: datetime | None,
) -> None:
    events: list[str] = []

    class FakeSession:
        async def new_page(self) -> object:
            events.append("new")
            return object()

        async def close_page(self, _page: object) -> None:
            events.append("close")

    class FakeExecutor:
        def grant_only_skip_reason(self, candidate: object, **_kwargs: object) -> str | None:
            return "work_ticket_cooldown" if candidate.item_id == 1 else None

        def grant_only_retry_at(self, _candidate: object) -> datetime | None:
            return retry_at

        async def execute_grant_only_candidate(
            self, _page: object, candidate: object, **_kwargs: object
        ) -> object:
            events.append(f"execute:{candidate.item_id}")
            return SimpleNamespace(
                resource="work_ticket", stop_reason="entry_confirmed", resource_consumed=True
            )

    async def fake_sleep(seconds: float) -> None:
        events.append(f"delay:{seconds}")

    monkeypatch.setattr(cli.asyncio, "sleep", fake_sleep)
    args = SimpleNamespace(
        output_root=Path("output/batch"),
        library_dir=Path("output/Books"),
        max_pages=1000,
        max_same_content=3,
        keep_open=False,
    )
    candidates = [
        SimpleNamespace(item_id=1, source_id=11, metadata={}, access_strategy="quota", quota_resource="work_ticket"),
        SimpleNamespace(item_id=2, source_id=22, metadata={}, access_strategy="quota", quota_resource="work_ticket"),
    ]

    processed, should_continue = await cli._execute_batch_candidates(
        args,
        FakeSession(),
        FakeExecutor(),
        candidates,
        phase="grant-only",
        inter_candidate_delay_ms=17,
        grant_only=True,
    )

    assert (processed, should_continue) == (1, True)
    assert events == ["new", "execute:2", "close"]
    output = capsys.readouterr().out
    assert "SKIPPED work_ticket_cooldown" in output
    if retry_at is None:
        assert "次回確認可能" not in output
    else:
        assert "次回確認可能: 2026-10-17 12:34 JST" in output


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "reason", ["comicdays_discovery_refresh_required", "already_accessible", "work_ticket_unavailable"]
)
async def test_grant_only_candidate_local_resource_skip_continues_to_later_candidates(
    monkeypatch: pytest.MonkeyPatch,
    reason: str,
) -> None:
    events: list[str] = []

    class FakeSession:
        async def new_page(self) -> object:
            page = object()
            events.append("new")
            return page

        async def close_page(self, _page: object) -> None:
            events.append("close")

    class FakeExecutor:
        def grant_only_skip_reason(self, _candidate: object, **_kwargs: object) -> None:
            return None

        async def execute_grant_only_candidate(
            self, _page: object, candidate: object, **_kwargs: object
        ) -> object:
            events.append(f"execute:{candidate.item_id}")
            if candidate.item_id == 1:
                raise cli.AccessResourceUnavailableError(reason)
            return SimpleNamespace(
                resource="work_ticket", resource_consumed=True, stop_reason="entry_confirmed"
            )

    args = SimpleNamespace(
        output_root=Path("output/batch"),
        library_dir=Path("output/Books"),
        max_pages=1000,
        max_same_content=3,
        keep_open=False,
    )
    candidates = [
        SimpleNamespace(
            item_id=1, source_id=11, metadata={}, access_strategy="quota", quota_resource="work_ticket"
        ),
        SimpleNamespace(
            item_id=2, source_id=22, metadata={}, access_strategy="quota", quota_resource="work_ticket"
        ),
        SimpleNamespace(
            item_id=3, source_id=33, metadata={}, access_strategy="quota", quota_resource="work_ticket"
        ),
    ]

    processed, should_continue = await cli._execute_batch_candidates(
        args,
        FakeSession(),
        FakeExecutor(),
        candidates,
        phase="grant-only",
        inter_candidate_delay_ms=0,
        grant_only=True,
    )

    assert (processed, should_continue) == (3, True)
    assert events == [
        "new", "execute:1", "close",
        "new", "execute:2", "close",
        "new", "execute:3", "close",
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "retry_at",
    [None, datetime(2026, 10, 17, 12, 34, tzinfo=JST)],
    ids=["no-retry-time", "retry-time"],
)
async def test_normal_work_cooldown_skip_does_not_open_page_or_delay(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    retry_at: datetime | None,
) -> None:
    events: list[str] = []

    class FakeSession:
        async def new_page(self) -> object:
            events.append("new")
            return object()

        async def close_page(self, _page: object) -> None:
            events.append("close")

    class FakeExecutor:
        def resource_state_skip_reason(self, candidate: object, **_kwargs: object) -> str | None:
            return "work_ticket_cooldown" if candidate.item_id == 1 else None

        def grant_only_retry_at(self, _candidate: object) -> datetime | None:
            return retry_at

        async def execute_candidate(
            self, _page: object, candidate: object, **_kwargs: object
        ) -> object:
            events.append(f"execute:{candidate.item_id}")
            return SimpleNamespace(archive_path=Path(f"item-{candidate.item_id}.zip"))

    async def fake_sleep(seconds: float) -> None:
        events.append(f"delay:{seconds}")

    monkeypatch.setattr(cli.asyncio, "sleep", fake_sleep)
    args = SimpleNamespace(
        output_root=Path("output/batch"),
        library_dir=Path("output/Books"),
        max_pages=1000,
        max_same_content=3,
        keep_open=False,
    )
    candidates = [
        SimpleNamespace(
            item_id=1, source_id=11, metadata={}, access_strategy="quota",
            quota_resource="work_ticket", consumes_quota=True,
        ),
        SimpleNamespace(
            item_id=2, source_id=22, metadata={}, access_strategy="quota",
            quota_resource="work_ticket", consumes_quota=True,
        ),
    ]

    processed, should_continue = await cli._execute_batch_candidates(
        args,
        FakeSession(),
        FakeExecutor(),
        candidates,
        phase="normal",
        inter_candidate_delay_ms=17,
    )

    assert (processed, should_continue) == (1, True)
    assert events == ["new", "execute:2", "close"]
    output = capsys.readouterr().out
    assert "SKIPPED work_ticket_cooldown" in output
    if retry_at is None:
        assert "次回確認可能" not in output
    else:
        assert "次回確認可能: 2026-10-17 12:34 JST" in output


class FakeLoginAdapter:
    def __init__(self, *, should_fail: bool) -> None:
        self.should_fail = should_fail
        self.page = None

    async def login(self, page: object, **_kwargs: object) -> None:
        self.page = page
        if self.should_fail:
            raise RuntimeError("login failed")


class FakeDiscoverySession:
    instances: ClassVar[list["FakeDiscoverySession"]] = []

    def __init__(self, endpoint: str) -> None:
        self.endpoint = endpoint
        self.page = object()
        self.closed_pages: list[object] = []
        self.closed = False
        self.__class__.instances.append(self)

    @classmethod
    async def connect(cls, endpoint: str) -> "FakeDiscoverySession":
        return cls(endpoint)

    async def new_page(self) -> object:
        return self.page

    async def close_page(self, page: object) -> None:
        self.closed_pages.append(page)

    async def close(self) -> None:
        self.closed = True


class FakeDiscoveryService:
    calls: ClassVar[list[tuple[str, str, object]]] = []
    failures: ClassVar[set[str]] = set()
    result_overrides: ClassVar[dict[str, tuple[str, bool | None]]] = {}
    incomplete_error: ClassVar[str | None] = "listing did not exhaust"

    def __init__(self, _catalog: object, _registry: object, *, watchlist=None) -> None:
        pass

    async def discover(self, page: object, target: object, mode: str) -> DiscoveryResult:
        self.calls.append((target.key, mode, page))
        if target.key in self.failures:
            raise RuntimeError(f"failure for {target.key}")
        stopped_reason, complete = self.result_overrides.get(
            target.key,
            ("known_streak", None),
        )
        return DiscoveryResult(
            mode=mode,  # type: ignore[arg-type]
            target_key=target.key,
            observed_count=2,
            new_count=1,
            known_count=1,
            complete=complete,
            stopped_reason=stopped_reason,
            warnings=(),
            error=self.incomplete_error if stopped_reason == "incomplete" else None,
        )


class FakeDiscoveryAdapter:
    supports_incremental_discovery = True
    supports_bounded_discovery = True
    supports_exclusion_only_scope = True
    supports_exclusion_replay = True


class FakeDiscoveryAdapterRegistry:
    def create(self, _site: str) -> FakeDiscoveryAdapter:
        return FakeDiscoveryAdapter()


def _write_discover_watchlist(path: Path, targets: str) -> None:
    lines: list[str] = []
    for line in targets.splitlines():
        lines.append(line)
        if line.lstrip().startswith("- key:"):
            key = line.split(":", 1)[1].strip()
            indent = line[: len(line) - len(line.lstrip())] + "  "
            lines.append(f"{indent}work_key: work-{key}")
            lines.append(f"{indent}label: Label {key}")
    path.write_text("targets:\n" + "\n".join(lines) + "\n", encoding="utf-8")


@pytest.mark.parametrize("scope", [("--all",), ("--site", "mangaone"), ("--key", "A")])
async def test_discover_archived_work_stops_before_browser(tmp_path, monkeypatch, capsys, scope):
    watchlist = WatchlistService(tmp_path / "watchlist.yaml")
    watchlist.add(key="A", work_key="archived", site="mangaone",
                  url="https://example.invalid/work", label="Archived")
    watchlist.set_work_archived("archived", True)
    catalog = tmp_path / "catalog.sqlite"
    monkeypatch.setattr(cli.BrowserSession, "connect", lambda *_: pytest.fail("connected"))
    args = _parser().parse_args([
        "discover", *scope, "--mode", "full",
        "--watchlist", str(watchlist.path), "--catalog", str(catalog),
    ])
    if scope[0] == "--key":
        with pytest.raises(WatchlistError, match="Archived Work"):
            await cli._run_discover(args)
    else:
        await cli._run_discover(args)
        assert "Archived Work skipped: archived" in capsys.readouterr().out
    assert not catalog.exists()


def test_watch_add_requires_work_key_and_label_and_watch_list_displays_them(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    watchlist = tmp_path / "watchlist.yaml"
    args = _parser().parse_args(
        [
            "watch", "add", "--watchlist", str(watchlist), "--key", "scope",
            "--work-key", "work", "--site", "mangaone", "--url", "https://example.test",
            "--catalog", str(tmp_path / "catalog.sqlite"),
            "--label", "作品",
        ]
    )
    cli._run_watch(args)
    output = capsys.readouterr().out
    assert "Added watchlist target 'scope'." in output

    cli._run_watch(_parser().parse_args(["watch", "list", "--watchlist", str(watchlist)]))
    listed = capsys.readouterr().out
    assert "scope\twork\tmangaone\tenabled\thttps://example.test\t作品" in listed


def test_watch_add_requires_work_key_and_label() -> None:
    with pytest.raises(SystemExit):
        _parser().parse_args(
            ["watch", "add", "--key", "scope", "--site", "mangaone", "--url", "https://example.test"]
        )


@pytest.mark.parametrize("mode", ["incremental", "full"])
async def test_discover_all_uses_enabled_targets_in_file_order_and_propagates_mode(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mode: str,
) -> None:
    watchlist = tmp_path / "watchlist.yaml"
    _write_discover_watchlist(
        watchlist,
        "  - key: A\n"
        "    site: mangaone\n"
        "    url: https://example.test/a\n"
        "    enabled: true\n"
        "  - key: B\n"
        "    site: mangaone\n"
        "    url: https://example.test/b\n"
        "    enabled: false\n"
        "  - key: C\n"
        "    site: bookwalker\n"
        "    url: https://example.test/c\n"
        "    enabled: true\n",
    )
    FakeDiscoverySession.instances = []
    FakeDiscoveryService.calls = []
    FakeDiscoveryService.failures = set()
    FakeDiscoveryService.result_overrides = (
        {"A": ("exhausted", True), "C": ("exhausted", True)}
        if mode == "full"
        else {}
    )
    monkeypatch.setattr(cli, "BrowserSession", FakeDiscoverySession)
    monkeypatch.setattr(cli, "DiscoveryService", FakeDiscoveryService)
    monkeypatch.setattr(cli, "_discovery_registry", FakeDiscoveryAdapterRegistry)
    runtime = tmp_path / "runtime.yaml"
    runtime.write_text(
        "sites:\n  mangaone:\n    discovery_inter_target_delay_ms: 17\n"
        "  bookwalker:\n    discovery_inter_target_delay_ms: 99\n", encoding="utf-8",
    )
    waits = []

    async def record_wait(seconds):
        # The prior Page and CDP connection must close before the next connects.
        assert FakeDiscoverySession.instances[-1].closed
        assert FakeDiscoverySession.instances[-1].closed_pages
        waits.append(seconds)

    monkeypatch.setattr("screenshot_crawler.discovery.pacing.asyncio.sleep", record_wait)
    monkeypatch.setattr(
        cli,
        "resolve_cdp_endpoint",
        lambda **kwargs: f"endpoint:{kwargs['site']}",
    )

    args = _parser().parse_args(
        ["discover", "--all", "--yes", "--mode", mode, "--watchlist", str(watchlist),
         "--crawler-config", str(runtime)]
    )
    await cli._run_discover(args)

    expected_keys = ["A", "B", "C"] if mode == "full" else ["A", "C"]
    assert [(key, target_mode) for key, target_mode, _ in FakeDiscoveryService.calls] == [
        (key, mode) for key in expected_keys
    ]
    expected_sites = ["mangaone", "mangaone", "bookwalker"] if mode == "full" else ["mangaone", "bookwalker"]
    assert [session.endpoint for session in FakeDiscoverySession.instances] == [
        f"endpoint:{site}" for site in expected_sites
    ]
    assert all(session.closed for session in FakeDiscoverySession.instances)
    assert all(session.closed_pages == [session.page] for session in FakeDiscoverySession.instances)
    assert waits == ([0.017, 0.017] if mode == "full" else [0.017])


@pytest.mark.parametrize("mode", ["incremental", "full"])
async def test_discover_site_uses_enabled_matching_targets_in_file_order(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    mode: str,
) -> None:
    watchlist = tmp_path / "watchlist.yaml"
    _write_discover_watchlist(
        watchlist,
        "  - key: A\n"
        "    site: mangaone\n"
        "    url: https://example.test/a\n"
        "    enabled: true\n"
        "  - key: B\n"
        "    site: mangaone\n"
        "    url: https://example.test/b\n"
        "    enabled: false\n"
        "  - key: C\n"
        "    site: bookwalker\n"
        "    url: https://example.test/c\n"
        "    enabled: true\n"
        "  - key: D\n"
        "    site: mangaone\n"
        "    url: https://example.test/d\n"
        "    enabled: true\n",
    )
    FakeDiscoverySession.instances = []
    FakeDiscoveryService.calls = []
    FakeDiscoveryService.failures = set()
    FakeDiscoveryService.result_overrides = {}
    monkeypatch.setattr(cli, "BrowserSession", FakeDiscoverySession)
    monkeypatch.setattr(cli, "DiscoveryService", FakeDiscoveryService)
    monkeypatch.setattr(cli, "_discovery_registry", FakeDiscoveryAdapterRegistry)
    monkeypatch.setattr(
        cli,
        "resolve_cdp_endpoint",
        lambda **kwargs: f"endpoint:{kwargs['site']}",
    )

    args = _parser().parse_args(
        ["discover", "--site", "mangaone", "--yes", "--mode", mode, "--watchlist", str(watchlist)]
    )
    await cli._run_discover(args)

    expected_keys = ["A", "B", "D"] if mode == "full" else ["A", "D"]
    assert [(key, target_mode) for key, target_mode, _ in FakeDiscoveryService.calls] == [
        (key, mode) for key in expected_keys
    ]
    assert [session.endpoint for session in FakeDiscoverySession.instances] == [
        "endpoint:mangaone"
    ] * len(expected_keys)
    assert all(session.closed for session in FakeDiscoverySession.instances)
    output = capsys.readouterr().out
    assert "  site: mangaone" in output
    assert f"  targets: {len(expected_keys)}" in output


async def test_discover_site_continues_after_failure_and_exits_as_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    watchlist = tmp_path / "watchlist.yaml"
    _write_discover_watchlist(
        watchlist,
        "  - key: A\n    site: mangaone\n    url: https://example.test/a\n"
        "  - key: B\n    site: bookwalker\n    url: https://example.test/b\n"
        "  - key: C\n    site: mangaone\n    url: https://example.test/c\n",
    )
    FakeDiscoverySession.instances = []
    FakeDiscoveryService.calls = []
    FakeDiscoveryService.failures = {"A"}
    FakeDiscoveryService.result_overrides = {}
    monkeypatch.setattr(cli, "BrowserSession", FakeDiscoverySession)
    monkeypatch.setattr(cli, "DiscoveryService", FakeDiscoveryService)
    monkeypatch.setattr(cli, "_discovery_registry", FakeDiscoveryAdapterRegistry)
    waits = []

    async def record_wait(seconds):
        assert FakeDiscoverySession.instances[-1].closed
        waits.append(seconds)

    monkeypatch.setattr("screenshot_crawler.discovery.pacing.asyncio.sleep", record_wait)

    args = _parser().parse_args(
        ["discover", "--site", "mangaone", "--mode", "incremental", "--watchlist", str(watchlist)]
    )
    with pytest.raises(cli.DiscoveryAllError):
        await cli._run_discover(args)

    assert [key for key, _mode, _page in FakeDiscoveryService.calls] == ["A", "C"]
    assert waits == [3.0]
    output = capsys.readouterr().out
    assert "[2/2] C (mangaone)" in output
    assert "  site: mangaone" in output
    assert "succeeded: 1" in output
    assert "failed: 1" in output
    assert "A: failure for A" in output


async def test_discover_site_with_no_enabled_targets_is_noop(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    watchlist = tmp_path / "watchlist.yaml"
    _write_discover_watchlist(
        watchlist,
        "  - key: disabled\n    site: mangaone\n    url: https://example.test/disabled\n"
        "    enabled: false\n"
        "  - key: other\n    site: bookwalker\n    url: https://example.test/other\n",
    )
    monkeypatch.setattr(
        cli,
        "BrowserSession",
        type("UnexpectedSession", (), {"connect": classmethod(lambda *_args: pytest.fail("connected"))}),
    )
    monkeypatch.setattr(cli, "DiscoveryService", lambda *_args: pytest.fail("discovered"))
    monkeypatch.setattr(cli, "CatalogService", lambda *_args: pytest.fail("catalog opened"))

    args = _parser().parse_args(
        ["discover", "--site", "mangaone", "--mode", "incremental", "--watchlist", str(watchlist)]
    )
    await cli._run_discover(args)

    assert capsys.readouterr().out.strip() == (
        "No enabled watchlist targets for site 'mangaone'."
    )


async def test_discover_all_continues_after_failure_and_exits_as_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    watchlist = tmp_path / "watchlist.yaml"
    _write_discover_watchlist(
        watchlist,
        "  - key: A\n    site: mangaone\n    url: https://example.test/a\n"
        "  - key: B\n    site: mangaone\n    url: https://example.test/b\n"
        "  - key: C\n    site: mangaone\n    url: https://example.test/c\n",
    )
    FakeDiscoverySession.instances = []
    FakeDiscoveryService.calls = []
    FakeDiscoveryService.failures = {"B"}
    FakeDiscoveryService.result_overrides = {}
    monkeypatch.setattr(cli, "BrowserSession", FakeDiscoverySession)
    monkeypatch.setattr(cli, "DiscoveryService", FakeDiscoveryService)
    monkeypatch.setattr(cli, "_discovery_registry", FakeDiscoveryAdapterRegistry)

    args = _parser().parse_args(
        ["discover", "--all", "--mode", "incremental", "--watchlist", str(watchlist)]
    )
    with pytest.raises(cli.DiscoveryAllError):
        await cli._run_discover(args)

    assert [key for key, _mode, _page in FakeDiscoveryService.calls] == ["A", "B", "C"]
    output = capsys.readouterr().out
    assert "[3/3] C (mangaone)" in output
    assert "succeeded: 2" in output
    assert "failed: 1" in output
    assert "B: failure for B" in output


@pytest.mark.parametrize("error_detail", [None, "listing did not exhaust"])
@pytest.mark.parametrize(
    ("mode", "incomplete_complete", "success_result"),
    [
        ("incremental", None, ("known_streak", None)),
        ("full", False, ("exhausted", True)),
    ],
)
async def test_discover_all_treats_incomplete_result_as_failure_and_continues(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    mode: str,
    incomplete_complete: bool | None,
    success_result: tuple[str, bool | None],
    error_detail: str | None,
) -> None:
    watchlist = tmp_path / "watchlist.yaml"
    _write_discover_watchlist(
        watchlist,
        "  - key: A\n    site: mangaone\n    url: https://example.test/a\n"
        "  - key: B\n    site: mangaone\n    url: https://example.test/b\n",
    )
    FakeDiscoverySession.instances = []
    FakeDiscoveryService.calls = []
    FakeDiscoveryService.failures = set()
    FakeDiscoveryService.result_overrides = {
        "A": ("incomplete", incomplete_complete),
        "B": success_result,
    }
    monkeypatch.setattr(cli, "BrowserSession", FakeDiscoverySession)
    monkeypatch.setattr(cli, "DiscoveryService", FakeDiscoveryService)
    monkeypatch.setattr(FakeDiscoveryService, "incomplete_error", error_detail)
    monkeypatch.setattr(cli, "_discovery_registry", FakeDiscoveryAdapterRegistry)

    args = _parser().parse_args(
        ["discover", "--all", "--yes", "--mode", mode, "--watchlist", str(watchlist),
         "--catalog", str(tmp_path / "catalog.sqlite")]
    )
    with pytest.raises(cli.DiscoveryAllError):
        await cli._run_discover(args)

    assert [key for key, _mode, _page in FakeDiscoveryService.calls] == ["A", "B"]
    output = capsys.readouterr().out
    assert "stopped_reason: incomplete" in output
    assert "status: FAILED" in output
    assert f"error: {error_detail or 'Discovery incomplete'}" in output
    assert "status: OK" in output
    assert "succeeded: 1" in output
    assert "failed: 1" in output


@pytest.mark.parametrize("mode", ["full", "incremental"])
def test_single_discovery_prints_specific_incomplete_reason(
    capsys: pytest.CaptureFixture[str], mode: str,
) -> None:
    cli._print_discovery_result(DiscoveryResult(
        mode=mode,
        target_key="failed-key",
        observed_count=0,
        new_count=0,
        known_count=0,
        complete=False if mode == "full" else None,
        stopped_reason="incomplete",
        warnings=(),
        error="listing did not exhaust",
    ))
    output = capsys.readouterr().out
    assert "Discovery incomplete:" in output
    assert "error: listing did not exhaust" in output
    assert "Discovery completed:" not in output


async def test_discover_all_success_is_normal_and_empty_enabled_is_noop(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    watchlist = tmp_path / "watchlist.yaml"
    _write_discover_watchlist(
        watchlist,
        "  - key: disabled\n    site: mangaone\n    url: https://example.test/disabled\n"
        "    enabled: false\n",
    )
    monkeypatch.setattr(
        cli,
        "BrowserSession",
        type("UnexpectedSession", (), {"connect": classmethod(lambda *_args: pytest.fail("connected"))}),
    )
    monkeypatch.setattr(cli, "DiscoveryService", lambda *_args: pytest.fail("discovered"))
    monkeypatch.setattr(cli, "CatalogService", lambda *_args: pytest.fail("catalog opened"))

    args = _parser().parse_args(
        ["discover", "--all", "--mode", "incremental", "--watchlist", str(watchlist)]
    )
    await cli._run_discover(args)

    assert capsys.readouterr().out.strip() == "No enabled watchlist targets."


@pytest.mark.parametrize("selector", [["--all"], ["--site", "mangaone"]])
@pytest.mark.parametrize("answer", ["yes", "no", "eof", "noninteractive"])
async def test_broad_full_requires_confirmation_before_catalog_or_browser(
    tmp_path, monkeypatch, capsys, selector, answer,
):
    watchlist = tmp_path / "watchlist.yaml"
    _write_discover_watchlist(watchlist,
        "  - key: off-key\n    site: mangaone\n    url: https://example.test/off\n    enabled: false\n")
    catalog = tmp_path / "catalog.sqlite"
    monkeypatch.setattr(cli.sys.stdin, "isatty", lambda: answer != "noninteractive")

    def confirm(_prompt):
        assert not catalog.exists()
        if answer == "eof":
            raise EOFError
        return answer

    monkeypatch.setattr("builtins.input", confirm)
    calls = []

    async def discover(**kwargs):
        calls.append(kwargs["target"].key)
        return cli.DiscoveryResult("full", "off-key", 0, 0, 0, True, "exhausted", ())

    monkeypatch.setattr(cli, "_discover_target", discover)
    args = _parser().parse_args([
        "discover", *selector, "--mode", "full", "--watchlist", str(watchlist),
        "--catalog", str(catalog),
    ])
    if answer == "noninteractive":
        with pytest.raises(WatchlistError, match="--yes"):
            await cli._run_discover(args)
    else:
        await cli._run_discover(args)
    assert calls == (["off-key"] if answer == "yes" else [])
    if answer != "yes":
        assert not catalog.exists()
    output = capsys.readouterr().out
    assert "works: 1; keys: 1" in output
    assert "Incremental OFF keys: 1" in output


@pytest.mark.parametrize("mode", ["incremental", "full"])
async def test_discover_key_still_runs_one_target(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mode: str,
) -> None:
    watchlist = tmp_path / "watchlist.yaml"
    _write_discover_watchlist(
        watchlist,
        "  - key: A\n    site: mangaone\n    url: https://example.test/a\n    enabled: false\n",
    )
    FakeDiscoveryService.calls = []
    FakeDiscoveryService.failures = set()
    FakeDiscoveryService.result_overrides = {}
    monkeypatch.setattr(cli, "BrowserSession", FakeDiscoverySession)
    monkeypatch.setattr(cli, "DiscoveryService", FakeDiscoveryService)
    monkeypatch.setattr(cli, "_discovery_registry", FakeDiscoveryAdapterRegistry)

    args = _parser().parse_args(
        ["discover", "--key", "A", "--mode", mode, "--watchlist", str(watchlist)]
    )
    await cli._run_discover(args)

    assert [key for key, _mode, _page in FakeDiscoveryService.calls] == (["A"] if mode == "full" else [])


async def test_discover_key_keep_open_waits_before_closing_session(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    watchlist = tmp_path / "watchlist.yaml"
    _write_discover_watchlist(
        watchlist,
        "  - key: A\n    site: mangaone\n    url: https://example.test/a\n",
    )
    FakeDiscoverySession.instances = []
    FakeDiscoveryService.calls = []
    FakeDiscoveryService.failures = set()
    FakeDiscoveryService.result_overrides = {}
    monkeypatch.setattr(cli, "BrowserSession", FakeDiscoverySession)
    monkeypatch.setattr(cli, "DiscoveryService", FakeDiscoveryService)
    monkeypatch.setattr(cli, "_discovery_registry", FakeDiscoveryAdapterRegistry)
    monkeypatch.setattr(
        builtins,
        "input",
        lambda _prompt="": pytest.fail("session closed before keep-open input")
        if FakeDiscoverySession.instances[0].closed
        else "",
    )

    args = _parser().parse_args(
        [
            "discover",
            "--key",
            "A",
            "--mode",
            "incremental",
            "--keep-open",
            "--watchlist",
            str(watchlist),
        ]
    )
    await cli._run_discover(args)

    assert FakeDiscoverySession.instances[0].closed


class FakeLoginRegistry:
    def __init__(self, adapter: FakeLoginAdapter) -> None:
        self.adapter = adapter

    def create(self, _site: str) -> FakeLoginAdapter:
        return self.adapter


class FakeLoginSession:
    instance = None

    def __init__(self, endpoint: str) -> None:
        self.endpoint = endpoint
        self.page = object()
        self.closed_pages: list[object] = []
        self.closed = False
        FakeLoginSession.instance = self

    @classmethod
    async def connect(cls, endpoint: str) -> "FakeLoginSession":
        return cls(endpoint)

    async def new_page(self) -> object:
        return self.page

    async def close_page(self, page: object) -> None:
        self.closed_pages.append(page)

    async def close(self) -> None:
        self.closed = True


@pytest.mark.parametrize("should_fail", [False, True])
async def test_login_always_uses_and_closes_a_new_page(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    should_fail: bool,
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "CRAWLER_CDP_ENDPOINT=http://shared.test:9222\n"
        "BOOKWALKER_URL=https://bookwalker.jp/\n"
        "BOOKWALKER_EMAIL=reader@example.com\n"
        "BOOKWALKER_PASSWORD=secret\n",
        encoding="utf-8",
    )
    adapter = FakeLoginAdapter(should_fail=should_fail)
    monkeypatch.setattr(cli, "_registry", lambda: FakeLoginRegistry(adapter))
    monkeypatch.setattr(cli, "BrowserSession", FakeLoginSession)
    args = _parser().parse_args(
        ["login", "--site", "bookwalker", "--env-file", str(env_file)]
    )

    if should_fail:
        with pytest.raises(RuntimeError, match="login failed"):
            await cli._run_login(args)
    else:
        await cli._run_login(args)

    session = FakeLoginSession.instance
    assert session is not None
    assert session.endpoint == "http://shared.test:9222"
    assert adapter.page is session.page
    assert session.closed_pages == [session.page]
    assert session.closed


@pytest.mark.asyncio
async def test_incremental_capability_rejects_before_cdp_or_catalog_access(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from screenshot_crawler.discovery.registry import DiscoveryAdapterRegistry

    class FullOnlyAdapter:
        supports_incremental_discovery = False

    registry = DiscoveryAdapterRegistry()
    registry.register("ebookjapan", FullOnlyAdapter)
    target = WatchlistTarget(
        key="example_ebookjapan",
        work_key="example",
        site="ebookjapan",
        url="https://ebookjapan.yahoo.co.jp/books/all/134336/",
        label="Example",
    )
    catalog = CatalogService(tmp_path / "catalog.sqlite")
    monkeypatch.setattr(
        cli,
        "resolve_cdp_endpoint",
        lambda **_kwargs: pytest.fail("CDP endpoint was resolved for rejected incremental"),
    )
    watchlist = WatchlistService(tmp_path / "watchlist.yaml")
    watchlist.add(
        key=target.key, work_key=target.work_key, site=target.site,
        url=target.url, label=target.label,
    )

    with pytest.raises(DiscoveryIncompleteError, match="does not support incremental discovery"):
        await cli._discover_target(
            target=target,
            mode="incremental",
            catalog=catalog,
            registry=registry,
            values={},
            cli_endpoint=None,
        )
    assert catalog.list_works() == []


@pytest.mark.asyncio
async def test_disabled_ebookjapan_key_skips_incremental_preflight_and_catalog_open(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    watchlist = tmp_path / "watchlist.yaml"
    _write_discover_watchlist(
        watchlist,
        "  - key: disabled_ebook\n"
        "    site: ebookjapan\n"
        "    url: https://ebookjapan.yahoo.co.jp/books/all/134336/\n"
        "    enabled: false\n",
    )
    catalog_path = tmp_path / "unused-catalog.sqlite"
    monkeypatch.setattr(cli, "_discovery_registry", lambda: object())
    monkeypatch.setattr(
        cli,
        "resolve_cdp_endpoint",
        lambda **_kwargs: pytest.fail("disabled target resolved a CDP endpoint"),
    )
    monkeypatch.setattr(
        cli,
        "BrowserSession",
        type("UnexpectedSession", (), {"connect": classmethod(lambda *_args: pytest.fail("connected"))}),
    )

    args = _parser().parse_args(
        [
            "discover",
            "--key",
            "disabled_ebook",
            "--mode",
            "incremental",
            "--catalog",
            str(catalog_path),
            "--watchlist",
            str(watchlist),
        ]
    )
    await cli._run_discover(args)

    assert "stopped_reason: disabled" in capsys.readouterr().out
    assert not catalog_path.exists()
    assert not catalog_path.with_suffix(catalog_path.suffix + ".job.lock").exists()
