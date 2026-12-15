# SPDX-License-Identifier: GPL-3.0-or-later
"""Every outgoing request names the curator (Phase 3, criterion 3): it can only leave
through the one client outside.py makes, which carries the User-Agent."""

import re
from pathlib import Path

import gexis_curator
from gexis_curator.outside import USER_AGENT, new_client

SOURCE = Path(gexis_curator.__file__).parent
OTHER_CLIENTS = re.compile(
    r"^\s*(import|from)\s+(urllib\.request|urllib3|http\.client|requests|httpx|pycurl)\b", re.M
)


def test_only_outside_py_makes_a_client() -> None:
    makers = [
        path.name
        for path in SOURCE.rglob("*.py")
        if re.search(r"\bClientSession\(", path.read_text()) and path.name != "outside.py"
    ]
    assert makers == []


def test_no_other_http_library_is_used() -> None:
    """Workers send through beets' own library, requests over urllib3; matching.py hooks
    urllib3 so each of those requests names the curator and waits its turn
    (tests/unit/test_matching.py). No other module may use one."""
    users = [path.name for path in SOURCE.rglob("*.py") if OTHER_CLIENTS.search(path.read_text())]
    assert users == ["matching.py"]


async def test_the_client_names_the_curator() -> None:
    async with new_client() as client:
        assert client.headers["User-Agent"] == USER_AGENT
    assert re.fullmatch(r"gexis-curator/\d+\.\d+\.\d+ \( https://github\.com/\S+ \)", USER_AGENT)
