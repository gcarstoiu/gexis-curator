# SPDX-License-Identifier: GPL-3.0-or-later
"""The image's Debian licence list (tools/debian_licences.py, Phase 12, M16): packages
and their sources read from dpkg's status, licences from machine-readable copyright
files, and the refusals that stop the build. The fixtures are written for these tests."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType

TOOLS = Path(__file__).parents[2] / "tools"


def _load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, TOOLS / f"{name}.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


debian = _load("debian_licences")
sources_tool = _load("debian_sources")

STATUS = """\
Package: tinyutil
Status: install ok installed
Section: utils
Architecture: amd64
Version: 1.2-3
Description: a made-up tool
 with a second line

Package: libtiny1
Status: install ok installed
Section: libs
Architecture: amd64
Source: tiny (1.2-3)
Version: 1.2-3+b1

Package: libtiny-data
Status: install ok installed
Section: libs
Architecture: all
Source: tiny
Version: 1.2-3

Package: gone
Status: deinstall ok config-files
Section: utils
Version: 0.1-1
"""

MACHINE_READABLE = """\
Format: https://www.debian.org/doc/packaging-manuals/copyright-format/1.0/
Upstream-Name: tiny

Files: *
Copyright: 2026 Someone
License: GPL-2+
 The full text is in /usr/share/common-licenses/GPL-2.

Files: lib/*
Copyright: 2026 Someone Else
License: LGPL-2.1+ or BSD-3-clause

Files: debian/*
Copyright: 2026 A Packager
License: GPL-2+

License: BSD-3-clause
 A stand-alone licence paragraph, which names no files.
"""

FREE_FORM = """\
This package was put together by a packager.

It is licensed under the terms of the GNU General Public License, version 2 or later.
"""


def test_installed_packages_and_their_sources() -> None:
    rows = debian.installed(STATUS)
    assert [r["package"] for r in rows] == ["tinyutil", "libtiny1", "libtiny-data"]
    tool, lib, data = rows
    # No Source field: the package is its own source.
    assert (tool["source"], tool["source_version"]) == ("tinyutil", "1.2-3")
    # A rebuild (+b1) names its source's version.
    assert (lib["source"], lib["source_version"], lib["version"]) == ("tiny", "1.2-3", "1.2-3+b1")
    # A source named without a version has the binary's.
    assert (data["source"], data["source_version"]) == ("tiny", "1.2-3")


def test_licences_from_a_machine_readable_file() -> None:
    assert debian.licences(MACHINE_READABLE) == ["GPL-2+", "LGPL-2.1+ or BSD-3-clause"]


def test_a_free_form_file_is_not_read() -> None:
    assert debian.licences(FREE_FORM) is None


def _row(
    section: str = "libs", copyright: str = "/c", licences: list[str] | str | None = None
) -> dict[str, object]:
    return {"section": section, "copyright": copyright, "licences": licences or ["MIT"]}


def test_what_stops_the_build() -> None:
    assert debian.refusals(_row()) == []
    assert debian.refusals(_row(licences=debian.NOT_MACHINE_READABLE)) == []
    assert debian.refusals(_row(section="non-free/libs")) == [
        "from Debian's non-free area, not main"
    ]
    assert debian.refusals(_row(section="contrib/utils")) == [
        "from Debian's contrib area, not main"
    ]
    assert debian.refusals(_row(copyright="")) == ["no copyright file, so its notices can't ship"]
    assert debian.refusals(_row(licences=["AGPL-3+"])) == ["names the AGPL"]
    assert debian.refusals(_row(licences=["Affero-GPL"])) == ["names the AGPL"]


def test_each_source_package_once() -> None:
    rows = debian.installed(STATUS)
    assert sources_tool.sources(rows) == [("tiny", "1.2-3"), ("tinyutil", "1.2-3")]
