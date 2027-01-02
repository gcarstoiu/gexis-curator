# SPDX-License-Identifier: GPL-3.0-or-later
"""The description of the API (openapi.yaml) says what the code has: every call and no other,
the parameters each takes, and the shape of its body (decision 0140)."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterator, Mapping, Sequence
from typing import Any

import pytest
from jsonschema import Draft202012Validator

from calls_for_tests import DESCRIPTION, Call, calls, described, resolved
from gexis_curator import __version__

KINDS = {
    str: "string",
    int: "integer",
    float: "number",
    bool: "boolean",
    list: "array",
    dict: "object",
}
# Their body isn't JSON: a picture.
UPLOADS = {("POST", "/api/uploads"), ("POST", "/api/libraries/{id}/artists/art/upload")}


def _kinds(schema: Mapping[str, Any]) -> set[str]:
    """The types a value may have."""
    if "type" in schema:
        kind = schema["type"]
        return {kind} if isinstance(kind, str) else set(kind)
    return {k for one in (*schema.get("anyOf", ()), *schema.get("oneOf", ())) for k in _kinds(one)}


def about(doc: Mapping[str, Any], call: Call) -> Iterator[str]:
    """What is missing in a call's description, or isn't as the code has it."""
    told = doc["paths"].get(call.path, {}).get(call.method.lower())
    if told is None:
        yield "isn't described"
        return
    for key in ("summary", "operationId", "tags", "x-stability", "responses"):
        if not told.get(key):
            yield f"has no {key}"
    if told.get("x-stability") not in ("stable", "internal"):
        yield "is neither stable nor internal"
    if not str(told.get("summary") or "").endswith("."):
        yield "its summary isn't a sentence"
    if "default" not in told["responses"]:
        yield "doesn't say how it refuses"
    for status, answer in told["responses"].items():
        if not resolved(doc, answer).get("description"):
            yield f"doesn't describe its answer {status}"
    parameters = [resolved(doc, p) for p in told.get("parameters", ())]
    for p in parameters:
        if not p.get("description") or not isinstance(p.get("schema"), dict):
            yield f"doesn't describe {p['name']}"
    named = {p["name"]: p for p in parameters if p["in"] == "path"}
    if set(named) != set(call.named):
        yield f"its path names {sorted(call.named)}, not {sorted(named)}"
    for name, pattern in call.named.items():
        kind = named.get(name, {}).get("schema", {})
        if pattern == r"\d+" and kind.get("type") != "integer":
            yield f"{name} is a whole number"
        if (
            pattern
            and "|" in pattern
            and sorted(kind.get("enum", ())) != sorted(pattern.split("|"))
        ):
            yield f"{name} is one of {pattern}"
    asked = {p["name"] for p in parameters if p["in"] == "query"}
    if call.query - asked:
        yield f"also asks for {sorted(call.query - asked)}"
    if asked - call.query and not call.unread:
        yield f"doesn't ask for {sorted(asked - call.query)}"
    for p in parameters:
        if p["in"] == "query" and not isinstance(p.get("required"), bool):
            yield f"doesn't say whether {p['name']} is needed"
    body = resolved(doc, told.get("requestBody", {}))
    if call.method == "GET":
        if body:
            yield "a GET has no body"
        return
    if (call.method, call.path) in UPLOADS:
        if not body:
            yield "doesn't describe what is uploaded"
        return
    if not call.bodies:
        if body and not call.unread:
            yield "takes no body"
        return
    schema = body.get("content", {}).get("application/json", {}).get("schema", {})
    shape, optional = call.bodies[0]
    if (told_of := set(schema.get("properties", {}))) != set(shape):
        yield f"its body holds {sorted(shape)}, not {sorted(map(str, told_of))}"
        return
    if set(schema.get("required", ())) != set(shape) - set(optional):
        yield f"its body needs {sorted(set(shape) - set(optional))}"
    if schema.get("additionalProperties") is not False:
        yield "its body takes no other key"
    for key, kind in shape.items():
        kinds = _kinds(schema["properties"][key])
        wanted = {KINDS[k] for k in (kind if isinstance(kind, tuple) else (kind,)) if k in KINDS}
        # One the code takes as any value is described as what it then does with it.
        if (
            wanted
            and kinds != wanted
            and not (wanted == {"number", "integer"} and kinds == {"number"})
        ):
            yield f"{key} is {sorted(wanted)}, not {sorted(kinds)}"
        if not schema["properties"][key].get("description"):
            yield f"doesn't describe {key}"


def wrong(doc: Mapping[str, Any], of: Sequence[Call]) -> list[str]:
    return [f"{c.method} {c.path}: {what}" for c in of for what in about(doc, c)]


@pytest.fixture(scope="module")
def code(tmp_path_factory: pytest.TempPathFactory) -> list[Call]:
    return calls(tmp_path_factory.mktemp("curator"))


def test_every_call_is_described_as_the_code_has_it(code: list[Call]) -> None:
    assert wrong(described(), code) == []


def test_nothing_is_described_that_isnt_there(code: list[Call]) -> None:
    there = {(c.method.lower(), c.path) for c in code}
    told = {
        (method, path)
        for path, of in described()["paths"].items()
        for method in of
        if method != "parameters"
    }
    assert told - there == set()


def test_every_call_has_a_name_and_a_group_of_its_own() -> None:
    doc = described()
    of = [call for path in doc["paths"].values() for call in path.values()]
    assert [n for n, k in Counter(c["operationId"] for c in of).items() if k > 1] == []
    groups = {t["name"] for t in doc["tags"]}
    assert {t for c in of for t in c["tags"]} == groups


# What a schema may say, of all that JSON Schema knows.
WORDS = {
    "$ref", "additionalProperties", "allOf", "anyOf", "const", "default", "description", "enum",
    "format", "items", "maxItems", "maxLength", "maxProperties", "maximum", "minItems",
    "minLength", "minimum", "multipleOf", "oneOf", "pattern", "properties",
    "propertyNames", "required", "type",
}  # fmt: skip


def _schemas(part: Any, at: str = "") -> Iterator[tuple[str, Mapping[str, Any]]]:
    """Every schema of the description, with where it is."""
    if isinstance(part, list):
        for n, one in enumerate(part):
            yield from _schemas(one, f"{at}[{n}]")
    elif isinstance(part, dict):
        for key, one in part.items():
            inside = f"{at}.{key}"
            if key in ("schema", "items", "additionalProperties", "propertyNames") and one != {}:
                yield from [(inside, one)] if isinstance(one, dict) else []
            elif key in ("properties", "schemas") or (key in ("anyOf", "allOf", "oneOf")):
                each = one.values() if isinstance(one, dict) else one
                yield from ((inside, x) for x in each)
            if key != "example":
                yield from _schemas(one, inside)


def test_every_schema_is_read_as_it_was_meant() -> None:
    """A comma in a text that isn't quoted makes the rest of it a key of its own."""
    assert [(at, k) for at, one in _schemas(described()) for k in one if k not in WORDS] == []


def test_every_example_is_one() -> None:
    doc = described()
    for path, of in doc["paths"].items():
        for method, told in of.items():
            kinds = [resolved(doc, r) for r in told["responses"].values()]
            kinds += [resolved(doc, told["requestBody"])] if "requestBody" in told else []
            for kind in (c for k in kinds for c in k.get("content", {}).values()):
                if "example" not in kind:
                    continue
                check = Draft202012Validator({**kind["schema"], "components": doc["components"]})
                assert [e.message for e in check.iter_errors(kind["example"])] == [], (method, path)


def test_every_stable_call_shows_an_example() -> None:
    doc = described()
    assert [
        f"{method} {path}"
        for path, of in doc["paths"].items()
        for method, told in of.items()
        if told["x-stability"] == "stable"
        for status, answer in told["responses"].items()
        if status < "3"
        for kind, one in resolved(doc, answer)["content"].items()
        if not kind.startswith("image/") and "example" not in one
    ] == []


def test_the_description_is_of_this_version() -> None:
    assert described()["info"]["version"] == __version__


def test_nothing_is_left_to_write() -> None:
    assert "TODO" not in DESCRIPTION.read_text(encoding="utf-8")
