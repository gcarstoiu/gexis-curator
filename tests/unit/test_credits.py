# SPDX-License-Identifier: GPL-3.0-or-later
"""The credits mediafile has no field for (decision 0067), written and read back in each
tag format, and taken from a recording as MusicBrainz gives it."""

import shutil
from pathlib import Path
from typing import Any

import mutagen
import mutagen.id3 as id3
import pytest
from mediafile import MediaFile

from gexis_curator import applying, credits
from gexis_curator.beets_plugins.curator_credits import credits as from_recording
from gexis_curator.tags import old_tags

SILENCE = Path(__file__).parents[1] / "fixtures" / "free" / "silence"
GIVEN: dict[str, Any] = {
    "conductors": ["Made-up Conductor"],
    "performers": [["violin", "Made-up Soloist"], ["orchestra", "Made-up Orchestra"]],
    "producers": ["Made-up Producer"],
    "engineers": ["Made-up Engineer"],
    "mixers": ["Made-up Mixer"],
    "work": "Concerto no. 1",
    "movementname": "I. Allegro",
    "movement": 1,
}


@pytest.mark.parametrize(
    ("source", "v23", "lacks"),
    [
        ("silence.flac", False, ()),
        ("silence.ogg", False, ()),
        ("silence.mp3", False, ()),
        ("silence.mp3", True, ()),
        ("silence.m4a", False, ("performers",)),
    ],
)
def test_credits_are_written_and_read_back(
    tmp_path: Path, source: str, v23: bool, lacks: tuple[str, ...]
) -> None:
    path = tmp_path / source
    shutil.copyfile(SILENCE / source, path)
    media = MediaFile(str(path))
    media.arrangers = ["Made-up Arranger"]  # mediafile's own, in ID3's TIPL with the rest
    media.save()
    credits.write(path, {k: v for k, v in GIVEN.items() if k not in lacks}, v23)
    assert credits.read(path) == {k: v for k, v in GIVEN.items() if k not in lacks}
    assert MediaFile(str(path)).arrangers == ["Made-up Arranger"]
    # What the curator writes is never offered among the old tags.
    assert old_tags(MediaFile(str(path))) == (["TSSE"] if source == "silence.mp3" else [])
    # Taken off again; the arranger stays.
    credits.write(path, dict.fromkeys(GIVEN), v23)
    assert credits.read(path) == {}
    assert MediaFile(str(path)).arrangers == ["Made-up Arranger"]


def test_id3v23_keeps_its_credits_in_ipls(tmp_path: Path) -> None:
    path = tmp_path / "a.mp3"
    shutil.copyfile(SILENCE / "silence.mp3", path)
    credits.write(path, GIVEN, True)
    raw: Any = id3.ID3(str(path), translate=False)  # type: ignore[no-untyped-call]
    assert raw.version[:2] == (2, 3)
    assert raw.getall("IPLS") and not raw.getall("TMCL") and not raw.getall("TIPL")
    assert raw.getall("TPE3")[0].text == ["Made-up Conductor"]


def test_a_recording_s_credits_as_musicbrainz_gives_them() -> None:
    """Shaped as beets hands a recording to its plugins: the sample release's first track
    (Vivaldi, The Four Seasons; MusicBrainz, 19 December 2026), names made up."""
    person = {"name": "Made-up Conductor", "id": "c", "sort_name": "Conductor, Made-up"}
    recording = {
        "artist_relations": [
            {"type": "conductor", "attributes": [], "artist": person},
            {"type": "instrument", "attributes": ["violin"], "artist": {"name": "Made-up Soloist"}},
            {
                "type": "performing orchestra",
                "attributes": [],
                "artist": {"name": "Made-up Orchestra"},
            },
            {"type": "vocal", "attributes": [], "artist": {"name": "Made-up Singer"}},
            {"type": "producer", "attributes": [], "artist": {"name": "Made-up Producer"}},
        ],
        "work_relations": [
            {
                "type": "performance",
                "work": {
                    "title": "Concerto no. 1: I. Allegro",
                    "work_relations": [
                        {"type": "arrangement", "direction": "forward", "work": {"title": "Else"}},
                        {
                            "type": "parts",
                            "direction": "backward",
                            "ordering_key": 1,
                            "work": {"title": "Concerto no. 1"},
                        },
                    ],
                },
            }
        ],
    }
    assert from_recording(recording) == {
        "conductors": ["Made-up Conductor"],
        "performers": [
            ["violin", "Made-up Soloist"],
            ["orchestra", "Made-up Orchestra"],
            ["vocals", "Made-up Singer"],
        ],
        "producers": ["Made-up Producer"],
        "parentwork": "Concerto no. 1",
        "movement": 1,
        "movementname": "I. Allegro",
    }
    assert from_recording({}) == {}


def test_an_orchestra_is_written_as_band_too(tmp_path: Path) -> None:
    """Finding 015: Lyrion showed an orchestra only as BAND (TXXX:BAND)."""
    for source, key in (("silence.flac", "BAND"), ("silence.mp3", "TXXX:BAND")):
        path = tmp_path / source
        shutil.copyfile(SILENCE / source, path)
        credits.write(path, {"performers": GIVEN["performers"]}, False)
        raw: Any = mutagen.File(str(path))
        found = raw.tags.getall(key)[0].text if key.startswith("TXXX") else raw.tags[key]
        assert list(found) == ["Made-up Orchestra"]


def test_an_id3v23_file_keeps_its_disc_subtitle(tmp_path: Path) -> None:
    """Finding 015: Lyrion reads TSST in ID3v2.3, as Picard writes it there; mediafile's
    saving as v2.3 drops it, so applying writes it again, and keeps it through later
    changes."""
    path = tmp_path / "a.mp3"
    shutil.copyfile(SILENCE / "silence.mp3", path)
    applying._edit([{"field": "disctitle", "from": None, "to": "Made-up disc"}], None, True)(path)
    assert credits.v23_disctitle(path) == "Made-up disc"
    assert MediaFile(str(path)).disctitle == "Made-up disc"
    applying._edit([{"field": "title", "from": None, "to": "Another"}], None, True)(path)
    assert credits.v23_disctitle(path) == "Made-up disc"
    raw: Any = id3.ID3(str(path), translate=False)  # type: ignore[no-untyped-call]
    assert raw.version[:2] == (2, 3)
