# SPDX-License-Identifier: GPL-3.0-or-later
"""Units for a real worker process, which a test starts (test_a_file_read_for_long.py)."""

from collections.abc import Mapping
from typing import Any

from gexis_curator import media


def quick(_subject: str, _params: Mapping[str, Any], _slots: Any) -> dict[str, Any]:
    return {"ok": True}


def stuck(_subject: str, _params: Mapping[str, Any], _slots: Any) -> dict[str, Any]:
    """Reads a file that never comes to an end; ends it as it is told to."""
    media.QUIET = 0.5
    try:
        with media.within(0):
            while True:
                pass
    except media.Overlong as error:
        return {"let_go": str(error)}
