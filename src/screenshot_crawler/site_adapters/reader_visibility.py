"""Read-only visibility checks used by adapters after a failed capture."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from playwright.async_api import Page


COMICI_BODY_CANVAS_SELECTOR = (
    "#xCVPages > .-cv-page:not(.mode-empty, .mode-ci, .mode-pr, .mode-good, .mode-last) canvas"
)


async def has_visible_reader_body(
    page: Page, viewer_url: str, body_selector: str, *, gate_selector: str = "",
) -> bool:
    if page.url != viewer_url:
        return False
    readable = await page.evaluate(
        r"""({viewerUrl, bodySelector, gateSelector}) => {
          if (location.href !== viewerUrl || location.protocol !== 'https:') return false;
          const visible = node => {
            const rect = node.getBoundingClientRect();
            return rect.width > 0 && rect.height > 0 && rect.right > 0 &&
              rect.bottom > 0 && rect.left < innerWidth && rect.top < innerHeight &&
              node.checkVisibility({checkVisibilityCSS: true, checkOpacity: true});
          };
          if (gateSelector && [...document.querySelectorAll(gateSelector)].some(visible)) return false;
          const accessText = /ログイン|会員登録|購入|レンタル|チケット|ポイント|コイン|試し読み.*(終了|ここまで)/;
          const dialogs = document.querySelectorAll('dialog,[role="dialog"],[aria-modal="true"],[class*="modal" i]');
          if ([...dialogs].some(node => visible(node) && accessText.test(node.innerText || ''))) return false;
          return [...document.querySelectorAll(bodySelector)].some(node => visible(node) && (
            (node instanceof HTMLCanvasElement && node.width > 0 && node.height > 0) ||
            (node instanceof HTMLImageElement && node.complete && node.naturalWidth > 0)
          ));
        }""",
        {"viewerUrl": viewer_url, "bodySelector": body_selector, "gateSelector": gate_selector},
    )
    return readable is True and page.url == viewer_url
