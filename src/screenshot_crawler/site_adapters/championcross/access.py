"""Non-consuming public access proof for Championcross episode readers."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from urllib.parse import urlsplit

from playwright.async_api import Error as PlaywrightError
from playwright.async_api import Page

from screenshot_crawler.core.access_guard import AccessProfile
from screenshot_crawler.core.errors import UnknownPageStateError
from screenshot_crawler.site_adapters.championcross.discovery import (
    ALLOWED_HOST,
    canonical_championcross_episode_url,
    canonical_championcross_work_url,
    parse_championcross_episode_url,
)

ACCESS_WAIT_MS = 12_000
ACCESS_POLL_MS = 200


@dataclass(frozen=True, slots=True)
class ChampioncrossEpisodeProof:
    episode_id: str
    work_id: str
    episode_title: str


_ACCESS_SNAPSHOT_SCRIPT = r"""(expected) => {
  const norm = value => (value || '').replace(/\s+/g, ' ').trim();
  const visible = element => {
    const rect = element?.getBoundingClientRect();
    const style = element ? getComputedStyle(element) : null;
    return !!rect && rect.width > 0 && rect.height > 0 &&
      style.display !== 'none' && style.visibility !== 'hidden';
  };
  const exactFree = row => {
    const wrappers = [...row.querySelectorAll('.series-eplist-item-access')];
    const wrapper = wrappers.length === 1 ? wrappers[0] : null;
    const children = wrapper ? [...wrapper.children] : [];
    const content = children.length === 1 && children[0].tagName === 'DIV' ? children[0] : null;
    const badges = wrapper ? [...wrapper.querySelectorAll('[data-e2e="eliFreeBadge"]')] : [];
    const otherSignals = wrapper ? [...wrapper.querySelectorAll(
      '.series-eplist-item-access-icon, .series-eplist-item-access-paid, [data-e2e="eliWfIcon"], [data-e2e="eliIfIcon"], [data-e2e="eliPrice"], [data-e2e="eliCoinIcon"]')
    ] : [];
    const badgeClasses = badges.length === 1 ? [...badges[0].classList].sort() : [];
    const unknownMarkers = wrapper ? [...wrapper.querySelectorAll('[data-e2e]')].filter(node =>
      node.dataset.e2e !== 'eliFreeBadge') : [];
    const allSignals = [...row.querySelectorAll(
      '.series-eplist-item-access-text, .series-eplist-item-access-icon, .series-eplist-item-access-paid, [data-e2e="eliFreeBadge"], [data-e2e="eliWfIcon"], [data-e2e="eliIfIcon"], [data-e2e="eliPrice"], [data-e2e="eliCoinIcon"]')];
    return wrappers.length === 1 && !!content && content.children.length === 1 &&
      badges.length === 1 && badges[0].tagName === 'SPAN' && badges[0].parentElement === content &&
      JSON.stringify(badgeClasses) === JSON.stringify(['mode-free', 'series-eplist-item-access-text']) &&
      norm(badges[0].textContent) === '無料' && norm(wrapper.textContent) === '無料' &&
      otherSignals.length === 0 && unknownMarkers.length === 0 &&
      allSignals.every(node => wrapper.contains(node));
  };
  const route = location.href;
  const canonicals = [...document.querySelectorAll('link[rel="canonical"]')].map(node => node.href);
  const headerRoots = [...document.querySelectorAll('header#xHeader')];
  const headerRoot = headerRoots.length === 1 ? headerRoots[0] : null;
  const headers = headerRoot ? [...headerRoot.querySelectorAll('a.ep-h-main-h-series')] : [];
  const header = headers.length === 1 ? headers[0] : null;
  const seriesId = headerRoot?.getAttribute('data-series-hash') || '';
  const workHref = header?.href || '';
  const viewerRoots = [...document.querySelectorAll('.-cv')];
  const viewerRoot = viewerRoots.length === 1 ? viewerRoots[0] : null;
  const epMain = [...document.querySelectorAll('.ep-main')];
  const epSeries = epMain.length === 1 ? [...epMain[0].querySelectorAll('.series.mode-ep')] : [];
  const series = epSeries.length === 1 ? epSeries[0] : null;
  const wraps = series ? [...series.querySelectorAll('.series-eplist-wrap')] : [];
  const wrap = wraps.length === 1 ? wraps[0] : null;
  const mains = wrap ? [...wrap.querySelectorAll('.series-eplist-main')] : [];
  const main = mains.length === 1 ? mains[0] : null;
  const roots = main ? [...main.children].filter(node => node.classList.contains('series-eplist')) : [];
  const publicRoots = roots.filter(node => !node.classList.contains('mode-user'));
  const userRoots = roots.filter(node => node.classList.contains('mode-user'));
  const publicRoot = publicRoots.length === 1 ? publicRoots[0] : null;
  const userRoot = userRoots.length === 1 ? userRoots[0] : null;
  const contentRoots = [...document.querySelectorAll('.ep-main-content')];
  const contentRoot = contentRoots.length === 1 ? contentRoots[0] : null;
  const visibleChargeActions = [...document.querySelectorAll('.ep-charge-act-btn')].filter(visible);
  const visibleAuthDialogs = [...document.querySelectorAll('dialog[open], [role="dialog"]')].filter(visible);
  const authDialog = visibleAuthDialogs.some(dialog => [...dialog.querySelectorAll(
    'a[href*="login" i], a[href*="register" i], button, input[type="submit"]')].some(control => {
      if (!visible(control)) return false;
      const label = norm(control.getAttribute('aria-label') || control.textContent || control.value || '');
      return /^(ログイン|会員登録|無料会員登録|新規登録|ログインして読む)$/.test(label);
    }));
  const publicDefaults = publicRoot ? [...publicRoot.children].filter(node =>
    node.classList.contains('series-eplist-default') && node.classList.contains('mode-last')) : [];
  const publicList = publicDefaults.length === 1 ? publicDefaults[0] : null;
  const currentRows = publicList ? [...publicList.children].filter(node =>
    node.classList.contains('series-eplist-item') && node.classList.contains('mode-current') && node.dataset.e2e === 'eli') : [];
  const current = currentRows.length === 1 ? currentRows[0] : null;
  const allLinks = current ? [...current.querySelectorAll('a.series-eplist-item-link')] : [];
  const links = allLinks.filter(node => node.dataset.e2e === 'eliLnk');
  const allTitles = current ? [...current.querySelectorAll('.series-eplist-item-h-text')] : [];
  const titles = allTitles.filter(node => node.tagName === 'SPAN' && node.dataset.e2e === 'eliTitle');
  const href = links.length === 1 ? links[0].href : '';
  const title = titles.length === 1 ? norm(titles[0].textContent) : '';
  const userState = !userRoot ? 'absent' : userRoot.classList.contains('mode-has-eps')
    ? 'has-eps' : userRoot.classList.contains('mode-no-user') ? 'no-user'
    : userRoot.classList.contains('mode-loading') ? 'loading' : 'unknown';
  let ownerReady = false;
  let userCurrentMatches = userState === 'absent' || userState === 'no-user';
  if (userState === 'absent') {
    ownerReady = visible(publicRoot);
  } else if (userState === 'no-user') {
    const rect = userRoot.getBoundingClientRect();
    ownerReady = userRoot.childElementCount === 0 && rect.height === 0 && visible(publicRoot);
  } else if (userState === 'has-eps') {
    const publicRect = publicRoot.getBoundingClientRect();
    const publicStyle = getComputedStyle(publicRoot);
    const userDefaults = [...userRoot.children].filter(node =>
      node.classList.contains('series-eplist-default') && node.classList.contains('mode-last'));
    const userList = userDefaults.length === 1 ? userDefaults[0] : null;
    const userRows = userList ? [...userList.children].filter(node =>
      node.classList.contains('series-eplist-item') && node.classList.contains('mode-current') && node.dataset.e2e === 'eli') : [];
    const userRow = userRows.length === 1 ? userRows[0] : null;
    const userLinks = userRow ? [...userRow.querySelectorAll('a.series-eplist-item-link')] : [];
    const userTitles = userRow ? [...userRow.querySelectorAll('.series-eplist-item-h-text')] : [];
    userCurrentMatches = userLinks.length === 1 && userLinks[0].dataset.e2e === 'eliLnk' && userLinks[0].href === href &&
      userTitles.length === 1 && userTitles[0].tagName === 'SPAN' && userTitles[0].dataset.e2e === 'eliTitle' &&
      norm(userTitles[0].textContent) === title;
    ownerReady = publicRect.width === 0 && publicRect.height === 0 && publicStyle.display === 'none' &&
      visible(userRoot) && userDefaults.length === 1 && userCurrentMatches;
  }
  const result = {
    route, canonicals, seriesId, workHref, viewerSeriesId: viewerRoot?.getAttribute('data-series-id') || '',
    title, href, ownerReady, userState,
    contentMode: contentRoot ? [...contentRoot.classList].filter(name => name.startsWith('mode-')).sort() : [],
    visibleChargeActionCount: visibleChargeActions.length, visibleAuthDialog: authDialog,
    currentRowCount: currentRows.length,
    currentExactFree: !!current && current.children.length === 1 && allLinks.length === 1 && links.length === 1 &&
      allTitles.length === 1 && titles.length === 1 &&
      links[0].contains(current.querySelector('.series-eplist-item-access')) && exactFree(current),
    userCurrentMatches,
  };
  const ready = route === expected.episodeUrl && canonicals.length === 1 &&
    canonicals[0] === expected.episodeUrl && headerRoots.length === 1 && headers.length === 1 &&
    seriesId === expected.workId && result.viewerSeriesId === expected.workId &&
    workHref === expected.workUrl && title.length > 0 && href === expected.episodeUrl &&
    contentRoots.length === 1 && JSON.stringify(result.contentMode) === JSON.stringify(['mode-viewer']) &&
    visibleChargeActions.length === 0 && !authDialog &&
    ownerReady && userState !== 'loading' && userState !== 'unknown' &&
    currentRows.length === 1 && result.currentExactFree && userCurrentMatches;
  return {ready, result};
}"""


def championcross_access_profile() -> AccessProfile:
    def relevant(url: str) -> bool:
        try:
            return (urlsplit(url).hostname or "").lower() == ALLOWED_HOST
        except ValueError:
            return False

    async def challenge(page: Page) -> str | None:
        for selector in ("#challenge-running", "#challenge-stage", "form#challenge-form"):
            try:
                locator = page.locator(selector)
                if await locator.count() and await locator.first.is_visible():
                    return f"cloudflare:{selector}"
            except PlaywrightError:
                continue
        return None

    return AccessProfile(relevant_host=relevant, challenge_detector=challenge)


def parse_episode_proof_url(url: str) -> tuple[str, str] | None:
    episode_id = parse_championcross_episode_url(url)
    if episode_id is None:
        return None
    canonical = canonical_championcross_episode_url(url)
    if canonical != url:
        return None
    return canonical, episode_id


async def wait_for_public_free_episode(
    page: Page, *, episode_url: str, episode_id: str, timeout_ms: int = ACCESS_WAIT_MS
) -> ChampioncrossEpisodeProof:
    parsed = parse_episode_proof_url(episode_url)
    if parsed is None or parsed != (episode_url, episode_id):
        raise UnknownPageStateError("Championcross requires an exact canonical episode URL")
    deadline = asyncio.get_running_loop().time() + timeout_ms / 1000
    previous: dict[str, object] | None = None
    while asyncio.get_running_loop().time() < deadline:
        try:
            header_identity = await page.evaluate(
                """() => {
                  const headers = [...document.querySelectorAll('header#xHeader')];
                  const links = headers.length === 1
                    ? [...headers[0].querySelectorAll('a.ep-h-main-h-series')] : [];
                  return {headerCount: headers.length, linkCount: links.length,
                    workId: headers.length === 1 ? headers[0].getAttribute('data-series-hash') : null};
                }"""
            )
        except PlaywrightError as exc:
            raise UnknownPageStateError("Championcross episode work identity could not be read") from exc
        work_id = header_identity.get("workId") if isinstance(header_identity, dict) else None
        work_url = f"https://{ALLOWED_HOST}/series/{work_id}" if isinstance(work_id, str) else ""
        try:
            valid_work_identity = (
                isinstance(work_id, str)
                and canonical_championcross_work_url(work_url) == work_url
                and header_identity.get("headerCount") == 1
                and header_identity.get("linkCount") == 1
            )
        except (TypeError, ValueError):
            valid_work_identity = False
        if not valid_work_identity:
            previous = None
            await page.wait_for_timeout(ACCESS_POLL_MS)
            continue
        expected = {"episodeUrl": episode_url, "workId": work_id, "workUrl": work_url}
        try:
            value = await page.evaluate(_ACCESS_SNAPSHOT_SCRIPT, expected)
        except PlaywrightError as exc:
            raise UnknownPageStateError("Championcross episode access proof could not be read") from exc
        if isinstance(value, dict) and value.get("ready") is True:
            snapshot = value.get("result")
            if not isinstance(snapshot, dict):
                raise UnknownPageStateError("Championcross episode access proof is malformed")
            if snapshot == previous:
                return ChampioncrossEpisodeProof(
                    episode_id=episode_id,
                    work_id=work_id,
                    episode_title=str(snapshot["title"]),
                )
            previous = snapshot
        else:
            previous = None
        await page.wait_for_timeout(ACCESS_POLL_MS)
    raise UnknownPageStateError(
        "Championcross episode has no settled same-document public free proof"
    )


async def require_current_public_free_episode(
    page: Page, *, episode_url: str, proof: ChampioncrossEpisodeProof
) -> None:
    """Recheck the exact fresh public free row without waiting or navigating."""

    try:
        value = await page.evaluate(
            _ACCESS_SNAPSHOT_SCRIPT,
            {
                "episodeUrl": episode_url,
                "workId": proof.work_id,
                "workUrl": f"https://{ALLOWED_HOST}/series/{proof.work_id}",
            },
        )
    except PlaywrightError as exc:
        raise UnknownPageStateError("Championcross current public access state could not be rechecked") from exc
    snapshot = value.get("result") if isinstance(value, dict) else None
    if (
        not isinstance(value, dict)
        or value.get("ready") is not True
        or not isinstance(snapshot, dict)
        or snapshot.get("title") != proof.episode_title
        or snapshot.get("seriesId") != proof.work_id
        or snapshot.get("viewerSeriesId") != proof.work_id
        or snapshot.get("href") != episode_url
        or snapshot.get("currentExactFree") is not True
    ):
        raise UnknownPageStateError("Championcross current row no longer proves direct public free access")


__all__ = [
    "ChampioncrossEpisodeProof",
    "championcross_access_profile",
    "parse_episode_proof_url",
    "require_current_public_free_episode",
    "wait_for_public_free_episode",
]
