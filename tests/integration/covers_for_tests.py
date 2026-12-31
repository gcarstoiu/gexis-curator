# SPDX-License-Identifier: GPL-3.0-or-later
"""Stand-ins for covers: refreshed_for_tests.Changing, with release groups, pictures of every
shape, refusals by address, and failures that pass. Made-up names only."""

from __future__ import annotations

import io
import json
import os
import random
import re
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

import refreshed_for_tests as refreshed
import world_for_tests as before
from world_for_tests import WORLD

from gexis_curator import jobs
from gexis_curator.slots import SlotClient


def shot(seed: int | str, width: int, height: int = 0) -> bytes:
    from PIL import Image

    out = io.BytesIO()
    if isinstance(seed, str):  # "dark" and "light": a flat picture with a small mark
        image = Image.new("RGB", (width, height or width), seed)
    else:
        rolled = random.Random(seed)
        small = Image.new("L", (9, 9))
        small.putdata([rolled.randrange(256) for _ in range(81)])
        image = small.resize((width, height or width)).convert("RGB")
    image.save(out, "JPEG", quality=90)
    return out.getvalue()


class Covers(refreshed.Changing):
    """covers, groups: by release and by release group, what shot() takes; no_thumbs: releases
    whose front-1200 and front-500 answer 404; fanart: by release group, its covers with likes;
    fail: [address pattern, what, how often (0: always)], what a status or "timeout"."""

    def answer(self, url: str) -> tuple[int, str, bytes]:
        import requests

        known = json.loads((self.folder / "world.json").read_text())
        parts = urlsplit(url)
        at = f"{parts.hostname}{unquote(parts.path)}"
        before_it = (
            (self.folder / "seen.txt").read_text().split()
            if (self.folder / "seen.txt").is_file()
            else []
        )
        with (self.folder / "seen.txt").open("a") as seen:
            seen.write(at + "\n")
        if known.get("gone_second") and at in before_it and at.endswith(".jpg"):
            return 404, "text/plain", b"not there"
        for n, (pattern, what, often) in enumerate(known.get("fail", [])):
            if not re.search(pattern, at):
                continue
            count = self.folder / f"failed-{n}"
            had = int(count.read_text()) if count.is_file() else 0
            if often and had >= often:
                continue
            count.write_text(str(had + 1))
            with (self.folder / "asked.txt").open("a") as asked:
                asked.write(f"{parts.hostname} {unquote(parts.path)} -> {what}\n")
            if what == "timeout":
                raise requests.exceptions.ReadTimeout(
                    f"HTTPSConnectionPool(host='{parts.hostname}', port=443): Read timed out. "
                    "(read timeout=30)"
                )
            return int(what), "text/plain", b"busy"
        if known.get("after_first") and at.endswith("front-1200"):
            count = self.folder / "failed-second"
            if count.is_file():
                with (self.folder / "asked.txt").open("a") as asked:
                    asked.write(f"{parts.hostname} {unquote(parts.path)} -> 503\n")
                return 503, "text/plain", b"busy"
            count.write_text("1")
        if known.get("vanish") and "/front-" in at:
            count = self.folder / "failed-gone"
            if count.is_file():
                return 404, "text/plain", b"not there"
            count.write_text("1")
        return super().answer(url)

    def _coverartarchive_org(self, path: str, _query: Mapping[str, str]) -> Any:
        _, kind, ident, *rest = path.split("/")
        known = self.known["covers" if kind == "release" else "groups"]
        if ident not in known:
            return None
        if rest and rest[0].startswith("front-") and ident in self.known.get("no_thumbs", []):
            return None
        if rest:
            return shot(*known[ident])
        base = f"https://coverartarchive.org/{kind}/{ident}/1"
        thumbs = {s: f"{base}-{s}.jpg" for s in ("250", "500", "1200")}
        return {
            "images": [
                {"front": True, "types": ["Front"], "image": f"{base}.jpg", "thumbnails": thumbs}
            ]
        }

    def _webservice_fanart_tv(self, path: str, query: Mapping[str, str]) -> Any:
        group = path.split("/")[-1]
        if "/albums/" not in path:
            return None
        if group not in self.known.get("fanart", {}):
            return None
        covers = [
            {"url": f"https://assets.fanart.tv/{group}/{n}.jpg", "likes": str(likes)}
            for n, (_, likes) in enumerate(self.known["fanart"][group])
        ]
        return {"albums": {group: {"albumcover": covers}}}

    def _assets_fanart_tv(self, path: str, _query: Mapping[str, str]) -> Any:
        _, group, name = path.split("/")
        return shot(*self.known["fanart"][group][int(name.split(".")[0])][0])


def _in_it(kind: str) -> Callable[[str, Mapping[str, Any], SlotClient], Any]:
    def unit(subject: str, params: Mapping[str, Any], slots: SlotClient) -> Any:
        from gexis_curator.worker import _load

        before.World = Covers  # type: ignore[misc]
        if os.environ.get("COVERS_FORGET_STAGED"):
            # As if what was looked at wasn't kept: the write asks for it again.
            from gexis_curator import covering

            covering.staged = lambda _chosen: None  # type: ignore[assignment]
        before._put_up()
        return _load(jobs.KINDS[kind])(subject, params, slots)

    return unit


edit, apply, match, tags = (_in_it(k) for k in ("edit", "apply", "match", "release-tags"))
KINDS = {
    **jobs.KINDS,
    **{kind: f"covers_for_tests:{kind}" for kind in ("edit", "apply", "match")},
    "release-tags": "covers_for_tests:tags",
}


def asked() -> list[str]:
    path = Path(os.environ[WORLD]) / "asked.txt"
    return path.read_text().splitlines() if path.is_file() else []


def seen() -> list[str]:
    """Every request that reached the stand-ins since forget(), as host and path."""
    path = Path(os.environ[WORLD]) / "seen.txt"
    return path.read_text().splitlines() if path.is_file() else []


def forget() -> None:
    for path in Path(os.environ[WORLD]).iterdir():
        if path.name in ("asked.txt", "seen.txt") or path.name.startswith("failed-"):
            path.unlink()
