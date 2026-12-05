from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import pytest

from screenshot_crawler.catalog.models import Source
from screenshot_crawler.catalog.service import JST
from screenshot_crawler.cli import (
    _batch_adapter_registry,
    _batch_policy_registry,
    _discovery_registry,
    _registry,
)
from screenshot_crawler.runtime_settings import SiteRuntimeSettings, load_runtime_settings
from screenshot_crawler.site_adapters.mangapark import (
    MangaParkAdapter,
    MangaParkDiscoveryAdapter,
)
from screenshot_crawler.site_policies import MangaparkSitePolicy, SitePolicyError

NOW = datetime(2026, 12, 6, 12, 0, tzinfo=JST)


def _source(**overrides: object) -> Source:
    fields: dict[str, object] = {
        "id": 1,
        "item_id": 1,
        "site": "mangapark",
        "external_id": "31705:383632",
        "discovery_key": "mangapark-audit",
        "access_mode": "free",
        "free_until": None,
        "available": True,
        "access_checked_at": None,
        "last_seen_at": None,
        "quota_started_at": None,
        "access_granted_until": None,
        "published_at": None,
        "created_at": NOW.isoformat(),
        "updated_at": NOW.isoformat(),
        "display_position": 1,
    }
    fields.update(overrides)
    return Source(**fields)  # type: ignore[arg-type]


def test_mangapark_policy_admits_only_direct_available_free() -> None:
    policy = MangaparkSitePolicy()
    decision = policy.evaluate(_source(), now=NOW, quota_available=100)

    assert (decision.eligible, decision.access_strategy, decision.reason) == (
        True,
        "direct",
        "free",
    )
    assert decision.consumes_quota is False
    assert decision.quota_resource is None
    assert policy.batch_ordering() == "catalog"
    assert policy.supported_access_resources() == ()
    assert policy.grant_only_supported_access_resources() == ()


@pytest.mark.parametrize(
    ("source", "reason"),
    [
        (_source(site="comicdays"), "wrong_site"),
        (_source(available=False), "unavailable"),
        (_source(access_mode="quota"), "quota_not_supported"),
        (_source(access_mode="paid"), "paid"),
        (_source(access_mode="unknown"), "unknown"),
        (_source(access_mode="owned"), "owned_not_verified"),
        (_source(access_mode="rental"), "rental_not_supported"),
        (_source(access_mode="grant"), "grant_not_supported"),
        (_source(external_id="31705:383632:extra"), "invalid_episode_identity"),
    ],
)
def test_mangapark_policy_rejects_nonfree_and_malformed_identity(
    source: Source, reason: str
) -> None:
    decision = MangaparkSitePolicy().evaluate(source, now=NOW, quota_available=None)

    assert (decision.eligible, decision.access_strategy, decision.reason) == (
        False,
        None,
        reason,
    )


def test_mangapark_policy_enforces_expiry_and_access_grant_fields() -> None:
    policy = MangaparkSitePolicy()
    future = NOW + timedelta(hours=1)

    assert policy.evaluate(
        _source(free_until=future), now=NOW, quota_available=None
    ).eligible
    assert policy.evaluate(
        _source(free_until=NOW), now=NOW, quota_available=None
    ).reason == "expired_free"
    assert policy.evaluate(
        _source(free_until="not-a-timestamp"), now=NOW, quota_available=None
    ).reason == "invalid_free_until"
    assert policy.evaluate(
        _source(access_granted_until=future), now=NOW, quota_available=None
    ).reason == "active_access_grant_not_supported"
    assert policy.evaluate(
        _source(access_granted_until="not-a-timestamp"), now=NOW, quota_available=None
    ).reason == "invalid_access_grant"
    assert policy.evaluate(
        _source(access_granted_until=NOW - timedelta(seconds=1)),
        now=NOW,
        quota_available=None,
    ).eligible


def test_mangapark_policy_requires_aware_now_and_has_no_resource_paths() -> None:
    policy = MangaparkSitePolicy()
    with pytest.raises(SitePolicyError, match="now must be timezone-aware"):
        policy.evaluate(
            _source(),
            now=datetime(2026, 12, 6, 12, 0),
            quota_available=None,
        )
    with pytest.raises(SitePolicyError, match="Unsupported access resource"):
        policy.validate_access_resource("ticket")
    with pytest.raises(SitePolicyError, match="Grant-only access resource is not implemented"):
        policy.validate_grant_only_resource("ticket")


def test_mangapark_is_registered_for_manual_batch_discovery_and_policy() -> None:
    assert isinstance(_registry().create("mangapark"), MangaParkAdapter)
    assert isinstance(_batch_adapter_registry({}).create("mangapark"), MangaParkAdapter)
    assert isinstance(_discovery_registry().create("mangapark"), MangaParkDiscoveryAdapter)
    assert type(_batch_policy_registry().create("mangapark")) is MangaparkSitePolicy


def test_mangapark_runtime_settings_have_bounded_pacing_and_all_stop_flags() -> None:
    settings = load_runtime_settings(Path(__file__).parents[2] / "crawler.yaml")

    assert settings.for_site("mangapark") == SiteRuntimeSettings(
        page_turn_delay_ms=1500,
        inter_candidate_delay_ms=5000,
        stop_on_http_403=True,
        stop_on_http_429=True,
        stop_on_challenge=True,
        stop_on_captcha=True,
        discovery_inter_target_delay_ms=5000,
    )
