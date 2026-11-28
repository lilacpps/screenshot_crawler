"""Batch planning result models."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

BatchAccessStrategy = Literal["direct", "quota"]


class BatchPlanningError(RuntimeError):
    """Raised when a Batch Plan cannot be generated safely."""


class BatchExecutionError(RuntimeError):
    """Raised when a Batch candidate cannot be completed safely."""

    def __init__(
        self,
        message: str,
        *,
        access_stop: BaseException | None = None,
        resource_consumed: bool | None = None,
    ) -> None:
        self.access_stop = access_stop
        self.resource_consumed = resource_consumed
        super().__init__(message)


class CandidateExecutionError(BatchExecutionError):
    """A candidate failed during execution."""

    def __init__(
        self, message: str, *, resource_consumed: bool | None = None,
        retryable: bool = False, crawl_run_id: int | None = None,
        diagnostics_dir: Path | None = None, stop_resource_pass: bool = False,
        unknown_page_state: bool = False,
    ) -> None:
        super().__init__(message, resource_consumed=resource_consumed)
        self.retryable = retryable
        self.crawl_run_id = crawl_run_id
        self.diagnostics_dir = diagnostics_dir
        self.stop_resource_pass = stop_resource_pass
        self.unknown_page_state = unknown_page_state
        self.can_continue_batch = False


class BatchInterruptedError(BatchExecutionError):
    """The operator interrupted the current Batch run."""

    stop_reason = "interrupted"


@dataclass(frozen=True, slots=True)
class BatchCandidate:
    """One source selected for a future site-neutral Crawl Request."""

    item_id: int
    source_id: int
    target_id: int
    site: str
    backend: str
    target_key: str
    locator: str
    access_strategy: BatchAccessStrategy
    metadata: dict[str, str] = field(default_factory=dict)
    access_mode: str = "unknown"
    reason: str = ""
    consumes_quota: bool = False
    quota_resource: str | None = None
    quota_scope: Literal["site", "work"] = "site"
    quota_limit: int | None = None
    quota_commit_mode: Literal["before_run", "after_observed_consumption"] = "before_run"
    artifact_prefix: str | None = None
    artifact_disambiguator: str | None = None
    external_id: str = ""
    work_id: int | None = None
    # Stable Watchlist ownership, retained so later resolver/revalidation
    # stages can enforce the original selection boundary without guessing from
    # display metadata.
    discovery_key: str | None = None
    capture_session_id: str | None = None
    capture_revision: str | None = None
    resume_page_count: int = 0
    resume_path: str | None = None
    local_completion: bool = False


@dataclass(frozen=True, slots=True)
class BatchSkipped:
    """One item or source omitted from a Batch Plan."""

    item_id: int
    source_id: int | None
    reason: str


@dataclass(slots=True)
class BatchPlan:
    """Read-only plan containing selected candidates and skip details."""

    candidates: list[BatchCandidate] = field(default_factory=list)
    skipped: list[BatchSkipped] = field(default_factory=list)
    quota_available: int | None = None
    quota_remaining: int | None = None
    warnings: list[str] = field(default_factory=list)

    @property
    def direct_count(self) -> int:
        return sum(candidate.access_strategy == "direct" for candidate in self.candidates)

    @property
    def quota_count(self) -> int:
        return sum(candidate.access_strategy == "quota" and not candidate.local_completion for candidate in self.candidates)


@dataclass(frozen=True, slots=True)
class BatchExecutionResult:
    """Archive and crawl status corresponding to one executed candidate."""

    item_id: int
    source_id: int
    target_id: int
    crawl_run_id: int
    artifact_id: int
    archive_path: Path
    status_path: Path
    page_count: int
    stop_reason: str
    stop_resource_pass: bool = False


@dataclass(frozen=True, slots=True)
class GrantOnlyExecutionResult:
    """Confirmed resource grant without content capture or Item completion."""

    item_id: int
    source_id: int
    target_id: int
    crawl_run_id: int
    resource: str
    resource_consumed: bool
    stop_reason: str
    stop_resource_pass: bool = False
