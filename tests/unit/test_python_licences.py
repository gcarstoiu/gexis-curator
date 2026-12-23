# SPDX-License-Identifier: GPL-3.0-or-later
"""The image's Python licence check (tools/licences.py): the AGPL passes only for the
package bundled with its source offered (decision 0046)."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType


def _load(name: str) -> ModuleType:
    path = Path(__file__).resolve().parents[2] / "tools" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


licences = _load("licences")


def test_agpl_only_for_the_package_named() -> None:
    assert licences.compatible("AGPL-3.0-only", "essentia-tensorflow")
    assert licences.compatible("AGPL-3.0-only", "Essentia-Tensorflow")
    assert not licences.compatible("AGPL-3.0-only", "another-package")
    assert not licences.compatible("AGPL-3.0-only")


def test_compatible_licences_still_pass() -> None:
    assert licences.compatible("MIT", "anything")
    assert licences.compatible("MIT AND (Apache-2.0 OR BSD-3-Clause)")
    assert licences.compatible("MIT-CMU", "pillow")
    assert not licences.compatible("")
    assert not licences.compatible("CC-BY-NC-4.0", "essentia-tensorflow")
