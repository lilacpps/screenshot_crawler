"""Non-consuming free and existing rental access proof for Championcross readers."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime
from urllib.parse import urlsplit

from playwright.async_api import Error as PlaywrightError
from playwright.async_api import Page

from screenshot_crawler.core.access_guard import AccessProfile
from screenshot_crawler.core.errors import (
    AccessResourceUnavailableError,
    AccessStopError,
    UnknownPageStateError,
)
from screenshot_crawler.discovery.service import DiscoveryIncompleteError
from screenshot_crawler.site_adapters.championcross.discovery import (
    ALLOWED_HOST,
    CAMPAIGN_FREE_LABEL,
    FREE_BADGE_LABELS,
    MEMBER_FREE_MARKER,
    ChampioncrossDiscoveryAdapter,
    canonical_championcross_episode_url,
    canonical_championcross_work_url,
    parse_championcross_episode_url,
)
from screenshot_crawler.site_adapters.championcross.rental import (
    RENTAL_COUNTDOWN_JS,
    parse_rental_countdown,
    rental_grant_until,
)

ACCESS_WAIT_MS = 12_000
ACCESS_POLL_MS = 200
LISTING_LOOKUP_TIMEOUT_MS = 360_000


@dataclass(frozen=True, slots=True)
class ChampioncrossEpisodeProof:
    episode_id: str
    work_id: str
    episode_title: str
    free_badge: tuple[str, str] | None
    from_work_listing: bool = False
    rental: bool = False
    rental_granted_until: datetime | None = None

    def snapshot_expected(self, episode_url: str) -> dict[str, object]:
        return {
            "episodeUrl": episode_url,
            "workId": self.work_id,
            "workUrl": f"https://{ALLOWED_HOST}/series/{self.work_id}",
            "freeBadgeLabels": FREE_BADGE_LABELS,
            "memberMarker": MEMBER_FREE_MARKER,
            "listingBadge": self.free_badge if self.from_work_listing else None,
            "catalogHeaderProof": self.free_badge is None and not self.rental,
        }


_ACCESS_SNAPSHOT_SCRIPT = r"""(expected) => {
  RENTAL_COUNTDOWN_HELPER
  const norm = value => (value || '').replace(/\s+/g, ' ').trim();
  const visible = element => {
    const rect = element?.getBoundingClientRect();
    const style = element ? getComputedStyle(element) : null;
    return !!rect && rect.width > 0 && rect.height > 0 &&
      style.display !== 'none' && style.visibility !== 'hidden';
  };
  const badgeSelector = '[data-e2e="eliFreeBadge"], [data-e2e="eliMemFreeBadge"]';
  const rentalSelector = '[data-e2e="eliRentStat"]';
  const exactQuotaIcons = row => {
    const wrappers = [...row.querySelectorAll('.series-eplist-item-access')];
    const wrapper = wrappers.length === 1 ? wrappers[0] : null;
    const content = wrapper?.children.length === 1 ? wrapper.firstElementChild : null;
    if (content?.tagName !== 'DIV' || content.children.length !== 2 ||
        norm(wrapper.textContent) !== '') return false;
    const icons = [...content.children];
    const markers = icons.map(node => node.dataset.e2e).sort();
    const signals = [...row.querySelectorAll('.series-eplist-item-access-text, ' +
      '.series-eplist-item-access-icon, .series-eplist-item-access-paid, ' +
      '[data-e2e="eliWfIcon"], [data-e2e="eliIfIcon"], [data-e2e="eliPrice"], [data-e2e="eliCoinIcon"], ' +
      badgeSelector + ', ' + rentalSelector)];
    return JSON.stringify(markers) === JSON.stringify(['eliIfIcon', 'eliWfIcon']) &&
      icons.every(node => node.tagName === 'svg' &&
        node.getAttribute('class') === 'series-eplist-item-access-icon') &&
      wrapper.querySelectorAll('[data-e2e]').length === 2 &&
      signals.length === 2 && signals.every(node => icons.includes(node));
  };
  const exactFreeBadge = row => {
    const wrappers = [...row.querySelectorAll('.series-eplist-item-access')];
    const wrapper = wrappers.length === 1 ? wrappers[0] : null;
    const children = wrapper ? [...wrapper.children] : [];
    const content = children.length === 1 && children[0].tagName === 'DIV' ? children[0] : null;
    const badges = wrapper ? [...wrapper.querySelectorAll(badgeSelector)] : [];
    const marker = badges.length === 1 ? badges[0].dataset.e2e : '';
    const label = badges.length === 1 ? norm(badges[0].textContent) : '';
    const otherSignals = wrapper ? [...wrapper.querySelectorAll(
      '.series-eplist-item-access-icon, .series-eplist-item-access-paid, [data-e2e="eliWfIcon"], [data-e2e="eliIfIcon"], [data-e2e="eliPrice"], [data-e2e="eliCoinIcon"]')
    ] : [];
    const badgeClasses = badges.length === 1 ? [...badges[0].classList].sort() : [];
    const unknownMarkers = wrapper ? [...wrapper.querySelectorAll('[data-e2e]')].filter(node =>
      node.dataset.e2e !== marker) : [];
    const allSignals = [...row.querySelectorAll(
      '.series-eplist-item-access-text, .series-eplist-item-access-icon, .series-eplist-item-access-paid, [data-e2e="eliWfIcon"], [data-e2e="eliIfIcon"], [data-e2e="eliPrice"], [data-e2e="eliCoinIcon"], ' + badgeSelector + ', ' + rentalSelector)];
    return wrappers.length === 1 && !!content && content.children.length === 1 &&
      badges.length === 1 && badges[0].tagName === 'SPAN' && badges[0].parentElement === content &&
      JSON.stringify(badgeClasses) === JSON.stringify(['mode-free', 'series-eplist-item-access-text']) &&
      expected.freeBadgeLabels[marker]?.includes(label) && norm(wrapper.textContent) === label &&
      otherSignals.length === 0 && unknownMarkers.length === 0 &&
      allSignals.every(node => wrapper.contains(node)) ? [marker, label] : null;
  };
  const route = location.href;
  const canonicals = [...document.querySelectorAll('link[rel="canonical"]')].map(node => node.href);
  const headerRoots = [...document.querySelectorAll('header#xHeader')];
  const headerRoot = headerRoots.length === 1 ? headerRoots[0] : null;
  const headers = headerRoot ? [...headerRoot.querySelectorAll('a.ep-h-main-h-series')] : [];
  const header = headers.length === 1 ? headers[0] : null;
  const headerTitles = headerRoot ? [...headerRoot.querySelectorAll(
    'h1.ep-h-main-h[data-e2e="ehTitle"] span[data-e2e="ehEpisodeTtl"]')] : [];
  const headerTitle = headerTitles.length === 1 ? norm(headerTitles[0].textContent) : '';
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
  const listingBranches = root => {
    const children = root ? [...root.children] : [];
    if (children.length === 1 && children[0].matches('.series-eplist-default.mode-last')) return children;
    if (children.length === 3 && children[0].matches('.series-eplist-default:not(.mode-last)') &&
      children[1].matches('.series-eplist-loader') && children[2].matches('.series-eplist-default.mode-last')) {
      return [children[0], children[2]];
    }
    return [];
  };
  const currentRowsIn = (root, branches) => {
    if (!branches.length) return [];
    return [...root.querySelectorAll('.series-eplist-item.mode-current')];
  };
  const currentRowIn = (rows, branches) => rows.length === 1 && rows[0].dataset.e2e === 'eli' &&
    branches.includes(rows[0].parentElement) ? rows[0] : null;
  const publicBranches = listingBranches(publicRoot);
  const currentRows = currentRowsIn(publicRoot, publicBranches);
  const current = currentRowIn(currentRows, publicBranches);
  const allLinks = current ? [...current.querySelectorAll('a.series-eplist-item-link')] : [];
  const links = allLinks.filter(node => node.dataset.e2e === 'eliLnk');
  const allTitles = current ? [...current.querySelectorAll('.series-eplist-item-h-text')] : [];
  const titles = allTitles.filter(node => node.tagName === 'SPAN' && node.dataset.e2e === 'eliTitle');
  const href = links.length === 1 ? links[0].href : '';
  const title = titles.length === 1 ? norm(titles[0].textContent) : '';
  const publicRowBound = current && current.children.length === 1 && allLinks.length === 1 &&
    links.length === 1 && allTitles.length === 1 && titles.length === 1 &&
    links[0].contains(current.querySelector('.series-eplist-item-access'));
  const publicBadge = publicRowBound ? exactFreeBadge(current) : null;
  const previewOmitsEpisode = (root, branches) =>
    branches.length === 2 &&
      branches.every(branch => branch.querySelector('a.series-eplist-item-link[data-e2e="eliLnk"]')) &&
      !root.querySelector('.series-eplist-item.mode-current') &&
      ![...root.querySelectorAll('a.series-eplist-item-link')].some(link => link.href === expected.episodeUrl);
  const userState = !userRoot ? 'absent' : userRoot.classList.contains('mode-has-eps')
    ? 'has-eps' : userRoot.classList.contains('mode-no-user') ? 'no-user'
    : userRoot.classList.contains('mode-loading') ? 'loading' : 'unknown';
  let ownerReady = false;
  let omittedOwnerReady = false;
  let userCurrentMatches = userState === 'absent' || userState === 'no-user';
  let userBadge = null;
  let userRentalCountdown = null;
  if (userState === 'absent') {
    ownerReady = visible(publicRoot);
  } else if (userState === 'no-user') {
    const rect = userRoot.getBoundingClientRect();
    ownerReady = userRoot.childElementCount === 0 && rect.height === 0 && visible(publicRoot);
  } else if (userState === 'has-eps' && publicRoot) {
    const publicRect = publicRoot.getBoundingClientRect();
    const publicStyle = getComputedStyle(publicRoot);
    const userBranches = listingBranches(userRoot);
    const userRow = currentRowIn(currentRowsIn(userRoot, userBranches), userBranches);
    const userLinks = userRow ? [...userRow.querySelectorAll('a.series-eplist-item-link')] : [];
    const userTitles = userRow ? [...userRow.querySelectorAll('.series-eplist-item-h-text')] : [];
    userCurrentMatches = userLinks.length === 1 && userLinks[0].dataset.e2e === 'eliLnk' && userLinks[0].href === href &&
      userTitles.length === 1 && userTitles[0].tagName === 'SPAN' && userTitles[0].dataset.e2e === 'eliTitle' &&
      norm(userTitles[0].textContent) === title;
    const userOwnsListing = publicRect.width === 0 && publicRect.height === 0 &&
      publicStyle.display === 'none' && visible(userRoot) && userBranches.length === publicBranches.length;
    ownerReady = userOwnsListing && userCurrentMatches;
    omittedOwnerReady = userOwnsListing && previewOmitsEpisode(userRoot, userBranches);
    if (ownerReady && userRow.children.length === 1 &&
      userLinks[0].contains(userRow.querySelector('.series-eplist-item-access'))) {
      userBadge = exactFreeBadge(userRow);
      userRentalCountdown = rentalCountdown(userRow);
    }
  }
  const result = {
    route, canonicals, seriesId, workHref, viewerSeriesId: viewerRoot?.getAttribute('data-series-id') || '',
    title, href, ownerReady, userState, publicBadge, userBadge, headerTitle,
    contentMode: contentRoot ? [...contentRoot.classList].filter(name => name.startsWith('mode-')).sort() : [],
    visibleChargeActionCount: visibleChargeActions.length, visibleAuthDialog: authDialog,
    currentRowCount: currentRows.length,
    userCurrentMatches,
  };
  const targetMatches = route === expected.episodeUrl && canonicals.length === 1 &&
    canonicals[0] === expected.episodeUrl && headerRoots.length === 1 && headers.length === 1 &&
    seriesId === expected.workId && workHref === expected.workUrl;
  const targetMismatch = route !== expected.episodeUrl ||
    (canonicals.length === 1 && canonicals[0] !== expected.episodeUrl) ||
    (workHref !== '' && workHref !== expected.workUrl) ||
    (result.viewerSeriesId !== '' && result.viewerSeriesId !== expected.workId) ||
    (href !== '' && href !== expected.episodeUrl);
  const entryBlocked = targetMatches && contentRoot?.classList.contains('mode-charge') === true &&
    visibleChargeActions.some(action => contentRoot.contains(action));
  const viewerReady = targetMatches && result.viewerSeriesId === expected.workId &&
    publicRoots.length === 1 && userRoots.length <= 1 &&
    contentRoots.length === 1 && JSON.stringify(result.contentMode) === JSON.stringify(['mode-viewer']) &&
    visibleChargeActions.length === 0 && !authDialog;
  const omittedPreviewReady = viewerReady && header?.dataset.e2e === 'ehSeriesLnk' &&
    headerTitle.length > 0 && previewOmitsEpisode(publicRoot, publicBranches) && (ownerReady || omittedOwnerReady);
  const rowReady = viewerReady && title.length > 0 && href === expected.episodeUrl && ownerReady &&
    currentRows.length === 1 && publicBadge !== null && (publicBadge[0] !== expected.memberMarker ||
      (userState === 'has-eps' && JSON.stringify(userBadge) === JSON.stringify(publicBadge)));
  const rentalReady = viewerReady && publicRowBound && href === expected.episodeUrl &&
    title.length > 0 && title === headerTitle && header?.dataset.e2e === 'ehSeriesLnk' &&
    ownerReady && exactQuotaIcons(current) && userRentalCountdown !== null;
  result.rentalCountdown = rentalReady ? userRentalCountdown : null;
  if (expected.listingBadge) {
    const ready = omittedPreviewReady &&
      (expected.listingBadge[0] !== expected.memberMarker || (userState === 'has-eps' && omittedOwnerReady));
    return {ready, result};
  }
  const ready = expected.catalogHeaderProof
    ? omittedPreviewReady || (rowReady && title === headerTitle)
    : rowReady;
  return {ready, omittedPreviewReady, authenticatedOmittedReady: omittedPreviewReady && omittedOwnerReady,
    targetMismatch, entryBlocked, result};
}""".replace("RENTAL_COUNTDOWN_HELPER", RENTAL_COUNTDOWN_JS)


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


async def wait_for_episode_access(
    page: Page, *, episode_url: str, episode_id: str, expected_work_id: str | None = None,
    allow_listing_lookup: bool = False, timeout_ms: int = ACCESS_WAIT_MS,
    catalog_grant_until: datetime | None = None,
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
        if expected_work_id is not None and work_id != expected_work_id:
            raise UnknownPageStateError("Championcross episode differs from the configured Catalog work")
        expected = {
            "episodeUrl": episode_url, "workId": work_id, "workUrl": work_url,
            "freeBadgeLabels": FREE_BADGE_LABELS, "memberMarker": MEMBER_FREE_MARKER,
        }
        try:
            value = await page.evaluate(_ACCESS_SNAPSHOT_SCRIPT, expected)
        except PlaywrightError as exc:
            raise UnknownPageStateError("Championcross episode access proof could not be read") from exc
        snapshot = value.get("result") if isinstance(value, dict) else None
        if expected_work_id is not None and isinstance(value, dict):
            if value.get("targetMismatch") is True:
                raise UnknownPageStateError("Championcross Viewer document differs from the configured target")
            if value.get("entryBlocked") is True:
                raise AccessResourceUnavailableError("championcross_direct_entry_requires_login_or_resource")
        ready = isinstance(snapshot, dict) and value.get("ready") is True
        rental_ready = isinstance(snapshot, dict) and parse_rental_countdown(
            snapshot.get("rentalCountdown")
        ) is not None
        # When the preview omits a rental, Batch needs both the saved deadline
        # and a signed-in Viewer. Manual crawl checks the exact Work listing row.
        omitted_with_viewer = isinstance(snapshot, dict) and value.get("omittedPreviewReady") is True
        omitted_ready = omitted_with_viewer and (
            allow_listing_lookup or (expected_work_id is not None and (
                catalog_grant_until is None or (
                    catalog_grant_until > datetime.now(UTC) and value.get("authenticatedOmittedReady") is True
                )
            ))
        )
        proven = ready or rental_ready or omitted_ready
        if proven and snapshot == previous:
            if ready:
                return ChampioncrossEpisodeProof(
                    episode_id=episode_id, work_id=work_id, episode_title=snapshot["title"],
                    free_badge=tuple(snapshot["publicBadge"]),
                )
            if rental_ready:
                return ChampioncrossEpisodeProof(
                    episode_id=episode_id, work_id=work_id, episode_title=snapshot["headerTitle"],
                    free_badge=None, rental=True,
                )
            if expected_work_id is not None:
                return ChampioncrossEpisodeProof(
                    episode_id=episode_id, work_id=work_id, episode_title=snapshot["headerTitle"],
                    free_badge=None, rental=catalog_grant_until is not None,
                    rental_granted_until=catalog_grant_until,
                )
            return await _prove_access_from_listing(
                page, episode_url=episode_url, episode_id=episode_id,
                work_id=work_id, header_title=snapshot["headerTitle"],
            )
        previous = snapshot if proven else None
        await page.wait_for_timeout(ACCESS_POLL_MS)
    if expected_work_id is not None:
        raise UnknownPageStateError("Championcross episode has no settled same-document direct Viewer proof")
    raise UnknownPageStateError(
        "Championcross episode has no settled same-document public free or rental proof"
    )


async def _prove_access_from_listing(
    page: Page, *, episode_url: str, episode_id: str, work_id: str, header_title: str,
) -> ChampioncrossEpisodeProof:
    observed_at = datetime.now(UTC)
    try:
        async with asyncio.timeout(LISTING_LOOKUP_TIMEOUT_MS / 1000):
            listing_page = await page.context.new_page()
            try:
                row = await ChampioncrossDiscoveryAdapter().find_episode(
                    listing_page, work_id=work_id, episode_id=episode_id,
                )
            finally:
                await listing_page.close()
    except DiscoveryIncompleteError as exc:
        if isinstance(exc.__cause__, AccessStopError):
            raise exc.__cause__ from None
        raise UnknownPageStateError("Championcross listing access proof could not be read") from exc
    except (PlaywrightError, TimeoutError) as exc:
        raise UnknownPageStateError("Championcross listing access proof could not be read") from exc
    grant_until = rental_grant_until(observed_at, row.access.rental_remaining)
    badge = row.access.free_badge_marker
    if row.title != header_title:
        raise UnknownPageStateError("Championcross listing title differs from the current episode")
    if row.access.access_mode == "free" and row.access.raw_labels == (CAMPAIGN_FREE_LABEL,) and badge:
        proof = ChampioncrossEpisodeProof(
            episode_id=episode_id, work_id=work_id, episode_title=row.title,
            free_badge=(badge, CAMPAIGN_FREE_LABEL), from_work_listing=True,
        )
    elif grant_until is not None and grant_until > datetime.now(UTC):
        proof = ChampioncrossEpisodeProof(
            episode_id=episode_id, work_id=work_id, episode_title=row.title,
            free_badge=None, rental=True, rental_granted_until=grant_until,
        )
    else:
        raise UnknownPageStateError("Championcross listing does not prove a campaign or active rental")
    await require_current_episode_access(page, episode_url=episode_url, proof=proof)
    return proof


async def require_current_episode_access(
    page: Page, *, episode_url: str, proof: ChampioncrossEpisodeProof
) -> None:
    """Recheck the Viewer gate and bound episode without waiting or navigating."""

    try:
        value = await page.evaluate(
            _ACCESS_SNAPSHOT_SCRIPT,
            proof.snapshot_expected(episode_url),
        )
    except PlaywrightError as exc:
        raise UnknownPageStateError("Championcross current access state could not be rechecked") from exc
    snapshot = value.get("result") if isinstance(value, dict) else None
    if proof.rental:
        if (
            isinstance(snapshot, dict)
            and snapshot.get("headerTitle") == proof.episode_title
            and (
                parse_rental_countdown(snapshot.get("rentalCountdown")) is not None
                or (
                    value.get("authenticatedOmittedReady") is True
                    and proof.rental_granted_until is not None
                    and proof.rental_granted_until > datetime.now(UTC)
                )
            )
        ):
            return
        raise UnknownPageStateError("Championcross current Viewer no longer proves active rental access")
    if (
        not isinstance(value, dict)
        or value.get("ready") is not True
        or not isinstance(snapshot, dict)
        or snapshot.get("seriesId") != proof.work_id
        or snapshot.get("viewerSeriesId") != proof.work_id
        or (
            snapshot.get("headerTitle") != proof.episode_title
            if proof.from_work_listing or proof.free_badge is None else
            snapshot.get("title") != proof.episode_title
            or snapshot.get("href") != episode_url
            or snapshot.get("publicBadge") != list(proof.free_badge)
        )
    ):
        raise UnknownPageStateError("Championcross current row no longer proves direct public free access")


__all__ = [
    "LISTING_LOOKUP_TIMEOUT_MS",
    "ChampioncrossEpisodeProof",
    "championcross_access_profile",
    "parse_episode_proof_url",
    "require_current_episode_access",
    "wait_for_episode_access",
]
