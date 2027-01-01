# SPDX-License-Identifier: GPL-3.0-or-later
"""One limit per outside host, for every request the curator sends
(the wiki's Architecture page, section 2; Phase 3, criterion 5).

Each host has a lane: requests wait their turn, one per interval, and a
request the user is waiting for goes ahead of background ones. A refusal
(HTTP 429 or 503) widens the host's interval for everyone and honours
Retry-After; answers that aren't refusals narrow it again, a quarter of the
way back to the published limit each time. Where a host asks to wait for longer
than a job should stand still, each request to it fails at once until then.
"""

from __future__ import annotations

import asyncio
import heapq
import itertools
import logging
import re
import time
from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

from aiohttp import (
    ClientError,
    ClientHandlerType,
    ClientMiddlewareType,
    ClientRequest,
    ClientResponse,
)

# Seconds between requests to each host, from the limits in the wiki's Architecture page:
# MusicBrainz's default gap is the setting confirmed by George on 14 December 2026
# (the wiki's Settings page); AcoustID allows 3 requests a second; the Cover Art Archive
# and the archive.org hosts it redirects to state no limit, so 1 a second each.
INTERVALS: Mapping[str, float] = {
    "musicbrainz.org": 2.0,
    "api.acoustid.org": 1 / 3,
    "coverartarchive.org": 1.0,
    # Wikimedia allows 200 requests a minute to a client naming itself and a contact in
    # its User-Agent (mediawiki.org, Wikimedia APIs/Rate limits, read by the S7 research,
    # 16 December 2026). fanart.tv and TheAudioDB's paid keys publish no limit, or 100 a
    # minute (theaudiodb.com/free_music_api): 1 a second each.
    "www.wikidata.org": 0.3,
    "commons.wikimedia.org": 0.3,
    "upload.wikimedia.org": 0.3,
    "en.wikipedia.org": 0.3,
    "webservice.fanart.tv": 1.0,
    "www.theaudiodb.com": 1.0,
    # MTG publishes no limit for its models' downloads (Phase 16); its server sent 18 MB in
    # 1.2 s on 17 December 2026, so 22 files a second apart took 22 s: four a second.
    "essentia.upf.edu": 0.25,
    # LRCLIB asks for one request at a time and gives an identified client about 90 a minute
    # (its docs, 17 December 2026; decision 0049).
    "lrclib.net": 0.7,
    "api.pwnedpasswords.com": 1.0,
    # Discogs' plugin asks for its 60 a minute; asked once a second it still refused some
    # (George's log of 29 December 2026), so a little less.
    "api.discogs.com": 1.1,
}
# Any other host, including each archive.org image host.
DEFAULT_INTERVAL = 1.0
# A host that keeps refusing is still asked every 30 seconds, as the approved design says
# of MusicBrainz when busy, and as Phase 0 resent (Finding 004).
MAX_INTERVAL = 30.0
# The first gap for a host asked without any, a MusicBrainz mirror, once it refuses: none
# doubled is none, and a busy mirror was asked again at once (rc.27 findings).
STEP = 0.5
REFUSALS = frozenset({429, 503})
# A host that asks to wait for longer than this (seconds) isn't waited for.
TOO_LONG = 15 * 60.0
# A wait shorter than this (seconds) is no time of day to say.
WORTH_SAYING = 60.0
# How many requests in a row to a host that nothing answered (no answer in time, or no one
# there) make it one that isn't answering.
SILENT = 3
# What answers for a host that nothing answers: nothing came, or the proxy in front of it says
# the server behind didn't.
UNANSWERED = frozenset({0, 502, 504})
# How long (seconds) a request may be out before what asked for it says it waits for the
# service, and before it says the service isn't answering: a look-up that takes its time on
# a big album is slow, one that takes this long on anything is not heard from.
ASKED_AFTER = 10.0
NO_ANSWER_AFTER = 20.0
# Or how many requests in a row it takes to say so, as a request given up on after ten seconds
# is never out for as long as that.
ASKED_NONE = 1
NO_ANSWER_NONE = 2

log = logging.getLogger(__name__)

# How the log and the diagnostics name each host (decision 0061); other hosts by name.
NAMES: Mapping[str, str] = {
    "musicbrainz.org": "MusicBrainz",
    "api.acoustid.org": "AcoustID",
    "coverartarchive.org": "Cover Art Archive",
    "www.wikidata.org": "Wikidata",
    "commons.wikimedia.org": "Wikimedia Commons",
    "upload.wikimedia.org": "Wikimedia Commons",
    "en.wikipedia.org": "Wikipedia",
    "webservice.fanart.tv": "fanart.tv",
    "www.theaudiodb.com": "TheAudioDB",
    "essentia.upf.edu": "Essentia's models",
    "lrclib.net": "LRCLIB",
    "api.pwnedpasswords.com": "Have I Been Pwned",
    "api.discogs.com": "Discogs",
}


# The other hosts of the services the curator and its plugins ask, known to everyone; any
# other is a server of the user's own.
PUBLIC = (
    *NAMES,
    "archive.org",
    "fanart.tv",
    "theaudiodb.com",
    "wikimedia.org",
    "discogs.com",
    "github.com",
    "githubusercontent.com",
    "search.brave.com",
)


def own(host: str) -> bool:
    """Whether a host is a server of the user's own, by its name; one asked by its address is
    blanked as any address is."""
    named_so = not re.fullmatch(r"[\d.]+|\[?[0-9a-fA-F:]+\]?", host)
    return named_so and not any(host == p or host.endswith(f".{p}") for p in PUBLIC)


# The servers of the user's own that are named for what they are, by host (mirror.py).
MINE: dict[str, str] = {}


def named(host: str) -> str:
    """A host as the screens call it: never an address."""
    if host == "archive.org" or host.endswith(".archive.org"):
        return "Cover Art Archive"
    if host in MINE:
        return MINE[host]
    if host in NAMES:
        return NAMES[host]
    # An address says nothing to the user; a name does.
    return (
        host
        if own(host) or any(host == p or host.endswith(f".{p}") for p in PUBLIC)
        else "A server"
    )


class AskedToWait(ClientError):
    """A service asks to be left alone for longer than a job should wait: who, and until when,
    as the reason what needed it failed."""


def clock_time(when: float) -> str:
    """A time today as 14:20, another day's with its date; by the server's clock."""
    try:
        at = datetime.fromtimestamp(when).astimezone()
    except OverflowError, OSError, ValueError:
        return "much later"
    today = datetime.now().astimezone().date()
    return f"{at:%H:%M}" if at.date() == today else f"{at.day} {at:%B, %H:%M}"


def result_of(status: int) -> str:
    """An answer as the diagnostics name it: ok, busy, refused, or unreachable."""
    if status == 0:
        return "unreachable"
    if status in REFUSALS:
        return "busy"
    if status in (401, 403) or status >= 500:
        return "refused"
    return "ok"


# The longest a service may ask to wait: what asks for more (a number of thirteen digits) is
# not a time anyone can mean, and none can be shown as a clock time.
LONGEST_WAIT = 30 * 86400.0


def retry_after(value: str | None, now: datetime | None = None) -> float | None:
    """Retry-After in seconds, from either of its two forms, at most LONGEST_WAIT; None if
    absent or unreadable."""
    if not value:
        return None
    value = value.strip()
    if value.isascii() and value.isdigit():
        return min(float(value), LONGEST_WAIT)
    try:
        when = parsedate_to_datetime(value)
    except TypeError, ValueError:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC)
    return min(max(0.0, (when - (now or datetime.now(UTC))).total_seconds()), LONGEST_WAIT)


@dataclass
class _Lane:
    base: float
    interval: float
    next_at: float = 0.0
    # (0 for a request someone waits for, 1 for background; arrival order; its turn)
    waiting: list[tuple[int, int, asyncio.Future[None]]] = field(default_factory=list)
    runner: asyncio.Task[None] | None = None
    # When the host last refused a request as busy, by the limiter's clock; and until when it
    # asked not to be asked again.
    refused_at: float | None = None
    asked_until: float = 0.0
    # The time last told to the log (seconds since the epoch).
    said: float | None = None
    # Its last answer, for the diagnostics (decision 0061): when (seconds since the epoch),
    # its HTTP status (0: none came), and what it came to.
    last_at: float | None = None
    last_status: int | None = None
    result: str = "ok"
    # How many requests in a row nothing answered, and how many in a row were refused as busy.
    silent: int = 0
    refusing: int = 0
    # When the last turn was given, by the limiter's clock.
    granted_at: float = float("-inf")
    # The requests that left and have no answer yet: token -> (job, when it left).
    out: dict[int, tuple[int | None, float]] = field(default_factory=dict)
    # Who waits for a turn here, by job (None: a request outside any job), and how many.
    waiters: dict[int | None, int] = field(default_factory=dict)


class Limiter:
    def __init__(
        self,
        intervals: Mapping[str, float] = INTERVALS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.intervals = dict(intervals)
        # Limits plugins ask for, for hosts they name (the wiki's Plugin contract page).
        self.asked: dict[str, float] = {}
        # How hosts of the user's own are named, such as a MusicBrainz mirror (mirror.py).
        self.names: dict[str, str] = {}
        self.clock = clock
        self.lanes: dict[str, _Lane] = {}
        self._order = itertools.count()

    def base(self, host: str) -> float:
        known, asked = self.intervals.get(host), self.asked.get(host)
        if known is not None and asked is not None:
            return max(known, asked)  # the lower rate of the two
        return asked if asked is not None else (known if known is not None else DEFAULT_INTERVAL)

    def at_most(self, host: str, interval: float) -> None:
        """A plugin's own limit for a host it names: the lower rate of that and any
        limit the curator already knows applies."""
        self.asked[host] = interval
        lane = self.lanes.get(host)
        if lane is not None:
            lane.base = self.base(host)
            lane.interval = max(lane.interval, lane.base)

    def lane(self, host: str) -> _Lane:
        if host not in self.lanes:
            base = self.base(host)
            self.lanes[host] = _Lane(base=base, interval=base)
        return self.lanes[host]

    def until(self, host: str) -> float | None:
        """Until when a host asked to wait, in seconds since the epoch; None once that is over,
        or less than a minute away, and where it didn't say."""
        lane = self.lanes.get(host)
        left = lane.asked_until - self.clock() if lane is not None else 0
        return time.time() + left if left > WORTH_SAYING else None

    def _asked_to_wait(self, host: str) -> AskedToWait | None:
        until = self.until(host)
        if until is None or until - time.time() <= TOO_LONG:
            return None
        name = self.names.get(host) or named(host)
        return AskedToWait(f"{name} asks to wait until {clock_time(until)}.")

    async def slot(self, host: str, *, urgent: bool = False, job: int | None = None) -> int:
        """Wait until a request to this host may leave; the token to give with its answer.
        job: the job it is for, so that what the job waits for is known while its unit runs."""
        lane = self.lane(host)
        if (too_long := self._asked_to_wait(host)) is not None:
            raise too_long
        turn: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        heapq.heappush(lane.waiting, (0 if urgent else 1, next(self._order), turn))
        if lane.runner is None or lane.runner.done():
            lane.runner = asyncio.create_task(self._run(lane))
        lane.waiters[job] = lane.waiters.get(job, 0) + 1
        try:
            await turn
        finally:
            lane.waiters[job] -= 1
            if not lane.waiters[job]:
                del lane.waiters[job]
        token = next(self._order)
        lane.out[token] = (job, self.clock())
        return token

    def dropped(self, host: str, token: int | None) -> None:
        """A request that will not be answered, as its worker ended."""
        if token is not None and (lane := self.lanes.get(host)) is not None:
            lane.out.pop(token, None)

    def out_for(self, job: int) -> dict[str, float]:
        """How long the oldest request of a job's unit has been out, per host, as they are named."""
        now, out = self.clock(), {}
        for host, lane in self.lanes.items():
            if ages := [now - at for who, at in lane.out.values() if who == job]:
                out[self.names.get(host) or named(host)] = max(ages)
        return out

    def waiting_for(self, job: int, hosts: Collection[str] = ()) -> list[str]:
        """The hosts a job's unit waits for its turn at now, as they are named; and, of those it
        needs (hosts), the ones that were asked and haven't answered for a while."""
        names = [
            self.names.get(host) or named(host)
            for host, lane in self.lanes.items()
            if lane.waiters.get(job)
        ]
        for name in self._quiet(job, hosts, ASKED_AFTER, ASKED_NONE):
            if name not in names:
                names.append(name)
        return names

    def silent_for(self, job: int, hosts: Collection[str] = ()) -> list[str]:
        """The services a job's unit asked, or needs (hosts), and nothing has come of for as
        long as it takes to say that none will: as they are named."""
        return self._quiet(job, hosts, NO_ANSWER_AFTER, NO_ANSWER_NONE)

    def _quiet(self, job: int, hosts: Collection[str], after: float, times: int) -> list[str]:
        """Those a request of the job has been out to for so long, or that gave no answer to
        so many in a row."""
        names = [n for n, age in self.out_for(job).items() if age >= after]
        for host in hosts:
            lane = self.lanes.get(host)
            name = self.names.get(host) or named(host)
            if lane is not None and lane.silent >= times and name not in names:
                names.append(name)
        return names

    async def _run(self, lane: _Lane) -> None:
        while lane.waiting:
            wait = lane.next_at - self.clock()
            if wait > 0:
                await asyncio.sleep(wait)
                continue
            _, _, turn = heapq.heappop(lane.waiting)
            if turn.done():  # given up while waiting
                continue
            turn.set_result(None)
            lane.granted_at = self.clock()
            lane.next_at = lane.granted_at + lane.interval

    def answered(
        self,
        host: str,
        status: int,
        wait: float | None = None,
        took: float | None = None,
        waited: float | None = None,
        token: int | None = None,
    ) -> None:
        """What the host answered; a refusal slows every request to it. took: how long the
        request took; waited: how long it waited for its turn; token: the one its turn gave."""
        lane = self.lane(host)
        self.dropped(host, token)
        was_busy = lane.refusing >= SILENT
        lane.silent = lane.silent + 1 if status in UNANSWERED else 0
        lane.refusing = lane.refusing + 1 if status in REFUSALS else 0
        if status in REFUSALS:
            lane.refused_at = self.clock()
            lane.interval = min(MAX_INTERVAL, max(lane.base, lane.interval * 2 or STEP))
            lane.next_at = max(lane.next_at, self.clock() + max(lane.interval, wait or 0.0))
            if wait and wait > lane.interval:
                lane.asked_until = self.clock() + wait
                if (too_long := self._asked_to_wait(host)) is not None:
                    # Those that wait for their turn already fail like the next ones.
                    turns, lane.waiting = lane.waiting, []
                    for _, _, turn in turns:
                        if not turn.done():
                            turn.set_exception(too_long)
        else:
            narrowed = lane.base + (lane.interval - lane.base) * 0.75
            # Back at the published limit once within 1% of it, or a hundredth of a second.
            near = max(lane.base * 0.01, 0.01)
            lane.interval = lane.base if narrowed - lane.base < near else narrowed
            if was_busy and status not in UNANSWERED:
                # The first good answer of a host that refused for long: it is back. Asked again
                # at its published limit at once, not after the gap its refusals had grown to;
                # nothing leaves sooner than that limit after the last request.
                lane.interval = lane.base
                lane.next_at = min(lane.next_at, lane.granted_at + lane.base)
                self._hurry(lane)
        self._said(host, lane, status, took, waited)

    def _hurry(self, lane: _Lane) -> None:
        """Those that wait for a turn are looked at again: the next may leave sooner."""
        if lane.waiting and lane.runner is not None and not lane.runner.done():
            lane.runner.cancel()
            lane.runner = asyncio.create_task(self._run(lane))

    def _said(
        self, host: str, lane: _Lane, status: int, took: float | None, waited: float | None
    ) -> None:
        """Each answer at Debug; a service turning busy, unreachable or refusing as a
        Warning, and answering again as Info: once each, not for every request."""
        name = self.names.get(host) or named(host)
        if log.isEnabledFor(logging.DEBUG):
            log.debug(
                "%s answered %s%s%s",
                name,
                status or "nothing",
                f" in {took:.1f} s" if took is not None else "",
                f", after waiting {waited:.1f} s for its turn" if waited else "",
            )
        result = result_of(status)
        lane.last_at, lane.last_status = time.time(), status
        until = self.until(host) if result == "busy" else None
        if until is not None and (lane.said is None or abs(until - lane.said) > 5):
            lane.said, lane.result = until, result
            log.warning(
                "%s refused a request as busy (HTTP %d) and asks to wait until %s",
                name,
                status,
                clock_time(until),
            )
            return
        if result == lane.result:
            return
        if result == "busy":
            log.warning(
                "%s refused a request as busy (HTTP %d); it is asked once every %g s for now",
                name,
                status,
                round(lane.interval, 1),
            )
        elif result == "unreachable":
            log.warning("%s didn’t answer a request", name)
        elif result == "refused":
            log.warning("%s refused a request (HTTP %d)", name, status)
        else:
            log.info("%s answers again", name)
        lane.result = result

    def not_answering(self, host: str) -> bool:
        """Whether the host's last requests were all unanswered: it is down, or too slow to
        be waited for. One answer of any kind ends it."""
        lane = self.lanes.get(host)
        return lane is not None and lane.silent >= SILENT

    def busy(self, host: str) -> bool:
        """Whether the host's last requests were all refused as busy: it is there, and keeps
        saying no. One other answer ends it."""
        lane = self.lanes.get(host)
        return lane is not None and lane.refusing >= SILENT

    def refused_lately(self, host: str, within: float = MAX_INTERVAL) -> bool:
        """Whether the host refused a request as busy within the longest wait it is given."""
        lane = self.lanes.get(host)
        return bool(
            lane and lane.refused_at is not None and self.clock() - lane.refused_at < within
        )

    def through(self) -> ClientMiddlewareType:
        """A client middleware: the service's own requests take their turn too.
        Someone is waiting for each of them, so they go ahead of background work."""

        async def middleware(request: ClientRequest, handler: ClientHandlerType) -> ClientResponse:
            host = request.url.host or ""
            began = time.monotonic()
            token = await self.slot(host, urgent=True)
            waited, sent = time.monotonic() - began, time.monotonic()
            try:
                response = await handler(request)
            except Exception:
                self.answered(host, 0, None, time.monotonic() - sent, waited, token)
                raise
            except BaseException:  # cancelled: no answer will come
                self.dropped(host, token)
                raise
            self.answered(
                host,
                response.status,
                retry_after(response.headers.get("Retry-After")),
                time.monotonic() - sent,
                waited,
                token,
            )
            return response

        return middleware
