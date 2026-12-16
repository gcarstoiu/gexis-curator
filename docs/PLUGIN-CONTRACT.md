# The curator's plugin contract

**Version:** `1`, frozen on 16 December 2026 at the end of Phase 10 (`ph-plugin-contract`).
**Status:** derived from the plugins the first release runs: the built-in sources and player profiles, Discogs and the notifier from the catalogue ([decision 0031](decisions/0031-discogs-and-notifications-prove-the-contract.md)), and the report check in `tests/plugins`. Version 0 was the draft; the curator refuses a plugin that asks for it.

Within version 1, fields may be added, and a plugin ignores fields it doesn't know. Nothing is removed or given another meaning: a change that can't be made that way is version 2. `tests/unit/test_contract_doc.py` fails when this document and the code differ on the tables below.

## What a plugin may and may not do

- **Plugins propose; only the service writes.** A plugin returns data: candidates, findings, or nothing (a notifier). Everything it proposes goes through the same preview (M2) and undo (M3) as the curator's own changes.
- **A plugin runs inside the curator,** in its worker processes, never in the service itself, with the curator's own access to the music folders. Nothing sandboxes it. So the guard is the reviewed catalogue ([decision 0030](decisions/0030-a-plugin-catalogue.md)), whose reading checks the rules here. A plugin added to the plugins folder by hand is the person's own responsibility.
- **Requests to outside services** go through `requests` or `urllib3`, so the worker's hook gives each its turn from the service's limiter and the curator's User-Agent. A plugin names every host it contacts in `hosts`, with the most requests per second it asks for there, and the limiter applies the lower of that and any limit the curator already knows. A plugin whose hosts depend on its settings says so in `contacts`. The service doesn't block a request to a host the plugin didn't name: the catalogue's reading checks it.
- **Every plugin has a switch** that it doesn't declare. A plugin arrives switched off, whether from the catalogue or by hand ([SETTINGS.md](SETTINGS.md)).
- **A failure is a failure.** A plugin that can't answer raises. The curator then fails that step for that album and tries it again later, or reports why a message wasn't sent. It never takes an error for an empty answer.

## The plugin folder

Each subfolder of the plugins folder (`/config/plugins`, or the folder `CURATOR_PLUGINS` names) that holds a `plugin.json` is a plugin, read each time the Plugins page lists them. The folder is put on the worker's import path, so a plugin carries what it imports beside its code; it may also import what the curator's image has. A folder whose manifest fails the checks below is listed with the reason and not loaded; the others carry on. Two plugins with the same `id`: the first, by folder name, is kept, and the built-ins always come first.

## The manifest

Every plugin has a `plugin.json`:

```json
{
  "contract": 1,
  "id": "discogs",
  "name": "Discogs",
  "version": "0.1.0",
  "licence": "GPL-3.0-or-later",
  "kinds": ["metadata_source"],
  "form": "python",
  "entry": "curator_discogs:DiscogsPlugin",
  "hosts": [{"host": "api.discogs.com", "per_second": 1.0}],
  "settings": [
    {"key": "user_token", "type": "text", "secret": true, "label": "Personal access token"}
  ]
}
```

### Manifest fields

| Field | Meaning |
| --- | --- |
| `contract` | The contract version the plugin speaks: `1`. Any other is refused, with the reason. |
| `id` | Unique: lower-case letters, digits, `-` and `_`, starting with a letter. A built-in's id is refused. |
| `name` | Shown to the user. |
| `version` | The plugin's own version, shown to the user. |
| `licence` | An SPDX identifier. An AGPL-licensed plugin is refused: it can't run inside the curator (M16). |
| `kinds` | One or more of the kinds below. |
| `form` | `python`. |
| `entry` | `module:Class`. The module is at the top of the plugin's folder. What the class is depends on the kind. A `player_profile` has none. |
| `hosts` | Every outside host it contacts, each with `host` and `per_second` above 0. Optional; none means it contacts nothing named in advance. |
| `contacts` | Optional, one line of at most 60 characters: who else it contacts, when its settings say so, such as `the services you set`. Shown with its hosts before installing and on its row. |
| `settings` | Its settings, as below. Optional. |
| `profile` | A `player_profile`'s data, as below. |

A field not in this table is refused, so a misspelt field never passes unnoticed.

### Setting fields

Settings use the same vocabulary as Gexis Player's:

| Field | Meaning |
| --- | --- |
| `key` | Lower-case letters, digits and `_`, unique within the plugin. A row called `enabled` is left out: the switch is the curator's own. |
| `type` | One of the setting types below. |
| `label` | Shown to the user. |
| `default` | Fits the type; without one: off, empty, 0, or a choice's first option. |
| `secret` | `true` for a value never written to a log, and shown to the screens only by its last four characters. |
| `scope` | One of the scopes below; `global` if left out. |
| `options` | A `choice` row's values, as strings. |
| `onlyWhen` | `[key, value]`: shown only while that row of its own, or `enabled`, has that value. |
| `note` | A line under the label. |

### Setting types

| Type | Value |
| --- | --- |
| `toggle` | `true` or `false` |
| `text` | a string; an empty one puts the default back |
| `number` | a number |
| `choice` | one of its `options` |

### Setting scopes

| Scope | Meaning |
| --- | --- |
| `global` | One value for the whole curator. |
| `library` | For now, the starting value for every library; each library setting its own comes with the library settings. |

Values are kept in the curator's database, under the plugin's id, and handed to the plugin with every default filled in.

## Kinds

### Plugin kinds

| Kind | Its `entry` | What it receives | What it returns |
| --- | --- | --- | --- |
| `metadata_source` | a beets `MetadataSourcePlugin` subclass | beets' calls: `candidates`, `item_candidates`, `album_for_id`, `track_for_id` | beets' `AlbumInfo` and `TrackInfo`, its `data_source` naming it |
| `report_check` | a class made with its settings | `report(albums)`: each album's folder, cover and index entries | findings: `{"album": folder, "message": text}` |
| `player_profile` | none | nothing: it is data | its `profile` block |
| `notifier` | a class made with its settings | `notify(message)` | nothing |

### Built-in kinds

Only the curator's own plugins have these, since their code is the curator's:

| Kind | The plugin |
| --- | --- |
| `identifier` | AcoustID (M5) |
| `artwork_source` | the Cover Art Archive (M7) |

### `metadata_source`

- **Loading:** the worker gives beets the plugin's folder in `pluginpath` and the entry's module in `plugins`. beets loads the module as `beetsplug.<module>` and makes the last `BeetsPlugin` subclass defined in it. The plugin's settings are its beets configuration, under the module's name. Every source runs with `data_source_mismatch_penalty` at 0 and beets' `raise_on_error` on: the curator weighs sources itself ([Finding 004](findings/004-beets-on-the-sample.md)). A source that can't be loaded fails the album, with its name.
- **Asking:** MusicBrainz is asked first. A plugin's sources are asked only for an album MusicBrainz has no sure match for; their candidates join MusicBrainz's in one list, by distance. A pick or a pasted link asks every source.
- **Sure:** the curator's rule applies to every source: within 0.04, and AcoustID agreeing on every file it has a recording for. Fingerprints name MusicBrainz recordings, so a release from another source is sure only when no file's fingerprint is known.
- **What follows from a source:** each candidate keeps its source's name, which the review shows. The Cover Art Archive is asked only for MusicBrainz releases. The tags written are the curator's list, filled from the source's `AlbumInfo`; MusicBrainz IDs come only from MusicBrainz.
- **A source's own failures** must raise, not return nothing: beets' Discogs plugin, for one, catches them, so the Discogs plugin overrides that ([gexis-curator-discogs](https://github.com/gcarstoiu/gexis-curator-discogs)).

### `report_check`

- It runs in the library's worker after the curator's own checks, each time the library is checked. Its class is made with one argument: its settings' values.
- The class's optional `title` and `about` name its section in the report; without them, the plugin's name is used.
- `report(albums)` gets each album as `{"folder", "cover", "files"}`, each file as its index entry: `name`, `format`, `length`, `tags` (mediafile's names), `images`, `front` and `error`.
- A check that raises is listed with its error, and the other checks still run.

### `player_profile`

- It has no `entry`: its `profile` block says what the player shows, as [Finding 006](findings/006-players-checked.md) checked it:
  - `several_values`: for each tag family (`id3v24`, `id3v23`, `vorbis`, `mp4`, `ape`, `asf`), whether several values in one artist tag show `apart`, `joined` (as one name) or `first`. A family not named counts as `joined`.
  - `several_album_artists`: the same for the album artist, where it differs.
  - `splits`: the separators it splits one value on, such as `;`.
  - `reads_through`: instead of the above, another profile's id, for a player that reads its library through that one.
  - `checked`: which version was checked, and when.
- The service, not the profile, combines a library's ticked players: per tag and family, a form every one shows apart, else the favoured player's.
- The four built-in profiles are always on; a profile from a folder or the catalogue is switched like any plugin.

### `notifier`

- The service tells every switched-on notifier when a check, a match, an apply or an undo finishes, and one notifier when the user presses Send a test message on its sheet, switched on or not. Each call runs on a worker of its own, outside the job queue: it never shows on the Jobs page or waits behind a job.
- Its class is made with its settings; `notify(message)` gets the curator's words, which it only sends:

#### Message fields

| Field | Meaning |
| --- | --- |
| `event` | One of the events below. |
| `title` | A short heading, such as `Matching finished`. |
| `body` | One sentence, such as `Music: 54 ready in the preview, 12 waiting for review.` |
| `library` | The library's name, or `null` for a test message. |

#### Events

| Event | When |
| --- | --- |
| `check` | A check of a library finished: its report is ready. |
| `match` | A match finished. |
| `apply` | Applying from the preview finished. |
| `undo` | Putting albums back finished. |
| `test` | The user asked for a test message. |

- A notifier may skip events its settings turn off. One that raises isn't asked again for that message. Its last result, sent or failed and why, is shown on its sheet, and a failure on its row.

## Packages

A plugin from the catalogue is a `.tar.gz` with `plugin.json` at its top and the plugin's other files beside it, as `python -m gexis_curator.packages <folder> <package.tar.gz>` makes one. The same check (`packages.check`) runs in the catalogue's pull request check and in the service before an install. A package holds plain files and folders only: no links, no hidden files, and no compiled code (`.so`, `.pyc` and the like, or a file that starts as a program does), which nobody reviewing a listing could read.

### Package limits

| Limit | Value |
| --- | --- |
| Packed | 20 MB |
| Unpacked | 100 MB |
| Files | 5000 |

Installed from the catalogue, a plugin's folder is `plugins/<id>`. It arrives switched off. An update replaces the folder and keeps its switch and settings; removing it keeps its settings. An update reaches a worker that is already running only for code that worker hasn't imported yet: a library's worker loads plugins when it starts, and a new one starts when the library next has work after an idle spell. A plugin placed in the folder by hand is listed as added by hand; the screens never update or remove it.

## The catalogue

The catalogue is [gcarstoiu/gexis-curator-plugins](https://github.com/gcarstoiu/gexis-curator-plugins), and its README is the authors' guide ([decision 0030](decisions/0030-a-plugin-catalogue.md)). Each version a listing gives carries its package's address, SHA-256 and size, its contract, the lowest curator release it needs, and its kinds, hosts and contacts, which must say what its `plugin.json` says. The curator offers a plugin's newest version whose contract it serves and whose curator release is no newer than its own. The catalogue can withdraw a plugin or a version, which then is no longer offered and is marked where installed. It can also block one, which also switches it off and refuses its switch; a block that is lifted later leaves it off.

## Not in version 1

- **The container form.** Nothing proved it in Phase 10 ([decision 0031](decisions/0031-discogs-and-notifications-prove-the-contract.md)). It comes as version 2, when a plugin needs it, such as an AGPL-licensed analyser; the person will start the container, and the curator will never get access to Docker.
- **Kinds without a built plugin:** `tag_enricher` (S5, S6, S12, C1, C3, C10), `fix_rule` (S4, S11) and `exporter` (C8). Each is added within version 1 when the first plugin of its kind is built, as a new kind, which changes nothing for existing plugins.
- **Per-library values** of `library` settings: see Setting scopes.
- **Artwork from a plugin.** The `artwork_source` kind is the Cover Art Archive's alone for now.
