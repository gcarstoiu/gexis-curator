# SPDX-License-Identifier: GPL-3.0-or-later
"""What a tool or a service says that no one planned for, and two threads at one folder's names."""

import stat
import threading
import time
from pathlib import Path

import pytest

from gexis_curator import limits, matching, mirror, named


@pytest.mark.parametrize("value", ["9" * 13, "9" * 400, "²", "٣"])
def test_a_wait_asked_for_is_a_time_that_can_be_shown(value: str) -> None:
    asked = limits.retry_after(value)
    assert asked is None or asked <= limits.LONGEST_WAIT
    if asked is not None:
        assert limits.clock_time(time.time() + asked)


def test_a_time_that_no_clock_shows_is_told_in_words() -> None:
    assert limits.clock_time(1e15) == "much later"


def test_fpcalc_that_speaks_in_another_encoding_is_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    tool = tmp_path / "fpcalc"
    tool.write_text(
        '#!/bin/sh\nprintf \'{"duration": 10, "fingerprint": "AQAA"}\'\nprintf \'\\377\\376\' >&2\n'
    )
    tool.chmod(tool.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("PATH", f"{tmp_path}:/usr/bin:/bin")
    assert matching.fingerprint(tmp_path / "x.mp3") == (10, "AQAA")


def test_fpcalc_whose_answer_is_no_json_makes_no_fingerprint(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    tool = tmp_path / "fpcalc"
    tool.write_text("#!/bin/sh\nprintf '\\377 not json'\n")
    tool.chmod(tool.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("PATH", f"{tmp_path}:/usr/bin:/bin")
    assert matching.fingerprint(tmp_path / "x.mp3", again=False) is None


def test_names_asked_by_two_threads_are_built_once(monkeypatch: pytest.MonkeyPatch) -> None:
    """A second thread that finds them being built waits; it never sees half of the index."""
    own = {f"{n:02}.mp3": named.Own(title=f"Song {n}") for n in range(30)}
    real = named._read

    def slow(file: str, mine: named.Own) -> object:
        time.sleep(0.002)
        return real(file, mine)

    monkeypatch.setattr(named, "_read", slow)
    one = named.Names(own)
    seen: list[int] = []

    def ask() -> None:
        one._build()
        seen.append(len(one._info))

    threads = [threading.Thread(target=ask) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert seen == [30, 30, 30, 30]


@pytest.mark.parametrize("text", ["http://[::1", "http://[192.168.1.10]:5000", "http://a]b:5000"])
def test_an_address_with_a_bracket_too_many_is_refused_with_words(text: str) -> None:
    """Settings, Services and keys: no address, not an error of the curator's."""
    assert mirror.address(text) is None
