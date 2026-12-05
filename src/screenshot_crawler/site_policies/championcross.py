"""Batch selection for Championcross free and already-rented episodes."""

from __future__ import annotations

from datetime import datetime

from screenshot_crawler.catalog.models import Source
from screenshot_crawler.site_policies.base import (
    BatchOrdering,
    PolicyDecision,
    SitePolicy,
)


class ChampioncrossSitePolicy(SitePolicy):
    """Permit available free episodes and unexpired rentals via direct entry."""

    site = "championcross"

    def batch_ordering(self) -> BatchOrdering:
        return "catalog"

    def evaluate(
        self,
        source: Source,
        *,
        now: datetime,
        quota_available: int | None,
    ) -> PolicyDecision:
        del quota_available
        if not source.available:
            return PolicyDecision(False, None, "unavailable")
        if source.access_mode == "free":
            return PolicyDecision(True, "direct", "free")
        if source.access_mode == "quota" and source.access_granted_until:
            try:
                expiry = datetime.fromisoformat(source.access_granted_until)
            except (TypeError, ValueError):
                expiry = None
            if expiry is not None and expiry.utcoffset() is not None and now.utcoffset() is not None:
                if expiry > now:
                    return PolicyDecision(True, "direct", "active_rental")
                return PolicyDecision(False, None, "expired_rental", pending_quota=True)
        reasons = {
            "quota": "quota_not_supported",
            "paid": "paid_not_supported",
            "unknown": "unknown",
            "owned": "owned_not_supported",
            "rental": "rental_not_supported",
            "grant": "grant_not_supported",
        }
        return PolicyDecision(
            False,
            None,
            reasons.get(source.access_mode, "unsupported_access_mode"),
            pending_quota=source.access_mode == "quota",
        )


__all__ = ["ChampioncrossSitePolicy"]
