from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import pytest

from screenshot_crawler.batch import BatchPlanner
from screenshot_crawler.catalog import (
    CatalogService,
    ItemInput,
    SourceInput,
    SourceTargetInput,
    WorkInput,
)
from screenshot_crawler.catalog.models import Source
from screenshot_crawler.catalog.service import JST
from screenshot_crawler.site_policies import SitePolicyRegistry
from screenshot_crawler.site_policies.championcross import ChampioncrossSitePolicy
from tests.helpers.acquisition_scope import synchronized_legacy_watchlist

NOW = datetime(2026, 11, 22, 12, 0, tzinfo=JST)


def _source(
    access_mode: str,
    *,
    available: bool = True,
    access_granted_until: str | None = None,
) -> Source:
    return Source(
        id=1,
        item_id=1,
        site="championcross",
        external_id="e1aa05ff39ede:9be2fa7797f29",
        discovery_key="championcross-test",
        access_mode=access_mode,
        free_until=None,
        available=available,
        access_checked_at=None,
        last_seen_at=None,
        quota_started_at="2026-11-21T12:00:00+09:00",
        access_granted_until=access_granted_until,
        published_at=None,
        created_at="2026-11-21T12:00:00+09:00",
        updated_at="2026-11-21T12:00:00+09:00",
        display_position=1,
    )


def test_available_free_is_direct_and_ticket_passes_are_work_then_premium() -> None:
    policy = ChampioncrossSitePolicy()
    decision = policy.evaluate(
        _source("free", access_granted_until="2099-11-22T12:00:00+09:00"),
        now=NOW,
        quota_available=99,
    )

    assert (decision.eligible, decision.access_strategy, decision.reason) == (
        True,
        "direct",
        "free",
    )
    assert not decision.consumes_quota
    assert decision.quota_resource is None
    assert not decision.pending_quota
    assert policy.batch_ordering() == "catalog"
    assert policy.supported_access_resources() == ("work_ticket", "premium_ticket")
    assert policy.ordered_access_resource_passes() == ("work_ticket", "premium_ticket")
    assert policy.grant_only_supported_access_resources() == ("work_ticket", "premium_ticket")
    assert not policy.resolve_batch_quota_per_work("work_ticket")
    assert not policy.resolve_grant_only_per_work("work_ticket")
    assert policy.resolve_batch_quota_per_work("premium_ticket")
    assert policy.resolve_grant_only_per_work("premium_ticket")
    assert policy.resource_state_scope("work_ticket") == "work"
    assert policy.resource_state_scope("premium_ticket") is None
    assert policy.additional_access_resource_passes() == ("premium_ticket",)


@pytest.mark.parametrize(
    ("access_mode", "reason"),
    [
        ("paid", "paid_not_supported"),
        ("unknown", "unknown"),
        ("owned", "owned_not_supported"),
        ("rental", "rental_not_supported"),
        ("grant", "grant_not_supported"),
        ("future_mode", "unsupported_access_mode"),
    ],
)
@pytest.mark.parametrize(
    "grant",
    [None, "2026-11-21T12:00:00+09:00", "2099-11-22T12:00:00+09:00"],
    ids=["no-grant", "expired-grant", "active-grant"],
)
def test_all_nonfree_modes_are_excluded_even_with_active_or_expired_grants(
    access_mode: str, reason: str, grant: str | None
) -> None:
    source = _source(access_mode, access_granted_until=grant)
    before = (source.quota_started_at, source.access_granted_until)

    decision = ChampioncrossSitePolicy().evaluate(
        source,
        now=NOW,
        quota_available=99,
    )

    if access_mode == "paid" and grant == "2099-11-22T12:00:00+09:00":
        assert (decision.eligible, decision.access_strategy, decision.reason) == (
            True,
            "direct",
            "active_rental",
        )
        assert not decision.consumes_quota
        assert decision.quota_resource is None
        assert (source.quota_started_at, source.access_granted_until) == before
        return

    assert (decision.eligible, decision.access_strategy, decision.reason) == (
        False,
        None,
        reason,
    )
    assert not decision.pending_quota
    assert not decision.consumes_quota
    assert decision.quota_resource is None
    assert (source.quota_started_at, source.access_granted_until) == before


@pytest.mark.parametrize("access_mode", ["free", "quota"])
def test_unavailable_source_is_excluded(access_mode: str) -> None:
    decision = ChampioncrossSitePolicy().evaluate(
        _source(access_mode, available=False, access_granted_until="2099-11-22T12:00:00+09:00"),
        now=NOW,
        quota_available=None,
    )
    assert (decision.eligible, decision.access_strategy, decision.reason) == (
        False,
        None,
        "unavailable",
    )


@pytest.mark.parametrize(
    ("grant", "eligible", "reason"),
    [
        (None, True, "work_ticket_candidate"),
        ("invalid", True, "work_ticket_candidate"),
        ("2099-11-22T12:00:00", True, "work_ticket_candidate"),
        ("2026-11-21T12:00:00+09:00", True, "work_ticket_candidate"),
        ("2026-11-22T12:00:00+09:00", True, "work_ticket_candidate"),
        ("2026-11-22T12:01:00+09:00", True, "active_rental"),
    ],
)
def test_quota_requires_a_future_aware_rental_grant(grant, eligible, reason) -> None:
    decision = ChampioncrossSitePolicy().evaluate(
        _source("quota", access_granted_until=grant), now=NOW, quota_available=0
    )

    assert (decision.eligible, decision.access_strategy, decision.reason) == (
        eligible,
        "direct" if reason == "active_rental" else "quota",
        reason,
    )
    assert decision.consumes_quota is (reason == "work_ticket_candidate")
    assert decision.quota_resource == (
        "work_ticket" if reason == "work_ticket_candidate" else None
    )
    if reason == "work_ticket_candidate":
        assert decision.quota_scope == "work"
        assert decision.quota_limit == 1
        assert decision.quota_commit_mode == "after_observed_consumption"
    else:
        assert not decision.pending_quota


@pytest.mark.parametrize(
    ("cooldown_hours", "expected"),
    [(None, 23), (0, 23), (4, 23), (23, 23), (48, 48)],
)
def test_work_ticket_cooldown_has_23_hour_minimum_and_honors_longer_setting(
    cooldown_hours: int | None, expected: int
) -> None:
    consumed = NOW
    retry_at = ChampioncrossSitePolicy().grant_only_retry_at(
        resource="work_ticket",
        last_consumed_at=consumed,
        cooldown_hours=cooldown_hours,
    )

    assert retry_at == consumed + timedelta(hours=expected)
    assert ChampioncrossSitePolicy().grant_only_skip_reason(
        resource="work_ticket",
        last_consumed_at=consumed,
        now=retry_at - timedelta(seconds=1),
        cooldown_hours=cooldown_hours,
    ) == "work_ticket_cooldown"
    assert ChampioncrossSitePolicy().grant_only_skip_reason(
        resource="work_ticket",
        last_consumed_at=consumed,
        now=retry_at,
        cooldown_hours=cooldown_hours,
    ) is None


def test_quota_resource_override_selects_each_ticket_resource() -> None:
    policy = ChampioncrossSitePolicy()
    decision = policy.evaluate_for_quota_resource(
        _source("quota"), now=NOW, quota_available=0, quota_resource="work_ticket"
    )
    assert decision.quota_resource == "work_ticket"
    assert decision.quota_scope == "work"
    assert decision.reason == "work_ticket_candidate"
    assert decision.quota_limit == 1

    premium = policy.evaluate_for_quota_resource(
        _source("quota"), now=NOW, quota_available=0, quota_resource="premium_ticket"
    )
    assert premium.quota_resource == "premium_ticket"
    assert premium.quota_scope == "work"
    assert premium.reason == "premium_ticket_candidate"
    assert premium.quota_limit is None


def test_batch_planner_keeps_all_same_work_premium_candidates_before_live_stock_clip(
    tmp_path: Path,
) -> None:
    catalog = CatalogService(tmp_path / "catalog.sqlite")
    work_hash = "f67370b40ec1a"
    work = catalog.create_work(WorkInput(work_key=f"championcross:{work_hash}", title="Test"))
    for index in range(3):
        episode_id = f"9be2fa7797f{index:02x}"
        item = catalog.create_item(
            ItemInput(item_title=f"Episode {index}", order_key=f"{index:02}"),
            work_id=work.id,
        )
        source = catalog.create_source(
            SourceInput(
                site="championcross",
                external_id=f"{work_hash}:{episode_id}",
                discovery_key=f"championcross:{work_hash}",
                access_mode="quota",
                available=True,
            ),
            item_id=item.id,
        )
        catalog.create_source_target(
            SourceTargetInput(
                backend="web",
                locator=f"https://championcross.jp/episodes/{episode_id}",
            ),
            source_id=source.id,
        )
    registry = SitePolicyRegistry()
    registry.register("championcross", ChampioncrossSitePolicy)
    planner = BatchPlanner(
        catalog,
        registry,
        watchlist=synchronized_legacy_watchlist(catalog),
    )

    work_plan = planner.plan(site="championcross", now=NOW, quota_resource="work_ticket")
    premium_plan = planner.plan(site="championcross", now=NOW, quota_resource="premium_ticket")

    assert len(work_plan.candidates) == 1
    assert work_plan.candidates[0].quota_limit == 1
    assert len(premium_plan.candidates) == 3
    assert all(candidate.quota_limit is None for candidate in premium_plan.candidates)
    assert all(candidate.quota_resource == "premium_ticket" for candidate in premium_plan.candidates)
