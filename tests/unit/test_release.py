# SPDX-License-Identifier: GPL-3.0-or-later
"""A release is what was tried (rc.31 findings): the image and the tests install the versions
the lock files name, by checksum, and nothing is published before that commit's tests pass."""

from __future__ import annotations

import re
import tomllib
from pathlib import Path
from typing import Any

import pytest
import yaml  # type: ignore[import-untyped]

ROOT = Path(__file__).parents[2]
PROJECT = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
IMAGE, TESTS = "requirements.lock", "requirements-dev.lock"


def named(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def locked(path: str) -> dict[str, tuple[str, int]]:
    """Each package of a lock file: its version, and how many checksums it has."""
    found = {}
    for block in re.split(r"\n(?=\S)", (ROOT / path).read_text()):
        if match := re.match(r"([A-Za-z0-9._-]+)==([^\s\\]+)", block):
            sums = re.findall(r"--hash=sha256:[0-9a-f]{64}\b", block)
            found[named(match[1])] = (match[2], len(sums))
    return found


def asked(*extras: str) -> dict[str, str]:
    """What pyproject.toml asks for, each by one version."""
    rows = [*PROJECT["dependencies"]]
    for extra in extras:
        rows += PROJECT["optional-dependencies"][extra]
    pairs = [row.split("==") for row in rows]
    assert all(len(pair) == 2 for pair in pairs), rows
    return {named(name): version for name, version in pairs}


@pytest.mark.parametrize(("path", "extra"), [(IMAGE, "analysis"), (TESTS, "dev")])
def test_a_new_version_in_pyproject_needs_new_lock_files(path: str, extra: str) -> None:
    held = {name: version for name, (version, _) in locked(path).items()}
    wanted = asked(extra)
    assert {name: held.get(name) for name in wanted} == wanted, "run tools/lock.py"


def test_every_package_has_a_checksum_and_the_tests_have_the_images_versions() -> None:
    image, tests = locked(IMAGE), locked(TESTS)
    assert all(sums for _, sums in [*image.values(), *tests.values()])
    only = {named(row.split("==")[0]) for row in PROJECT["optional-dependencies"]["analysis"]}
    assert image.keys() - tests.keys() == only | {"six"}  # six: Essentia's own need
    assert {n: v[0] for n, v in image.items() if n in tests} == {
        n: v[0] for n, v in tests.items() if n in image
    }


def installs(text: str) -> list[str]:
    return re.findall(r"pip install [^\n&]*", text.replace("\\\n", " "))


def test_the_image_and_the_tests_install_from_the_lock_files() -> None:
    for text, path in (
        ((ROOT / "Dockerfile").read_text(), IMAGE),
        ((ROOT / ".github/workflows/tests.yml").read_text(), TESTS),
    ):
        packages, project = installs(text)
        assert "--require-hashes" in packages and "--no-deps" in packages
        assert f"-r {path}" in packages
        assert "--no-deps" in project
    # The build is given only what .dockerignore names.
    assert f"!{IMAGE}" in (ROOT / ".dockerignore").read_text().splitlines()
    assert f"cache-dependency-path: {TESTS}" in (ROOT / ".github/workflows/tests.yml").read_text()


def workflow(name: str) -> dict[Any, Any]:
    found: dict[Any, Any] = yaml.safe_load((ROOT / ".github/workflows" / name).read_text())
    # YAML reads the key "on" as true.
    return {**found, "on": found.get("on", found.get(True))}


def test_nothing_is_published_before_the_tests_of_that_commit_pass() -> None:
    image, tests = workflow("image.yml"), workflow("tests.yml")
    # Either main's, on the very commit the tag names, which aren't run again (they take half an
    # hour), or those of the tag's own run.
    [look] = image["jobs"]["tested"]["steps"]
    for asked in ("tests.yml/runs", "head_sha=$GITHUB_SHA", "event=push", "branch=main"):
        assert asked in look["run"]
    assert look["run"].count("status=success") == 2
    # Or a pull request's, on a commit with exactly the same files.
    assert '[ "$same" = "$tree" ] || continue' in look["run"]
    assert image["jobs"]["tests"]["uses"] == "./.github/workflows/tests.yml"
    assert image["jobs"]["tests"]["needs"] == "tested"
    runs = "github.ref_type == 'tag' && needs.tested.outputs.passed == 'false'"
    assert image["jobs"]["tests"]["if"] == runs
    publish = image["jobs"]["publish"]
    assert set(publish["needs"]) == {"build", "tested", "tests"}
    # Skipped is only good enough where they were found to have passed: a look that failed skips
    # them too.
    assert " ".join(publish["if"].split()) == (
        "!cancelled() && github.ref_type == 'tag' && needs.build.result == 'success' && "
        "(needs.tests.result == 'success' || "
        "(needs.tests.result == 'skipped' && needs.tested.outputs.passed == 'true'))"
    )
    assert "workflow_call" in tests["on"]
    # A branch's are its pull request's, and a tag's the Image workflow's: each commit's run once.
    assert tests["on"]["push"] == {"branches": ["main"]}
    assert tests["on"]["pull_request"] == {"branches": ["main"]}
    assert "tags" in image["on"]["push"]
