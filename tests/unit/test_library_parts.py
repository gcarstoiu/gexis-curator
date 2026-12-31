# SPDX-License-Identifier: GPL-3.0-or-later
"""Finding mounted folders, walking a library and naming it, without HTTP."""

import asyncio
import json
import os
import sqlite3
from pathlib import Path
from typing import Any

import pytest

from gexis_curator.away import away
from gexis_curator.db import SCHEMA, open_database, relaxed
from gexis_curator.library import (
    Libraries,
    disc_groups,
    library_name,
    mounted_folders,
    resolve,
)
from gexis_curator.listing import Listing, Passed, cover_file, walk, walk_one, walking
from gexis_curator.scan import READ_VERSION


def test_what_is_left_out_by_its_name(tmp_path: Path) -> None:
    """Names that begin with a dot are read as any other; known ones of systems and programs
    aren't, nor the curator's own, nor those no one can read."""
    music = {
        ".38 Made Up/1981 - Songs/01.mp3",
        "Band/...And So On/01.mp3",
        "Band/...And So On/.Prelude.mp3",
        "Band/Lost+Found/01.mp3",
        "Band/#1/01.mp3",
        "Band/@ Home/01.mp3",
    }
    bins = {
        "#recycle/Band",
        "Band/@Recycle",
        "$RECYCLE.BIN/x",
        "#snapshot/2026-12-01/Band",
        ".Trash-1000/files",
        ".Recycle.Bin/Band",
        ".stversions/Band",
    }
    own = {
        "lost+found/a",
        "Band/@eaDir",
        "System Volume Information/a",
        ".AppleDouble",
        ".stfolder",
        ".quarantine/Band",
    }
    for name in (
        *music,
        *(f"{f}/01.mp3" for f in bins | own),
        "Band/#1/._01.mp3",
        "Band/#1/.01.curator-new.mp3",
    ):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x")
    # Written in Latin-1, as they were once.
    for old in (b"W\xe4ve/Album/01.mp3", b"Band/#1/Caf\xe9.mp3", b"Band/#1/Caf\xe9.pdf"):
        path = tmp_path / os.fsdecode(old)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x")
    passed = Passed()
    found = dict(walking(tmp_path, passed=passed))
    assert {f"{folder}/{name}" for folder, one in found.items() for name in one.files} == music
    assert {name if "@" in name else name.split("/")[0] for name in bins} == set(passed.bins)
    assert sorted(passed.names) == ["Band/#1/Caf�.mp3", "Band/#1/Caf�.pdf", "W�ve/"]
    assert walk_one(tmp_path, "Band/...And So On").keys() == {"01.mp3", ".Prelude.mp3"}
    # Everywhere else such names were passed over, too.
    assert resolve(str(tmp_path / ".38 Made Up"), [tmp_path]) is not None
    assert resolve(str(tmp_path / "Band" / "@Recycle"), [tmp_path]) is None
    assert away(tmp_path / ".38 Made Up", had=True) is None


def test_mounted_folders_leave_out_the_system_and_the_curators_own(tmp_path: Path) -> None:
    music = tmp_path / "my music"
    downloads = tmp_path / "downloads"
    config = tmp_path / "config"
    for folder in (music, downloads, config, config / "plugins"):
        folder.mkdir(parents=True)
    (tmp_path / "hosts").write_text("")
    escaped = str(music).replace(" ", "\\040")
    info = tmp_path / "mountinfo"
    info.write_text(
        "\n".join(
            [
                "1 0 0:1 / / rw - overlay overlay rw",
                "2 1 0:2 / /proc rw - proc proc rw",
                "3 1 0:3 / /etc/hosts rw - ext4 /dev/sda rw",
                f"4 1 8:1 /data/music {escaped} rw - ext4 /dev/sdb rw",
                f"5 1 8:1 /data/dl {downloads} rw - ext4 /dev/sdb rw",
                f"6 1 8:1 /data/config {config} rw - ext4 /dev/sdb rw",
                f"7 1 8:1 /data/config/plugins {config / 'plugins'} rw - ext4 /dev/sdb rw",
                f"8 1 8:1 /data/hosts {tmp_path / 'hosts'} rw - ext4 /dev/sdb rw",
                "short line",
            ]
        )
    )
    # pytest's folders are under /tmp, a system path in the container, so the test names its own.
    assert mounted_folders(info, [config], system=("/proc", "/etc")) == sorted([music, downloads])
    assert mounted_folders(tmp_path / "missing", []) == []


def test_a_library_is_named_after_its_folder() -> None:
    assert library_name(Path("/music")) == "Music"
    assert library_name(Path("/data/downloads-clean")) == "Downloads-clean"


def test_cover_files_by_the_names_players_look_for() -> None:
    assert cover_file(["01.mp3", "Folder.JPG", "cover.png"]) == "cover.png"
    assert cover_file(["back.jpg", "front.webp"]) == "front.webp"
    assert cover_file(["scan.jpg", "01.mp3"]) is None


def test_walk_lists_audio_folders_and_only_audio(tmp_path: Path) -> None:
    (tmp_path / "A").mkdir()
    (tmp_path / "A" / "01.mp3").write_bytes(b"x" * 10)
    (tmp_path / "A" / "cover.jpg").write_bytes(b"jpg")
    (tmp_path / "A" / "notes.txt").write_text("hi")
    (tmp_path / "A" / "._01.mp3").write_bytes(b"x")
    (tmp_path / "A" / "CD 2").mkdir()
    (tmp_path / "A" / "CD 2" / "01.FLAC").write_bytes(b"y" * 5)
    (tmp_path / ".trash").mkdir()
    (tmp_path / ".trash" / "01.mp3").write_bytes(b"z")
    (tmp_path / "empty").mkdir()
    (tmp_path / "loose.ogg").write_bytes(b"o")
    os.symlink(tmp_path / "A" / "01.mp3", tmp_path / "A" / "link.mp3")
    found = walk(tmp_path)
    assert sorted(found) == ["", "A", os.path.join("A", "CD 2")]
    assert list(found["A"].files) == ["01.mp3"]
    assert found["A"].files["01.mp3"][0] == 10
    assert found["A"].cover == "cover.jpg"
    assert found[os.path.join("A", "CD 2")].cover is None


def test_walk_goes_folder_by_folder_and_never_takes_a_lost_folder_for_an_empty_one(
    tmp_path: Path,
) -> None:
    for name in ("B", "A", "C"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "01.mp3").write_bytes(b"x")
    os.symlink(tmp_path / "A", tmp_path / "Linked")
    # In the order their folders are found, which is the order the check reads them in.
    assert [folder for folder, _ in walking(tmp_path)] == ["A", "B", "C"] == list(walk(tmp_path))
    with pytest.raises(FileNotFoundError):
        walk(tmp_path / "unmounted")
    assert walk_one(tmp_path, "A") == walk(tmp_path)["A"].files
    assert walk_one(tmp_path, "gone") == {}


def _index(tmp_path: Path) -> tuple[Libraries, int]:
    libraries = Libraries(open_database(tmp_path / "curator.db"))
    library = libraries.add(tmp_path / "music", "inplace", None, ["lyrion"])
    libraries.conn.execute(
        "INSERT INTO folders (library_id, folder, cover) VALUES (?, 'Album', NULL)", (library,)
    )
    return libraries, library


def _file(name: str, album: str, mtime: int) -> dict[str, object]:
    return {"name": name, "size": 10, "mtime_ns": mtime, "format": "mp3", "tags": {"album": album}}


def test_an_album_s_name_is_kept_until_its_files_are_read_again(tmp_path: Path) -> None:
    libraries, library = _index(tmp_path)
    libraries.keep(library, "Album", [_file("01.mp3", "Old", 1)])
    assert libraries.named(library)["Album"]["title"] == "Old"
    kept = libraries.conn.execute("SELECT named FROM folders").fetchone()[0]
    assert kept is not None and "Old" in kept
    libraries.keep(library, "Album", [_file("01.mp3", "New", 2)])
    assert libraries.named(library)["Album"]["title"] == "New"


def test_an_album_s_checksum_changes_with_its_files(tmp_path: Path) -> None:
    libraries, library = _index(tmp_path)
    libraries.keep(library, "Album", [_file("01.mp3", "Old", 1)])
    before = libraries.signature(library, "Album")
    assert libraries.signatures(library) == {"Album": before}
    libraries.keep(library, "Album", [_file("01.mp3", "Old", 2)])
    assert libraries.signature(library, "Album") not in (None, before)


def test_albums_known_before_schema_16_take_when_their_files_were_first_read(
    tmp_path: Path,
) -> None:
    path = tmp_path / "curator.db"
    # A database as schema 15 left it.
    conn = sqlite3.connect(path, isolation_level=None)
    for statements in SCHEMA[:15]:
        for statement in statements:
            conn.execute(statement)
    conn.execute("PRAGMA user_version = 15")
    conn.execute(
        "INSERT INTO libraries (name, folder, mode, players, created)"
        " VALUES ('M', '/m', 'inplace', '[]', 'x')"
    )
    conn.execute("INSERT INTO folders (library_id, folder) VALUES (1, 'A')")
    for name, read in (
        ("1.mp3", "2026-12-02T10:00:00+00:00"),
        ("2.mp3", "2026-12-01T09:00:00+00:00"),
    ):
        conn.execute(
            "INSERT INTO files (library_id, folder, name, size, mtime_ns, tags, images, front,"
            " read_at) VALUES (1, 'A', ?, 1, 1, '{}', 0, 0, ?)",
            (name, read),
        )
    conn.close()
    upgraded = open_database(path)
    assert (
        upgraded.execute("SELECT added FROM folders").fetchone()[0] == "2026-12-01T09:00:00+00:00"
    )


def _proposals_31(path: Path, rows: list[tuple[int, str, str, Any, Any]]) -> None:
    """A database as schema 31 left it, with these proposals: number, folder, state, what was
    chosen, detail."""
    conn = sqlite3.connect(path, isolation_level=None)
    for statements in SCHEMA[:31]:
        for statement in statements:
            conn.execute(statement)
    conn.execute("PRAGMA user_version = 31")
    conn.execute(
        "INSERT INTO libraries (name, folder, mode, players, created)"
        " VALUES ('M', '/m', 'inplace', '[]', 'x')"
    )
    for pid, folder, state, chosen, detail in rows:
        texts = [json.dumps(v) if v is not None else None for v in (chosen, detail)]
        conn.execute(
            "INSERT INTO proposals (id, library_id, folder, state, candidates, chosen, detail,"
            " job_id, updated, brief, sorted) VALUES (?, 1, ?, ?, '[]', ?, ?, 3, 'then', NULL,"
            " '{\"files\": 1}')",
            (pid, folder, state, *texts),
        )
    conn.close()


def test_a_proposal_kept_before_schema_32_is_as_it_was(tmp_path: Path) -> None:
    """Its large parts stand apart now (0100): given whole as before, only marked in the
    lists, and kept when a detail from a list is written back."""
    from gexis_curator.proposals import Proposals

    path = tmp_path / "curator.db"
    heard = {"1.mp3": ["rec-1"], "2.mp3": None}
    old = {"seen": "s", "heard": heard}
    rows: list[tuple[int, str, str, Any, Any]] = [
        (7, "A", "sure", {"release": "r", "changes": []}, old),
        (9, "B", "sure", None, {"heard": None}),
        (10, "C", "sure", None, None),
    ]
    _proposals_31(path, rows)
    upgraded = open_database(path)
    assert upgraded.execute("PRAGMA foreign_key_check").fetchall() == []
    store = Proposals(upgraded)
    found = store.get(7)
    assert found is not None and found["detail"] == {"seen": "s", "heard": heard}
    assert (found["library"], found["folder"], found["updated"]) == (1, "A", "then")
    assert found["chosen"] == {"release": "r", "changes": []} and store.found(7) == {"files": 1}
    assert [p["detail"] for p in store.all(1)][1:] == [{"heard": None}, {}]
    assert [p["id"] for p in store.all(1, ("sure",), {9, 10})] == [9, 10]
    assert store.all(1, ("review",)) == []
    [brief] = [b for b in store.briefs(1) if b["id"] == 7]
    assert "rec-1" not in json.dumps(brief["detail"])
    store.set_state(7, "review", {**brief["detail"], "more": 1})
    again = store.get(7)
    assert again is not None and again["detail"] == {"seen": "s", "more": 1, "heard": heard}
    # Matched anew, it has what was heard then; and what is large goes with its album.
    store.keep(1, "A", "failed", [], None, {"error": "x"}, 4)
    failed = store.get(7)
    assert failed is not None and failed["detail"] == {"error": "x"}
    store.forget(7)
    assert [r[0] for r in upgraded.execute("SELECT id FROM proposal_parts ORDER BY id")] == [9, 10]


def test_what_is_large_of_a_proposal_stands_apart(tmp_path: Path) -> None:
    """What an album had before an edit, a pick or a pair holds each file's changes: the lists
    get where it stood and its release (0100)."""
    from gexis_curator.proposals import Proposals

    libraries, library = _index(tmp_path)
    store = Proposals(libraries.conn)
    path = {"from": "A/1.mp3", "to": "New/1.mp3"}
    chosen = {"release": "r", "changes": [{"file": "1.mp3", "tags": [], "path": path}]}
    waits = {"state": "applied", "chosen": chosen}
    detail = {"pair": {"how": "apart"}, "pair_chosen": chosen, "before_pick": waits}
    store.keep(library, "A", "sure", [], chosen, detail, None)
    [brief] = store.briefs(library)
    assert "1.mp3" not in json.dumps(brief["detail"])
    assert brief["detail"]["pair_chosen"]["to"] == ["New"]
    assert brief["detail"]["before_pick"]["chosen"] == {"release": "r"}
    whole = store.find(library, "A")
    assert whole is not None and whole["detail"] == detail
    # One part gone, the other as it was, though the list only had its mark.
    left = {k: v for k, v in brief["detail"].items() if k != "pair_chosen"}
    store.set_state(brief["id"], "sure", left)
    whole = store.find(library, "A")
    assert whole is not None and whole["detail"] == {k: detail[k] for k in ("pair", "before_pick")}


def test_albums_taken_up_keep_what_they_waited_with(tmp_path: Path) -> None:
    """Edited from here on (0100): an album's changes from before are given with it, and not
    written a second time; one that waited with an edit already, whole; one never matched."""
    from gexis_curator.proposals import Proposals

    libraries, library = _index(tmp_path)
    store = Proposals(libraries.conn)
    chosen = {"release": "r", "changes": [{"file": "1.mp3", "tags": [], "path": None}]}
    store.keep(library, "A", "applied", [], chosen, {"tags_only": True, "heard": {"1": []}}, 1)
    store.keep(library, "B", "edited", [], chosen, {"pre_edit": None}, 2)
    store.take_up(library, ["A", "B", "New"])
    assert store.states(library) == dict.fromkeys(("A", "B", "New"), "editing")
    a, b, new = (store.find(library, f) or {} for f in ("A", "B", "New"))
    assert a["detail"] == {
        "tags_only": True,
        "heard": {"1": []},
        "pre_edit": {"state": "applied", "chosen": chosen},
    }
    before = {"state": "edited", "chosen": chosen, "pre_edit": None}
    assert b["detail"] == {"pre_edit": before}
    assert new["detail"] == {"pre_edit": None}
    kept = store.conn.execute("SELECT kept FROM proposal_parts WHERE id = ?", (a["id"],))
    assert "1.mp3" not in kept.fetchone()[0]
    # The edit writes its own, and what was before it stays with the album.
    store.keep(library, "A", "edited", [], {**chosen, "by_hand": ["genre"]}, a["detail"], 3)
    done = store.find(library, "A") or {}
    assert done["chosen"]["by_hand"] == ["genre"] and done["detail"] == a["detail"]


def test_files_left_as_they_are_follow_an_album_only_where_they_went(tmp_path: Path) -> None:
    libraries, library = _index(tmp_path)
    for name in ("went.mp3", "stayed.mp3"):
        libraries.ignore(library, "Album", name, True)
    libraries.moved(library, "Album", "New", [_file("went.mp3", "X", 1)], None)
    assert libraries.ignored(library) == {"New": {"went.mp3"}, "Album": {"stayed.mp3"}}
    other = libraries.add(tmp_path / "other", "inplace", None, ["lyrion"])
    libraries.carry(library, "New", other, "In", [], None)
    assert libraries.ignored(library) == {"New": {"went.mp3"}, "Album": {"stayed.mp3"}}
    libraries.carry(library, "New", other, "In", [_file("went.mp3", "X", 1)], None)
    assert libraries.ignored(other) == {"In": {"went.mp3"}}
    assert libraries.ignored(library) == {"Album": {"stayed.mp3"}}


def test_disc_folders_inside_an_album_folder_make_one_album() -> None:
    """Decision 0076, by beets' rule for disc folders: two or more folders with audio,
    inside one without, all named alike with a disc's number."""
    folders = [
        "Harbour Lights/Low Tide/CD1",
        "Harbour Lights/Low Tide/CD2",
        "Band/Box/Disc 1",
        "Band/Box/Disc 10",
        "Band/Box/Disc 2",
        "Band/Odd/CD1",
        "Band/Odd/Bonus",
        "Band/Holds/CD1",
        "Band/Holds/CD2",
        "Band/Holds",
        "Band/Single/cd1",
        "Band/Vinyl/Vinyl 1",
        "Band/Vinyl/vinyl 2",
    ]
    assert disc_groups(folders) == {
        "Harbour Lights/Low Tide": ["Harbour Lights/Low Tide/CD1", "Harbour Lights/Low Tide/CD2"],
        "Band/Box": ["Band/Box/Disc 1", "Band/Box/Disc 2", "Band/Box/Disc 10"],
        "Band/Vinyl": ["Band/Vinyl/Vinyl 1", "Band/Vinyl/vinyl 2"],
    }
    # Matched each on its own, as the user chose.
    assert "Band/Box" not in disc_groups(folders, apart=["Band/Box"])
    # Disc folders in the library's own folder stay albums of their own.
    assert disc_groups(["CD1", "CD2"]) == {}
    # Signs that are digits, but no numbers: letters among others.
    assert disc_groups(["Box/①", "Box/②", "Ten/CD¹", "Ten/CD²"]) == {}
    assert disc_groups(["Box/CD1 ①", "Box/CD10", "Box/CD2 ²"]) == {
        "Box": ["Box/CD1 ①", "Box/CD2 ²", "Box/CD10"]
    }


def test_a_runs_action_comes_from_its_job_else_from_what_waits() -> None:
    """Decision 0081: a run is named after the action that found it; one found by a job
    that isn't an action, as before decision 0079, is a rename when its files move."""
    from gexis_curator.proposals import run_action

    rename = {"kind": "edit", "params": {"rename": True}}
    assert run_action(rename, {}) == ("rename", False)
    assert run_action({"kind": "sound", "params": {"now": True}}, {}) == ("sound", True)
    assert run_action({"kind": "report", "params": {}}, {"to": [["A/B", 3]]}) == ("rename", False)
    assert run_action({"kind": "report", "params": {}}, {"to": None}) == ("edit", False)
    assert run_action(None, {"lyrics": True}) == ("lyrics", False)


def test_a_walk_beside_the_index_in_one_go_or_in_steps(tmp_path: Path) -> None:
    """What a check keeps is the same however it is kept; in steps, the screens are
    answered between them (rc.23 findings)."""
    outcomes = []
    for name in ("sync", "steps"):
        (tmp_path / name).mkdir()
        libraries, library = _index(tmp_path / name)
        libraries.conn.execute("DELETE FROM folders")
        first = {f"A{n:04}": Listing({"01.mp3": (10, 1)}, None) for n in range(900)}

        def bring(
            found: dict[str, Listing], held: Libraries = libraries, how: str = name
        ) -> list[str]:
            if how == "sync":
                return held.plan(1, found)
            return asyncio.run(held.planned(1, found))

        assert bring(first) == list(first)
        # Found and not read yet: no album of the library, nor summed up again and again.
        assert libraries.folders(library) == [] == list(libraries.named(library))
        for folder in first:
            libraries.keep(
                library,
                folder,
                [{**_file("01.mp3", folder, 1), "read_v": READ_VERSION, "wrong": None}],
            )
        assert libraries.folders(library) == list(first)
        assert bring(first) == []
        # One file changed, one folder gone, one new, one with a cover now, one lost a file.
        libraries.keep(
            library,
            "A0003",
            [{**_file("02.mp3", "A0003", 1), "read_v": READ_VERSION}],
        )
        second = {k: v for k, v in first.items() if k != "A0001"}
        second["A0002"] = Listing({"01.mp3": (10, 2)}, None)
        second["A0004"] = Listing({"01.mp3": (10, 1)}, "cover.jpg")
        second["New"] = Listing({"01.mp3": (5, 5)}, None)
        assert bring(second) == ["A0002", "New"]
        rows = libraries.conn.execute("SELECT folder, cover, named FROM folders ORDER BY folder")
        outcomes.append([(f, c, bool(n)) for f, c, n in rows.fetchall()])
        assert "A0001" not in libraries.folders(library)
        assert libraries.indexed(library, "A0003") == {"01.mp3": (10, 1)}
        libraries.conn.close()
    assert outcomes[0] == outcomes[1]
    kept = {f: (c, n) for f, c, n in outcomes[0]}
    assert kept["A0004"] == ("cover.jpg", True) and kept["New"] == (None, False)
    assert kept["A0003"] == (None, False)  # to be summed up without the file that is gone


def test_what_is_kept_between_requests_follows_every_change(tmp_path: Path) -> None:
    """Folders, disc folders and credits are worked out once until something changes."""
    libraries, library = _index(tmp_path)
    libraries.conn.execute("DELETE FROM folders")
    for disc in ("Album/CD1", "Album/CD2"):
        libraries.plan(
            library,
            {
                **{f: Listing({"01.mp3": (10, 1)}, None) for f in libraries.folders(library)},
                disc: Listing({"01.mp3": (10, 1)}, None),
            },
        )
        libraries.keep(library, disc, [_file("01.mp3", "Album", 1)])
    assert libraries.discs(library) == {"Album": ["Album/CD1", "Album/CD2"]}
    # What is handed out is the asker's own.
    libraries.discs(library)["Album"].clear()
    libraries.folders(library).clear()
    assert libraries.discs(library) == {"Album": ["Album/CD1", "Album/CD2"]}
    libraries.hint(library, "Album", "apart", True)
    assert libraries.discs(library) == {}
    libraries.hint(library, "Album", "apart", False)
    libraries.moved(library, "Album/CD2", "Elsewhere", [_file("01.mp3", "Else", 1)], None)
    assert libraries.folders(library) == ["Album/CD1", "Elsewhere"]
    assert libraries.discs(library) == {}
    tagged = {**_file("01.mp3", "Else", 2)}
    tagged["tags"] = {"mb_albumartistid": "a", "albumartist": "Band", "mb_albumid": "r"}
    libraries.keep(library, "Elsewhere", [tagged])
    assert libraries.credited(library)[-1] == {
        "folder": "Elsewhere",
        "credits": [("a", "Band")],
        "release": "r",
    }
    # Each answer is the asker's own, however deep it is changed (F8 point 2).
    asked = libraries.credited(library)
    asked[-1]["credits"].clear()
    asked[-1]["release"] = "changed"
    asked.clear()
    assert libraries.credited(library)[-1] == {
        "folder": "Elsewhere",
        "credits": [("a", "Band")],
        "release": "r",
    }
    counts = libraries._counted(library)
    counts["files"] = -1
    assert libraries._counted(library)["files"] != -1
    libraries.left(library, "Elsewhere", [])
    assert libraries.folders(library) == ["Album/CD1"]
    assert [c["folder"] for c in libraries.credited(library)] == ["Album/CD1"]


def test_when_an_album_came_in_stays_with_it_as_its_discs_are_put_together(tmp_path: Path) -> None:
    libraries, library = _index(tmp_path)
    for disc, added in (("Album/CD1", "2026-02-01"), ("Album/CD2", "2026-01-01")):
        libraries.plan(library, {f"Album/CD{n}": Listing({"1": (1, 1)}, None) for n in (1, 2)})
        libraries.conn.execute("UPDATE folders SET added = ? WHERE folder = ?", (added, disc))
        libraries.keep(library, disc, [_file("01.mp3", "Album", 1)])
    libraries.moved(
        library, "Album", "New", [_file("1.mp3", "X", 2)], None, ["Album/CD1", "Album/CD2"]
    )
    assert libraries.covers(library) == {"New": (None, "2026-01-01")}


def test_only_what_is_read_again_if_lost_skips_waiting_for_the_disk(tmp_path: Path) -> None:
    libraries, _ = _index(tmp_path)
    conn = libraries.conn

    def level() -> int:
        return int(conn.execute("PRAGMA synchronous").fetchone()[0])

    assert level() == 2  # FULL: an undo record is on the disk before a file is written
    with relaxed(conn):
        assert level() == 1
        conn.execute("BEGIN")
        conn.execute("UPDATE folders SET cover = 'half.jpg'")
        # Something failed before its COMMIT: nothing half-kept, and the next can begin.
    assert level() == 2 and not conn.in_transaction
    assert conn.execute("SELECT cover FROM folders").fetchone()[0] is None
