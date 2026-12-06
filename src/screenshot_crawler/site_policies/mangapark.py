"""Direct-only Batch eligibility for currently free Manga Park chapters."""

from __future__ import annotations

import re
from datetime import datetime

from screenshot_crawler.catalog.models import Source
from screenshot_crawler.catalog.service import JST
from screenshot_crawler.site_policies.base import PolicyDecision, SitePolicy, SitePolicyError

_EXTERNAL_ID = re.compile(r"^(?P<work>[1-9][0-9]{0,15}):(?P<episode>[1-9][0-9]{0,15})$")


class MangaparkSitePolicy(SitePolicy):
    """Select only available free Sources for direct, non-resource entry."""

    site = "mangapark"

    def evaluate(
        self,
        source: Source,
        *,
        now: datetime,
        quota_available: int | None,
    ) -> PolicyDecision:
        del quota_available
        if now.tzinfo is None or now.utcoffset() is None:
            raise SitePolicyError("now must be timezone-aware")
        current = now.astimezone(JST)

        if source.site != self.site:
            return PolicyDecision(False, None, "wrong_site")
        if not source.available:
            return PolicyDecision(False, None, "unavailable")
        if source.access_mode != "free":
            reason = {
                "quota": "quota_not_supported",
                "paid": "paid",
                "owned": "owned_not_verified",
                "rental": "rental_not_supported",
                "grant": "grant_not_supported",
            }.get(source.access_mode, "unknown")
            return PolicyDecision(False, None, reason)
        if not self._valid_external_id(source.external_id):
            return PolicyDecision(False, None, "invalid_episode_identity")

        try:
            free_until = self._parse_timestamp(source.free_until, "free_until")
        except (TypeError, ValueError):
            return PolicyDecision(False, None, "invalid_free_until")
        if free_until is not None and free_until <= current:
            return PolicyDecision(False, None, "expired_free")

        try:
            granted_until = self._parse_timestamp(
                source.access_granted_until, "access_granted_until"
            )
        except (TypeError, ValueError):
            return PolicyDecision(False, None, "invalid_access_grant")
        if granted_until is not None and granted_until > current:
            return PolicyDecision(False, None, "active_access_grant_not_supported")

        return PolicyDecision(True, "direct", "free")

    @staticmethod
    def _valid_external_id(value: object) -> bool:
        return isinstance(value, str) and _EXTERNAL_ID.fullmatch(value) is not None

    @staticmethod
    def _parse_timestamp(value: datetime | str | None, field: str) -> datetime | None:
        if value is None:
            return None
        parsed = datetime.fromisoformat(value) if isinstance(value, str) else value
        if not isinstance(parsed, datetime):
            raise TypeError(f"{field} must be a datetime, ISO timestamp, or null")
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise ValueError(f"{field} must be timezone-aware")
        return parsed.astimezone(JST)


__all__ = ["MangaparkSitePolicy"]
