# SPDX-License-Identifier: GPL-3.0-or-later
"""What the screens' api() says of an answer that breaks off or can't be read (ui/src/lib/api.js,
run here in node over its own source): status 0, so that every list keeps what it had, and never
an empty answer that shows as none."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

LIB = Path(__file__).parents[2] / "ui" / "src" / "lib"
API = LIB / "api.js"
NODE = shutil.which("node")


def answers() -> list[tuple[str, int, str | None, bool]]:
    """What the service sends: the case, the status, the body (None: it breaks off while it is
    read), and whether the connection itself fails."""
    return [
        ("json", 200, '{"rows": [1, 2]}', False),
        ("cut off", 200, '{"rows": [1, 2', False),
        ("breaks while read", 200, None, False),
        ("created", 201, '{"id": 3}', False),
        ("same", 304, "", False),
        ("proxy error", 502, "<html>Bad gateway</html>", False),
        ("refused", 409, '{"error": "state"}', False),
        ("unreachable", 0, "", True),
        ("curator unavailable", 503, '{"error": "unavailable"}', False),
        ("proxy busy", 503, "<html>Service Unavailable</html>", False),
        ("proxy 404", 404, "<html>Not found</html>", False),
    ]


@pytest.mark.skipif(NODE is None, reason="needs node")
def test_an_answer_that_breaks_off_is_not_an_empty_answer(tmp_path: Path) -> None:
    text = API.read_text()
    code = text[text.index("export async function api") : text.index("/**\n * Whether the service")]
    code = code.replace("export ", "")
    live = (LIB / "live.svelte.js").read_text()
    code = (
        live[live.index("/** Statuses") : live.index("/** What a response says")].replace(
            "export ", ""
        )
        + code
    )
    script = (
        "const go = () => {}; const session = {}; const heard = [];\n"
        "const answered = (it) => heard.push(it); const refusal = () => {};\n"
        + code
        + f"""
const cases = {json.dumps(answers())};
const out = [];
for (const [name, status, body, down] of cases) {{
  globalThis.fetch = async () => {{
    if (down) throw new Error('down');
    return {{ status, headers: {{ get: () => null }},
      text: async () => {{ if (body === null) throw new Error('reset'); return body; }} }};
  }};
  out.push([name, await api('/x')]);
}}
console.log(JSON.stringify({{ out, heard }}));
"""
    )
    done = subprocess.run(
        [NODE or "node", "--input-type=module", "-e", script],
        capture_output=True, text=True, check=True,
    )  # fmt: skip
    said = json.loads(done.stdout)
    # A proxy that answers for the curator, or no connection: it isn't there.
    assert said["heard"] == [True, True, True, True, True, False, True, False, True, False, False]
    seen = {name: (r["status"], r["data"]) for name, r in said["out"]}
    assert seen == {
        "json": (200, {"rows": [1, 2]}),
        "cut off": (0, {}),
        "breaks while read": (0, {}),
        "created": (201, {"id": 3}),
        "same": (304, {}),
        "proxy error": (502, {}),
        "refused": (409, {"error": "state"}),
        "unreachable": (0, {}),
        "curator unavailable": (503, {"error": "unavailable"}),
        "proxy busy": (503, {}),
        "proxy 404": (404, {}),
    }
