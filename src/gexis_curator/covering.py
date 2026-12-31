# SPDX-License-Identifier: GPL-3.0-or-later
"""Finding an album's cover from the user's sources (decisions 0044, 0079, 0131).

Each source is asked in the user's order, and each picture it offers is looked at, as fresh.compare
puts it beside the one the album has: one that shows the same is the album's cover already, and
the looking stops there; one that can't be used, or is smaller, is passed over for the next
(and says the album's cover is as good as the sources' if none takes its place); the
first that passes the cover rules (applying.cover_trouble) and takes the place of the one the
album has is the cover. What a source offers is what Find a cover lists for it, so that both ways of
looking find the same covers. The picture looked at is kept, and is the one written: it isn't
fetched again. A source that can't be asked is told apart from one that has nothing."""

from __future__ import annotations

import hashlib
import logging
import os
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, NamedTuple

from . import applying, fresh, matching
from .matching import Failed
from .slots import SlotClient

log = logging.getLogger(__name__)

# Where each service's lists of covers are asked for, by MusicBrainz release or release group.
CAA = "https://coverartarchive.org/{}/{}"
FANART_ALBUMS = "https://webservice.fanart.tv/v3/music/albums/{}"
AUDIODB_ALBUM = "https://www.theaudiodb.com/api/v2/json/lookup/album_mb/{}"
NAMES = {"caa": "Cover Art Archive", "fanart": "fanart.tv", "theaudiodb": "TheAudioDB"}
# Where the pictures of the Cover Art Archive are served, as its own lists name them.
CAA_HOSTS = ("coverartarchive.org", "archive.org")
# How many of fanart.tv's covers are looked at, the best liked first.
FANART_MOST = 3
# A release's cover is looked at no further than this far: the album's release group may have
# a larger one only where the release's shorter side is under GROUP_OVER pixels, and then it
# takes its place where it has this many times the pixels.
GROUP_OVER = 1000
GROUP_LARGER = 1.25
# A service is asked this often for one thing: a second time where it was busy or silent.
TIMES = 2
BUSY = (429, 500, 502, 503, 504)
AGAIN = (500, 502, 503, 504)
# The largest picture taken, in bytes.
LARGEST = 40_000_000
# What was looked at is kept here, beside what refreshes came to, until it is written.
STAGED = "staged"


class Away(NamedTuple):
    """A source that couldn't be asked: which, what happened, and what helps."""

    source: str
    name: str
    said: str
    help: str

    def text(self) -> str:
        return f"{self.said} {self.help}"


class Unasked(Failed):
    """A service didn't answer: not that it has nothing."""

    def __init__(self, away: Away) -> None:
        super().__init__(away.said)
        self.away = away


def _away(source: str, status: int | None) -> Away:
    """What went wrong with a service, from its status; None: it didn't answer at all."""
    name = NAMES[source]
    if status is None:
        return Away(source, name, f"{name} couldn’t be reached.", "Ask again later.")
    if status in (401, 403):
        return Away(
            source, name, f"{name} refused its key.", "Check it in Settings → Services and keys."
        )
    if status in BUSY:
        return Away(source, name, f"{name} was busy.", "Ask again later.")
    return Away(source, name, f"{name} answered with an error (HTTP {status}).", "Ask again later.")


def ask(
    source: str, url: str, headers: Mapping[str, str] | None = None, timeout: int = 30
) -> Any | None:
    """A service's answer, or None where it has nothing (404). A busy or silent one is asked
    once more, as every request is, in its turn (matching.install_hook); one that refuses its
    key, or fails again, is Unasked."""
    away = _away(source, None)
    for _ in range(TIMES):
        try:
            response = matching._session().get(
                url, timeout=timeout, headers=dict(headers) if headers else None
            )
        except OSError:
            away = _away(source, None)
            continue
        status = int(response.status_code)
        if status == 200:
            return response
        if status == 404:
            return None
        away = _away(source, status)
        if status in (401, 403) and headers:
            break
        if status not in AGAIN:
            break
    raise Unasked(away)


def _json(source: str, url: str, headers: Mapping[str, str] | None = None) -> Any:
    response = ask(source, url, headers)
    if response is None:
        return None
    try:
        return response.json()
    except ValueError:
        name = NAMES[source]
        raise Unasked(
            Away(source, name, f"{name} gave an answer the curator can’t read.", "Ask again later.")
        ) from None


def _on(url: str, hosts: Sequence[str]) -> bool:
    if not url.startswith("https://"):
        return False
    host = url.split("/")[2].lower()
    return any(host == h or host.endswith("." + h) for h in hosts)


def _picture(source: str, url: str) -> bytes | None:
    """The picture at an address on its service's own hosts; None where it isn't there."""
    hosts = CAA_HOSTS if source == "caa" else applying.COVER_HOSTS
    if not _on(url, hosts):
        return None
    response = ask(source, url, timeout=60)
    if response is None or len(response.content) > LARGEST:
        return None
    return bytes(response.content)


# What each service offers ------------------------------------------------------------------


def _caa(kind: str, of: str) -> Iterator[tuple[list[str], str]]:
    """The front covers the Archive lists for a release or release group: the addresses of
    each, its 1,200 and 500 pixel ones and the original, and its small one."""
    answer = _json("caa", CAA.format(kind, of), {"Accept": "application/json"})
    for image in (answer or {}).get("images") or []:
        if not image.get("front"):
            continue
        thumbs = image.get("thumbnails") or {}
        urls = [thumbs.get("1200"), thumbs.get("large") or thumbs.get("500"), image.get("image")]
        small = str(thumbs.get("250") or thumbs.get("small") or "")
        yield [str(u).replace("http://", "https://", 1) for u in urls if u], small


def _fanart(group: str, key: str) -> Iterator[tuple[list[str], str]]:
    answer = _json("fanart", FANART_ALBUMS.format(group), {"api-key": key})
    covers = (((answer or {}).get("albums") or {}).get(group) or {}).get("albumcover") or []
    for cover in sorted(covers, key=lambda c: -int(c.get("likes") or 0))[:FANART_MOST]:
        if cover.get("url"):
            yield [str(cover["url"])], ""


def _audiodb(group: str, key: str) -> Iterator[tuple[list[str], str]]:
    answer = _json("theaudiodb", AUDIODB_ALBUM.format(group), {"X-API-KEY": key})
    found = (answer or {}).get("lookup") or []
    if found and isinstance(found[0], dict) and found[0].get("strAlbumThumb"):
        yield [str(found[0]["strAlbumThumb"])], ""


# What looking came to ----------------------------------------------------------------------


class Taken(NamedTuple):
    source: str
    url: str
    small: str
    data: bytes


@dataclass
class Choice:
    """What looking through the sources came to for one album. cover: the one taken, as a
    chosen cover is kept (applying.fetch_cover); data: its picture. Otherwise unused: what
    was found and fails the rules, each with its service; same: something that passes but is
    no better than the album's own, or is it; away: the services that couldn't be asked."""

    cover: dict[str, str] | None = None
    data: bytes | None = None
    unused: list[str] = field(default_factory=list)
    same: bool = False
    # What was found is smaller than the album's own cover, which stays for that.
    larger: bool = False
    away: list[Away] = field(default_factory=list)

    def outcome(self) -> str:
        """found, away (what helps is asking again), same, unused or none."""
        if self.cover is not None:
            return "found"
        if self.away:
            return "away"
        return "same" if self.same else "unused" if self.unused else "none"

    def holds(self) -> bool:
        """Whether the album's own cover stays: nothing found takes its place, because it is as
        good or better, and nothing found fails the rules or couldn't be asked."""
        return self.same and not self.unused and not self.away

    def why(self) -> str:
        """In words, for a cover not found."""
        kind = self.outcome()
        if kind == "away":
            return " ".join(dict.fromkeys(a.text() for a in self.away))
        if kind == "same":
            return "Your cover sources have none that takes the place of the one it has."
        if kind == "unused":
            return "Found, and not used: " + "; ".join(dict.fromkeys(self.unused)) + "."
        return "None of your cover sources has one for it."


class _Look:
    """One album's looking: what it has, and what each picture looked at came to."""

    def __init__(self, there: bytes | None) -> None:
        self.there = there
        self.unused: list[str] = []
        self.same = False
        self.larger = False
        self.stopped = False

    def takes(self, source: str, data: bytes) -> bool:
        """Whether a picture passes the rules and takes the place of the one there is. One that
        shows the same as it is the album's cover already: nothing after it is looked at (same)."""
        trouble = applying.cover_trouble(data)
        if trouble:
            self.unused.append(f"{NAMES[source]}: {trouble}")
            return False
        kind = fresh.compare(self.there, data)
        if kind in (fresh.UNLIKE, fresh.LARGER_ONE):
            return True
        self.same = True
        self.larger = kind == fresh.SMALLER and bool(fresh.pixels(data))
        self.stopped = kind == fresh.SAME
        return False

    def group_over(self, release: Taken, group: Taken) -> bool:
        """Whether a group's cover has the pixels to take the place of the release's: a quarter
        more than it, and than the one there where that shows the release's."""
        need = GROUP_LARGER * fresh.pixels(release.data)
        if self.there and fresh.shows_the_same(self.there, release.data):
            need = max(need, GROUP_LARGER * fresh.pixels(self.there))
        return fresh.pixels(group.data) >= need

    def first(self, source: str, offers: Iterator[tuple[list[str], str]]) -> Taken | None:
        """The first picture of those offered that is taken. Where an address has nothing, the
        offer's next is tried; one that was fetched is judged alone."""
        for urls, small in offers:
            for url in urls:
                data = _picture(source, url)
                if data is None:
                    continue
                if self.takes(source, data):
                    return Taken(source, url, small or url, data)
                if self.stopped:
                    return None
                break
        return None


def _shorter(data: bytes) -> int:
    size = applying.dimensions(data)
    return min(size) if size else 0


def _caa_cover(album: Mapping[str, Any], look: _Look) -> Taken | None:
    """The release's front cover, and where it gave nothing usable or is under 1,000 pixels the
    group's, if that has a quarter more pixels than the release's, and than the one there is
    where that shows the release's. A picture that shows the same as the one there is ends the
    looking: it is the album's cover already."""
    best = look.first("caa", _caa("release", album["release"])) if album.get("release") else None
    if look.stopped:
        return None
    group = album.get("release_group")
    if group and (best is None or _shorter(best.data) < GROUP_OVER):
        try:
            again = look.first("caa", _caa("release-group", group))
        except Unasked:
            # What the release gave is used; with none, the service couldn't be asked.
            if best is None:
                raise
            return best
        if look.stopped:
            return None
        if again is not None and (best is None or look.group_over(best, again)):
            best = again
    return best


def choose_cover(
    album: Mapping[str, Any], params: Mapping[str, Any], there: bytes | None = None
) -> Choice:
    """The album's cover from the first source in the user's order that has one that takes the
    place of the one it has (there). Cover Art Archive: by its MusicBrainz release, then its
    release group; fanart.tv and TheAudioDB by release group, each only with its key.

    A source that can't be asked: with no cover there the next is asked, and it is said which
    couldn't be where none gives one; with one there, nothing further down takes its place (it
    may be a higher one's, decision 0131), so it stops there."""
    keys = params.get("keys") or {}
    look = _Look(there)
    away: list[Away] = []
    got: Taken | None = None
    for source in params.get("cover_order") or ["caa"]:
        group = album.get("release_group")
        try:
            if (
                source == "caa"
                and album.get("source", matching.MUSICBRAINZ) == matching.MUSICBRAINZ
            ):
                if album.get("release") or group:
                    got = _caa_cover(album, look)
            elif source == "fanart" and keys.get("fanart") and group:
                got = look.first(source, _fanart(str(group), str(keys["fanart"])))
            elif source == "theaudiodb" and keys.get("theaudiodb") and group:
                got = look.first(source, _audiodb(str(group), str(keys["theaudiodb"])))
        except Unasked as error:
            away.append(error.away)
            if there is not None:
                break
            continue
        if got is not None or look.stopped:
            break
    choice = Choice(unused=look.unused, same=look.same, larger=look.larger, away=away)
    if got is None:
        return choice
    choice.data = got.data
    choice.cover = {
        "source": got.source,
        "url": got.url,
        "thumbnail": got.small,
        **({"release": str(album["release"])} if album.get("release") else {}),
    }
    return choice


# Kept for the write ------------------------------------------------------------------------


def stage(choice: Choice, folder: str | None) -> None:
    """The picture taken is kept, and named in the cover, for fetch_cover to write: it was
    looked at, and is what is written."""
    if choice.cover is None or choice.data is None:
        return
    choice.cover["direct"] = "yes"
    if not folder:
        return
    name = hashlib.sha256(choice.data).hexdigest()
    path = Path(folder)
    try:
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
        part = path / f".{name}.{os.getpid()}"
        part.write_bytes(choice.data)
        part.replace(path / name)
    except OSError as error:
        log.warning("A cover looked at can't be kept in %s: %s", folder, error)
        return
    choice.cover["staged"] = str(path / name)


def staged(chosen: Mapping[str, Any] | None) -> bytes | None:
    """What was kept of a cover chosen, if it is there still and is what its name says."""
    where = str((chosen or {}).get("staged") or "")
    if not where:
        return None
    path = Path(where)
    try:
        data = path.read_bytes()
    except OSError:
        return None
    return data if hashlib.sha256(data).hexdigest() == path.name else None


def prepare(slots: SlotClient | None, user_agent: str) -> None:
    """Every request of this worker waits its turn for its host, and names the curator, before
    the first is sent."""
    if slots is not None:
        matching.install_hook(slots, user_agent)
