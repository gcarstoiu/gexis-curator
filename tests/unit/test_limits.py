# SPDX-License-Identifier: GPL-3.0-or-later
"""One limit per host (the wiki's Architecture page, section 2; Phase 3, criterion 5)."""

import asyncio
import itertools
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from gexis_curator.limits import MAX_INTERVAL, AskedToWait, Limiter, clock_time, retry_after
from gexis_curator.outside import new_client

ServerMaker = Callable[[web.Application], Awaitable[TestServer]]


def test_retry_after_in_both_forms() -> None:
    now = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)
    assert retry_after("120") == 120.0
    assert retry_after("Tue, 15 Dec 2026 12:00:30 GMT", now) == 30.0
    assert retry_after("Tue, 15 Dec 2026 11:00:00 GMT", now) == 0.0
    assert retry_after("soon") is None
    assert retry_after("") is None
    assert retry_after(None) is None


async def grants(limiter: Limiter, host: str, count: int) -> list[float]:
    times: list[float] = []

    async def one() -> None:
        await limiter.slot(host)
        times.append(time.monotonic())

    await asyncio.gather(*(one() for _ in range(count)))
    return times


async def test_requests_to_a_host_are_spaced() -> None:
    times = await grants(Limiter({"h": 0.05}), "h", 5)
    gaps = [b - a for a, b in itertools.pairwise(times)]
    assert min(gaps) >= 0.045


async def test_hosts_have_lanes_of_their_own() -> None:
    limiter = Limiter({"a": 0.5, "b": 0.5})
    start = time.monotonic()
    await limiter.slot("a")
    await limiter.slot("b")
    assert time.monotonic() - start < 0.1


async def test_a_request_someone_waits_for_goes_first() -> None:
    limiter = Limiter({"h": 0.05})
    await limiter.slot("h")
    order: list[str] = []

    async def one(name: str, urgent: bool) -> None:
        await limiter.slot("h", urgent=urgent)
        order.append(name)

    background = [asyncio.create_task(one(name, False)) for name in ("first", "second")]
    await asyncio.sleep(0)
    await asyncio.gather(one("user", True), *background)
    assert order == ["user", "first", "second"]


async def test_a_refusal_slows_the_host_down_and_answers_narrow_it_again() -> None:
    now = [100.0]
    limiter = Limiter({"h": 1.0}, clock=lambda: now[0])
    lane = limiter.lane("h")
    limiter.answered("h", 503)
    assert (lane.interval, lane.next_at) == (2.0, 102.0)
    limiter.answered("h", 429, wait=30.0)
    assert (lane.interval, lane.next_at) == (4.0, 130.0)
    limiter.answered("h", 200)
    assert lane.interval == 1.0 + 3.0 * 0.75
    for _ in range(100):
        limiter.answered("h", 200)
    assert lane.interval == 1.0
    for _ in range(20):
        limiter.answered("h", 503)
    assert lane.interval == MAX_INTERVAL


async def test_a_host_asked_without_a_gap_gets_one_while_it_refuses(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """George's mirror, asked as fast as it answers: twice no gap was none (rc.27 findings)."""
    now = [100.0]
    limiter = Limiter({"h": 0.0}, clock=lambda: now[0])
    lane = limiter.lane("h")
    with caplog.at_level("INFO"):
        limiter.answered("h", 503)
        assert (lane.interval, lane.next_at) == (0.5, 100.5)
        limiter.answered("h", 503)
        assert lane.interval == 1.0
        for _ in range(20):
            limiter.answered("h", 200)
        assert lane.interval == 0.0
        limiter.answered("h", 0)
    assert [r.getMessage() for r in caplog.records] == [
        "h refused a request as busy (HTTP 503); it is asked once every 0.5 s for now",
        "h answers again",
        "h didn’t answer a request",
    ]


async def test_a_service_that_asks_to_wait_for_hours_isnt_waited_for(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """What needs it fails at once, saying until when, also what waited for its turn; the log
    said that it was asked every second or so, and everything stood still."""
    now = [100.0]
    limiter = Limiter({"lrclib.net": 1.0}, clock=lambda: now[0])
    await limiter.slot("lrclib.net")
    waits = asyncio.create_task(limiter.slot("lrclib.net"))
    await asyncio.sleep(0)
    with caplog.at_level("WARNING"):
        limiter.answered("lrclib.net", 429, wait=86400)
    until = clock_time(time.time() + 86400)
    with pytest.raises(AskedToWait, match=f"^LRCLIB asks to wait until {until}.$"):
        await waits
    with pytest.raises(AskedToWait):
        await limiter.slot("lrclib.net", urgent=True)
    assert [r.getMessage() for r in caplog.records] == [
        f"LRCLIB refused a request as busy (HTTP 429) and asks to wait until {until}"
    ]
    await limiter.slot("musicbrainz.org")  # any other goes on
    # Near the end of it, a request waits its turn again; after it, it leaves.
    now[0] += 86400 - 0.05
    last = asyncio.create_task(limiter.slot("lrclib.net"))
    await asyncio.sleep(0.01)
    assert not last.done() and limiter.until("lrclib.net") is None
    now[0] += 0.1
    await asyncio.wait_for(last, 5)


async def test_a_short_wait_is_kept_and_told(caplog: pytest.LogCaptureFixture) -> None:
    now = [100.0]
    limiter = Limiter({"h": 1.0}, clock=lambda: now[0])
    with caplog.at_level("WARNING"):
        limiter.answered("h", 503, wait=300)
        limiter.answered("h", 503, wait=300)
    until = clock_time(time.time() + 300)
    assert limiter.until("h") == pytest.approx(time.time() + 300, abs=1)
    assert [r.getMessage() for r in caplog.records] == [
        f"h refused a request as busy (HTTP 503) and asks to wait until {until}"
    ]
    waits = asyncio.create_task(limiter.slot("h"))
    await asyncio.sleep(0.01)
    assert not waits.done()  # it waits, as asked
    waits.cancel()


async def test_the_services_own_requests_wait_their_turn(aiohttp_server: ServerMaker) -> None:
    async def busy(_request: web.Request) -> web.Response:
        return web.Response(status=503, headers={"Retry-After": "1"})

    async def fine(_request: web.Request) -> web.Response:
        return web.Response(text="ok")

    app = web.Application()
    app.router.add_get("/busy", busy)
    app.router.add_get("/fine", fine)
    server = await aiohttp_server(app)
    limiter = Limiter({"127.0.0.1": 0.2})
    async with new_client(limiter) as client:
        start = time.monotonic()
        for _ in range(2):
            async with client.get(server.make_url("/fine")) as response:
                assert response.status == 200
        assert time.monotonic() - start >= 0.19
        async with client.get(server.make_url("/busy")) as response:
            assert response.status == 503
        refused = time.monotonic()
        async with client.get(server.make_url("/fine")):
            pass
        # Retry-After: 1 is honoured, though the doubled interval is only 0.4 s.
        assert time.monotonic() - refused >= 0.95
    assert limiter.lane("127.0.0.1").interval < 0.4


def test_dates_without_a_zone_are_read_as_utc() -> None:
    now = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)
    later = (now + timedelta(seconds=10)).strftime("%a, %d %b %Y %H:%M:%S")
    assert retry_after(later, now) == 10.0


def test_a_host_nothing_answers_three_times_in_a_row_isnt_answering() -> None:
    limiter = Limiter({"mb.test": 0.0})
    limiter.answered("mb.test", 0)
    limiter.answered("mb.test", 504)
    assert not limiter.not_answering("mb.test")
    limiter.answered("mb.test", 502)
    assert limiter.not_answering("mb.test")
    # A refusal as busy is an answer: someone is there.
    limiter.answered("mb.test", 503)
    assert not limiter.not_answering("mb.test")
    for status in (0, 0, 0):
        limiter.answered("mb.test", status)
    limiter.answered("mb.test", 200)
    assert not limiter.not_answering("mb.test") and not limiter.not_answering("nobody.test")


async def test_a_host_that_refused_for_long_is_asked_at_its_limit_at_once_when_it_answers() -> None:
    """Three others waited the 30 s its refusals had grown the gap to, one after another."""
    limiter = Limiter({"h": 0.1})
    lane = limiter.lane("h")
    first = await limiter.slot("h")
    for _ in range(12):
        limiter.answered("h", 503)
    assert limiter.busy("h") and lane.interval == MAX_INTERVAL
    others = [asyncio.create_task(limiter.slot("h")) for _ in range(3)]
    await asyncio.sleep(0.05)
    began = time.monotonic()
    limiter.answered("h", 200, token=first)
    assert not limiter.busy("h") and lane.interval == 0.1
    await asyncio.wait_for(asyncio.gather(*others), 2)
    # Each after the published limit since the one before it, and no sooner.
    assert 0.2 <= time.monotonic() - began < 1.0


async def test_one_refusal_or_two_are_no_reason_to_widen_the_gap_back_at_once() -> None:
    limiter = Limiter({"h": 1.0})
    lane = limiter.lane("h")
    limiter.answered("h", 503)
    limiter.answered("h", 503)
    assert not limiter.busy("h")
    limiter.answered("h", 200)
    assert lane.interval == 1.0 + 3.0 * 0.75
