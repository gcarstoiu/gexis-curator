# The curator's plugin contract

**Version:** `0` (draft), 14 December 2026, Phase 1 (`ph-architecture`).
**Status:** a draft derived from the parts the first release builds as plugins ([DEVELOPMENT.md](DEVELOPMENT.md#plugins)). None of them exists yet. Version 0 changes as they are built, from Phase 4 on. Version 1 is frozen in Phase 10, once a plugin from another repository and a plugin of a different kind work with no change to the service. That rule is taken from Gexis Player's [contract](https://github.com/gcarstoiu/gexis-player/blob/main/docs/PLUGIN-CONTRACT.md).

## What a plugin may and may not do

- **Plugins propose; only the service writes.** A plugin returns data: candidates, evidence, proposed tag changes, findings. It never changes a user's music file itself. Everything it proposes goes through the same preview (M2) and undo (M3) as the curator's own changes.
- **Every request to an outside service goes through the service's limiter** ([ARCHITECTURE.md](ARCHITECTURE.md), section 2):
  - A plugin uses the HTTP client the curator hands it.
  - It names every host it contacts in its manifest.
  - A request to a host it didn't name is refused.
- **Every plugin has a switch** that it doesn't declare, as in Gexis Player. A plugin installed from the catalogue starts switched off, until the user has filled in its settings and switched it on ([SETTINGS.md](SETTINGS.md)).
- **A failure is a failure.** A plugin that can't answer raises an error. The curator then fails that step for that album and retries it later. It never treats the error as an empty answer.

## Two forms

| Form | Runs in | For |
| --- | --- | --- |
| `python` | the worker processes ([ARCHITECTURE.md](ARCHITECTURE.md), section 1), never in the service itself | most plugins, and every source that carries a beets metadata source |
| `container` | its own Docker container, which the service calls over HTTP on the Docker network | components whose licence or weight keeps them out of the image, such as AGPL-licensed audio analysis (M16) |

A `python` plugin is loaded when a worker starts, so a change to its settings applies from the next job. That is the same rule as for library settings.

## The manifest

Every plugin ships a `plugin.json`:

```json
{
  "contract": 0,
  "id": "discogs",
  "name": "Discogs",
  "version": "0.1.0",
  "licence": "MIT",
  "kinds": ["metadata_source", "artwork_source"],
  "form": "python",
  "entry": "curator_discogs.plugin:DiscogsPlugin",
  "hosts": [{"host": "api.discogs.com", "per_second": 1.0}],
  "settings": [
    {"key": "token", "type": "text", "secret": true, "scope": "global", "label": "Personal access token"},
    {"key": "use_for_artwork", "type": "toggle", "default": false, "scope": "library", "label": "Use Discogs images",
     "onlyWhen": ["enabled", true]}
  ]
}
```

| Field | Meaning |
| --- | --- |
| `contract` | The contract version the plugin speaks. The service serves the versions it knows, and refuses any other with a reason. It never guesses. |
| `id` | Unique, `[a-z][a-z0-9_-]*`. A duplicate is refused. |
| `name`, `version` | Shown to the user. The version is the plugin's own. |
| `licence` | An SPDX identifier. A plugin with an AGPL licence must use the `container` form (M16). |
| `kinds` | One or more of the kinds below. |
| `form` | `python` or `container`. |
| `entry` | For `python`, the module and class to load, as `module:Class`. For `container`, the base URL the service calls. |
| `hosts` | Every outside host the plugin contacts, and the most requests per second it asks for there. The service applies the lower of that and any limit it already knows for the host. |
| `settings` | The plugin's own settings, as below. |

**Settings rows** use the same vocabulary as Gexis Player's: `key`, `type` (`toggle`, `text`, `number`, `choice`), `label`, `default`, `secret`, `onlyWhen`, `options` (a `choice` row's values, as strings) and `note` (a line under the label). The curator adds one field:

- **`scope`:** `global`, or `library` for a value each library sets for itself ([0004](decisions/0004-library-mode-per-library.md)).
- **Prefixed keys:** keys are stored prefixed with the plugin's ID, such as `discogs.token`, but the plugin sees its own key.
- **`onlyWhen`** names only the plugin's own rows.
- **`secret`:** a `secret` value is never written to a log or sent back to the browser in full.

## Kinds

Each kind is derived from a built-in part of the first release, named in brackets. The method names are the draft for the Python form; the container form gets the same calls as HTTP requests with JSON bodies.

| Kind | Derived from | What it receives | What it returns |
| --- | --- | --- | --- |
| `metadata_source` | MusicBrainz (M4) | A beets `MetadataSourcePlugin` class, which the worker loads into beets | Candidates, through beets' own `candidates`, `item_candidates`, `album_for_id` and `track_for_id` |
| `identifier` | AcoustID (M5) | A file's fingerprint and duration | Recordings, each with a score and the source's ID. The curator turns them into candidates through a `metadata_source`, and into evidence for its own scoring. |
| `artwork_source` | Cover Art Archive (M7) | A matched release | Candidate images: address, type (front, back), size if known. The service downloads them through the limiter and applies the size and squareness rules. |
| `player_profile` | Gexis Player, Lyrion, Jellyfin, Plex (M15) | A matched release and the proposed tags | The tags as that player needs them: multi-value artist separators, release type values, the ID3 version. A library can tick several players ([0022](decisions/0022-players-that-read-a-library.md)): the service writes what every ticked profile accepts, and where they disagree, the favoured player's form. How a profile states what it accepts is designed in Phase 7 ([Finding 005](findings/005-what-players-read.md)). |
| `report_check` | The health report's sections (M10) | Read-only access to the file index | Findings: section, album or file, severity, message |
| `tag_enricher` | none yet (S5, S6, S12, C1, C3, C10) | A matched album and its files | Further proposed tags |
| `fix_rule` | none yet (S4, S11) | A file's tags | Proposed tag changes |
| `notifier` | none yet (S13) | An event: a job finished, albums waiting for review | Nothing. It sends a message through the limiter. |
| `exporter` | none yet (C8) | Read-only access to the file index | One file, written to `/config/exports` |

The `metadata_source` kind is how a beets source such as Discogs (S8) or beetcamp (C4) is carried ([DEVELOPMENT.md](DEVELOPMENT.md#plugins), approach 2). The worker runs every metadata source with beets' `data_source_mismatch_penalty` at 0. The curator weighs sources and evidence itself, because beets 2.15.0 penalises every candidate once a second source is loaded ([Finding 004](findings/004-beets-on-the-sample.md)).

## Versioning

- `contract` is an integer. Version 0 is a draft: anything in it may change, and a plugin written against it is not promised to keep working.
- From version 1, as in Gexis Player, fields are added within a version and never removed or repurposed, and a plugin ignores fields it doesn't know. A change that can't be made that way is version 2. The service states which versions it serves.

## As built in Phase 3

- **The plugins folder** is `plugins` in the data folder (`/config/plugins`), or the folder `CURATOR_PLUGINS` names. Each subfolder holding a `plugin.json` is a plugin, found when the Plugins page opens.
- **A manifest that fails** the checks above is listed with the reason and not loaded. The other plugins carry on. Two plugins with the same `id`: the first, by folder name, is kept. A row with the key `enabled` is left out, because the switch is the curator's own.
- **The switch** is off until the user turns it on, and the values set for a plugin's settings are kept in the database. A `secret` value is shown to the screens only by its last four characters, and is hidden from the log.
- **Each host** a plugin names joins the limiter at the lower rate of the plugin's own and any limit the curator already knows.
- **Loading a plugin's code** comes with the phases whose kinds it has: metadata sources and identifiers in Phase 5.

## As built in Phase 5: the built-in sources

- MusicBrainz (`metadata_source`) and AcoustID (`identifier`) are plugins shipped with the curator, in `src/gexis_curator/builtin_plugins`, with manifests like any other. They are listed first, start switched on, and can be switched off. A plugin in the plugins folder can't take a built-in's `id`.
- MusicBrainz's `entry` names beets' own plugin, which the worker loads into beets by name. Loading another `metadata_source` from its folder comes with the contract's proof (Phase 10).
- Switching MusicBrainz off stops matching. Switching AcoustID off stops fingerprint lookups, and then distance alone decides what is sure.

## As built in Phase 4: `report_check`

- A switched-on `report_check` plugin of the `python` form runs in the library's worker, after the curator's own checks, each time the library is checked. Its folder joins the import path, and its `entry` class is made with one argument: its settings' values, defaults filled in.
- Its optional `title` and `about` name its section in the report; without them, the plugin's name is used.
- `report(albums)` returns its findings, as a list of `{"album": folder, "message": text}`. Each album is `{"folder", "cover", "files"}`; each file is the index entry: `name`, `format`, `length`, `tags` (mediafile's names), `images`, `front` and `error`.
- A check that raises is listed with its error, and the other checks still run. Its findings are never taken as none.
- The example is `tests/plugins/short-tracks`.

## As built in Phase 7: `player_profile`

- A plugin whose only kind is `player_profile` is data: it needs no `entry`. Its `profile` block says what the player shows, as [Finding 006](findings/006-players-checked.md) checked it:
  - `several_values`: for each tag family (`id3v24`, `id3v23`, `vorbis`, `mp4`, `ape`, `asf`), what the player shows for several values in one artist tag: `apart`, `joined` (one name) or `first`. A family it doesn't name counts as `joined`.
  - `several_album_artists`: the same for the album artist, where it differs.
  - `splits`: the separators it splits one value on, such as `;`.
  - `reads_through`: instead of the above, another profile's id, for a player that reads its library through that one.
  - `checked`: which version was checked, and when.
- The four built-ins are always on: libraries name their players, so switching one off is refused. A profile from the plugins folder or the catalogue is switched like any plugin.
- The service, not the profile, combines a library's ticked players: per tag and family, a form every one shows apart, else the favoured player's ([decisions log](decisions/README.md)).
- The Cover Art Archive is a built-in `artwork_source`; its code is the curator's own, as MusicBrainz's is beets'.

## As built in Phase 9: packages and the catalogue

- **A package** is a `.tar.gz` holding `plugin.json` at its top and the plugin's other files beside it, as `python -m gexis_curator.packages <folder> <package.tar.gz>` makes one. It holds plain files and folders only: no links, no hidden files, and no compiled code (`.so`, `.pyc` and the like, or a file that starts as a program does). It is at most 20 MB packed, 100 MB unpacked and 5,000 files. Its manifest passes the checks above and is of the `python` form. The same check (`packages.check`) runs in the catalogue's pull request check and in the service before an install.
- **A plugin needs what it imports** in its package, beside its code: the curator installs nothing from elsewhere, so the bytes installed are the bytes read. It may import what the curator's image has.
- **The catalogue** ([decision 0030](decisions/0030-a-plugin-catalogue.md)) lists each version with its package's address, SHA-256, size, contract, lowest curator release, kinds and hosts; the authors' guide is the README of `gcarstoiu/gexis-curator-plugins`. The service offers a plugin's newest version whose contract it serves and whose curator release is no newer than its own.
- **Installed from the catalogue,** a plugin's folder is `plugins/<id>`. It arrives switched off; an update keeps its switch and settings, and removing it keeps its settings. A plugin placed in the folder by hand is listed as added by hand, and the screens never update or remove it.
- **An update reaches a worker that is already running** only for code it hasn't imported yet: a library's worker loads plugins when it starts, and a new worker starts when the library next has work after an idle spell.
- **Withdrawn and blocked:** the catalogue can withdraw a plugin or a version, which then is no longer offered, and is marked where installed; or block it, which also switches it off and refuses its switch.

## Deliberately not here yet

- **Isolating a `python` plugin.** It runs inside a worker with the service's own user, so it can read and write what the service can. The guard is the reviewed catalogue, whose reading checks for this ([decision 0030](decisions/0030-a-plugin-catalogue.md)). The `container` form isolates through Docker.
- **Container plugins from the catalogue** come with Phase 10's container plugin; the user starts the container, and the curator never gets access to Docker.
- **Per-library values.** A `library` row's value is, for now, the starting value for every library; each library setting its own comes with the library settings.
- **A test pinning this document to the code** comes with version 1 (Phase 10, criterion 1).
