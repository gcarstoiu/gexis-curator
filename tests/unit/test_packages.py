# SPDX-License-Identifier: GPL-3.0-or-later
"""A plugin's package (Phase 9): what the catalogue's check and the install accept."""

from __future__ import annotations

import gzip
import io
import json
import tarfile
from pathlib import Path

import pytest

from gexis_curator import packages
from gexis_curator.plugins import Refused

FIXTURES = Path(__file__).parents[1] / "plugins"


def tar_of(members: list[tuple[tarfile.TarInfo, bytes | None]]) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w", format=tarfile.PAX_FORMAT) as tar:
        for info, data in members:
            if data is None:
                tar.addfile(info)
            else:
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))
    return gzip.compress(buffer.getvalue(), mtime=0)


def file(name: str, data: bytes) -> tuple[tarfile.TarInfo, bytes]:
    return tarfile.TarInfo(name), data


MANIFEST = (FIXTURES / "short-tracks" / "plugin.json").read_bytes()
CODE = (FIXTURES / "short-tracks" / "short_tracks.py").read_bytes()


def test_a_plugin_folder_packs_the_same_bytes_each_time_and_passes() -> None:
    first = packages.pack(FIXTURES / "short-tracks")
    assert first == packages.pack(FIXTURES / "short-tracks")
    checked = packages.check(first)
    assert (checked.plugin.id, checked.plugin.version, checked.files) == (
        "short-tracks",
        "0.1.0",
        2,
    )


def test_unpack_puts_the_files_in_place(tmp_path: Path) -> None:
    archive = tar_of([file("./plugin.json", MANIFEST), file("./short_tracks.py", CODE)])
    checked = packages.unpack(archive, tmp_path / "short-tracks")
    assert sorted(p.name for p in (tmp_path / "short-tracks").iterdir()) == [
        "plugin.json",
        "short_tracks.py",
    ]
    assert checked.plugin.folder == str(tmp_path / "short-tracks")


def symlink() -> tuple[tarfile.TarInfo, None]:
    info = tarfile.TarInfo("link.py")
    info.type, info.linkname = tarfile.SYMTYPE, "short_tracks.py"
    return info, None


def hardlink() -> tuple[tarfile.TarInfo, None]:
    info = tarfile.TarInfo("again.py")
    info.type, info.linkname = tarfile.LNKTYPE, "short_tracks.py"
    return info, None


@pytest.mark.parametrize(
    ("extra", "reason"),
    [
        ([symlink()], "a link, device or pipe"),
        ([hardlink()], "a link, device or pipe"),
        ([file("short_tracks.py", b"x = 1\n")], "in the package twice"),
        ([file("../outside.py", b"x")], "points outside the package"),
        ([file("/etc/outside.py", b"x")], "points outside the package"),
        ([file(".hidden", b"x")], "is hidden"),
        ([file("lib/speedup.so", b"x")], "compiled code"),
        ([file("lib/cache.pyc", b"x")], "compiled code"),
        ([file("lib/helper.py", b"\x7fELF\x02\x01")], "compiled code"),
    ],
)
def test_refused_members(
    tmp_path: Path, extra: list[tuple[tarfile.TarInfo, bytes | None]], reason: str
) -> None:
    archive = tar_of([file("plugin.json", MANIFEST), file("short_tracks.py", CODE), *extra])
    with pytest.raises(Refused, match=reason):
        packages.unpack(archive, tmp_path / "plugin")
    assert not (tmp_path / "plugin").exists()


def test_plugin_json_must_be_at_the_top(tmp_path: Path) -> None:
    archive = tar_of([file("short-tracks/plugin.json", MANIFEST)])
    with pytest.raises(Refused, match="not at the top"):
        packages.unpack(archive, tmp_path / "plugin")
    assert not (tmp_path / "plugin").exists()


def test_not_a_tar_gz(tmp_path: Path) -> None:
    with pytest.raises(Refused, match=r"readable \.tar\.gz"):
        packages.unpack(b"plain text", tmp_path / "plugin")


def test_sizes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    archive = tar_of([file("plugin.json", MANIFEST), file("short_tracks.py", CODE)])
    monkeypatch.setattr(packages, "MAX_BYTES", len(archive) - 1)
    with pytest.raises(Refused, match="larger than"):
        packages.check(archive)
    monkeypatch.setattr(packages, "MAX_BYTES", 10**6)
    monkeypatch.setattr(packages, "MAX_UNPACKED", 1000)
    with pytest.raises(Refused, match="unpacks to more than"):
        packages.check(archive)
    monkeypatch.setattr(packages, "MAX_UNPACKED", 10**6)
    monkeypatch.setattr(packages, "MAX_FILES", 1)
    with pytest.raises(Refused, match="more than 1 files"):
        packages.check(archive)


def test_the_manifest_is_the_curator_s_own_check(tmp_path: Path) -> None:
    broken = json.loads(MANIFEST)
    broken["contract"] = 9
    archive = tar_of([file("plugin.json", json.dumps(broken).encode())])
    with pytest.raises(Refused, match="asks for contract 9"):
        packages.unpack(archive, tmp_path / "plugin")
    assert not (tmp_path / "plugin").exists()


def test_container_plugins_are_not_installed_from_a_package() -> None:
    manifest = json.loads(MANIFEST)
    manifest.update(form="container", entry="http://moods:8080")
    archive = tar_of([file("plugin.json", json.dumps(manifest).encode())])
    with pytest.raises(Refused, match="must be python, not 'container'"):
        packages.check(archive)


def test_replace_folder_swaps_in_the_new_one(tmp_path: Path) -> None:
    final = tmp_path / "short-tracks"
    final.mkdir()
    (final / "old.py").write_text("old")
    staged = tmp_path / ".staging"
    staged.mkdir()
    (staged / "new.py").write_text("new")
    packages.replace_folder(staged, final)
    assert [p.name for p in final.iterdir()] == ["new.py"]
    assert sorted(p.name for p in tmp_path.iterdir()) == ["short-tracks"]
