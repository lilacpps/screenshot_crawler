"""Explicit repair of the BookWalker reservation in the current quota window."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from screenshot_crawler.catalog import CatalogError, CatalogService, now_jst
from screenshot_crawler.catalog.models import Source
from screenshot_crawler.site_policies.bookwalker import BookWalkerSitePolicy


def restore_bookwalker_quota(path: str | Path, *, apply: bool) -> Source | None:
    """Return the reservation before clearing it, or None if the slot is available."""
    path = Path(path)
    if not path.is_file():
        raise CatalogError(f"Catalog does not exist: {path}")
    catalog = CatalogService(path)
    with catalog.job_lock():
        candidates = _current_window_sources(catalog, now_jst())
        if not candidates:
            return None
        if len(candidates) != 1:
            raise CatalogError(
                "Multiple current-window BookWalker reservations found; "
                "expected at most one. No changes."
            )
        source = candidates[0]
        if apply:
            assert source.quota_started_at is not None
            catalog.clear_quota_access(source.id, expected_quota_started_at=source.quota_started_at)
        return source


def _current_window_sources(catalog: CatalogService, now: datetime) -> list[Source]:
    window_start, window_end = BookWalkerSitePolicy.quota_window(now)
    candidates = []
    for source in catalog.list_sources(site="bookwalker"):
        if source.quota_started_at is None:
            continue
        try:
            started = datetime.fromisoformat(source.quota_started_at)
        except ValueError as exc:
            raise CatalogError(f"Invalid quota_started_at for Source {source.id}") from exc
        if started.tzinfo is None or started.utcoffset() is None:
            raise CatalogError(f"Source {source.id}: quota_started_at must be timezone-aware")
        if window_start <= started < window_end:
            candidates.append(source)
    return candidates
