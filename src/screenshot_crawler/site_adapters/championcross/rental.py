"""Evidence for an existing Championcross rental shown by the signed-in site."""

from __future__ import annotations

import re
from datetime import datetime, timedelta

_COUNTDOWN = re.compile(r"(?:(?:([1-9][0-9]?)日\+)?([0-9]{1,2})時間|([0-9]{1,2})分)")

# Used by both the Work listing and the current episode preview. The caller
# must separately prove the row is in the visible, identity-matched user list.
RENTAL_COUNTDOWN_JS = r"""const rentalCountdown = row => {
  if (!row?.classList.contains('mode-read')) return null;
  const wrappers = [...row.querySelectorAll('.series-eplist-item-access')];
  const wrapper = wrappers.length === 1 ? wrappers[0] : null;
  const content = wrapper?.children.length === 1 ? wrapper.firstElementChild : null;
  const badge = content?.tagName === 'DIV' && content.children.length === 1
    ? content.firstElementChild : null;
  const signals = [...row.querySelectorAll('.series-eplist-item-access-text, ' +
    '.series-eplist-item-access-icon, .series-eplist-item-access-paid, ' +
    '[data-e2e="eliRentStat"], [data-e2e="eliFreeBadge"], [data-e2e="eliMemFreeBadge"], ' +
    '[data-e2e="eliWfIcon"], [data-e2e="eliIfIcon"], [data-e2e="eliPrice"], [data-e2e="eliCoinIcon"]')];
  if (badge?.tagName !== 'SPAN' || badge.dataset.e2e !== 'eliRentStat' ||
      badge.className !== 'series-eplist-item-access-text' ||
      signals.length !== 1 || signals[0] !== badge || wrapper.querySelectorAll('[data-e2e]').length !== 1) {
    return null;
  }
  const segments = [''];
  for (const node of badge.childNodes) {
    if (node.nodeType === Node.TEXT_NODE) segments[segments.length - 1] += node.textContent;
    else if (node.tagName === 'BR' && node.attributes.length === 0) segments.push('');
    else return null;
  }
  const [rental, expiry, countdown] = segments.map(label => label.trim());
  return segments.length === 3 && rental === 'レンタル中' && expiry === '閲覧期限' &&
    wrapper.textContent.trim() === badge.textContent.trim() ? countdown : null;
};"""


def parse_rental_countdown(value: object) -> timedelta | None:
    match = _COUNTDOWN.fullmatch(value) if isinstance(value, str) else None
    if match is None:
        return None
    days, hours, minutes = (int(component or 0) for component in match.groups())
    duration = timedelta(days=days, hours=hours, minutes=minutes)
    if hours > 23 or minutes > 59 or not timedelta(0) < duration <= timedelta(days=15):
        return None
    return duration


def rental_grant_until(observed_at: datetime, remaining: timedelta | None) -> datetime | None:
    # Leave one hour for the site's display rounding. Near-expiry rentals
    # can still be confirmed on their current Viewer row.
    rounding = timedelta(hours=1)
    if remaining is None or remaining <= rounding:
        return None
    return observed_at + remaining - rounding
