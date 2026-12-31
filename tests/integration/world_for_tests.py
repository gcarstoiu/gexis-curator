# SPDX-License-Identifier: GPL-3.0-or-later
"""Stand-ins for every outside service the curator's workers ask, answering as each did when
it was checked: by address, also with the refusals real ones give, such as the Cover Art
Archive's HTTP 400 for a release that is no MusicBrainz ID. The workers run the curator's own
code; only what goes out over the network is answered here. An address no stand-in knows is a
failure of the test: nothing is ever asked for real.

What the services know, and where what they were asked is noted, is in the folder that the
CURATOR_TEST_WORLD variable names, which the worker processes inherit."""

from __future__ import annotations

import io
import json
import os
import re
import uuid
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

from gexis_curator import jobs
from gexis_curator.slots import SlotClient

WORLD = "CURATOR_TEST_WORLD"
UUID = re.compile(r"^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$")


def ident(name: str) -> str:
    """The MusicBrainz ID a name has in this world, the same each time."""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, name))


def picture(name: str, side: int = 600) -> bytes:
    """A JPEG in a colour of its own."""
    from PIL import Image

    colour = tuple(uuid.uuid5(uuid.NAMESPACE_URL, name).bytes[:3])
    out = io.BytesIO()
    Image.new("RGB", (side, side), colour).save(out, "JPEG")
    return out.getvalue()


class World:
    """What the services know: covers by release and by release group, artists by ID, lyrics
    by title. down: hosts that answer 503."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.known: dict[str, Any] = json.loads((folder / "world.json").read_text())

    def answer(self, url: str) -> tuple[int, str, bytes]:
        """Its status, content type and body for an address."""
        parts = urlsplit(url)
        host, path = str(parts.hostname), unquote(parts.path)
        query = {k: v[0] for k, v in parse_qs(parts.query).items()}
        with (self.folder / "asked.txt").open("a", encoding="utf-8") as asked:
            asked.write(f"{host} {path} {json.dumps(query, sort_keys=True)}\n")
        if host in self.known.get("down", ()):
            return 503, "text/plain", b"busy"
        found = getattr(self, "_" + re.sub(r"\W", "_", host), None)
        if found is None:
            raise AssertionError(f"No stand-in for {host}{path}")
        given = found(path, query)
        if given is None:
            return 404, "application/json", b"{}"
        if isinstance(given, bytes):
            return 200, "image/jpeg", given
        if isinstance(given, int):
            return given, "text/plain", b""
        return 200, "application/json", json.dumps(given).encode()

    def _coverartarchive_org(self, path: str, _query: Mapping[str, str]) -> Any:
        _, kind, release, *rest = path.split("/")
        if kind not in ("release", "release-group") or not UUID.match(release):
            return 400  # as it answered for a release that isn't an ID, 25 December 2026
        if release not in self.known["covers"]:
            return None
        if rest:
            return picture(release)
        front = f"https://coverartarchive.org/release/{release}/1.jpg"
        return {"images": [{"front": True, "image": front, "thumbnails": {"250": front}}]}

    def _webservice_fanart_tv(self, path: str, _query: Mapping[str, str]) -> Any:
        found = path.split("/")[-1]
        if "/albums/" in path:
            if found not in self.known["fanart_albums"]:
                return None
            url = f"https://assets.fanart.tv/fanart/{found}.jpg"
            return {"albums": {found: {"albumcover": [{"url": url, "likes": "1"}]}}}
        who = self.known["artists"].get(found) or {}
        if not who.get("fanart"):
            return None
        return {
            "artistthumb": [{"url": f"https://assets.fanart.tv/fanart/{found}-t.jpg"}],
            "artistbackground": [{"url": f"https://assets.fanart.tv/fanart/{found}-b.jpg"}],
        }

    def _assets_fanart_tv(self, path: str, _query: Mapping[str, str]) -> Any:
        return picture(path)

    def _musicbrainz_org(self, path: str, _query: Mapping[str, str]) -> Any:
        who = self.known["artists"].get(path.split("/")[-1])
        if "/artist/" not in path or who is None:
            return None
        relations = []
        if who.get("wikipedia"):
            page = {"resource": "https://www.wikidata.org/wiki/Q1"}
            relations = [{"type": "wikidata", "url": page}]
        return {"name": who["name"], "sort-name": who["name"], "relations": relations}

    def _www_wikidata_org(self, _path: str, _query: Mapping[str, str]) -> Any:
        return {"entities": {"Q1": {"sitelinks": {"enwiki": {"title": "Someone"}}, "claims": {}}}}

    def _en_wikipedia_org(self, _path: str, _query: Mapping[str, str]) -> Any:
        return {"type": "standard", "extract": "Someone makes music."}

    def _lrclib_net(self, _path: str, query: Mapping[str, str]) -> Any:
        return self.known["lyrics"].get(query["track_name"])


def _put_up() -> None:
    """Every request this process sends is answered by the world from here on."""
    import requests
    from requests.adapters import HTTPAdapter

    if getattr(HTTPAdapter.send, "world", False):
        return
    world = World(Path(os.environ[WORLD]))

    def send(_self: HTTPAdapter, request: Any, **_kwargs: Any) -> requests.Response:
        response = requests.Response()
        response.status_code, kind, body = world.answer(str(request.url))
        response.headers["Content-Type"] = kind
        response.raw, response.url, response.request = io.BytesIO(body), str(request.url), request
        return response

    send.world = True  # type: ignore[attr-defined]
    HTTPAdapter.send = send  # type: ignore[method-assign, assignment]


def _in_it(kind: str) -> Callable[[str, Mapping[str, Any], SlotClient], Any]:
    def unit(subject: str, params: Mapping[str, Any], slots: SlotClient) -> Any:
        from gexis_curator.worker import _load

        _put_up()
        return _load(jobs.KINDS[kind])(subject, params, slots)

    return unit


edit, lyrics, artists, apply = (_in_it(kind) for kind in ("edit", "lyrics", "artists", "apply"))

# The curator's own kinds, those that ask something outside asking it here; the sound
# analysis, whose library tests don't have, by a stand-in (kinds_for_tests.py).
KINDS = {
    **jobs.KINDS,
    **{kind: f"world_for_tests:{kind}" for kind in ("edit", "lyrics", "artists", "apply")},
    "sound": "kinds_for_tests:fake_sound",
}
