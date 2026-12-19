from __future__ import annotations

import asyncio
import time
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest

from screenshot_crawler.core.errors import UnknownPageStateError
from screenshot_crawler.site_adapters.championcross.access import wait_for_navigation_armed
from screenshot_crawler.site_adapters.championcross.adapter import (
    MAX_VIEWER_WRAPPERS,
    _ChampioncrossNavigationGuard,
    _parse_snapshot,
)


@pytest.mark.parametrize("resource", ["work_ticket", "premium_ticket", "both"])
@pytest.mark.parametrize(
    ("shape", "expected_reason"),
    [
        ("same_like", None),
        ("wrong_episode_like", "off_target_episode_api"),
        ("like_post", "unexpected_write"),
    ],
)
async def test_ticket_guard_aborts_only_exact_current_episode_like_get(
    resource: str, shape: str, expected_reason: str | None
) -> None:
    page = SimpleNamespace(main_frame=object(), on=lambda *_args: None)
    guard = _ChampioncrossNavigationGuard(page)
    if resource in {"work_ticket", "both"}:
        guard.configure_work_ticket(
            episode_id="9be2fa7797f29",
            work_id="e1aa05ff39ede",
            observer=None,
        )
    if resource in {"premium_ticket", "both"}:
        guard.configure_premium_ticket(
            episode_id="9be2fa7797f29",
            work_id="e1aa05ff39ede",
            observer=None,
        )
    if resource == "both" and shape == "same_like":
        expected_reason = "off_target_episode_api"

    target_id = "9be2fa7797f29"
    if shape == "wrong_episode_like":
        target_id = "1111111111111"
    request = SimpleNamespace(
        method="POST" if shape == "like_post" else "GET",
        resource_type="fetch",
        is_navigation_request=lambda: False,
        frame=page.main_frame,
        url=f"https://championcross.jp/api/episodes/{target_id}/like?source=viewer",
        headers={},
        post_data="{}",
        post_data_json={},
    )

    class Route:
        def __init__(self) -> None:
            self.request = request
            self.aborted = False

        async def abort(self) -> None:
            self.aborted = True

    route = Route()
    await guard(route)

    assert route.aborted is True
    assert guard.violation is (expected_reason is not None)
    assert guard.reason == expected_reason
    assert guard.work_ticket_dispatched is False
    assert guard.premium_ticket_dispatched is False


async def test_navigation_arm_wait_propagates_task_failure_after_event_is_set() -> None:
    armed = asyncio.Event()

    async def fail_after_arm():
        armed.set()
        raise RuntimeError("registration failed")

    task = asyncio.create_task(fail_after_arm())
    await asyncio.sleep(0)

    with pytest.raises(RuntimeError, match="registration failed"):
        await wait_for_navigation_armed(
            armed,
            task,
            deadline=asyncio.get_running_loop().time() + 1,
        )


async def test_navigation_arm_wait_rejects_arm_after_absolute_deadline() -> None:
    armed = asyncio.Event()

    async def arm_late_after_blocking_loop_turn():
        # Model a browser callback which cannot report that expect_navigation
        # was installed until after the consuming lease has expired.
        time.sleep(0.02)  # noqa: ASYNC251 - model an event-loop callback arriving late
        armed.set()
        await asyncio.Event().wait()

    task = asyncio.create_task(arm_late_after_blocking_loop_turn())
    with pytest.raises(UnknownPageStateError, match="missed its deadline"):
        await wait_for_navigation_armed(
            armed,
            task,
            deadline=asyncio.get_running_loop().time() + 0.005,
        )
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


@pytest.mark.parametrize("resource", ["work_ticket", "premium_ticket"])
async def test_expired_checkout_lease_cannot_accept_late_dispatch(resource: str) -> None:
    page = SimpleNamespace(main_frame=object(), on=lambda *_args: None)
    guard = _ChampioncrossNavigationGuard(page)
    if resource == "work_ticket":
        guard.configure_work_ticket(
            episode_id="9be2fa7797f29",
            work_id="e1aa05ff39ede",
            observer=None,
        )
        guard.arm_work_ticket_checkout()
        guard.work_ticket_armed = True
        guard.work_ticket_reload_deadline = asyncio.get_running_loop().time() - 0.001
        post_data = '{"articleIds":["9be2fa7797f29"]}'
        request = SimpleNamespace(
            method="POST",
            resource_type="fetch",
            is_navigation_request=lambda: False,
            frame=page.main_frame,
            url="https://championcross.jp/api/checkout/rental",
            headers={"content-type": "text/plain;charset=UTF-8"},
            post_data=post_data,
        )
        accepted = guard._exact_work_ticket_checkout(request, urlsplit(request.url))
    else:
        guard.configure_premium_ticket(
            episode_id="9be2fa7797f29",
            work_id="e1aa05ff39ede",
            observer=None,
        )
        guard.arm_premium_ticket_checkout()
        guard.premium_ticket_armed = True
        guard.premium_ticket_checkout_deadline = asyncio.get_running_loop().time() - 0.001
        request = SimpleNamespace(
            method="POST",
            resource_type="fetch",
            is_navigation_request=lambda: False,
            frame=page.main_frame,
            url="https://championcross.jp/api/checkout/rental",
            headers={"content-type": "text/plain;charset=UTF-8"},
            post_data_json={
                "articleIds": ["9be2fa7797f29"],
                "amount": 0,
                "ticketCount": 1,
            },
        )
        accepted = guard._exact_premium_ticket_checkout(request, urlsplit(request.url))

    assert accepted is False
    assert guard.work_ticket_dispatched is False
    assert guard.premium_ticket_dispatched is False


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
