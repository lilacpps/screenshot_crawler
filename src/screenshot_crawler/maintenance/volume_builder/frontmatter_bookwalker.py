"""Prepare a bounded, user-authorized trial prefix independently of Batch."""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from screenshot_crawler.auth.env import read_env_file
from screenshot_crawler.catalog.job_lock import CatalogJobLock
from screenshot_crawler.core.browser import BrowserSession, resolve_cdp_endpoint
from screenshot_crawler.core.errors import (
    AccessStopError,
    CaptureUnavailableError,
    MaxPagesExceededError,
    PageChangeTimeoutError,
    SameContentExceededError,
    UnknownPageStateError,
)
from screenshot_crawler.core.models import RunConfig
from screenshot_crawler.core.runner import CrawlerRunner
from screenshot_crawler.core.state import PageState
from screenshot_crawler.runtime_settings import load_runtime_settings
from screenshot_crawler.site_adapters.bookwalker.adapter import BookWalkerStrictEntryError
from screenshot_crawler.site_adapters.bookwalker.frontmatter import (
    BookWalkerFrontmatterAdapter,
    trial_redirect_content_id,
)

from .frontmatter import (
    DEFAULT_MATERIAL_PAGES,
    MAX_MATERIAL_PAGES,
    current_mapping,
    load_frontmatter_state,
    load_material,
    material_page_paths,
    merge_volume_starts,
    prepare_local_material,
)
from .inventory import FinalizationCancelled, FinalizationError, FinalizationStale, checked_path

SOURCE_NATIVE_CAPTURE_POLICY = "source-native-full-pixel-v2"


class _PrefixComplete(Exception):
    """A committed prefix is ready; this is neither END nor max_pages failure."""


class _PrefixRunner(CrawlerRunner):
    """Stop at the existing post-commit/pre-turn boundary, retaining Core guards.

    A final spread can commit one extra image; only the requested prefix is
    published. Normal Runner limits and site END detection are left untouched.
    """

    def __init__(self, config, count, check, progress):
        super().__init__(config)
        self.count, self.check, self.progress = count, check, progress

    def _pages(self):
        return json.loads((self.config.output_dir / "manifest.json").read_text(encoding="utf-8"))["pages"]

    async def _adapter_call(self, awaitable, operation, **kwargs):
        try:
            self.check()
        except BaseException:
            awaitable.close()
            raise
        value = await super()._adapter_call(awaitable, operation, **kwargs)
        self.check()
        return value

    async def _pace_before_page_turn(self, page):
        self.check()
        saved = len(self._pages())
        self.progress(f"巻頭素材 {min(saved, self.count)} / {self.count} 枚を取得")
        if saved >= self.count:
            await self._check_access(page)
            raise _PrefixComplete
        await super()._pace_before_page_turn(page)

    async def _write_failure_diagnostics(self, page, error, **kwargs):
        if not isinstance(error, _PrefixComplete):
            await super()._write_failure_diagnostics(page, error, **kwargs)


async def _run_checked(runner, page, adapter, check):
    task = asyncio.create_task(runner.run(page, adapter))
    try:
        while not task.done():
            check()
            await asyncio.wait({task}, timeout=0.1)
        return await task
    finally:
        if not task.done():
            task.cancel()
        await asyncio.gather(task, return_exceptions=True)


async def _capture(url, directory, count, runtime, check, progress):
    settings = load_runtime_settings(runtime).for_site("bookwalker")
    env = Path(".env")
    values = read_env_file(env) if env.is_file() else {}
    endpoint = resolve_cdp_endpoint(site="bookwalker", values=values)
    session = await asyncio.wait_for(BrowserSession.connect(endpoint), timeout=12)
    try:
        page = await session.new_page()
        try:
            config = RunConfig(
                site="bookwalker", source_url=url, output_dir=directory,
                diagnostics_dir=directory.parent / "diagnostics",
                max_pages=count + 1, page_turn_delay_ms=settings.page_turn_delay_ms,
                # Access stops remain mandatory for this isolated preparation.
            )
            runner = _PrefixRunner(config, count, check, progress)
            adapter = BookWalkerFrontmatterAdapter()
            try:
                result = await _run_checked(runner, page, adapter, check)
            except _PrefixComplete:
                reason = "limit_reached"
            else:
                if result.stop_state is not PageState.END:
                    raise FinalizationError("試し読みの提供終了を確認できませんでした")
                reason = "source_exhausted"
            check()
            entries = runner._pages()[:count]
            files = tuple(checked_path(directory / entry["file"]) for entry in entries)
            if not files or any(path.parent != directory for path in files):
                raise FinalizationError("試し読みの先頭画像を確認できませんでした")
            proof = getattr(adapter, 'trial_redirect', None)
            if proof is not None:
                if trial_redirect_content_id(proof, url) is None:
                    raise FinalizationError("試し読みの公式転送を検証できませんでした")
                (directory / 'entry-provenance.json').write_text(
                    json.dumps(proof, ensure_ascii=False), encoding='utf-8',
                )
            return files, reason
        finally:
            await session.close_page(page)
    finally:
        await session.close()


async def prepare_bookwalker_volume(
    root, plan, volume, *, runtime, catalog, authorization, count=DEFAULT_MATERIAL_PAGES, replace=False,
    check=lambda: None, progress=lambda _text: None, fresh_plan=None,
):
    """Publish only a completely validated prefix, with CAS against its mapping."""
    if type(count) is not int or not 1 <= count <= MAX_MATERIAL_PAGES:
        raise FinalizationError(f"要求枚数は1〜{MAX_MATERIAL_PAGES}枚で指定してください")
    if not isinstance(authorization, str) or not authorization.strip():
        raise FinalizationError("素材準備の実行指示が必要です")
    root = checked_path(root)
    # Match the normal job exclusion and serialize this operation across Works.
    with CatalogJobLock(catalog), CatalogJobLock(root / "frontmatter-browser"):
        check()
        starts = merge_volume_starts(plan)
        state, token, _ = load_frontmatter_state(root, plan.inventory)
        mapping = current_mapping(plan, state, volume, starts[volume]) if volume in starts else None
        if mapping is None or mapping.get("status") != "confirmed":
            raise FinalizationError("先に「公開巻を選択…」でBOOK☆WALKERの商品を紐付けてください")
        provenance = {"kind": "bookwalker_trial", "url": mapping["url"],
                      "product_id": mapping["product_id"], "capture_policy": SOURCE_NATIVE_CAPTURE_POLICY}
        previous = load_material(root, plan.inventory.work.work_key, volume, allow_stale=True,
                                 expected_volume_start_source_id=starts[volume])
        previous_source = dict(previous.get('source') or {}) if previous else {}
        previous_redirect = previous_source.pop('trial_redirect', None)
        if (not replace and previous and not previous.get("stale")
                and previous_source == provenance
                and (previous_redirect is None
                     or trial_redirect_content_id(previous_redirect, mapping['url']) is not None)
                and previous.get("requested_count") == count):
            material_page_paths(root, plan.inventory.work.work_key, volume, check)
            return {**previous, "skipped": True}
        # Keep transient reader artifacts outside the managed material tree.
        root.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(prefix=".bw-frontmatter-", dir=root.parent) as temporary:
            directory = Path(temporary).resolve() / "capture"
            files, reason = await asyncio.wait_for(
                _capture(mapping["url"], directory, count, runtime, check, progress),
                timeout=180 + count * 60,
            )
            entry_file = directory / 'entry-provenance.json'
            if entry_file.is_file():
                redirect = json.loads(entry_file.read_text(encoding='utf-8'))
                if trial_redirect_content_id(redirect, mapping['url']) is None:
                    raise FinalizationError("試し読み素材の公式転送を検証できませんでした")
                provenance['trial_redirect'] = redirect
            check()
            current = fresh_plan() if fresh_plan is not None else plan
            if current.draft != plan.draft or current.inventory.layout_revision != plan.inventory.layout_revision:
                raise FinalizationStale("素材準備中に巻設定または入力が変わりました。再読込してください")
            current_state, current_token, _ = load_frontmatter_state(root, current.inventory)
            if current_token != token or current_mapping(current, current_state, volume, starts[volume]) != mapping:
                raise FinalizationStale("素材準備中に巻の紐付けまたは素材が変わりました")
            return prepare_local_material(
                root, current.inventory, volume, directory, authorization_basis=authorization,
                requested_count=count, expected_token=token, ordered_files=files,
                reapprove=replace, check=check, volume_start_source_id=starts[volume],
                source_provenance=provenance,
                completion_reason=reason,
            )


@dataclass(frozen=True, slots=True)
class VolumePreparation:
    number: int
    count: int = DEFAULT_MATERIAL_PAGES
    replace: bool = False


@dataclass(frozen=True, slots=True)
class VolumePreparationResult:
    number: int
    status: str
    pages: int = 0
    detail: str = ""


async def prepare_bookwalker_volumes(
    root, plan, requests, *, runtime, catalog, authorization, check=lambda: None,
    progress=lambda _text: None, fresh_plan=None,
):
    """Execute reviewed volumes serially; resource rejection stops the whole pass."""
    requests = tuple(requests)
    if not isinstance(authorization, str) or not authorization.strip():
        raise FinalizationError("素材準備の実行指示が必要です")
    numbers = [request.number for request in requests]
    starts = merge_volume_starts(plan)
    if (not requests or len(numbers) != len(set(numbers))
            or any(type(number) is not int or number not in starts for number in numbers)
            or any(type(request.count) is not int or not 1 <= request.count <= MAX_MATERIAL_PAGES
                   or type(request.replace) is not bool for request in requests)):
        raise FinalizationError("一括準備の対象巻・枚数・再取得指定が不正です")
    root = checked_path(root)
    with CatalogJobLock(catalog), CatalogJobLock(root / "frontmatter-browser"):
        state, _, _ = load_frontmatter_state(root, plan.inventory)
        expected = {number: current_mapping(plan, state, number, starts[number]) for number in numbers}
        if any(not entry or entry.get("status") != "confirmed" for entry in expected.values()):
            raise FinalizationError("一括準備の前に、選択した全巻の対応を確定・保存してください")
        settings = load_runtime_settings(runtime).for_site("bookwalker")
        deadline = 0.0
        results = []
        stopped = False
        for index, request in enumerate(requests):
            if stopped:
                results.append(VolumePreparationResult(request.number, "not_attempted", detail="前の巻で一括処理を停止"))
                continue
            attempted = False
            try:
                loop = asyncio.get_running_loop()
                while (remaining := deadline - loop.time()) > 0:
                    check()
                    await asyncio.sleep(min(0.1, remaining))
                check()
                current = fresh_plan() if fresh_plan is not None else plan
                if current.draft != plan.draft or current.inventory.layout_revision != plan.inventory.layout_revision:
                    raise FinalizationStale("一括準備中に巻設定または入力が変わりました")
                current_state, _, _ = load_frontmatter_state(root, current.inventory)
                for number in numbers[index:]:
                    if current_mapping(current, current_state, number, starts[number]) != expected[number]:
                        raise FinalizationStale("一括準備中に未処理巻の対応が変わりました")
                progress(f"{index + 1} / {len(requests)} 巻: 実巻 {request.number} の素材を準備中…")
                attempted = True
                material = await prepare_bookwalker_volume(
                    root, current, request.number, runtime=runtime, catalog=catalog,
                    authorization=authorization, count=request.count, replace=request.replace,
                    check=check, progress=progress, fresh_plan=fresh_plan,
                )
                attempted = not material.get("skipped", False)
                results.append(VolumePreparationResult(
                    request.number, "skipped" if material.get("skipped") else "prepared",
                    material["available_count"], material["status"],
                ))
            except FinalizationCancelled as exc:
                results.append(VolumePreparationResult(request.number, "cancelled", detail=str(exc)))
                stopped = True
            except (AccessStopError, FinalizationStale) as exc:
                results.append(VolumePreparationResult(request.number, "stopped", detail=str(exc)))
                stopped = True
            except (FinalizationError, BookWalkerStrictEntryError, UnknownPageStateError,
                    CaptureUnavailableError, SameContentExceededError, MaxPagesExceededError,
                    PageChangeTimeoutError) as exc:
                results.append(VolumePreparationResult(request.number, "failed", detail=str(exc)))
            except Exception as exc:  # noqa: BLE001 - unexpected/global failures end the pass
                results.append(VolumePreparationResult(request.number, "stopped", detail=str(exc)))
                stopped = True
            if attempted:
                deadline = asyncio.get_running_loop().time() + settings.inter_candidate_delay_ms / 1000
        return tuple(results)
