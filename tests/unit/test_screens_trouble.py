# SPDX-License-Identifier: GPL-3.0-or-later
"""What the screens say when something is wrong: the curator not answering, a library
folder that is gone, the service's own words for a full disk, and what a job waits for. They
are read from the screens' code, as the other tests of the screens are."""

from __future__ import annotations

from pathlib import Path

UI = Path(__file__).parents[2] / "ui" / "src"


def read(name: str) -> str:
    return (UI / name).read_text()


def test_the_page_says_when_the_curator_is_down_and_reads_again_when_back() -> None:
    assert "The curator isn’t answering. What you see is from" in read("App.svelte")
    api = read("lib/api.js")
    assert "answered(false)" in api and "answered(" in api
    assert "whenBack(catchUp)" in read("lib/events.svelte.js")
    # What is open: a mixed folder's group, an album's panel, Identify's open row.
    for screen in (
        "screens/identify/MixedScreen.svelte",
        "screens/Library.svelte",
        "screens/Identify.svelte",
    ):
        assert "down.back" in read(screen), screen


def test_a_folder_that_is_gone_has_its_notice() -> None:
    notice = read("screens/shared/EmptyNotice.svelte")
    assert "l.empty || l.gone" in notice
    assert "isn’t there." in notice


def test_a_list_that_could_not_be_read_says_the_services_words() -> None:
    assert "refused.text" in read("screens/shared/ListWait.svelte")
    live = read("lib/live.svelte.js")
    assert "'room'" in live and "'records'" in live


def test_what_a_job_waits_for_is_said_where_jobs_are_shown() -> None:
    jobs = read("lib/jobs.svelte.js")
    assert "waiting_for" in jobs and "export function holdOnLibrary" in jobs
    for screen in (
        "screens/shared/RunningNow.svelte",
        "lib/mixed.svelte.js",
        "screens/library/RefreshSheet.svelte",
    ):
        text = read(screen)
        assert "waitsFor" in text or "holdOnLibrary" in text, screen


def test_asking_says_when_the_service_does_not_answer() -> None:
    asking = read("screens/shared/Asking.svelte")
    assert "isn’t answering" in asking and "is busy" in asking and "It is asked again." in asking


def test_a_row_that_could_not_be_looked_up_has_try_again_as_its_button() -> None:
    identify = read("screens/Identify.svelte")
    assert "label: x.st === 'failed' ? 'Try again' : 'Identify'" in identify


def test_a_field_a_file_cant_take_is_marked_and_shown_when_save_is_pressed() -> None:
    edit = read("screens/shared/EditSheet.svelte")
    # Every field with a number: marked and said to be invalid, the dates too.
    for key in ("disc", "track", "bpm"):
        assert f"aria-invalid={{badValue('{key}', tracks[name].{key}) ? 'true' : 'false'}}" in edit
    assert "aria-invalid={dateBad(key) ? 'true' : 'false'}" in edit
    # Save can be pressed; it brings the first such field into view instead.
    assert "disabled={busy || !changed || !detail || unreadable.length > 0} onclick={add}" in edit
    assert "if (badDate || badNumbers.length) return showBad();" in edit
    assert "scrollIntoView({ block: 'center' })" in edit


def test_home_says_when_the_music_is_under_a_minute_in_the_words_used_elsewhere() -> None:
    home = read("screens/Home.svelte")
    assert "import { lasting } from '../lib/lasting.js';" in home
    assert "if (seconds < 60) return [lasting(seconds), 'of music'];" in home
    assert "`${one}${n === 1 ? '' : 's'} of music`" in home
