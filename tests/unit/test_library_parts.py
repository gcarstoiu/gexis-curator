# SPDX-License-Identifier: GPL-3.0-or-later
"""Finding mounted folders, walking a library and naming it, without HTTP."""

import os
from pathlib import Path

from gexis_curator.library import cover_file, library_name, mounted_folders, walk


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
    (tmp_path / "A" / ".hidden.mp3").write_bytes(b"x")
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
