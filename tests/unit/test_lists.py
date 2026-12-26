# SPDX-License-Identifier: GPL-3.0-or-later
"""Cue sheets and playlists with the new names of the files they name (lists.py): the names
alone, in the character set the list has."""

import pytest

from gexis_curator import lists

WAS, NOW = "/m/band/tide rip", "/m/Band/2001 - Tide"
MOVED = lists.Moved(
    {
        f"{WAS}/01 star.flac": f"{NOW}/01 Star.flac",
        f"{WAS}/02 Café.flac": f"{NOW}/02 Café Noir.flac",
        f"{WAS}/CD2/01 moon.flac": f"{NOW}/2-01 Moon & Sea.flac",
    }
)


def renamed(text: str, ending: str, kind: str = "utf-8", was: str = WAS, now: str = NOW) -> str:
    out = lists.renamed(text.encode(kind), ending, MOVED, was, now)
    assert out is not None
    return out.decode(kind)


@pytest.mark.parametrize("kind", ["utf-8", "utf-8-sig", "utf-16", "cp1252"])
def test_a_cue_sheet(kind: str) -> None:
    cue = (
        'PERFORMER "Bänd"\r\nFILE "01 star.flac" WAVE\r\n  TRACK 01 AUDIO\r\n'
        '    TITLE "01 star.flac"\r\nFILE "02 Café.wav" WAVE\r\nFILE CD2\\01 moon.flac WAVE\r\n'
        'FILE "gone.flac" WAVE\r\n'
    )
    told = (
        cue.replace('FILE "01 star.flac"', 'FILE "01 Star.flac"')
        .replace("02 Café.wav", "02 Café Noir.wav")
        .replace("CD2\\01 moon.flac", "2-01 Moon & Sea.flac")
    )
    assert renamed(cue, ".cue", kind) == told


def test_playlists() -> None:
    begins, ends = "#EXTM3U\n#EXTINF:1,01 star.flac\n", "\nhttp://a/01 star.flac"
    m3u = f"{begins}01 star.flac\n./CD2/01 moon.flac{ends}"
    assert renamed(m3u, ".m3u") == f"{begins}01 Star.flac\n./2-01 Moon & Sea.flac{ends}"
    # With all its folders, as another program saw them.
    assert renamed("M:\\music\\band\\Tide Rip\\01 star.flac\n", ".m3u8") == (
        "M:\\music\\Band\\2001 - Tide\\01 Star.flac\n"
    )
    assert renamed("/x/band/tide rip/02%20Caf%C3%A9.flac", ".m3u8") == (
        "/x/Band/2001%20-%20Tide/02%20Caf%C3%A9%20Noir.flac"
    )
    assert renamed("[playlist]\nFile1=01 star.flac\nTitle1=01 star.flac\n", ".pls") == (
        "[playlist]\nFile1=01 Star.flac\nTitle1=01 star.flac\n"
    )
    assert renamed('<media src="CD2\\01 moon.flac"/>', ".wpl") == (
        '<media src="2-01 Moon &amp; Sea.flac"/>'
    )
    assert renamed("<location>file:///x/band/tide%20rip/01%20star.flac</location>", ".xspf") == (
        "<location>file:///x/Band/2001%20-%20Tide/01%20Star.flac</location>"
    )


def test_an_old_character_set_is_told_by_the_names_in_it() -> None:
    old, new = "/m/a/01 Звезда.mp3", "/m/b/01 Звезда и море.mp3"
    moved = lists.Moved({old: new})
    data = 'TITLE "Звезда"\nFILE "01 Звезда.mp3" MP3\n'.encode("cp1251")
    told = 'TITLE "Звезда"\nFILE "01 Звезда и море.mp3" MP3\n'.encode("cp1251")
    assert lists.renamed(data, ".cue", moved, "/m/a", "/m/b") == told
    # Or by the words of the new names, where the old ones don't say.
    moved = lists.Moved({"/m/a/t1.mp3": "/m/b/01 星の海.mp3"})
    data = 'TITLE "星の海"\nFILE "t1.mp3" MP3\n'.encode("cp932")
    told = 'TITLE "星の海"\nFILE "01 星の海.mp3" MP3\n'.encode("cp932")
    assert lists.renamed(data, ".cue", moved, "/m/a", "/m/b") == told
    # A name the set has no letters for stays; and every byte with it.
    data = 'TITLE "Caf\xe9"\nFILE "t1.mp3" MP3\n'.encode("latin-1")
    assert lists.renamed(data, ".cue", moved, "/m/a", "/m/b") is None


def test_nothing_to_change() -> None:
    assert lists.renamed(b"cover.jpg\nother.mp3\n", ".m3u", MOVED, WAS, NOW) is None
    assert lists.renamed(b"", ".cue", MOVED, WAS, NOW) is None
    # A list that stays in the artist's folder leads to where the tracks went.
    assert renamed("tide rip/01 star.flac", ".m3u", was="/m/band", now="/m/band") == (
        "../Band/2001 - Tide/01 Star.flac"
    )
