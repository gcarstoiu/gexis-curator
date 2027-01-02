# SPDX-License-Identifier: GPL-3.0-or-later
"""What each call of the API takes, read from its code: the parameters its path names, the
query parameters it asks for, and the shape its body is checked against (body.read_json).
Followed into the functions of the curator it hands the request to."""

from __future__ import annotations

import ast
import inspect
import re
import textwrap
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from types import ModuleType
from typing import Any

import yaml
from aiohttp import web

import gexis_curator
from gexis_curator.app import create_app
from gexis_curator.body import read_json
from gexis_curator.config import from_env

DESCRIPTION = Path(gexis_curator.__file__).with_name("openapi.yaml")
PARAMETER = re.compile(r"\{(\w+)(?::([^{}]+(?:\{[^{}]*\}[^{}]*)*))?\}")


@cache
def described() -> dict[str, Any]:
    """The description of the API. Not to be changed: it is read once."""
    doc: dict[str, Any] = yaml.safe_load(DESCRIPTION.read_text(encoding="utf-8"))
    return doc


def resolved(doc: Mapping[str, Any], part: Mapping[str, Any]) -> Mapping[str, Any]:
    """A part of the description, or what it points at."""
    while "$ref" in part:
        at: Any = doc
        for name in part["$ref"].removeprefix("#/").split("/"):
            at = at[name]
        part = at
    return part


@dataclass
class Call:
    """A call, as its code has it."""

    method: str
    path: str  # as OpenAPI writes it: /api/jobs/{id}
    handler: Callable[..., Any]
    named: dict[str, str | None]  # the path's parameters, each with its pattern
    query: set[str] = field(default_factory=set)
    bodies: list[tuple[dict[str, type], tuple[str, ...]]] = field(default_factory=list)
    unread: list[str] = field(default_factory=list)  # what couldn't be read from the code


# What a name in a function stands for: the request, what its address asks for, or a text.
REQUEST, QUERY = object(), object()


def _what(node: ast.AST, names: Mapping[str, object]) -> object | None:
    if isinstance(node, ast.Name):
        return names.get(node.id)
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Attribute) and node.attr == "query":
        return QUERY if _what(node.value, names) is REQUEST else None
    return None


def _target(node: ast.expr, module: ModuleType) -> Any:
    """The function of the curator a call names, if it names one that is there."""
    found: Any = None
    if isinstance(node, ast.Name):
        found = getattr(module, node.id, None)
    elif isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
        found = getattr(getattr(module, node.value.id, None), node.attr, None)
    found = inspect.unwrap(found) if callable(found) else None
    return found if inspect.isfunction(found) else None


def _read(call: Call, code: Callable[..., Any], given: Mapping[str, object], deep: int) -> None:
    """Notes what a function takes of the request, and what those do that it hands it to."""
    module = inspect.getmodule(code)
    if module is None or not module.__name__.startswith("gexis_curator") or deep < 0:
        return
    tree = ast.parse(textwrap.dedent(inspect.getsource(code)))
    names = dict(given)
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            to, is_ = node.targets[0], node.value
            pairs = (
                list(zip(to.elts, is_.elts, strict=True))
                if isinstance(to, ast.Tuple) and isinstance(is_, ast.Tuple)
                else [(to, is_)]
            )
            for name, value in pairs:
                if isinstance(name, ast.Name) and _what(value, names) is QUERY:
                    names[name.id] = QUERY
    for node in ast.walk(tree):
        asked: ast.AST | None = None
        if isinstance(node, ast.Subscript) and _what(node.value, names) is QUERY:
            asked = node.slice
        elif isinstance(node, ast.Compare) and any(
            _what(c, names) is QUERY for c in node.comparators
        ):
            asked = node.left
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Attribute) and _what(node.func.value, names) is QUERY:
                asked = node.args[0] if node.args else None
            elif (target := _target(node.func, module)) is not None:
                if target is read_json:
                    _body(call, node, tree, module)
                else:
                    of = list(inspect.signature(target).parameters)
                    passed = {
                        name: what
                        for name, value in (
                            *zip(of, node.args, strict=False),
                            *((k.arg, k.value) for k in node.keywords if k.arg),
                        )
                        if (what := _what(value, names)) is not None
                    }
                    if any(what in (REQUEST, QUERY) for what in passed.values()):
                        _read(call, target, passed, deep - 1)
        if asked is not None:
            what = _what(asked, names)
            if isinstance(what, str):
                call.query.add(what)
            else:
                call.unread.append(f"{code.__name__}: {ast.unparse(node)}")


def _body(call: Call, node: ast.Call, tree: ast.AST, module: ModuleType) -> None:
    """Notes the shape a body is checked against, as the curator's own source has it."""
    given = {k.arg: k.value for k in node.keywords}
    known: dict[str, Any] = {}
    shape: ast.AST = node.args[1] if len(node.args) > 1 else given["shape"]
    optional = node.args[2] if len(node.args) > 2 else given.get("optional")
    if isinstance(shape, ast.Name) and not hasattr(module, shape.id):
        # Written just before it is used.
        name = shape.id
        for line in ast.walk(tree):
            if isinstance(line, ast.AnnAssign | ast.Assign) and line.value:
                to = line.target if isinstance(line, ast.AnnAssign) else line.targets[0]
                if isinstance(to, ast.Name) and to.id == name:
                    known[name] = eval(ast.unparse(line.value), vars(module))
    told: list[Any] = [
        eval(ast.unparse(x), vars(module), known) if x else () for x in (shape, optional)
    ]
    call.bodies.append((told[0], tuple(told[1])))


def calls(folder: Path) -> list[Call]:
    """Every call the curator answers, in the order they are added. folder: an empty one."""
    (folder / "config").mkdir(exist_ok=True)
    app: web.Application = create_app(
        from_env(
            {
                "CURATOR_CONFIG": str(folder / "config"),
                "CURATOR_FOLDERS": str(folder),
                "CURATOR_UI": str(folder),
            }
        )
    )
    out = []
    for route in app.router.routes():
        if route.method not in ("GET", "POST", "PUT", "DELETE") or route.resource is None:
            continue
        pattern = route.resource.get_info().get("formatter") or route.resource.canonical
        if not pattern.startswith("/api/"):
            continue
        raw = getattr(route.resource, "_orig_path", pattern)
        call = Call(route.method, pattern, route.handler, dict(PARAMETER.findall(raw)))
        code = inspect.unwrap(route.handler)
        _read(call, code, {next(iter(inspect.signature(code).parameters)): REQUEST}, 5)
        out.append(call)
    return out
