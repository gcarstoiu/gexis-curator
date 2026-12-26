# SPDX-License-Identifier: GPL-3.0-or-later
"""Plugins found in the plugins folder (Phase 3, criterion 6; the wiki's Plugin contract page).

Each subfolder holding a plugin.json is a plugin. Its manifest is checked
against contract version 1 (the wiki's Plugin contract page); one that fails is listed
with the reason and never loaded, and the others carry on. Every plugin gets a switch it doesn't
declare, off until the user turns it on, and the settings its manifest
declares. The hosts it names are added to the limiter, at the lower of its
own rate and any limit the curator already knows. Loading a plugin's code
comes with the phases whose kinds it has.
"""

from __future__ import annotations

import json
import logging
import re
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from aiohttp import web

from . import profiles
from .body import NO_PLUGIN, read_json, refuse
from .keys import hide
from .limits import Limiter

log = logging.getLogger(__name__)

# Contract version 1, frozen in Phase 10 (decision 0031); 0 was the draft.
CONTRACTS = frozenset({1})
# The kinds a plugin from a folder may have: those the service runs from a folder.
KINDS = frozenset({"metadata_source", "report_check", "player_profile", "notifier"})
# And those only the curator's own plugins have: their code is the curator's.
BUILTIN_KINDS = frozenset({"identifier", "artwork_source"})
# Every field a manifest may hold; any other is refused, so a typo isn't ignored.
FIELDS = frozenset(
    {
        "contract",
        "id",
        "name",
        "version",
        "licence",
        "kinds",
        "form",
        "entry",
        "hosts",
        "contacts",
        "settings",
        "profile",
    }
)
SETTING_FIELDS = frozenset(
    {
        "key",
        "type",
        "label",
        "default",
        "min",
        "max",
        "secret",
        "scope",
        "options",
        "onlyWhen",
        "note",
    }
)
# Version 1 has the python form only: nothing proved a container form (decision 0031).
FORMS = frozenset({"python"})
TYPES = frozenset({"toggle", "text", "number", "choice"})
SCOPES = frozenset({"global", "library"})
_NAME = re.compile(r"[a-z][a-z0-9_-]*")
_KEY = re.compile(r"[a-z][a-z0-9_]*")


class Refused(ValueError):
    """Why a plugin isn't loaded, in words for the Plugins screen."""


@dataclass(frozen=True)
class Setting:
    key: str
    type: str
    label: str
    default: Any
    secret: bool
    scope: str
    options: tuple[str, ...]
    only_when: tuple[str, Any] | None
    note: str
    # The lowest and highest a number may be, where it says.
    min: float | None = None
    max: float | None = None

    def takes(self, value: Any) -> bool:
        return _fits(self.type, value, self.options) and self.within(value)

    def within(self, value: Any) -> bool:
        return (self.min is None or value >= self.min) and (self.max is None or value <= self.max)

    def value(self, values: dict[str, Any]) -> Any:
        """What was set, or its default: also where a newer version of the plugin no longer
        takes what was."""
        return values[self.key] if self.set(values) else self.default

    def set(self, values: dict[str, Any]) -> bool:
        return self.key in values and self.takes(values[self.key])


@dataclass(frozen=True)
class Plugin:
    id: str
    name: str
    version: str
    licence: str
    kinds: tuple[str, ...]
    form: str
    entry: str
    hosts: tuple[tuple[str, float], ...]
    settings: tuple[Setting, ...]
    # Who else it contacts, when that depends on its settings ("the services you set").
    contacts: str = ""
    # Where it was found, so a worker can load its code.
    folder: str = ""
    # Shipped with the curator: on until switched off, and not removable.
    builtin: bool = False
    # A player_profile's data: what the player shows (Phase 7).
    profile: profiles.Profile | None = None


def _text(manifest: dict[str, Any], field: str) -> str:
    value = manifest.get(field)
    if not isinstance(value, str) or not value.strip():
        raise Refused(f"Its plugin.json has no {field}.")
    return value.strip()


def _fits(kind: str, value: Any, options: tuple[str, ...] = ()) -> bool:
    if kind == "toggle":
        return isinstance(value, bool)
    if kind == "number":
        return isinstance(value, int | float) and not isinstance(value, bool)
    if kind == "choice":
        return isinstance(value, str) and value in options
    return isinstance(value, str)


def _bounds(key: str, kind: str, row: dict[str, Any]) -> tuple[float | None, float | None]:
    """The lowest and highest a number setting says it takes."""
    for name in ("min", "max"):
        if name in row and kind != "number":
            raise Refused(f"The setting {key} says what {name} it takes, which only a number can.")
        if name in row and not _fits("number", row[name]):
            raise Refused(f"The setting {key} has a {name} that isn't a number.")
    least, most = row.get("min"), row.get("max")
    if least is not None and most is not None and least > most:
        raise Refused(f"The setting {key} has a min above its max.")
    return least, most


def _number(value: float) -> str:
    return str(int(value) if value == int(value) else value)


def _range(setting: Setting) -> str:
    """What a number setting takes, as the rest of a sentence."""
    if setting.min is None:
        return f"at most {_number(setting.max or 0)}."
    if setting.max is None:
        return f"at least {_number(setting.min)}."
    return f"between {_number(setting.min)} and {_number(setting.max)}."


def _setting(row: Any) -> Setting:
    if not isinstance(row, dict):
        raise Refused("Each of its settings must be an object.")
    unknown = sorted(set(row) - SETTING_FIELDS)
    if unknown:
        raise Refused(f"A setting has a field this curator doesn't know: {unknown[0]}.")
    key = row.get("key")
    if not isinstance(key, str) or not _KEY.fullmatch(key):
        raise Refused(f"A setting's key, {key!r}, isn't allowed: lower-case letters, digits and _.")
    kind = row.get("type")
    if kind not in TYPES:
        raise Refused(
            f"The setting {key} has the type {kind!r}; it must be toggle, text, number or choice."
        )
    label = row.get("label")
    if not isinstance(label, str) or not label.strip():
        raise Refused(f"The setting {key} has no label.")
    options: tuple[str, ...] = ()
    if kind == "choice":
        raw = row.get("options")
        if not isinstance(raw, list) or not raw or not all(isinstance(o, str) for o in raw):
            raise Refused(f"The setting {key} is a choice without a list of options.")
        options = tuple(raw)
    least, most = _bounds(key, str(kind), row)
    # Without one, a number is 0, or the nearest to it that it takes.
    nearest = least if (least or 0) > 0 else most if (most or 0) < 0 else 0
    default = row.get(
        "default",
        {"toggle": False, "text": "", "number": nearest}.get(str(kind), options[:1] and options[0]),
    )
    if not _fits(str(kind), default, options):
        raise Refused(f"The default of the setting {key} doesn't fit its type.")
    scope = row.get("scope", "global")
    if scope not in SCOPES:
        raise Refused(f"The setting {key} has the scope {scope!r}; it must be global or library.")
    only_when = row.get("onlyWhen")
    if only_when is not None and (
        not isinstance(only_when, list) or len(only_when) != 2 or not isinstance(only_when[0], str)
    ):
        raise Refused(f"The setting {key} has an onlyWhen that isn't [key, value].")
    note = row.get("note", "")
    setting = Setting(
        key=key,
        type=str(kind),
        label=label.strip(),
        default=default,
        secret=row.get("secret") is True,
        scope=str(scope),
        options=options,
        only_when=(only_when[0], only_when[1]) if only_when else None,
        note=note if isinstance(note, str) else "",
        min=least,
        max=most,
    )
    if not setting.within(default):
        raise Refused(f"The default of the setting {key} doesn't fit its min and max.")
    return setting


def read_manifest(folder: Path, builtin: bool = False) -> Plugin:
    """The plugin in this folder, or Refused with the reason."""
    path = folder / "plugin.json"
    if not path.is_file():
        raise Refused("There is no plugin.json in it.")
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except OSError, UnicodeDecodeError:
        raise Refused("Its plugin.json can't be read.") from None
    except json.JSONDecodeError as error:
        raise Refused(f"Its plugin.json isn't valid JSON (line {error.lineno}).") from None
    if not isinstance(manifest, dict):
        raise Refused("Its plugin.json isn't a JSON object.")
    contract = manifest.get("contract")
    if contract not in CONTRACTS or isinstance(contract, bool):
        known = ", ".join(str(c) for c in sorted(CONTRACTS))
        raise Refused(
            f"Its plugin.json asks for contract {contract}. This curator knows contract {known}."
        )
    unknown_fields = sorted(set(manifest) - FIELDS)
    if unknown_fields:
        raise Refused(
            f"Its plugin.json has a field this curator doesn't know: {unknown_fields[0]}."
        )
    plugin_id = _text(manifest, "id")
    if not _NAME.fullmatch(plugin_id):
        raise Refused(
            f"Its id, {plugin_id!r}, isn't allowed: lower-case letters, digits, - and _,"
            " starting with a letter."
        )
    licence = _text(manifest, "licence")
    kinds = manifest.get("kinds")
    if not isinstance(kinds, list) or not kinds:
        raise Refused("Its plugin.json names no kinds.")
    runs = KINDS | BUILTIN_KINDS if builtin else KINDS
    unknown = [k for k in kinds if k not in runs]
    if unknown:
        raise Refused(f"It names a kind this curator doesn't run from a plugin: {unknown[0]}.")
    form = manifest.get("form")
    if form not in FORMS:
        raise Refused(f"Its form must be python, not {form!r}.")
    if "AGPL" in licence.upper():
        # Never inside the curator (M16); its own container comes with contract 2.
        raise Refused("An AGPL-licensed plugin can't run inside the curator.")
    hosts = manifest.get("hosts", [])
    if not isinstance(hosts, list):
        raise Refused("Its hosts must be a list.")
    named: list[tuple[str, float]] = []
    for host in hosts:
        name = host.get("host") if isinstance(host, dict) else None
        rate = host.get("per_second") if isinstance(host, dict) else None
        if (
            not isinstance(name, str)
            or not name
            or isinstance(rate, bool)
            or not isinstance(rate, int | float)
            or rate <= 0
        ):
            raise Refused("Each of its hosts needs a host name and a per_second above 0.")
        named.append((name.lower(), float(rate)))
    contacts = manifest.get("contacts", "")
    if not isinstance(contacts, str) or len(contacts) > 60 or "\n" in contacts:
        raise Refused("Its contacts must be one line of at most 60 characters.")
    rows = manifest.get("settings", [])
    if not isinstance(rows, list):
        raise Refused("Its settings must be a list.")
    # The switch is the curator's own: a row called enabled is left out (as in Gexis Player).
    settings = tuple(s for s in (_setting(row) for row in rows) if s.key != "enabled")
    keys = [s.key for s in settings]
    if len(set(keys)) != len(keys):
        raise Refused("Two of its settings have the same key.")
    for setting in settings:
        if setting.only_when and setting.only_when[0] not in {*keys, "enabled"}:
            raise Refused(
                f"The setting {setting.key} shows only when {setting.only_when[0]} is set, "
                "which isn't one of its settings."
            )
    # A plugin that is only a player profile is data, with no code to load.
    data_only = set(kinds) == {"player_profile"}
    entry = str(manifest.get("entry") or "").strip() if data_only else _text(manifest, "entry")
    profile = None
    if "player_profile" in kinds:
        try:
            profile = profiles.from_manifest(
                plugin_id, _text(manifest, "name"), manifest.get("profile")
            )
        except profiles.Invalid as reason:
            raise Refused(str(reason)) from reason
    return Plugin(
        id=plugin_id,
        name=_text(manifest, "name"),
        version=_text(manifest, "version"),
        licence=licence,
        kinds=tuple(kinds),
        form=str(form),
        entry=entry,
        hosts=tuple(named),
        settings=settings,
        contacts=contacts.strip(),
        folder=str(folder),
        profile=profile,
    )


# The curator's own sources, as plugins under the contract (Phase 5, criterion 6).
BUILTIN = Path(__file__).parent / "builtin_plugins"
# In the order the Plugins page lists them, as drawn.
BUILTIN_ORDER = ("musicbrainz", "acoustid", "caa", "gexis-player", "lyrion", "jellyfin", "plex")


def discover(root: Path, builtin: Path | None = None) -> tuple[list[Plugin], list[dict[str, str]]]:
    """The built-in plugins, then those in the folder, and the folders refused with their
    reasons."""
    found: list[Plugin] = []
    refused: list[dict[str, str]] = []
    if builtin is not None and builtin.is_dir():
        folders = [p for p in builtin.iterdir() if p.is_dir()]
        rank = {name: i for i, name in enumerate(BUILTIN_ORDER)}
        for folder in sorted(folders, key=lambda p: (rank.get(p.name, len(rank)), p.name)):
            found.append(replace(read_manifest(folder, builtin=True), builtin=True))
    if not root.is_dir():
        return found, refused
    try:
        inside = [p for p in root.iterdir() if p.is_dir() and not p.name.startswith(".")]
    except OSError:  # said as the service starts (own_files.py)
        return found, refused
    for folder in sorted(inside):
        try:
            plugin = read_manifest(folder)
        except Refused as reason:
            refused.append({"folder": folder.name, "reason": str(reason)})
            continue
        if any(p.id == plugin.id and p.builtin for p in found):
            refused.append(
                {
                    "folder": folder.name,
                    "reason": f"A built-in plugin already has the id {plugin.id}.",
                }
            )
            continue
        if any(p.id == plugin.id for p in found):
            refused.append(
                {"folder": folder.name, "reason": f"Another plugin already has the id {plugin.id}."}
            )
            continue
        found.append(plugin)
    return found, refused


class PluginStore:
    """Each plugin's switch and the values set for its settings, in the database."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def every(self) -> list[tuple[str, str, Any]]:
        """Every value set, by its plugin and key: of plugins removed since too."""
        rows = self.conn.execute("SELECT plugin, key, value FROM plugin_settings").fetchall()
        return [(plugin, key, json.loads(value)) for plugin, key, value in rows]

    def enabled(self, plugin: str, default: bool = False) -> bool:
        """Switched on? A plugin never switched keeps its default: off, or on for a built-in."""
        row = self.conn.execute("SELECT enabled FROM plugins WHERE id = ?", (plugin,)).fetchone()
        return bool(row[0]) if row else default

    def switch(self, plugin: str, on: bool) -> None:
        self.conn.execute(
            "INSERT INTO plugins (id, enabled) VALUES (?, ?)"
            " ON CONFLICT (id) DO UPDATE SET enabled = excluded.enabled",
            (plugin, int(on)),
        )

    def values(self, plugin: str) -> dict[str, Any]:
        rows = self.conn.execute(
            "SELECT key, value FROM plugin_settings WHERE plugin = ?", (plugin,)
        ).fetchall()
        return {key: json.loads(value) for key, value in rows}

    def set(self, plugin: str, key: str, value: Any) -> None:
        if value is None:
            self.conn.execute(
                "DELETE FROM plugin_settings WHERE plugin = ? AND key = ?", (plugin, key)
            )
            return
        self.conn.execute(
            "INSERT INTO plugin_settings (plugin, key, value) VALUES (?, ?, ?)"
            " ON CONFLICT (plugin, key) DO UPDATE SET value = excluded.value",
            (plugin, key, json.dumps(value)),
        )


def _unlogged(setting: Setting | None, value: Any) -> None:
    """Keep what was typed for a setting out of the log: a secret wherever it stands; another
    text, or one whose plugin is gone, as a whole word. A choice is the plugin's own word."""
    if isinstance(value, str) and (setting is None or setting.type == "text"):
        hide(value, whole=setting is None or not setting.secret)


def _from_hand(plugin: Plugin) -> dict[str, Any]:
    origin = "builtin" if plugin.builtin else "hand"
    return {"origin": origin, "update": None, "withdrawn": None, "blocked": None}


@dataclass
class PluginService:
    root: Path
    store: PluginStore
    limiter: Limiter
    builtin: Path | None = BUILTIN
    # Where a plugin came from, and what the catalogue says of it: set by the catalogue
    # (Phase 9). A plugin the catalogue blocks is off, whatever its switch says.
    about: Callable[[Plugin], dict[str, Any]] = _from_hand
    # A notifier's last result, sent or failed and why: set by notify.py (Phase 10).
    last: Callable[[Plugin], dict[str, Any] | None] = lambda _plugin: None

    def __post_init__(self) -> None:
        known = {(p.id, s.key): s for p in self.scan()[0] for s in p.settings}
        for plugin, key, value in self.store.every():
            _unlogged(known.get((plugin, key)), value)

    def on(self, plugin: Plugin) -> bool:
        if self.about(plugin)["blocked"]:
            return False
        return self.store.enabled(plugin.id, default=plugin.builtin)

    def is_on(self, plugin_id: str) -> bool:
        return any(p.id == plugin_id and self.on(p) for p in self.scan()[0])

    def scan(self) -> tuple[list[Plugin], list[dict[str, str]]]:
        found, refused = discover(self.root, self.builtin)
        for plugin in found:
            for host, per_second in plugin.hosts:
                self.limiter.at_most(host, 1 / per_second)
        return found, refused

    def loaded(self, plugin: Plugin) -> dict[str, Any]:
        """A plugin as a worker loads it: folder, entry and the values of its settings,
        defaults filled in."""
        values = self.store.values(plugin.id)
        for setting in plugin.settings:  # one placed since the start brings its own
            _unlogged(setting, values.get(setting.key))
        return {
            "id": plugin.id,
            "name": plugin.name,
            "builtin": plugin.builtin,
            "path": plugin.folder,
            "entry": plugin.entry,
            "settings": {s.key: s.value(values) for s in plugin.settings},
        }

    def running(self, kind: str) -> list[dict[str, Any]]:
        """The switched-on plugins of a kind, as a worker loads them."""
        return [
            self.loaded(plugin)
            for plugin in self.scan()[0]
            if kind in plugin.kinds and plugin.form == "python" and self.on(plugin)
        ]

    def shown(self, plugin: Plugin) -> dict[str, Any]:
        values = self.store.values(plugin.id)
        rows = []
        for setting in plugin.settings:
            value = setting.value(values)
            row: dict[str, Any] = {
                "key": setting.key,
                "type": setting.type,
                "label": setting.label,
                "scope": setting.scope,
                "secret": setting.secret,
                "note": setting.note,
                "options": list(setting.options),
                "min": setting.min,
                "max": setting.max,
                "onlyWhen": list(setting.only_when) if setting.only_when else None,
                "set": setting.set(values),
            }
            if setting.secret:
                row["value"] = None
                row["end"] = value[-4:] if setting.set(values) and isinstance(value, str) else None
            else:
                row["value"] = value
            rows.append(row)
        return {
            "id": plugin.id,
            "name": plugin.name,
            "version": plugin.version,
            "licence": plugin.licence,
            "kinds": list(plugin.kinds),
            "form": plugin.form,
            "hosts": [{"host": h, "per_second": r} for h, r in plugin.hosts],
            "contacts": plugin.contacts,
            "enabled": self.on(plugin),
            "builtin": plugin.builtin,
            "settings": rows,
            "last": self.last(plugin),
            **self.about(plugin),
        }


PLUGINS_KEY = web.AppKey("plugins", PluginService)


def _find(service: PluginService, plugin_id: str) -> Plugin | None:
    return next((p for p in service.scan()[0] if p.id == plugin_id), None)


async def list_plugins(request: web.Request) -> web.Response:
    service = request.app[PLUGINS_KEY]
    found, refused = service.scan()
    return web.json_response({"plugins": [service.shown(p) for p in found], "refused": refused})


async def switch_plugin(request: web.Request) -> web.Response:
    service = request.app[PLUGINS_KEY]
    on = (await read_json(request, {"on": bool}))["on"]
    plugin = _find(service, request.match_info["id"])
    if plugin is None:
        return refuse("not found", NO_PLUGIN, 404)
    if plugin.builtin and plugin.profile is not None:
        # Libraries name their players; the built-in profiles stay on (Phase 7).
        return refuse("always on", "this plugin is built in and always on.", 409)
    blocked = service.about(plugin)["blocked"]
    if on and blocked:
        return refuse(
            "blocked",
            "the catalogue has blocked this plugin, so it can’t be switched on. Its page says why.",
            409,
            reason=blocked,
        )
    service.store.switch(plugin.id, on)
    log.info("Plugin %s switched %s", plugin.id, "on" if on else "off")
    return web.json_response({"plugin": service.shown(plugin)})


async def set_setting(request: web.Request) -> web.Response:
    """One setting's value; null puts it back to its default."""
    service = request.app[PLUGINS_KEY]
    body = await read_json(request, {"key": str, "value": object})
    plugin = _find(service, request.match_info["id"])
    setting = next((s for s in plugin.settings if s.key == body["key"]), None) if plugin else None
    if plugin is None or setting is None:
        return refuse(
            "not found", "that plugin or setting isn’t there any more. Reload the page.", 404
        )
    value = body["value"]
    if isinstance(value, str) and setting.type == "text":
        value = value.strip() or None
    if value is not None and not _fits(setting.type, value, setting.options):
        return refuse("value", "that value doesn’t suit this setting. Check it and try again.", 422)
    if value is not None and not setting.within(value):
        return refuse("range", _range(setting), 422)
    _unlogged(setting, value)
    service.store.set(plugin.id, setting.key, value)
    # Named, never its value: a plugin's settings hold addresses and tokens.
    log.info("Plugin %s: setting %s changed", plugin.id, setting.key)
    return web.json_response({"plugin": service.shown(plugin)})


def add_routes(app: web.Application) -> None:
    app.router.add_get("/api/plugins", list_plugins)
    app.router.add_post(r"/api/plugins/{id:[a-z][a-z0-9_-]*}/switch", switch_plugin)
    app.router.add_post(r"/api/plugins/{id:[a-z][a-z0-9_-]*}/settings", set_setting)
