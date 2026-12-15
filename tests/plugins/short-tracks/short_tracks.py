# SPDX-License-Identifier: GPL-3.0-or-later
"""An example report_check plugin: albums with tracks shorter than a setting."""

from collections.abc import Mapping, Sequence
from typing import Any


class ShortTracks:
    title = "Very short tracks"
    about = "Tracks shorter than the plugin's setting, which may be cut off."

    def __init__(self, settings: Mapping[str, Any]) -> None:
        self.seconds = float(settings["seconds"])

    def report(self, albums: Sequence[Mapping[str, Any]]) -> list[dict[str, str]]:
        found = []
        for album in albums:
            short = [
                f
                for f in album["files"]
                if not f.get("error") and (f.get("length") or 0) < self.seconds
            ]
            if short:
                noun = "track" if len(short) == 1 else "tracks"
                found.append(
                    {
                        "album": album["folder"],
                        "message": f"{len(short)} {noun} under {self.seconds:g} s",
                    }
                )
        return found
