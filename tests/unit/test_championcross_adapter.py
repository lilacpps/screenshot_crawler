from __future__ import annotations

import pytest

from screenshot_crawler.core.errors import UnknownPageStateError
from screenshot_crawler.site_adapters.championcross.adapter import (
    MAX_VIEWER_WRAPPERS,
    _parse_snapshot,
)


def test_viewer_wrapper_count_has_a_hard_upper_bound() -> None:
    raw = {
        "rootCount": 1,
        "presentation": "spread",
        "wrapperCount": 1,
        "pagesListCount": 1,
        "pagesDirect": True,
        "seekCount": 1,
        "seekType": "range",
        "currentCount": 1,
        "totalCount": 1,
        "modeLastPage": False,
        "rootModes": ["mode-h", "mode-dir-rtl", "mode-nav-dir-rtl", "mode-spread", "mode-pc"],
        "slots": [None] * (MAX_VIEWER_WRAPPERS + 1),
        "viewportWidth": 800,
        "viewportHeight": 600,
    }

    with pytest.raises(UnknownPageStateError, match="page count or viewport"):
        _parse_snapshot(raw)
