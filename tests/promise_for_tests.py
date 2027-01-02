# SPDX-License-Identifier: GPL-3.0-or-later
"""What an answer of the curator doesn't keep of what the description of its API says."""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping
from functools import cache
from typing import Any

from aiohttp import ClientResponse
from jsonschema import Draft202012Validator

from calls_for_tests import described, resolved


@cache
def _calls() -> list[tuple[str, re.Pattern[str], str, Mapping[str, Any]]]:
    """Each call: its method, what its address looks like, its path, and what is said of it."""
    doc, out = described(), []
    for path, of in doc["paths"].items():
        for method, told in of.items():
            like = re.escape(path)
            for one in (resolved(doc, p) for p in told.get("parameters", ())):
                if one["in"] == "path":
                    schema = one["schema"]
                    only = "|".join(schema["enum"]) if "enum" in schema else r"[^/]+"
                    form = r"\d+" if schema.get("type") == "integer" else f"(?:{only})"
                    like = like.replace(re.escape("{" + one["name"] + "}"), form)
            out.append((method.upper(), re.compile(like), path, told))
    return out


@cache
def _checks(path: str, method: str, status: str) -> Draft202012Validator | None:
    doc = described()
    answers = doc["paths"][path][method.lower()]["responses"]
    told = resolved(doc, answers.get(status) or answers["default"])
    schema = told.get("content", {}).get("application/json", {}).get("schema")
    if schema is None:
        return None
    return Draft202012Validator({**schema, "components": doc["components"]})


def _faults(check: Draft202012Validator, answer: Any) -> Iterator[str]:
    for error in check.iter_errors(answer):
        at = ".".join(str(p) for p in error.absolute_path)
        yield f"{at or 'the answer'}: {error.message[:300]}"


def call_of(method: str, address: str) -> tuple[str, Mapping[str, Any]] | None:
    """The call an address is of: its path, and what is said of it."""
    asked = address.partition("?")[0]
    found = (
        (path, told) for m, like, path, told in _calls() if m == method and like.fullmatch(asked)
    )
    return next(found, None)


async def unkept(method: str, address: str, response: ClientResponse) -> str | None:
    """Why an answer isn't as it is described, or None."""
    found = call_of(method, address)
    if found is None:
        return None
    path, told = found
    status = str(response.status)
    if response.status < 300 and status not in told["responses"]:
        return f"{method} {path} answered {status}"
    if told["x-stability"] != "stable" or response.content_type != "application/json":
        return None
    check = _checks(path, method, status)
    if check is None:
        return None
    why = next(_faults(check, await response.json()), None)
    return f"{method} {path}, {status}: {why}" if why else None
