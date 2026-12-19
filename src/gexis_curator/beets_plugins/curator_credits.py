# SPDX-License-Identifier: GPL-3.0-or-later
"""A beets plugin, loaded by the curator's matching only: each recording's credits beets
reads but doesn't keep, from the same MusicBrainz answer (decision 0067). Conductors,
performers with what they play or sing, producers, engineers and mixers; the work a
movement is part of, and the movement's number and name."""

from __future__ import annotations

from typing import Any

from beets.plugins import BeetsPlugin

# MusicBrainz's relation types, as the curator keeps them.
_LISTS = {
    "conductor": "conductors",
    "producer": "producers",
    "engineer": "engineers",
    "mix": "mixers",
}
_PLAYING = ("instrument", "vocal", "performer", "performing orchestra")


def _role(relation: dict[str, Any]) -> str:
    """What a performer did, as Picard names it: the instrument, the kind of voice,
    "orchestra", or nothing for a performer otherwise unnamed."""
    kind = relation.get("type")
    said = [str(a) for a in relation.get("attributes") or [] if a]
    if kind == "performing orchestra":
        return "orchestra"
    if kind == "vocal":
        return ", ".join(said) if said else "vocals"
    return ", ".join(said)


def credits(recording: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for relation in recording.get("artist_relations") or []:
        name = (relation.get("artist") or {}).get("name")
        kind = relation.get("type")
        if not name:
            continue
        if kind in _LISTS:
            names = out.setdefault(_LISTS[kind], [])
            if name not in names:
                names.append(name)
        elif kind in _PLAYING:
            played = out.setdefault("performers", [])
            pair = [_role(relation), name]
            if pair not in played:
                played.append(pair)
    for performance in recording.get("work_relations") or []:
        if performance.get("type") != "performance":
            continue
        work = performance.get("work") or {}
        for part in work.get("work_relations") or []:
            # Backward: the recording's work is a part of this one.
            if part.get("type") != "parts" or part.get("direction") != "backward":
                continue
            parent = str((part.get("work") or {}).get("title") or "")
            if not parent:
                continue
            out["parentwork"] = parent
            order = part.get("ordering_key")
            if isinstance(order, int) and order > 0:
                out["movement"] = order
            title = str(work.get("title") or "")
            # "Concerto …: I. Allegro" is the movement "I. Allegro" of "Concerto …".
            name = title[len(parent) :].lstrip(" :.-–—") if title.startswith(parent) else title
            if name:
                out["movementname"] = name
            break
        if "parentwork" in out:
            break
    return out


class CuratorCredits(BeetsPlugin):
    def __init__(self) -> None:
        super().__init__()
        # beets types a listener as returning nothing; mb_track_extract keeps what it returns.
        self.register_listener("mb_track_extract", self.extract)  # type: ignore[call-overload]

    def extract(self, data: dict[str, Any]) -> dict[str, Any]:
        return credits(data)
