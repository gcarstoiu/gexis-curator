# SPDX-License-Identifier: GPL-3.0-or-later
"""Sort out works out in the browser what goes where (ui/src/lib/sortOut.js), and the service what
is written: over made-up folders of every shape, with choices made at random, both come to the
same (decision 0128)."""

import json
import random
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from gexis_curator import loose, sorting
from gexis_curator.arranging import WAYS
from gexis_curator.choosing import Choices, by_default, there
from gexis_curator.loose import Limits
from gexis_curator.proposals import MATCH_KEY

SHEET = Path(__file__).parents[2] / "ui" / "src" / "lib" / "sortOut.js"
FOLDERS = 600
# Each folder's sheet as it opens, and once some of it was changed.
SCRIPT = """
import { readFileSync } from 'node:fs';
const { sortedOut, nothingYet } = await import(process.argv[1]);
let x = 7;
const chance = (p) => (x = (x * 48271) % 2147483647) / 2147483647 < p;
const out = JSON.parse(readFileSync(0)).map((plan) => {
  const chosen = nothingYet(plan.way);
  const first = sortedOut(plan, chosen);
  for (const s of plan.songs) {
    if (s.unsure && chance(0.5)) chosen.sure[s.file] = true;
    if (chance(0.2)) chosen.each[s.file] = ['together', 'albums', 'artist', 'stay'][x % 4];
  }
  for (const r of [...sortedOut(plan, chosen).rows, ...sortedOut(plan, chosen).rows]) {
    if (chance(0.2)) chosen.ticks[r.key] = !r.on;
    if (r.switches && chance(0.3)) chosen.own[r.key] = !r.own;
    if (chance(0.7)) chosen.edition[r.key] = r.album.editions[x % r.album.editions.length].release;
  }
  return [first, sortedOut(plan, chosen)].map((s) => ({ body: s.body, goes: s.goes }));
});
console.log(JSON.stringify(out));
"""


def world(rng: random.Random) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    """Which albums each recording is on, as MusicBrainz says; and the tracks of each release."""
    recordings = [f"r{n}" for n in range(rng.randint(4, 14))]
    held: dict[str, dict[str, Any]] = {r: {} for r in recordings}
    releases: dict[str, Any] = {}
    for a in range(rng.randint(2, 6)):
        second = rng.random() < 0.4
        about = {
            "group": f"g{a}",
            "title": f"Title {a}",
            "artist": "Various Artists" if second else f"Artist {a}",
            "type": "Album",
            "kinds": ["Compilation"] if second else [],
            "second": second,
            "date": str(1980 + rng.randint(0, 30)),
            "official": True,
        }
        base = rng.sample(recordings, rng.randint(1, min(8, len(recordings))))
        for e in range(rng.choice([1, 1, 2, 3])):
            has = sorted({r for r in base if not e or rng.random() < 0.8})
            has += [r for r in rng.sample(recordings, 1) if e and r not in has]
            row = {"official": True, "date": about["date"], "country": "XE", "media": "CD"}
            row |= {"says": "", "tracks": len(has) + rng.choice([0, 0, 1, 3, 8])}
            releases[f"g{a}-{e}"] = {"of": about, "has": has}
            for r in has:
                album = held[r].setdefault(f"g{a}", {**about, "releases": {}})
                album["releases"][f"g{a}-{e}"] = row
    return held, releases


def change(file: str, recording: str, release: str, releases: dict[str, Any]) -> Any:
    """What a release changes in a file, or None for one that isn't on it."""
    of, has = releases[release]["of"], releases[release]["has"]
    if recording not in has:
        return None
    names = {"title": f"T {recording}", "artist": f"A {recording}", "album": of["title"]}
    names |= {"albumartist": of["artist"], "track": has.index(recording) + 1, "year": 2000}
    tags = [{"field": "title", "from": None, "to": recording}]
    own = {"album": None}
    return {"file": file, "tags": tags, "path": None, "names": names, "own": own}


def folder(rng: random.Random) -> tuple[dict[str, Any], dict[str, str], dict[str, Any]]:
    """What was found for a made-up folder; which song each file is; and the releases."""
    held, releases = world(rng)
    recordings = list(held)
    truth, files = {}, {}
    for n in range(rng.randint(3, 14)):
        again = rng.random() < 0.3
        r = rng.choice(recordings) if again else recordings[n % len(recordings)]
        name = f"{n:02}{rng.choice(['.mp3', '.mp3', '.flac'])}"
        named = [a["title"] for a in held[r].values()] if rng.random() < 0.4 else []
        truth[name] = r
        files[name] = {
            "recordings": [r],
            "how": "sound",
            "score": 0.6 if rng.random() < 0.2 else 0.95,
            "album": rng.choice(named) if named else None,
        }
    placed, albums = loose.assigned(files, held)
    found: dict[str, Any] = {"files": {}, "albums": albums, "changes": {}}
    for name, at in placed.items():
        release = loose.release_of(albums[at["of"]], name)
        mine = change(name, truth[name], release, releases)
        # Every song that was placed is on the release it is tagged by.
        assert mine is not None
        found["changes"].setdefault(release, []).append(mine)
        kept = {k: files[name][k] for k in ("recordings", "how", "score")}
        found["files"][name] = {
            **kept,
            **at,
            **loose.about(mine),
            "agrees": False,
            "tagged": None,
        }
    found["unknown"] = sorted(files.keys() - placed.keys())
    return found, truth, releases


def opened(found: dict[str, Any], way: str) -> tuple[Any, sorting._Folder]:
    """The request and the folder that sorting.py's functions get."""
    library = {"id": 1, "folder": "/m", "copy_to": "/n", "mode": "copy", "name": "M"}
    library |= {"loose": way, "loose_ask": True}
    libraries: Any = SimpleNamespace(
        landing=lambda own: own, inside=lambda _own, at: at, album=lambda *_: None
    )
    proposals = SimpleNamespace(find=lambda *_: None)
    service: Any = SimpleNamespace(libraries=libraries, proposals=proposals)
    matches = SimpleNamespace(forms=lambda _l: ({}, False), lacking=lambda _l: [])
    detail: dict[str, Any] = {"folder": "Many", "detail": {}, "id": 1, "library": 1}
    names = there(found)
    of = sorting._Folder(service, library, detail, found, Limits(), names, [], [])
    return SimpleNamespace(app={MATCH_KEY: matches}), of


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")
def test_the_sheet_and_the_service_come_to_the_same() -> None:
    rng = random.Random(128)
    each = []
    for _ in range(FOLDERS):
        way = rng.choice(WAYS)
        found, truth, releases = folder(rng)
        each.append((way, truth, releases, *opened(found, way)))
    plans = json.dumps([sorting._shown(request, of) for *_, request, of in each])
    node = ["node", "--input-type=module", "-e", SCRIPT, SHEET.as_uri()]
    ran = subprocess.run(node, input=plans, capture_output=True, text=True, check=True)

    def written(request: Any, of: Any, choices: Choices, truth: Any, releases: Any) -> Any:
        """What goes where, each file with the song it is; with the tags looked up for it."""
        albums = of.each["albums"]
        wanted = [(r, f) for r, files in choices.albums for f in files]
        for file, (_, key) in choices.singles.items():
            wanted.append((loose.release_of(albums[key], file), file))
        changes: dict[str, list[Any]] = {}
        for release, file in wanted:
            mine = change(file, truth[file], release, releases)
            assert mine is not None, (release, file)
            changes.setdefault(release, []).append(mine)
        looked_up = of._replace(each={**of.each, "changes": changes})
        plan = sorting._arranged(request, looked_up, choices, "Many", [])["loose"]["parts"]
        ends = {n: Path(n).suffix for n in truth}
        return sorted(
            (p["kind"], p["release"] or "", truth[f], ends[f]) for p in plan for f in p["files"]
        )

    for (way, truth, releases, request, of), sheets in zip(
        each, json.loads(ran.stdout), strict=True
    ):
        first, later = sheets
        for sheet in sheets:
            said = sorting._said(sheet["body"], of)
            assert not isinstance(said, str), (said, sheet["body"])
            assert len(written(request, of, said, truth, releases)) == sheet["goes"]
        begins = sorting._said(first["body"], of)
        assert not isinstance(begins, str)
        default = by_default(of.each, of.limits, of.names, way)
        assert written(request, of, begins, truth, releases) == written(
            request, of, default, truth, releases
        )
        assert later["goes"] <= len(of.names)
