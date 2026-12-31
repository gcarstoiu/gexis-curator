# SPDX-License-Identifier: GPL-3.0-or-later
"""Where the parts of one album go: an album spread over several folders ends
up in one, never over a file, and an Undo takes back only its own files. With the real
workers, on made-up music."""

import asyncio
import itertools
import random
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest
from mediafile import MediaFile
from test_beside import album, folders, snapshot
from test_unread import Client, ClientMaker, idle, posted, rows, service
from test_written_beside import service as service_by_tags
from test_written_beside import tree

from gexis_curator.app import JOBS_KEY


async def move(client: Client, *names: str) -> tuple[int, dict[str, Any]]:
    return await posted(client, "/api/libraries/1/move", {"folders": list(names)})


async def test_two_halves_of_one_release_go_into_one_folder(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    old, new = tmp_path / "share" / "old", tmp_path / "share" / "new"
    album(old / "A", "rel-1", numbers=[1, 2, 3, 4])
    album(old / "B", "rel-1", numbers=[5, 6, 7, 8])
    before = snapshot(old)
    client = await service(aiohttp_client, tmp_path, "copy")
    assert (await move(client, "A"))[0] == 202
    assert (await move(client, "B"))[0] == 202
    assert folders(new) == ["Band/2001 - Tide"]
    assert len(list((new / "Band" / "2001 - Tide").iterdir())) == 8
    assert not [r for r in (await rows(client)).values() if r["stuck"]]
    assert snapshot(old) == before


def part(folder: Path, numbers: Sequence[int]) -> None:
    """Some tracks of release rel-1, each file saying which folder it came in."""
    album(folder, "rel-1", numbers=numbers)
    for path in folder.iterdir():
        media = MediaFile(str(path))
        media.comments = folder.name
        media.save()


def where(root: Path) -> dict[str, dict[int, str]]:
    """Each folder with music, with the track numbers in it and the folder they came in."""
    out: dict[str, dict[int, str]] = {}
    for path in sorted(root.rglob("*.mp3")):
        media = MediaFile(str(path))
        out.setdefault(path.parent.relative_to(root).as_posix(), {})[int(media.track)] = str(
            media.comments
        )
    return out


def audio(root: Path) -> dict[str, bytes]:
    return {k: v for k, v in snapshot(root).items() if k.endswith(".mp3")}


async def written_by(client: Client, ask: Any) -> list[int]:
    """The numbers of the apply jobs that came of a request."""
    before = {j["id"] for j in client.app[JOBS_KEY].all()}
    await ask()
    await idle(client)
    return sorted(
        j["id"]
        for j in client.app[JOBS_KEY].all()
        if j["kind"] == "apply" and j["id"] not in before
    )


def asking(client: Client, mode: str, names: Sequence[str]) -> Any:
    path = "/api/libraries/1/edit" if mode == "inplace" else "/api/libraries/1/move"
    body: dict[str, Any] = {"folders": list(names)}
    if mode == "inplace":
        body |= {"album": {}, "rename": True}
    return lambda: client.post(path, json=body)


CASES = [(mode, seed) for mode in ("copy", "move", "inplace") for seed in range(8)]


@pytest.mark.parametrize(("mode", "seed"), CASES)
async def test_an_album_in_parts_goes_into_one_folder_whatever_the_order(
    aiohttp_client: ClientMaker, tmp_path: Path, mode: str, seed: int
) -> None:
    """Random splits of one release over two or three folders, overlapping or not, written
    one after the other in either order, or at once; then undone in both orders. Each part
    goes whole or stays whole, no track is written twice, no file is replaced, and an Undo
    gives back its own files, byte for byte."""
    rng = random.Random(f"{mode}-{seed}")
    total = rng.randint(4, 8)
    names = ["A", "B", "C"][: rng.choice([2, 3])]
    cut = sorted(rng.sample(range(1, total), len(names) - 1))
    every = list(range(1, total + 1))
    pieces = [every[a:b] for a, b in zip([0, *cut], [*cut, total], strict=True)]
    if rng.random() < 0.5:  # overlapping: each also holds a track or two of another
        for one in pieces:
            one.extend(rng.sample(every, rng.randint(1, 2)))
    pieces = [sorted(set(one)) for one in pieces]
    home = tmp_path / "share" / "old"
    new = home if mode == "inplace" else tmp_path / "share" / "new"
    for name, numbers in zip(names, pieces, strict=True):
        part(home / name, numbers)
    before = snapshot(home)
    client = await service(aiohttp_client, tmp_path, mode)
    order = rng.sample(names, len(names))
    how = rng.choice(["one by one", "all at once", "two requests at once"])
    said = (pieces, order, how)
    shots: list[dict[str, bytes]] = [audio(new)]
    jobs: list[int] = []
    if how == "one by one":
        for name in order:
            jobs += await written_by(client, asking(client, mode, [name]))
            shots.append(audio(new))
    elif how == "all at once":
        jobs += await written_by(client, asking(client, mode, order))
    else:
        both = [asking(client, mode, [n]) for n in order]
        jobs += await written_by(
            client,
            lambda: asyncio.gather(*(ask() for ask in both)),
        )
    # Each part went whole or stayed whole, and no folder holds a track twice.
    stands = where(new)
    library = {f: t for f, t in stands.items() if f not in names}
    overlap = sum(map(len, pieces)) != total
    # Renamed in place, a part that holds tracks another has goes beside it, as before.
    assert len(library) <= 1 or (mode == "inplace" and overlap), (said, stands)
    for folder, tracks in library.items():
        assert len(list((new / folder).glob("*.mp3"))) == len(tracks), (said, stands)
    left = {f: t for f, t in where(home).items() if f in names}
    for name, numbers in zip(names, pieces, strict=True):
        came = {n for t in library.values() for n, f in t.items() if f == name}
        assert came in (set(), set(numbers)), (said, name, stands)
        if mode != "copy":
            assert set(left.get(name, {})) == (set(numbers) if not came else set()), (said, name)
    if not overlap:  # no part has a track of another: everything goes in
        assert {n for t in library.values() for n in t} == set(every), (said, stands)
    # Undone, the last first: each gives back the library as it was before that job.
    # Undone, the first first: what is left stands as it was, but for the files undone.
    first = rng.random() < 0.5 and how == "one by one"
    wrote = [False] * len(jobs)
    if how == "one by one":
        wrote = [a != b for a, b in itertools.pairwise(shots)]
    gone: set[str] = set()
    for at, (number, did) in sorted(enumerate(zip(jobs, wrote, strict=True)), reverse=not first):
        status, out = await posted(client, f"/api/jobs/{number}/undo", {})
        assert status == 202 or (not did and out["error"] == "nothing"), (said, number, out)
        if how == "one by one" and mode != "inplace":
            # Its own files go, and the rest stand as they were, byte for byte.
            gone |= set(shots[at + 1]) - set(shots[at])
            assert audio(new) == {k: v for k, v in shots[-1].items() if k not in gone}, (said, at)
    assert snapshot(home) == before, (said, first)
    assert audio(new) == {k: v for k, v in before.items() if new == home and k in audio(new)}
    if mode != "inplace":
        assert not folders(new)


async def test_a_part_that_is_not_there_yet_is_not_said_to_be(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """The library has the release, in a folder, without these tracks: they go in; with some of
    them, the user is asked and nothing is written; with all of them they stay."""
    old, new = tmp_path / "share" / "old", tmp_path / "share" / "new"
    part(old / "A", [1, 2, 3, 4])
    part(old / "B", [5, 6, 7, 8])
    part(old / "C", [4, 5, 9])
    part(old / "D", [1, 2])
    client = await service(aiohttp_client, tmp_path, "copy")
    await move(client, "A")
    found = await rows(client)
    assert found["B"]["in_library"] is None
    assert found["C"]["in_library"] is None
    assert found["D"]["in_library"] == "Band/2001 - Tide"
    # Copy all takes the part that has none of the tracks there, and says what it leaves.
    status, out = await posted(client, "/api/libraries/1/move", {})
    assert status == 202, out
    assert out["there"] == 1
    there = where(new)
    assert list(there) == ["Band/2001 - Tide"]
    assert there["Band/2001 - Tide"] == {
        1: "A",
        2: "A",
        3: "A",
        4: "A",
        5: "B",
        6: "B",
        7: "B",
        8: "B",
    }
    row = (await rows(client))["C"]
    stuck = row["stuck"]
    assert row["stays"] is False
    assert stuck is not None and stuck["code"] == "there"
    assert stuck["why"].startswith("The library has this release, in Band/2001 - Tide, without")
    assert len(audio(new)) == 8


async def test_copy_it_anyway_beside_it_goes_beside_what_the_library_has(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """A copy left as it is, then asked for beside the other: Use refused it, as the library
    has the release."""
    from test_written_beside import album as made
    from test_written_beside import use
    from test_written_more import same_is

    old, new = tmp_path / "share" / "old", tmp_path / "share" / "new"
    made(new / "Band" / "2001 - Tide", "rel-1", prefix="Older ", named=True)
    made(old / "A", "rel-1")
    made(old / "B", "rel-1", kind="flac")
    before = snapshot(old)
    client = await service_by_tags(aiohttp_client, tmp_path)
    await same_is(client, "leave")
    found = await rows(client)
    assert found["A"]["state"] == "left"
    status, out = await posted(
        client, f"/api/proposals/{found['A']['proposal']}/pair", {"how": "apart"}
    )
    assert status == 200, out
    status, out = await use(client, "A")
    assert status == 202, out
    assert sorted(tree(new)) == ["Band/2001 - Tide", "Band/2001 - Tide (MP3)"]
    assert (await rows(client))["A"]["stuck"] is None
    assert snapshot(old) == before


async def test_a_folder_with_only_a_cover_is_no_album_and_nothing_there_is_replaced(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """The album goes into it; its cover and notes stay as they are, and an Undo leaves them."""
    from test_written_beside import album as made
    from test_written_beside import use

    old, new = tmp_path / "share" / "old", tmp_path / "share" / "new"
    held = new / "Band" / "2001 - Tide"
    held.mkdir(parents=True)
    (held / "cover.jpg").write_bytes(b"a picture that was there first")
    (held / "notes.txt").write_bytes(b"notes")
    made(old / "A", "rel-1")
    with_cover = old / "A" / "cover.jpg"
    with_cover.write_bytes(b"the album's own picture")
    before, there = snapshot(old), snapshot(new)
    client = await service_by_tags(aiohttp_client, tmp_path)
    status, out = await use(client, "A")
    assert status == 202, out
    assert (await rows(client))["A"]["stuck"] is None
    assert len(tree(new)["Band/2001 - Tide"]) == 2
    assert (held / "cover.jpg").read_bytes() == b"a picture that was there first"
    assert (held / "notes.txt").read_bytes() == b"notes"
    after = snapshot(new)
    assert all(after[k] == v for k, v in there.items())
    assert b"the album's own picture" in {v for v in after.values()}
    jobs = [j["id"] for j in client.app[JOBS_KEY].all() if j["kind"] == "apply"]
    assert (await posted(client, f"/api/jobs/{jobs[-1]}/undo", {}))[0] == 202
    assert snapshot(new) == there and snapshot(old) == before


async def test_the_library_has_the_album_in_a_folder_that_names_no_release(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """Files without MusicBrainz IDs, of the same album and artist, most of them tracks of the
    release by number and title, are the album: it stays (all there) or the user is asked
    (some there), and none of those files is changed. Another album's, or too few, aren't."""
    from test_written_beside import album as made
    from test_written_beside import use

    old, new = tmp_path / "share" / "old", tmp_path / "share" / "new"
    made(new / "Band" / "Tide, as it was", "rel-1", tracks=4)
    made(new / "Band" / "Other", "rel-9", title="Other", tracks=4)
    made(old / "Whole", "rel-1", tracks=4)
    made(old / "More", "rel-2", tracks=8, edition="remaster")
    made(old / "Rest", "rel-3", numbers=[5, 6, 7, 8])
    made(old / "Else", "rel-4", title="Else", tracks=3)
    before_library = snapshot(new)
    client = await service_by_tags(aiohttp_client, tmp_path)
    for name in ("Whole", "More", "Rest"):
        assert (await use(client, name))[0] == 202
    found = await rows(client)
    # Of one release, all there: it stays. Some there: the user is asked. None: it goes in.
    assert found["Whole"]["stuck"]["code"] == "there"
    assert found["Whole"]["stuck"]["why"].startswith("The same release is already in the library")
    assert found["More"]["stuck"]["code"] == "there"
    assert found["More"]["stuck"]["why"].startswith("The library has this release, in Band/")
    assert (await use(client, "Else"))[0] == 202
    assert (await rows(client))["Else"]["stuck"] is None
    after = snapshot(new)
    assert all(after[k] == v for k, v in before_library.items())
    # None of its files is changed by itself, and nothing is written into the folder.
    assert len(tree(new)["Band/Tide, as it was"]) == 4
    assert "Band/2001 - Else" in tree(new)
