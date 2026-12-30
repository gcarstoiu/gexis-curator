# SPDX-License-Identifier: GPL-3.0-or-later
"""Tempo, key, moods and styles from the sound, with Essentia, in a worker process
(Phase 16; decisions 0046 and 0047; Findings 010 and 011).

Each album is analysed in a worker of its own, at the priority the user chose, with
TensorFlow on one thread: its default threads cost 4.3 times the CPU time for the same
results (Finding 011). Essentia's own loader decodes every file but Opus, which crashes it;
Opus goes through Debian's opusdec. What is found becomes an edit of the album (editing.py),
so it waits in the preview and is written by apply, with its undo.
"""

from __future__ import annotations

import contextlib
import io
import os
import shutil
import subprocess
import sys
import wave
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any

import mutagen
from mediafile import MediaFile

from . import fresh, mend, several
from .editing import edit_album, tracks_of
from .proposals import TEMPLATE
from .slots import SlotClient

# The longest track analysed: 40 minutes took 2.4 GB (Finding 011).
LONGEST = 40 * 60
PROFILES = ("bgate", "edma", "temperley")
# Each mood head, the class its probability is of, and the value written.
HEADS = {
    "mood_happy": ("happy", "Happy"),
    "mood_sad": ("sad", "Sad"),
    "mood_relaxed": ("relaxed", "Relaxed"),
    "mood_aggressive": ("aggressive", "Aggressive"),
    "mood_party": ("party", "Party"),
    "danceability": ("danceable", "Danceable"),
    "mood_acoustic": ("acoustic", "Acoustic"),
    "mood_electronic": ("electronic", "Electronic"),
    "voice_instrumental": ("instrumental", "Instrumental"),
}
# "Written when the analysis is" (0047; cut-offs in Finding 011): tempo confidence, key
# profiles agreeing, a mood's probability, a style's mean activation over the album.
LEVELS: dict[str, dict[str, Any]] = {
    "sure": {"tempo": 1.5, "key": "all", "mood": 0.8, "style": 0.3},
    "fairly": {"tempo": 1.0, "key": "two", "mood": 0.65, "style": 0.2},
    "any": {"tempo": None, "key": "one", "mood": 0.5, "style": 0.1},
}
STYLES = 3
# The styles kept with an album's analysis, for the preview.
KEPT_STYLES = 10

# MTG's models (decision 0045), as published at essentia.upf.edu on 17 December 2026: each
# file's path there and SHA-256. The JSON files name each model's classes.
MODELS_URL = "https://essentia.upf.edu/models/"
EFFNET = "feature-extractors/discogs-effnet/discogs-effnet-bs64-1.pb"
STYLE_HEAD = "classification-heads/genre_discogs400/genre_discogs400-discogs-effnet-1"
MODEL_FILES: tuple[tuple[str, str], ...] = (
    (EFFNET, "3ed9af50d5367c0b9c795b294b00e7599e4943244f4cbd376869f3bfc87721b1"),
    (f"{STYLE_HEAD}.pb", "3885ba078a35249af94b8e5e4247689afac40deca4401a4bc888daf5a579c01c"),
    (f"{STYLE_HEAD}.json", "2d367319d9b782ffa10f69abf0e805b3ac4e10899025e5bdbaceda3919b243e0"),
    *(
        (f"classification-heads/{head}/{head}-discogs-effnet-1.{ext}", sha)
        for head, ext, sha in (
            (
                "mood_happy",
                "pb",
                "de322aee7f4da29ecbd149c86e7964bd6fabe41ca85698a0be40a39d49e88633",
            ),
            (
                "mood_happy",
                "json",
                "ed4601bc396b23367d29cf45aa327366cdfdbd3e2baeb7a3f7893237f1ffd9e6",
            ),
            ("mood_sad", "pb", "4865cba49968b6ec295db3e8af6b4a7bb506b1a646628b9f07ee9910d52df82c"),
            (
                "mood_sad",
                "json",
                "7f2c00099ad8255af33e43ab77d1ac2c86a1dd9f46d3e5ea2a9a52246f5033d9",
            ),
            (
                "mood_relaxed",
                "pb",
                "2c5aa6666b58fe80429a2dc677a135e9995922889b5a399af87d1c15f0ebb71d",
            ),
            (
                "mood_relaxed",
                "json",
                "86c0fe1c2c6d49bf08537bc2d3a602204feaede011ed119c1fc6c36270f60e6a",
            ),
            (
                "mood_aggressive",
                "pb",
                "7705284e3a67f23f04d3f2fd75e18a82c0e70db8875b7b6f7061f2432de80858",
            ),
            (
                "mood_aggressive",
                "json",
                "81773e95d78db1b93283d73b2d06344d1ff79685b57d9428a40d47fdfcf537b8",
            ),
            (
                "mood_party",
                "pb",
                "bbd773a27002978179dd6fc5ffb75b7c41e6a7e412b5c5254d51a025e5b9373e",
            ),
            (
                "mood_party",
                "json",
                "a7f15c6e05db7c3e9226646a87162ebb9cc00aea8bdbbc910aedafa7f4a8fdfb",
            ),
            (
                "danceability",
                "pb",
                "e1251f02cdc846445e2bc1fb3fe9963e32728c5c000e009188ae47c8963cb4c4",
            ),
            (
                "danceability",
                "json",
                "589e61dc05f0d7935be4b5fa7ab4341e5dc7cfecc6898f83503558564790cd75",
            ),
            (
                "mood_acoustic",
                "pb",
                "96a48d403f52fe9047214437fe396dd2f46699da765c911cd6dfbd456a20f733",
            ),
            (
                "mood_acoustic",
                "json",
                "45f61055d1d87d5e7f8a413b06b57eca20c3af1a23cf8912e0d916422e5207e1",
            ),
            (
                "mood_electronic",
                "pb",
                "74cb244069c3803d86e6ee7c2817ecac46e37ac2759c457fa2f20d2132a8cb8b",
            ),
            (
                "mood_electronic",
                "json",
                "150c21220b7f383868b60e495163498dbabfc4f73d4d1804f525ef352f2897b9",
            ),
            (
                "voice_instrumental",
                "pb",
                "c8033548e17c292874265db62e82a051247768d10375a35a769e7bf695f16acf",
            ),
            (
                "voice_instrumental",
                "json",
                "43ac2c3b055dfaed20f6232e0f10636c287f1c5a6e5bd02c5585860031964c8f",
            ),
        )
    ),
    ("LICENSE", "f0c076094cc08acb265ea3304ec522cf331917d19bdd271ed69f10ef174f3ea4"),
)


# Their size together, for the download's progress: 22 files (measured 17 December 2026).
MODEL_BYTES = 25_159_621


def models_ready(folder: Path) -> bool:
    """Every model file is there (each was checked against its checksum when downloaded)."""
    return all((folder / Path(path).name).is_file() for path, _ in MODEL_FILES)


# The worker's side ------------------------------------------------------------------

_tools: dict[str, Any] = {}


def _essentia(models: Path | None) -> dict[str, Any]:
    """Essentia's algorithms, made once per worker process; TensorFlow on one thread."""
    key = str(models)
    if key in _tools:
        return dict(_tools[key])
    for name in ("TF_NUM_INTRAOP_THREADS", "TF_NUM_INTEROP_THREADS", "OMP_NUM_THREADS"):
        os.environ[name] = "1"
    os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")
    with _quietly():
        return _made(key, models)


@contextlib.contextmanager
def _quietly() -> Iterator[None]:
    """Without the lines Essentia and TensorFlow write into the container's log as they load,
    past Python's own output. What goes wrong is raised, and told as any failure."""
    sys.stdout.flush()
    sys.stderr.flush()
    kept = [(fd, os.dup(fd)) for fd in (1, 2)]
    nowhere = os.open(os.devnull, os.O_WRONLY)
    try:
        for fd, _ in kept:
            os.dup2(nowhere, fd)
        yield
    finally:
        sys.stdout.flush()
        sys.stderr.flush()
        for fd, copy in kept:
            os.dup2(copy, fd)
            os.close(copy)
        os.close(nowhere)


def _made(key: str, models: Path | None) -> dict[str, Any]:
    import importlib

    essentia = importlib.import_module("essentia")
    # Before its algorithms are loaded, which has it say things already.
    essentia.log.warningActive = False
    essentia.log.infoActive = False
    es = importlib.import_module("essentia.standard")
    tools: dict[str, Any] = {
        "es": es,
        "rhythm": es.RhythmExtractor2013(method="multifeature"),
        "keys": {p: es.KeyExtractor(profileType=p, sampleRate=44100) for p in PROFILES},
    }
    if models is not None:
        import json

        def classes(stem: str) -> list[str]:
            return list(json.loads((models / f"{stem}.json").read_text())["classes"])

        tools["effnet"] = es.TensorflowPredictEffnetDiscogs(
            graphFilename=str(models / Path(EFFNET).name), output="PartitionedCall:1"
        )
        stem = Path(STYLE_HEAD).name
        tools["styles"] = es.TensorflowPredict2D(
            graphFilename=str(models / f"{stem}.pb"),
            input="serving_default_model_Placeholder",
            output="PartitionedCall:0",
        )
        tools["style_names"] = classes(stem)
        tools["heads"] = {
            head: (
                es.TensorflowPredict2D(
                    graphFilename=str(models / f"{head}-discogs-effnet-1.pb"),
                    output="model/Softmax",
                ),
                classes(f"{head}-discogs-effnet-1").index(HEADS[head][0]),
            )
            for head in HEADS
        }
    _tools.clear()
    _tools[key] = tools
    return dict(tools)


def _decode(path: Path, es: Any) -> Any:
    """Mono at 44,100 Hz: Essentia's loader, or opusdec for Opus (which crashes Essentia)."""
    opened = mutagen.File(str(path))
    if type(opened).__name__ != "OggOpus":
        with mend.begins_well(path, mend.of(opened)) as sound:
            return es.MonoLoader(filename=str(sound), sampleRate=44100)()
    import numpy as np

    # opusdec from Debian's opus-tools, on the path; the file is the only input.
    done = subprocess.run(  # noqa: S603
        ["opusdec", "--quiet", "--force-wav", "--rate", "48000", str(path), "-"],  # noqa: S607
        capture_output=True,
        timeout=600,
        check=True,
    )
    with wave.open(io.BytesIO(done.stdout)) as decoded:
        channels, rate = decoded.getnchannels(), decoded.getframerate()
        frames = decoded.readframes(decoded.getnframes())
    samples = np.frombuffer(frames, dtype="<i2").astype(np.float32) / 32768.0
    mono = samples.reshape(-1, channels).mean(axis=1).astype(np.float32)
    return es.Resample(inputSampleRate=rate, outputSampleRate=44100, quality=1)(mono)


def _track(path: Path, tools: Mapping[str, Any]) -> tuple[dict[str, Any], Any]:
    """One track's values, and its 400 style activations (or None without the models)."""
    es = tools["es"]
    audio = _decode(path, es)
    bpm, _ticks, confidence, _estimates, _intervals = tools["rhythm"](audio)
    keys = {}
    for profile, extractor in tools["keys"].items():
        key, scale, strength = extractor(audio)
        keys[profile] = [str(key), str(scale), round(float(strength), 3)]
    found: dict[str, Any] = {
        "bpm": round(float(bpm), 2),
        "bpm_confidence": round(float(confidence), 3),
        "keys": keys,
    }
    if "effnet" not in tools:
        return found, None
    low = es.Resample(inputSampleRate=44100, outputSampleRate=16000, quality=4)(audio)
    embeddings = tools["effnet"](low)
    if len(embeddings) == 0:
        return found, None  # shorter than one of the model's patches
    found["moods"] = {
        head: round(float(model(embeddings).mean(axis=0)[index]), 3)
        for head, (model, index) in tools["heads"].items()
    }
    return found, tools["styles"](embeddings).mean(axis=0)


# How many tracks of a folder are analysed before they are handed to the service, which keeps
# them: a folder of thousands takes hours, and Cancel or a restart comes between two pieces.
PIECE = 100


def analyse(here: Path, names: list[str], tools: Mapping[str, Any]) -> dict[str, Any]:
    """Every track's tempo, key and moods; and of the styles, which are the album's, the sum of
    its tracks' activations, and of how many."""
    tracks: dict[str, Any] = {}
    activations, heard = None, 0
    for name in names:
        path = here / name
        try:
            length = float(MediaFile(str(path)).length or 0)
        except Exception as error:
            tracks[name] = {"error": f"{type(error).__name__}", "disk": _disk(path)}
            continue
        if length > LONGEST:
            tracks[name] = {"skipped": "long"}
            continue
        try:
            found, acts = _track(path, tools)
        except Exception as error:
            tracks[name] = {"error": f"{type(error).__name__}", "disk": _disk(path)}
            continue
        tracks[name] = found
        if acts is not None:
            before = activations or [0.0] * len(acts)
            activations = [b + float(a) for b, a in zip(before, acts, strict=True)]
            heard += 1
    return {
        "tracks": tracks,
        "acts": activations or [],
        "heard": heard,
        "models": "effnet" in tools,
    }


def _disk(path: Path) -> str:
    """What the disk said, where it doesn't give a file whole."""
    try:
        with path.open("rb") as f:
            while f.read(1 << 20):
                pass
    except OSError as error:
        return error.strerror or type(error).__name__
    return ""


def together(one: Mapping[str, Any], more: Mapping[str, Any]) -> dict[str, Any]:
    """Two pieces of an album's analysis as one."""
    acts = [one["acts"], more["acts"]]
    return {
        "tracks": {**one["tracks"], **more["tracks"]},
        "acts": [a + b for a, b in zip(*acts, strict=True)] if all(acts) else acts[0] or acts[1],
        "heard": one["heard"] + more["heard"],
        "models": more["models"],
    }


def whole(part: Mapping[str, Any], tools: Mapping[str, Any]) -> dict[str, Any]:
    """An album's analysis, its styles worked out over all of its tracks: what is kept, and what
    the preview shows."""
    mean = [a / part["heard"] for a in part["acts"]]
    order = sorted(range(len(mean)), key=lambda i: -mean[i])[:KEPT_STYLES]
    styles = [[tools["style_names"][i], round(mean[i], 3)] for i in order]
    return {"tracks": part["tracks"], "styles": styles, "models": part["models"]}


def notation(key: list[Any]) -> str:
    """Standard notation: 'Am' for A minor, 'C' for C major (0046)."""
    return f"{key[0]}m" if key[1] == "minor" else str(key[0])


def style_name(label: str) -> str:
    """'Electronic---Techno' gives 'Techno': the style is what joins the genres (0046)."""
    return label.split("---", 1)[-1]


def tempo_sure(found: Mapping[str, Any], level: str) -> bool:
    least = LEVELS[level]["tempo"]
    if float(found.get("bpm") or 0) <= 0:
        return False
    confidence = float(found.get("bpm_confidence") or 0)
    if least is None:
        return True
    return bool(confidence > least if level == "sure" else confidence >= least)


def key_sure(found: Mapping[str, Any], level: str) -> bool:
    keys = found.get("keys") or {}
    if "bgate" not in keys:
        return False
    named = {p: (keys[p][0], keys[p][1]) for p in PROFILES if p in keys}
    need = LEVELS[level]["key"]
    if need == "all":
        return len(named) == len(PROFILES) and len(set(named.values())) == 1
    if need == "two":
        return bool(named.get("edma") == named["bgate"])
    return True


def moods_sure(found: Mapping[str, Any], level: str) -> list[str]:
    least = LEVELS[level]["mood"]
    moods = found.get("moods") or {}
    return [HEADS[h][1] for h in HEADS if float(moods.get(h, 0)) >= least]


def styles_sure(styles: list[list[Any]], level: str) -> list[str]:
    least = LEVELS[level]["style"]
    out: list[str] = []
    for label, value in styles:
        name = style_name(str(label))
        if float(value) >= least and name.lower() not in {o.lower() for o in out}:
            out.append(name)
    return out[:STYLES]


def _added(now: list[str], new: list[str]) -> list[str]:
    """What the file has, with the new values it lacks after it (any case)."""
    have = {v.lower() for v in now}
    return now + [v for v in new if v.lower() not in have]


def wanted(path: Path, found: Mapping[str, Any], styles: list[str], level: str) -> dict[str, Any]:
    """What the analysis would write to one file: a tempo or key only where it has none
    (0047); moods and styles added to what it has, as several values in every format
    (null-separated in ID3v2.3, several.py)."""
    media = MediaFile(str(path))
    listed = several.read(path)
    out: dict[str, Any] = {}
    if not media.bpm and tempo_sure(found, level):
        out["bpm"] = round(float(found["bpm"]))
    if not media.initial_key and key_sure(found, level):
        out["initial_key"] = notation(found["keys"]["bgate"])
    for field, new in (("mood", moods_sure(found, level)), ("genre", styles)):
        now = [str(v) for v in listed.get(field) or []]
        after = _added(now, new)
        if new and after != now:
            out[field] = after
    return out


# What a refresh calls each field, and another value of it.
FIELDS = {
    "bpm": ("Tempo", "Another tempo"),
    "initial_key": ("Key", "Another key"),
    "mood": ("Moods", "Other moods"),
    "genre": ("Styles", "Other styles"),
}
# What the curator wrote to a file, by the field: every value of its own so far. "unsure": the
# fields where that is only worked out from an analysis kept before it was noted.
Wrote = Mapping[str, list[Any]]


def wrote_before(
    found: Mapping[str, Any],
    styles: list[list[Any]],
    level: str,
    added: Mapping[str, list[str]] | None,
) -> dict[str, list[Any]]:
    """What an analysis from before that was noted wrote to one file. added: the styles and
    moods, where what was written says them."""
    out: dict[str, list[Any]] = {
        "bpm": [round(float(found["bpm"]))],
        "mood": moods_sure(found, level) if added is None else added["mood"],
        "genre": styles_sure(styles, level) if added is None else added["genre"],
        "unsure": ["genre", "mood"] if added is None else [],
    }
    if "bgate" in (found.get("keys") or {}):
        out["initial_key"] = [notation(found["keys"]["bgate"])]
    return out


def _with(wrote: Wrote, more: Mapping[str, list[Any]]) -> dict[str, list[Any]]:
    return {**wrote, **{f: list(dict.fromkeys([*wrote.get(f, []), *more[f]])) for f in more}}


def _added_to(path: Path, want: Mapping[str, Any]) -> dict[str, list[Any]]:
    """The curator's own of what is to be written to a file (wanted)."""
    listed = several.read(path) if want else {}
    return {
        f: [v for v in to if v not in (listed.get(f) or [])] if isinstance(to, list) else [to]
        for f, to in want.items()
    }


def _own(now: list[str], wrote: Wrote, field: str) -> list[str]:
    """What of a file's moods or genres isn't the curator's. Its styles come after those the
    file had: where it isn't sure, only those at the end are taken for its own, and never all."""
    theirs = wrote.get(field) or []
    if field not in wrote.get("unsure", []):
        return [v for v in now if v not in theirs]
    at = len(now)
    while at > 1 and now[at - 1] in theirs:
        at -= 1
    return now[:at]


class _Afresh:
    """One file in a refresh: what is written to it (want), with what it has now (changes); what
    stays though the analysis says otherwise (kept): edited by hand, or a tempo or key that
    isn't the curator's; and what the curator wrote to it by then (wrote)."""

    def __init__(
        self,
        path: Path,
        found: Mapping[str, Any],
        styles: list[str],
        level: str,
        wrote: Wrote,
        hand: Sequence[str],
        mine: bool,
    ) -> None:
        media = MediaFile(str(path))
        listed = several.read(path)
        self.want: dict[str, Any] = {}
        self.changes: dict[str, tuple[Any, Any]] = {}
        self.kept: dict[str, tuple[Any, Any]] = {}
        ours: dict[str, list[Any]] = {}
        single = {
            "bpm": round(float(found["bpm"])) if tempo_sure(found, level) else None,
            "initial_key": notation(found["keys"]["bgate"]) if key_sure(found, level) else None,
        }
        for field, value in single.items():
            now = getattr(media, field) or None
            if value is None or value == now:
                continue
            if mine or now is None or (now in wrote.get(field, []) and field not in hand):
                self.want[field], self.changes[field] = value, (now, value)
                ours[field] = [value]
            else:
                self.kept[field] = (now, value)
        for field, new in (("mood", moods_sure(found, level)), ("genre", styles)):
            has = [str(v) for v in listed.get(field) or []]
            own = _own(has, wrote, field)
            ours[field] = [v for v in has if v not in own]
            to = _added(own, new)
            if not new or sorted(v.lower() for v in to) == sorted(v.lower() for v in has):
                continue
            if mine or not has or field not in hand:
                self.want[field], self.changes[field] = to, (has, to)
                ours[field] += [v for v in to if v not in own]
            else:
                self.kept[field] = (has, to)
        unsure = ("unsure", *wrote.get("unsure", []))
        self.wrote = _with({f: v for f, v in wrote.items() if f not in unsure}, ours)


def _entries(tracks: Sequence[Mapping[str, tuple[Any, Any]]]) -> list[dict[str, Any]]:
    """What a refresh says of an album: each field that is another, and in how many tracks."""
    rows = []
    for field, (called, other) in FIELDS.items():
        each = [t[field] for t in tracks if field in t]
        if each and all(pair == each[0] for pair in each):
            rows.append(fresh.row(called, *each[0]))
        elif each:
            rows.append(fresh.row(called, f"{len(each):,} tracks", other))
    return [fresh.entry("sound", rows, n=sum(map(bool, tracks)))] if rows else []


def _why_none(part: Mapping[str, Any]) -> str:
    """Why no track of an album could be analysed."""
    said = next((t["disk"] for t in part["tracks"].values() if t.get("disk")), "")
    why = f"the disk gave an error ({said})" if said else "their sound couldn’t be decoded"
    return f"None of its {len(part['tracks']):,} tracks could be analysed: {why}."


def analyse_album(subject: str, params: Mapping[str, Any], slots: SlotClient) -> dict[str, Any]:
    """A sound unit: one album analysed, or a piece of it, unless its analysis is kept already,
    then what it would write worked out as an edit on top of what waits in the preview
    (editing.py). In a refresh that takes the place of what the curator wrote before."""
    here = Path(params["root"]) / subject
    names = tracks_of(here, params)
    if not names:
        return {"state": "nothing", "reason": "no audio files"}
    sound = params.get("stored")
    if sound and not any(name in (sound.get("tracks") or {}) for name in names):
        sound = None  # kept of files that had other names
    if not sound:
        models = Path(params["models"]) if params.get("models") else None
        tools = _essentia(models if models is not None and models_ready(models) else None)
        # A large folder a piece at a time, on from what is kept of it.
        part = params.get("part")
        if part and part["models"] != ("effnet" in tools):
            part = None
        left = [n for n in names if n not in part["tracks"]] if part else names
        # Not too many of them either: each is a step of the job's unit within the last.
        piece = max(PIECE, len(names) // 100)
        take = left if len(left) < piece * 3 // 2 else left[:piece]
        found = analyse(here, take, tools)
        part = together(part, found) if part else found
        if len(take) < len(left):
            return {"state": "part", "part": part, "seen": params.get("seen")}
        if all("error" in t for t in part["tracks"].values()):
            return {"state": "failed", "sound": whole(part, tools), "reason": _why_none(part)}
        sound = whole(part, tools)
    level = str(params.get("sure") or "sure")
    styles = styles_sure(sound.get("styles") or [], level)
    tracks: dict[str, Any] = {}
    again = fresh.asked(params)
    looked: list[_Afresh] = []
    heard = dict(sound.get("tracks") or {})
    for name in names:
        found = heard.get(name) or {}
        if "bpm" not in found:
            continue
        wrote = (params.get("wrote") or {}).get(name) or {}
        if again:
            hand = params.get("hand") or ()
            it = _Afresh(here / name, found, styles, level, wrote, hand, again.mine)
            looked.append(it)
            want, wrote = it.want, it.wrote
        else:
            want = wanted(here / name, found, styles, level)
            wrote = _with(wrote, _added_to(here / name, want))
        heard[name] = {**found, "wrote": wrote}
        if want:
            tracks[name] = want
    sound = {**sound, "tracks": heard}
    token = params.get("token")

    def analysed(edit: dict[str, Any] | None) -> dict[str, Any]:
        out = {"state": "analysed", "sound": sound, "edit": edit, "token": token}
        if again:
            went = (edit or {}).get("state") == "edited"
            new = _entries([it.changes for it in looked]) if went else []
            same = sum(1 for it in looked if not it.changes and not it.kept)
            kept = _entries([it.kept for it in looked])
            out["fresh"] = fresh.came(new, kept, {"sound": same})
        return out

    if not tracks:
        return analysed(None)
    edit = edit_album(
        subject,
        {
            "root": params["root"],
            "skip": params.get("skip", ()),
            "pieces": params.get("pieces"),
            "template": params.get("template") or TEMPLATE,
            "base": params.get("base"),
            "album": {},
            "tracks": tracks,
        },
        slots,
    )
    return analysed(edit)


def download_models(subject: str, params: Mapping[str, Any], slots: SlotClient) -> dict[str, Any]:
    """A models unit: one of MTG's model files from essentia.upf.edu, checked against its
    checksum, into the folder that replaces the old one once every file is there (sound.py).
    One unit a file, so the download's progress shows file by file (rc.6 findings)."""
    import hashlib

    from .matching import _session, install_hook

    sums = dict(MODEL_FILES)
    if subject not in sums:
        return {"state": "failed", "reason": "not one of the model files"}
    install_hook(slots, str(params["user_agent"]))
    part = Path(params["folder"] + ".part")
    part.mkdir(parents=True, exist_ok=True)
    response = _session().get(MODELS_URL + subject, timeout=120)
    if response.status_code != 200:
        raise RuntimeError(f"essentia.upf.edu answered HTTP {response.status_code}")
    data = response.content
    if hashlib.sha256(data).hexdigest() != sums[subject]:
        raise RuntimeError(f"{Path(subject).name} isn't the file expected")
    (part / Path(subject).name).write_bytes(data)
    return {"state": "downloaded", "bytes": len(data)}


def models_in_place(folder: Path) -> bool:
    """The downloaded files take the old folder's place, once every one is there."""
    part = folder.with_name(folder.name + ".part")
    if not models_ready(part):
        return False
    shutil.rmtree(folder, ignore_errors=True)
    part.rename(folder)
    return True
