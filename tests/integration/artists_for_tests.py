# SPDX-License-Identifier: GPL-3.0-or-later
"""Stands in for artists.look_up in the worker: what its sources have for an artist is what
is in a folder beside the curator's, one for each artist."""

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from gexis_curator.artists import Failed, afresh, keep_picture
from gexis_curator.slots import SlotClient


def look_up(subject: str, params: Mapping[str, Any], _slots: SlotClient) -> dict[str, Any]:
    staging = Path(params["staging"])
    has = staging.parent.parent / "sources" / subject
    if (has / "down").exists():
        raise Failed("webservice.fanart.tv answered HTTP 502")
    found: dict[str, Any] = {"facts": {"name": subject[0].upper(), "type": "Group"}}
    asked = (params.get("refresh") or {}).get("topics", ["picture", "background", "bio"])
    for topic in ("picture", "background"):
        if topic in asked and (has / f"{topic}.jpg").exists():
            staged = keep_picture(staging, (has / f"{topic}.jpg").read_bytes())
            found[topic] = {"staged": staged, "source": "fanart.tv", "page": "", "licence": ""}
    if "bio" in asked and (has / "bio.json").exists():
        found["bios"] = [
            {"text": text, "source": source, "page": "", "licence": ""}
            for source, text in json.loads((has / "bio.json").read_text()).items()
        ]
        found["bio"] = found["bios"][0]
    found["state"] = "found" if len(found) > 1 else "nothing"
    return afresh(found, params) if params.get("refresh") else found
