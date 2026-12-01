"""Data model for a watchlist target."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class DiscoveryScope:
    """Optional site-native boundaries for a bounded Discovery target."""

    from_url: str | None = None
    through_url: str | None = None
    excluded_external_ids: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ArchiveSegment:
    """An oldest-first interval placed in a Work's explicit archive sequence."""

    order: int
    start_external_id: str | None = None
    end_external_id: str | None = None


@dataclass(frozen=True, slots=True)
class WatchlistTarget:
    """One human-managed Discovery starting point."""

    key: str
    work_key: str
    site: str
    url: str
    label: str
    enabled: bool = True
    discovery_scope: DiscoveryScope | None = None
    archive_order: int | None = None
    archive_segments: tuple[ArchiveSegment, ...] | None = None


@dataclass(frozen=True, slots=True)
class WatchlistSnapshot:
    """Targets and Work archive state from one version of the Watchlist file."""

    targets: tuple[WatchlistTarget, ...]
    archived_work_keys: tuple[str, ...]
    revision: str
    archive_receipts: tuple[tuple[str, str], ...] = ()

    def is_archived(self, work_key: str) -> bool:
        return work_key in self.archived_work_keys

    def archive_receipt(self, work_key: str) -> str | None:
        return dict(self.archive_receipts).get(work_key) if self.is_archived(work_key) else None
