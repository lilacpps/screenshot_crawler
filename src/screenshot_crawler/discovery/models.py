"""Site-neutral models exchanged by Discovery adapters and the service."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Literal

DiscoveryMode = Literal["full", "incremental"]
TimestampValue = datetime | str | None
INCREMENTAL_KNOWN_STREAK_LIMIT = 5


@dataclass(frozen=True, slots=True)
class DiscoverySourceSnapshot:
    """Run-start source state exposed to site-specific Discovery hooks."""

    external_id: str
    discovery_key: str | None
    access_mode: str
    available: bool
    access_granted_until: datetime | str | None = None


class IncrementalStopDecision(StrEnum):
    """Whether an adapter overrides the service's generic known-streak rule."""

    DEFAULT = "default"
    CONTINUE = "continue"
    STOP = "stop"


@dataclass(frozen=True, slots=True)
class DiscoveredItem:
    canonical_title: str | None = None
    author: str | None = None
    genre: str | None = None
    kind: str | None = None
    order_key: str | None = None
    order_label: str | None = None


@dataclass(frozen=True, slots=True)
class DiscoveredSource:
    external_id: str
    url: str
    access_mode: str = "unknown"
    free_until: TimestampValue = None
    published_at: TimestampValue = None
    access_granted_until: TimestampValue = None
    access_granted_until_observed: bool = False
    available: bool | None = None
    access_checked_at: TimestampValue = None
    last_seen_at: TimestampValue = None
    # Run-local metadata from a complete site listing. It is not persisted as
    # a separate Catalog/schema field.
    global_display_position: int | None = None


@dataclass(frozen=True, slots=True)
class DiscoveredRecord:
    item: DiscoveredItem
    source: DiscoveredSource


@dataclass(frozen=True, slots=True)
class CompleteListingPosition:
    external_id: str
    display_position: int
    in_scope: bool


@dataclass(frozen=True, slots=True)
class CompleteListingInventory:
    """Adapter-proven full listing identity and its selected membership mask."""

    listing_identity: str
    positions: tuple[CompleteListingPosition, ...]


@dataclass(frozen=True, slots=True)
class DiscoveryResult:
    mode: DiscoveryMode
    target_key: str
    observed_count: int
    new_count: int
    known_count: int
    complete: bool | None
    stopped_reason: str
    warnings: tuple[str, ...]
    error: str | None = None
