from __future__ import annotations

from datetime import datetime

import pytest

from screenshot_crawler.catalog.models import Source
from screenshot_crawler.catalog.service import JST
from screenshot_crawler.site_policies.championcross import ChampioncrossSitePolicy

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


def test_available_free_uses_direct_and_no_resource_passes() -> None:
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
    assert policy.supported_access_resources() == ()
    assert policy.ordered_access_resource_passes() == ()
    assert policy.grant_only_supported_access_resources() == ()
    assert policy.additional_access_resource_passes() == ()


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
        (None, False, "quota_not_supported"),
        ("invalid", False, "quota_not_supported"),
        ("2099-11-22T12:00:00", False, "quota_not_supported"),
        ("2026-11-21T12:00:00+09:00", False, "expired_rental"),
        ("2026-11-22T12:00:00+09:00", False, "expired_rental"),
        ("2026-11-22T12:01:00+09:00", True, "active_rental"),
    ],
)
def test_quota_requires_a_future_aware_rental_grant(grant, eligible, reason) -> None:
    decision = ChampioncrossSitePolicy().evaluate(
        _source("quota", access_granted_until=grant), now=NOW, quota_available=0
    )

    assert (decision.eligible, decision.access_strategy, decision.reason) == (
        eligible,
        "direct" if eligible else None,
        reason,
    )
    assert not decision.consumes_quota
    assert decision.quota_resource is None
    assert decision.pending_quota is not eligible
