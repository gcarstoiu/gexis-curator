# SPDX-License-Identifier: GPL-3.0-or-later
"""The dictionaries of LooseBook, used by several threads: the list (keep_up), a folder's
screen and what a job kept (refresh) each work in one of their own."""

import sys
import threading
from collections.abc import Callable, Iterator
from types import SimpleNamespace
from typing import Any

import pytest

from gexis_curator.loose_rows import Folder, LooseBook, _Library
from gexis_curator.piles import Piles


@pytest.fixture
def hurried() -> Iterator[None]:
    """Threads take turns as often as they can: what is rare in a day is seen in a second."""
    before = sys.getswitchinterval()
    sys.setswitchinterval(1e-6)
    yield
    sys.setswitchinterval(before)


def together(work: Callable[[int], None], threads: int = 8) -> list[str]:
    """What this raised, done by so many threads at once."""
    raised: list[str] = []

    def run(n: int) -> None:
        try:
            work(n)
        except Exception as error:
            raised.append(f"{type(error).__name__}: {error}")

    each = [threading.Thread(target=run, args=(n,)) for n in range(threads)]
    for thread in each:
        thread.start()
    for thread in each:
        thread.join()
    return raised


def book(**more: Any) -> LooseBook:
    libraries = SimpleNamespace(found=lambda number: {"id": number})
    marks = SimpleNamespace(of=lambda _name: ())
    jobs = SimpleNamespace(get=lambda _job: {"params": {"sort": {"Many": {"groups": []}}}})
    given: Any = {"proposals": None, "libraries": libraries, "jobs": jobs, "limits": None}
    given |= {"places": None, "marks": lambda _library: marks, **more}
    return LooseBook(**given)


def test_the_last_folders_kept(hurried: None, monkeypatch: pytest.MonkeyPatch) -> None:
    one = book()
    monkeypatch.setattr(LooseBook, "_made_of", lambda _s, found, *_: (found["id"],))
    monkeypatch.setattr(
        LooseBook,
        "_worked_out",
        lambda _s, found, *_: Folder(found, {}, Piles(), {}, {}, [], set()),
    )
    home = _Library("", {}, [])

    def work(n: int) -> None:
        for i in range(4000):
            one.folder(
                {"id": n * 10000 + i, "library": 1, "folder": "Many", "detail": {}}, home=home
            )

    assert together(work) == []


def test_what_jobs_are_to_write(hurried: None) -> None:
    """A folder's row says what is on its way (_going): each job's groups are kept."""
    one = book()

    def work(n: int) -> None:
        for i in range(1500):
            one._going({str(n * 10000 + i)}, "Many")

    assert together(work) == []
