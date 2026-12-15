# SPDX-License-Identifier: GPL-3.0-or-later
"""Phase 7 end to end, in-process: for each set of players, a library of one mock album in
seven formats, a proposal as the worker records it (each file's credit), written by the
curator's own apply job. What was written is copied to the player checks' music folder as
albums "Curator · <set> · <format>". Made-up names only. Counts and tags printed only.
Usage: curator_written.py <tones folder> <work folder> <players' music folder>"""
import asyncio, shutil, sys
from pathlib import Path

from aiohttp.test_utils import TestClient, TestServer
from mediafile import MediaFile

from gexis_curator import profiles, several
from gexis_curator.access import Scrypt
from gexis_curator.app import JOBS_KEY, create_app
from gexis_curator.config import Config
from gexis_curator.matching import FIELDS
from gexis_curator.players import PLAYERS_KEY
from gexis_curator.proposals import MATCH_KEY

TONES = WORK = OUT = Path()
FORMATS = {"MP3": "tone.mp3", "FLAC": "tone.flac", "M4A": "tone.m4a", "Ogg": "tone.ogg",
           "Opus": "tone.opus", "WavPack": "tone.wv", "WMA": "tone.wma"}
SETS = [
    ("Lyrion", ["lyrion"], None),
    ("Jellyfin", ["jellyfin"], None),
    ("Plex", ["plex"], None),
    ("Lyrion and Plex", ["lyrion", "plex"], None),
    ("Lyrion and Plex, Plex favoured", ["lyrion", "plex"], "plex"),
    ("Lyrion and Jellyfin", ["lyrion", "jellyfin"], None),
]
PASSWORD = "a fairly long test passphrase"


async def idle(client):
    for _ in range(1200):
        if not client.app[JOBS_KEY].runnable():
            return
        await asyncio.sleep(0.05)
    raise TimeoutError


async def one(n, name, players, favour):
    music, config = WORK / f"music-{n}", WORK / f"config-{n}"
    shutil.rmtree(music, ignore_errors=True); shutil.rmtree(config, ignore_errors=True)
    (music / "Piano").mkdir(parents=True); config.mkdir(parents=True)
    for fmt, tone in FORMATS.items():
        path = music / "Piano" / f"{fmt}{Path(tone).suffix}"
        shutil.copyfile(TONES / tone, path)
        media = MediaFile(str(path))
        media.title, media.album, media.artist, media.albumartist = fmt, "Piano", "Old", "Old"
        media.track = list(FORMATS).index(fmt) + 1
        media.save()
    app = create_app(Config(8484, config, Path("/nonexistent"), folders=(music,)), cost=Scrypt(n=2**10),
                     breach_check=lambda _p: asyncio.sleep(0, False))
    async with TestClient(TestServer(app)) as client:
        await client.post("/api/setup", json={"password": PASSWORD, "again": PASSWORD})
        body = {"folder": str(music), "mode": "inplace", "copy_to": None, "players": players}
        assert (await client.post("/api/libraries", json=body)).status == 201
        if favour:
            assert (await client.post("/api/libraries/1/players", json={"players": players, "favour": favour})).status == 200
        await client.post("/api/libraries/1/scan", json={})
        await idle(client)
        library = client.app[MATCH_KEY].libraries.get(1)
        forms, v23 = client.app[PLAYERS_KEY].forms(library)
        changes = []
        for fmt, tone in FORMATS.items():
            path = music / "Piano" / f"{fmt}{Path(tone).suffix}"
            import mutagen
            credit = {"kind": type(mutagen.File(str(path))).__name__,
                      "artist": {"printed": "Kim Pair feat. Lou Pair", "values": ["Kim Pair", "Lou Pair"]},
                      "albumartist": {"printed": "Kim Pair & Lou Pair", "values": ["Kim Pair", "Lou Pair"]},
                      "now": several.read(path)}
            album = f"Curator · {name} · {fmt}"
            changes.append(profiles.reshaped({"file": path.name, "tags": [{"field": "album", "from": "Piano", "to": album}],
                                              "path": None, "credit": credit}, forms, v23, FIELDS))
        client.app[MATCH_KEY].proposals.keep(1, "Piano", "sure", [], {"release": "mock", "changes": changes, "cover": None}, {}, None)
        job = (await (await client.post("/api/libraries/1/apply", json={})).json())["job"]["id"]
        await idle(client)
        [unit] = client.app[JOBS_KEY].results(job)
        print(f"{name}: forms {forms} -> {unit['result']['state']}, written {unit['result'].get('written')}")
    for fmt, tone in FORMATS.items():
        path = music / "Piano" / f"{fmt}{Path(tone).suffix}"
        print(f"   {fmt:8} artist {several.read(path).get('artist')} album artist {several.read(path).get('albumartist')}")
        target = OUT / f"Curator · {name} · {fmt}"
        target.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target / path.name)


async def main():
    for n, (name, players, favour) in enumerate(SETS, 1):
        await one(n, name, players, favour)

if __name__ == "__main__":
    TONES, WORK, OUT = (Path(a) for a in sys.argv[1:4])
    asyncio.run(main())
