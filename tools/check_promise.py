#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Whether every call the last release promised as stable still keeps its promise:

    python tools/check_promise.py OLD    OLD: openapi.yaml as that release had it

A stable call may take more and answer more, never less (decision 0140): it stays, it asks for
nothing it didn't, and every part of its answer stays, of the same type."""

import sys
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

import yaml

NOW = Path(__file__).resolve().parents[1] / "src" / "gexis_curator" / "openapi.yaml"


def whole(doc: Mapping[str, Any], part: Mapping[str, Any]) -> dict[str, Any]:
    """A part with what it points at, and what several schemas say of it, in one."""
    if "$ref" in part:
        at: Any = doc
        for name in part["$ref"].removeprefix("#/").split("/"):
            at = at[name]
        return whole(doc, at)
    out = {k: v for k, v in part.items() if k != "allOf"}
    for one in part.get("allOf", ()):
        more = whole(doc, one)
        out["properties"] = {**out.get("properties", {}), **more.pop("properties", {})}
        out["required"] = [*out.get("required", ()), *more.pop("required", ())]
        out = {**more, **out}
    return out


def kinds(doc: Mapping[str, Any], schema: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """What a value may be: each type, with its schema."""
    schema = whole(doc, schema)
    if "anyOf" in schema:
        return {k: v for one in schema["anyOf"] for k, v in kinds(doc, one).items()}
    if "const" in schema:
        return {"string": {"enum": [schema["const"]]}}
    of = schema.get("type", [])
    return {k: schema for k in ([of] if isinstance(of, str) else of)}


def answers(
    old: Mapping[str, Any], new: Mapping[str, Any], was: Any, now: Any, at: str
) -> Iterator[str]:
    """What an answer no longer holds as it was promised."""
    before, after = kinds(old, was), kinds(new, now)
    if more := set(after) - set(before) - ({"integer"} if "number" in before else set()):
        yield f"{at} can now be {' or '.join(sorted(more))}"
    for kind, schema in before.items():
        if (then := after.get(kind)) is None:
            continue
        if "enum" in schema and (more := set(then.get("enum", ["anything"])) - set(schema["enum"])):
            yield f"{at} can now be {' or '.join(sorted(map(str, more)))}"
        kept = then.get("properties", {})
        for name, one in schema.get("properties", {}).items():
            inside = f"{at}.{name}".lstrip(".")
            if name not in kept:
                yield f"{inside} is gone"
                continue
            if name in schema.get("required", ()) and name not in then.get("required", ()):
                yield f"{inside} can be missing now"
            yield from answers(old, new, one, kept[name], inside)
        for key in ("items", "additionalProperties"):
            if isinstance(schema.get(key), dict) and isinstance(then.get(key), dict):
                yield from answers(old, new, schema[key], then[key], f"{at}[]")


def takes(
    old: Mapping[str, Any], new: Mapping[str, Any], was: Any, now: Any, at: str
) -> Iterator[str]:
    """What it no longer takes, or needs now."""
    before, after = kinds(old, was), kinds(new, now)
    if less := set(before) - set(after):
        yield f"{at} can no longer be {' or '.join(sorted(less))}"
    for kind, schema in before.items():
        then = after.get(kind, {})
        if "enum" in then and (less := set(schema.get("enum", [])) - set(then["enum"])):
            yield f"{at} can no longer be {' or '.join(sorted(map(str, less)))}"
        for name, one in schema.get("properties", {}).items():
            if name not in then.get("properties", {}):
                yield f"{at} no longer takes {name}"
            else:
                yield from takes(old, new, one, then["properties"][name], f"{at} {name}")
        for name in set(then.get("required", ())) - set(schema.get("required", ())):
            yield f"{at} needs {name} now"


def content(doc: Mapping[str, Any], part: Mapping[str, Any] | None) -> dict[str, Any]:
    return {k: v.get("schema") for k, v in whole(doc, part or {}).get("content", {}).items()}


def call(
    old: Mapping[str, Any], new: Mapping[str, Any], was: Mapping[str, Any], now: Mapping[str, Any]
) -> Iterator[str]:
    """What a stable call no longer does as it was promised."""
    if now.get("x-stability") != "stable":
        yield "is no longer stable"
    before, after = (
        {(p["in"], p["name"]): p for p in (whole(doc, p) for p in one.get("parameters", ()))}
        for doc, one in ((old, was), (new, now))
    )
    for key, one in before.items():
        if key not in after:
            yield f"no longer takes {key[1]}"
        else:
            yield from takes(old, new, one["schema"], after[key]["schema"], key[1])
    for key, one in after.items():
        if one.get("required") and not before.get(key, {}).get("required"):
            yield f"needs {key[1]} now"
    sent, taken = content(old, was.get("requestBody")), content(new, now.get("requestBody"))
    if taken and not sent:
        yield "needs a body now"
    for kind, schema in sent.items():
        if kind not in taken:
            yield f"no longer takes {kind}"
        elif schema:
            yield from takes(old, new, schema, taken[kind], "the body")
    for status, answer in was["responses"].items():
        if status not in now["responses"]:
            yield f"no longer answers {status}"
            continue
        gave, gives = content(old, answer), content(new, now["responses"][status])
        for kind, schema in gave.items():
            if kind not in gives:
                yield f"no longer answers {status} as {kind}"
            elif schema:
                yield from answers(old, new, schema, gives[kind], "")


def broken(old: Mapping[str, Any], new: Mapping[str, Any]) -> list[str]:
    """Every promise of the old description that the new one doesn't keep."""
    return [
        f"{method.upper()} {path}: {what}"
        for path, of in old["paths"].items()
        for method, was in of.items()
        if was.get("x-stability") == "stable"
        for what in (
            call(old, new, was, new["paths"][path][method])
            if method in new["paths"].get(path, {})
            else ["is gone"]
        )
    ]


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    was, now = (yaml.safe_load(Path(p).read_text(encoding="utf-8")) for p in (sys.argv[1], NOW))
    faults = broken(was, now)
    print("\n".join(faults) or "Every stable call is as it was promised.")
    sys.exit(1 if faults else 0)
