"""Site-independent crawler state machine."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass
from pathlib import Path

from playwright.async_api import Page

from screenshot_crawler.core.access_guard import AccessGuard
from screenshot_crawler.core.capture import capture_locator, save_capture
from screenshot_crawler.core.diagnostics import write_diagnostics
from screenshot_crawler.core.errors import (
    AccessConsumptionUnconfirmedError,
    CaptureUnavailableError,
    MaxPagesExceededError,
    PageChangeTimeoutError,
    SameContentExceededError,
    UnknownPageStateError,
)
from screenshot_crawler.core.fingerprint import fingerprint_bytes
from screenshot_crawler.core.models import (
    CapturedPage,
    ContentContext,
    ContentIdentity,
    RunConfig,
)
from screenshot_crawler.core.progress import ProgressStore, ensure_new_run, normalize_path
from screenshot_crawler.core.resume import ResumeError
from screenshot_crawler.core.state import PageState
from screenshot_crawler.site_adapters.base import SiteAdapter

_CLEANUP_TIMEOUT_SECONDS = 5


@dataclass(frozen=True, slots=True)
class RunResult:
    pages: tuple[CapturedPage, ...]
    stop_state: PageState
    stop_reason: str
    entry_confirmed: bool = False


def _identity_key(identity: ContentIdentity) -> tuple[object, ...]:
    """Return the complete identity record for progress/debug bookkeeping."""

    return (
        identity.page_id,
        identity.page_number,
        identity.source_id,
        identity.fingerprint,
    )


def _capture_key(
    identity_key: tuple[object, ...],
    *,
    part_index: int,
    part_count: int,
    fingerprint: str,
) -> tuple[object, ...]:
    """Identify one captured part within one logical page or spread.

    Encoded bytes are not globally unique page identity. Two logical pages can
    legitimately share the same source bytes, and two parts of one spread can
    also share them. The logical identity and spread position therefore form
    part of the duplicate key.
    """

    return (identity_key, part_count, part_index, fingerprint)


_STRONG_CONTEXT_FIELDS = ("content_id", "work_id", "episode_id", "chapter_id")


def _has_context(context: ContentContext) -> bool:
    return any(
        getattr(context, field) is not None for field in _STRONG_CONTEXT_FIELDS
    )


def _context_changed(initial: ContentContext, current: ContentContext) -> bool:
    """Compare only identifiers known at both points in the run.

    Viewer metadata is often populated asynchronously. A title changing from
    ``None`` to a value, or another optional field becoming available, must not
    be treated as navigation to another work. A change is meaningful only when
    the same strong identifier is present in both contexts and differs.
    """

    return any(
        (initial_value := getattr(initial, field)) is not None
        and (current_value := getattr(current, field)) is not None
        and initial_value != current_value
        for field in _STRONG_CONTEXT_FIELDS
    )


class CrawlerRunner:
    """Run an adapter while keeping all site decisions outside Core."""

    def __init__(
        self,
        config: RunConfig,
        *,
        sleep: Callable[[int], Awaitable[None]] | None = None,
    ) -> None:
        self.config = config
        self._sleep = sleep

    async def _pace_before_page_turn(self, page: Page) -> None:
        if self._sleep is not None:
            await self._sleep(self.config.page_turn_delay_ms)
        else:
            await page.wait_for_timeout(self.config.page_turn_delay_ms)

    async def _adapter_call(
        self,
        awaitable: object,
        operation: str,
        *,
        timeout_ms: int | None = None,
    ):
        budget_ms = (
            self.config.page_change_timeout_ms
            if timeout_ms is None
            else timeout_ms
        )
        timeout_seconds = (budget_ms + self.config.adapter_timeout_grace_ms) / 1000
        guard = getattr(self, "_access_guard", None)
        if guard is None:
            try:
                return await asyncio.wait_for(awaitable, timeout=timeout_seconds)
            except TimeoutError as exc:
                raise PageChangeTimeoutError(
                    f"Adapter operation timed out: {operation}"
                ) from exc

        operation_task = asyncio.ensure_future(awaitable)
        stop_task = asyncio.create_task(guard.wait_for_stop())
        try:
            done, _pending = await asyncio.wait(
                {operation_task, stop_task},
                timeout=timeout_seconds,
                return_when=asyncio.FIRST_COMPLETED,
            )
            if stop_task in done:
                operation_task.cancel()
                await asyncio.gather(operation_task, return_exceptions=True)
                error = stop_task.result()
                if error is not None:
                    raise error
            if operation_task not in done:
                operation_task.cancel()
                await asyncio.gather(operation_task, return_exceptions=True)
                raise PageChangeTimeoutError(
                    f"Adapter operation timed out: {operation}"
                )
            return operation_task.result()
        finally:
            if not operation_task.done():
                operation_task.cancel()
                await asyncio.gather(operation_task, return_exceptions=True)
            if not stop_task.done():
                stop_task.cancel()
                await asyncio.gather(stop_task, return_exceptions=True)

    async def _check_access(self, page: Page) -> None:
        guard = getattr(self, "_access_guard", None)
        if guard is not None:
            await guard.check_page(page)

    async def _write_failure_diagnostics(
        self,
        page: Page,
        error: BaseException,
        *,
        adapter: SiteAdapter | None = None,
        state: PageState = PageState.UNKNOWN,
        current_context: object | None = None,
        saved_pages: int = 0,
        include_page_snapshot: bool = True,
    ) -> None:
        if isinstance(error, (KeyboardInterrupt, asyncio.CancelledError)):
            return
        metadata = dict(self.config.diagnostics_metadata or {})
        metadata.update(
            {
                "detected_state": state.value,
                "content_context": asdict(current_context)
                if current_context is not None
                else {},
                "saved_pages": saved_pages,
            }
        )
        if hasattr(error, "reason") and hasattr(error, "url"):
            metadata["access_stop"] = {
                "reason": error.reason,
                "site": getattr(error, "site", self.config.site),
                "url": error.url,
                "host": getattr(error, "host", None),
                "status": getattr(error, "status", None),
                "retry_after": getattr(error, "retry_after", None),
                "classification": getattr(error, "classification", None),
                "provider": getattr(error, "provider", None),
            }
        if adapter is not None:
            try:
                adapter_debug = await asyncio.wait_for(
                    adapter.collect_debug_metadata(page), timeout=2
                )
                if isinstance(adapter_debug, dict):
                    metadata["adapter_debug"] = adapter_debug
            except BaseException:  # noqa: BLE001 - diagnostics must not replace the error
                metadata["adapter_debug"] = {}
        try:
            await asyncio.wait_for(
                write_diagnostics(
                    page,
                    self.config.diagnostics_dir,
                    metadata=metadata,
                    error=error,
                    include_page_snapshot=include_page_snapshot,
                ),
                timeout=20,
            )
        except BaseException:  # noqa: BLE001, S110
            pass

    async def _detect_non_loading_state(self, page: Page, adapter: SiteAdapter) -> PageState:
        state = await self._adapter_call(adapter.detect_state(page), "detect_state")
        for attempt in range(self.config.retry_count):
            if state is not PageState.LOADING:
                return state
            await page.wait_for_timeout(min(250 * (attempt + 1), 1000))
            state = await self._adapter_call(adapter.detect_state(page), "detect_state")
        if state is PageState.LOADING:
            raise PageChangeTimeoutError("Loading state did not resolve within retry limit")
        return state

    async def run(
        self, page: Page, adapter: SiteAdapter, *,
        prepared_entry: bool = False, access_guard: AccessGuard | None = None,
    ) -> RunResult:
        session = self.config.capture_session
        if session is None:
            return await self._run(page, adapter, prepared_entry=prepared_entry, access_guard=access_guard)
        if prepared_entry or self.config.entry_only:
            raise ValueError("Capture sessions cannot use grant-only/prepared entry")
        if normalize_path(self.config.output_dir).resolve() != session.directory:
            raise ResumeError("Capture session output directory changed")
        operation = asyncio.create_task(self._run(page, adapter))
        deadline = asyncio.create_task(session.wait_for_budget())
        try:
            done, _ = await asyncio.wait({operation, deadline}, return_when=asyncio.FIRST_COMPLETED)
            if operation in done:
                result = operation.result()
                if result.stop_state in {PageState.END, PageState.NEXT_CONTENT}:
                    session.finish(result.stop_state.value, result.stop_reason, adapter.get_output_metadata())
                return result
            operation.cancel()
            # Closing only this Page also unblocks pending browser operations.
            await asyncio.wait_for(page.close(), timeout=_CLEANUP_TIMEOUT_SECONDS)
            session.mark_reader_closed()
            await asyncio.wait_for(asyncio.gather(operation, return_exceptions=True), timeout=_CLEANUP_TIMEOUT_SECONDS)
            return RunResult(tuple(session.saved_pages()), PageState.UNKNOWN, "quota_time_budget")
        finally:
            for task in (operation, deadline):
                if not task.done():
                    task.cancel()
            try:
                await asyncio.wait_for(asyncio.gather(operation, deadline, return_exceptions=True), timeout=_CLEANUP_TIMEOUT_SECONDS)
                if not page.is_closed():
                    await asyncio.wait_for(page.close(), timeout=_CLEANUP_TIMEOUT_SECONDS)
                session.mark_reader_closed()
            except BaseException:
                session.invalidate("reader_close_or_cancellation_failed")
                raise

    async def _run(
        self, page: Page, adapter: SiteAdapter, *,
        prepared_entry: bool = False, access_guard: AccessGuard | None = None,
    ) -> RunResult:
        if prepared_entry and (not self.config.entry_only or access_guard is None):
            raise ValueError("Prepared access requires entry_only and its active resolver guard")
        if access_guard is not None and not prepared_entry:
            raise ValueError("A borrowed access guard requires prepared entry")
        output_dir = normalize_path(self.config.output_dir)
        session = self.config.capture_session
        if session is None:
            ensure_new_run(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        profile = adapter.get_access_profile()
        owns_guard = access_guard is None
        guard = access_guard or AccessGuard.from_profile(
            site=self.config.site,
            profile=profile,
            stop_on_http_403=self.config.stop_on_http_403,
            stop_on_http_429=self.config.stop_on_http_429,
            stop_on_challenge=self.config.stop_on_challenge,
            stop_on_captcha=self.config.stop_on_captcha,
            event_sink=self.config.access_event_sink,
        )
        self._access_guard = guard
        if owns_guard:
            guard.start(page)
        try:
            prepare_page = (
                adapter.prepare_entry_only_page
                if self.config.entry_only
                else adapter.prepare_page
            )
            await self._adapter_call(
                prepare_page(page),
                "prepare_entry_only_page" if self.config.entry_only else "prepare_page",
            )
            await self._adapter_call(
                adapter.configure_run(page, self.config.access_strategy),
                "configure_run",
            )
            # Validate the resource before navigation can expose an access screen.
            await self._adapter_call(
                adapter.configure_quota_resource(page, self.config.quota_resource),
                "configure_quota_resource",
            )
            if session is not None:
                await self._adapter_call(adapter.configure_capture_session(page, session), "configure_capture_session")
            initial_navigation_url = adapter.resolve_initial_navigation_url(
                self.config.source_url
            )
            if prepared_entry:
                adopted = await self._adapter_call(
                    adapter.adopt_prepared_access_entry(page, self.config.source_url),
                    "adopt_prepared_access_entry",
                )
                if not adopted:
                    raise UnknownPageStateError("Adapter rejected prepared access entry")
            else:
                await page.goto(
                    initial_navigation_url,
                    timeout=self.config.navigation_timeout_ms,
                    wait_until="commit",
                )
            await self._check_access(page)
            initialize = (
                adapter.initialize_entry_only
                if self.config.entry_only
                else adapter.initialize
            )
            await self._adapter_call(
                initialize(page),
                "initialize_entry_only" if self.config.entry_only else "initialize",
                timeout_ms=adapter.get_initialize_timeout_ms(
                    adapter.get_page_change_timeout_ms(self.config.page_change_timeout_ms)
                ),
            )
            await self._check_access(page)
            initial_context = await self._adapter_call(
                adapter.get_content_context(page), "get_content_context"
            )
            if self.config.entry_only:
                # Retain the second preflight normally performed by ProgressStore.
                ensure_new_run(output_dir)
                store = None
            elif session is not None:
                session.attach_context(initial_context)
                store = session.store
            else:
                store = ProgressStore(
                    manifest_path=output_dir / "manifest.json",
                    progress_path=output_dir / "progress.json",
                    source_url=self.config.source_url,
                    site=self.config.site,
                    content_context=initial_context,
                )
        except BaseException as exc:
            await self._write_failure_diagnostics(
                page,
                exc,
                adapter=adapter,
                include_page_snapshot=not self.config.entry_only,
            )
            if owns_guard:
                await self._close_guard(guard, suppress_cancellation=True)
            self._access_guard = None
            if not isinstance(exc, (KeyboardInterrupt, asyncio.CancelledError)):
                guard.raise_if_stopped()
            raise

        saved_pages: list[CapturedPage] = session.saved_pages() if session else []
        seen_capture_keys: set[tuple[object, ...]] = {
            _capture_key(_identity_key(p.identity), part_index=p.metadata.get("part", 1) - 1,
                         part_count=p.metadata.get("parts", 1),
                         fingerprint=store.pages[index]["fingerprint"])
            for index, p in enumerate(saved_pages)
        }
        same_content_count = 0
        previous_identity: ContentIdentity | None = None

        primary_error: BaseException | None = None
        try:
            if saved_pages:
                identity = await self._adapter_call(adapter.get_content_identity(page), "get_content_identity")
                if identity != saved_pages[-1].identity:
                    raise ResumeError("Resume boundary identity changed before advance")
                previous_identity = identity
                await self._pace_before_page_turn(page)
                await self._check_access(page)
                await self._adapter_call(adapter.go_next(page), "go_next")
                await self._adapter_call(adapter.wait_for_change(page, identity), "wait_for_change",
                                         timeout_ms=adapter.get_page_change_timeout_ms(self.config.page_change_timeout_ms))
            while True:
                await self._check_access(page)
                if self.config.entry_only:
                    consumption = adapter.get_access_consumption()
                    if not consumption.consumed:
                        raise AccessConsumptionUnconfirmedError(
                            "access resource consumption was not confirmed"
                        )
                    return RunResult(
                        tuple(saved_pages),
                        PageState.END,
                        "entry_confirmed",
                        entry_confirmed=True,
                    )
                state = await self._detect_non_loading_state(page, adapter)
                if state in {PageState.END, PageState.NEXT_CONTENT}:
                    return RunResult(tuple(saved_pages), state, state.value)
                if state is PageState.UNKNOWN:
                    raise UnknownPageStateError("Adapter returned UNKNOWN page state")
                if state is PageState.AD:
                    await self._check_access(page)
                    await self._adapter_call(adapter.go_next(page), "go_next")
                    await self._adapter_call(
                        adapter.wait_for_change(page, previous_identity),
                        "wait_for_change",
                        timeout_ms=adapter.get_page_change_timeout_ms(
                            self.config.page_change_timeout_ms
                        ),
                    )
                    continue
                if state is not PageState.CONTENT:
                    raise UnknownPageStateError(f"Unsupported page state: {state}")
                if len(saved_pages) >= self.config.max_pages:
                    raise MaxPagesExceededError(
                        f"max_pages exceeded: {self.config.max_pages}"
                    )

                current_context = await self._adapter_call(
                    adapter.get_content_context(page), "get_content_context"
                )
                await self._check_access(page)
                if _has_context(initial_context) and _has_context(current_context) and _context_changed(
                    initial_context, current_context
                ):
                    return RunResult(tuple(saved_pages), PageState.NEXT_CONTENT, "context_changed")

                identity = await self._adapter_call(
                    adapter.get_content_identity(page), "get_content_identity"
                )
                await self._check_access(page)
                identity_key = _identity_key(identity)
                try:
                    capture_timeout_ms = adapter.get_capture_timeout_ms(
                        self.config.page_change_timeout_ms
                    )
                    captures = await self._adapter_call(
                        adapter.capture_page(page), "capture_page", timeout_ms=capture_timeout_ms
                    )
                except (CaptureUnavailableError, PageChangeTimeoutError):
                    captures = None
                if captures is None:
                    targets = await self._adapter_call(
                        adapter.get_capture_targets(page), "get_capture_targets"
                    )
                    try:
                        captures = [
                            await capture_locator(target)
                            for target in targets
                        ]
                    finally:
                        await self._adapter_call(
                            adapter.cleanup_capture_targets(page),
                            "cleanup_capture_targets",
                        )
                if not captures:
                    raise LookupError("Adapter returned no capture results")
                await self._check_access(page)
                capture_debug = await self._adapter_call(
                    adapter.collect_debug_metadata(page), "collect_debug_metadata"
                )
                if not isinstance(capture_debug, dict):
                    capture_debug = {}
                fingerprints = [fingerprint_bytes(capture.data) for capture in captures]
                part_count = len(captures)
                new_captures = [
                    (
                        index,
                        capture,
                        fingerprints[index],
                        _capture_key(
                            identity_key,
                            part_index=index,
                            part_count=part_count,
                            fingerprint=fingerprints[index],
                        ),
                    )
                    for index, capture in enumerate(captures)
                    if _capture_key(
                        identity_key,
                        part_index=index,
                        part_count=part_count,
                        fingerprint=fingerprints[index],
                    )
                    not in seen_capture_keys
                ]
                if not new_captures:
                    same_content_count += 1
                    if same_content_count >= self.config.max_same_content:
                        raise SameContentExceededError(
                            "The same content/capture fingerprint repeated after the retry limit"
                        )
                    await self._adapter_call(
                        adapter.wait_for_change(page, identity),
                        "wait_for_change",
                        timeout_ms=adapter.get_page_change_timeout_ms(
                            self.config.page_change_timeout_ms
                        ),
                    )
                    continue

                same_content_count = 0
                if session is not None and len(saved_pages) + len(new_captures) > self.config.max_pages:
                    raise MaxPagesExceededError(f"max_pages exceeded: {self.config.max_pages}")
                checkpoint = None
                if session is not None:
                    checkpoint = await self._adapter_call(adapter.get_resume_checkpoint(page), "get_resume_checkpoint")
                    if await adapter.get_content_identity(page) != identity:
                        raise ResumeError("Capture identity changed before checkpoint commit")
                captured_pages: list[CapturedPage] = []
                captured_fingerprints: list[str] = []
                captured_keys: list[tuple[object, ...]] = []
                for part_index, capture, fingerprint, capture_key in new_captures:
                    if len(saved_pages) + len(captured_pages) >= self.config.max_pages:
                        raise MaxPagesExceededError(
                            f"max_pages exceeded: {self.config.max_pages}"
                        )
                    sequence = len(saved_pages) + len(captured_pages) + 1
                    extension = capture.file_extension.lower()
                    if not extension.startswith(".") or "/" in extension or "\\" in extension:
                        raise ValueError(
                            f"Capture returned an unsafe file extension: {capture.file_extension!r}"
                        )
                    filename = Path(f"page-{sequence:04d}{extension}")
                    if session is not None and (output_dir / filename).exists():
                        raise ResumeError("Uncommitted artifact would be overwritten")
                    save_capture(capture, output_dir / filename)
                    captured = CapturedPage(
                        sequence=sequence,
                        file=filename,
                        identity=identity,
                        width=capture.width,
                        height=capture.height,
                        mime_type=capture.mime_type,
                        file_extension=extension,
                        metadata=(
                            {
                                **({"part": part_index + 1, "parts": part_count} if part_count > 1 else {}),
                                **capture_debug,
                            }
                        ),
                    )
                    captured_pages.append(captured)
                    captured_fingerprints.append(fingerprint)
                    captured_keys.append(capture_key)
                assert store is not None
                if session is None:
                    store.add_pages(captured_pages, captured_fingerprints)
                else:
                    store.add_pages(captured_pages, captured_fingerprints, checkpoint=checkpoint)
                saved_pages.extend(captured_pages)
                seen_capture_keys.update(captured_keys)
                previous_identity = identity

                await self._pace_before_page_turn(page)
                await self._check_access(page)
                await self._adapter_call(adapter.go_next(page), "go_next")
                await self._adapter_call(
                    adapter.wait_for_change(page, previous_identity),
                    "wait_for_change",
                    timeout_ms=adapter.get_page_change_timeout_ms(
                        self.config.page_change_timeout_ms
                    ),
                )
        except MaxPagesExceededError as exc:
            primary_error = exc
            raise
        except BaseException as exc:
            primary_error = exc
            await self._write_failure_diagnostics(
                page,
                exc,
                adapter=adapter,
                state=locals().get("state", PageState.UNKNOWN),
                current_context=locals().get("current_context"),
                saved_pages=len(saved_pages),
                include_page_snapshot=not self.config.entry_only,
            )
            raise
        finally:
            if owns_guard:
                await self._close_guard(
                    guard, suppress_cancellation=primary_error is not None
                )
            self._access_guard = None
            if primary_error is not None and not isinstance(
                primary_error, (KeyboardInterrupt, asyncio.CancelledError)
            ):
                # Diagnostics/cleanup can observe a rejection after the original
                # timeout. A fresh-page retry must never discard that fatal stop.
                guard.raise_if_stopped()

    @staticmethod
    async def _close_guard(
        guard: AccessGuard, *, suppress_cancellation: bool = False
    ) -> None:
        """Stop the candidate monitor without masking the active exception."""

        task = asyncio.create_task(guard.close())
        try:
            await asyncio.wait_for(
                asyncio.shield(task), timeout=_CLEANUP_TIMEOUT_SECONDS
            )
        except TimeoutError:
            if not task.done():
                task.cancel()
        except (KeyboardInterrupt, asyncio.CancelledError):
            if not task.done():
                task.cancel()
            if not suppress_cancellation:
                raise
        except BaseException:  # noqa: BLE001 - cleanup is best effort
            if not task.done():
                task.cancel()


async def run_crawler(page: Page, adapter: SiteAdapter, config: RunConfig) -> RunResult:
    """Functional entry point for callers that do not need a Runner object."""

    return await CrawlerRunner(config).run(page, adapter)
