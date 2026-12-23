# SPDX-License-Identifier: GPL-3.0-or-later
"""Stand-ins for drawing a notification's picture (strip.draw) that go wrong. They run in
real worker processes, which import this module by its name."""

import os
import signal
import time
from collections.abc import Mapping
from typing import Any

from gexis_curator.slots import SlotClient


def crash(_subject: str, _params: Mapping[str, Any], _slots: SlotClient) -> dict[str, Any]:
    """As a cover that breaks its decoder ends the process."""
    os.kill(os.getpid(), signal.SIGSEGV)
    return {}


def hang(_subject: str, _params: Mapping[str, Any], _slots: SlotClient) -> dict[str, Any]:
    time.sleep(60)
    return {}


def fail(_subject: str, _params: Mapping[str, Any], _slots: SlotClient) -> dict[str, Any]:
    raise RuntimeError("no memory left")
