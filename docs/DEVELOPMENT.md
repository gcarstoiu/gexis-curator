# Development

The phases, and how phases work, are on the [Roadmap](https://github.com/gcarstoiu/gexis-curator/wiki/Roadmap#how-phases-work). This page keeps the rest of the development plan: the plugin approach and the test tiers.

## Plugins

The curator can be extended through plugins, as Gexis Player can ([0014](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0014-extensible-through-plugins)).

### What Gexis Player learned

From its [DEVELOPMENT.md](https://github.com/gcarstoiu/gexis-player/blob/main/docs/DEVELOPMENT.md) (Phases 10, 11 and 24) and its [plugin contract](https://github.com/gcarstoiu/gexis-player/blob/main/docs/PLUGIN-CONTRACT.md):

- The contract was derived from the player's own built-in parts rather than designed up front.
- It was frozen only after two plugins had been built against it: one from a separate repository, and one of a different kind. Between them they forced six amendments, each found by building rather than by reading.
- Each plugin declares itself in a manifest, gets an on/off switch, and declares its own settings.
- A catalogue came after the first public release: a public repository where each listing is added by pull request and read by a person, published as a signed index.

### What beets allows

Checked in beets 2.15.0's code on 13 December 2026:

- Plugins are found by name in the `beetsplug` package and in folders listed under `pluginpath`, and are turned on by the `plugins` list in the configuration (`beets/plugins.py`). Python entry points are not used.
- beets has one global configuration (`beets/__init__.py`, line 51) and loads its plugins once per process (`load_plugins` in `beets/plugins.py`).
- A metadata source subclasses `MetadataSourcePlugin` and provides `album_for_id`, `track_for_id`, `candidates` and `item_candidates` (`beets/metadata_plugins.py`). The `beetsplug` package ships 82 modules and packages.

### The approach

1. **The curator has its own plugin contract; beets' plugin system is not it.** beets' plugins are configured once per process, while each library has its own mode and settings ([0004](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0004-library-mode-per-library)). Several extension points below are not beets concepts at all: player profiles, report checks and notifications.
2. **A curator plugin can carry a beets metadata source**, so sources beets already has, such as Discogs, and community ones, such as beetcamp, stay within reach (S8, C4).
3. **The first release's own parts are written as plugins:** the MusicBrainz and AcoustID sources, the Cover Art Archive and the four player profiles. The contract is derived from them, as in Gexis Player.
4. **Plugins propose; only the service writes.** A plugin never changes a user's file itself: its changes go through the same preview (M2) and undo (M3) as everything else. For the user, no plugin can change a file without the change being shown first and being undoable.
5. **Two forms:** a Python package loaded into the service, or a separate container the service talks to. The second keeps AGPL-licensed components such as Essentia and AudioMuse-AI optional and separate (M16).
6. **Every plugin gets a switch and its own settings**, in a Plugins section of the settings. Its screens are designed in Phase 2.
7. **Plugins are installed from the web interface** from the first release, through a catalogue whose listings are reviewed (M18, Phase 9).
8. **The contract is frozen before the first release**, once a plugin from a separate repository and a plugin of a different kind, both installed from the catalogue, work with no change to the service (Phase 10).

| Extension point | First release, built in | Later, from the roadmap |
| --- | --- | --- |
| Metadata source | MusicBrainz (M4), AcoustID (M5); Discogs (S8) from the catalogue | Bandcamp (C4) |
| Artwork source | Cover Art Archive (M7) | Artist pictures from fanart.tv and TheAudioDB (S7) |
| Player profile | Gexis Player, Lyrion, Jellyfin, Plex (M15) | Navidrome, Kodi (S9) |
| Report check | Health report sections (M10) | |
| Tag enricher | | Classical (S5), genres (S6), ReplayGain (S12), lyrics (C3), mood (C1), tempo and key (C10) |
| Fix rule | | Bulk rules (S4), broken characters (S11) |
| Notifier | Notifications (S13) from the catalogue | |
| Exporter | | Metadata spreadsheet (C8) |

## Test tiers

| Tier | When | What |
| --- | --- | --- |
| 0 Static | Every pull request | Linting, formatting, type checks |
| 1 Unit | Every pull request | Service logic, plugin loading, tag mapping |
| 2 Integration | Every pull request | Matching against recorded service answers; tag writing and undo on generated files of every format |
| 3 Accuracy | Before each release, and when matching changes | The hand-checked sample against the live services, within their limits |
| 4 Players | Before each release | Files written with each profile, read by each player |
| 5 Trial | Before each release candidate | The curator used as a user with a large library uses it, over made-up music, and over folders made of real albums chosen at random (their data only, no audio): every journey, the screen, the service and the disk compared after each step, every press timed, the memory read, and random walks with everything checked ([0134](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0134-a-trial-at-a-users-scale), [0137](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0137-one-folder-never-takes-the-others)) |

Two rules: CI never calls a live service, and no test touches a real library.

The tests of damaged music need `curator-hear`, which decodes files for the health check, and are skipped without it. Build it into a folder on the `PATH`, with FFmpeg's development files installed:

```sh
gcc -O2 -Wall -Wextra -o ~/.local/bin/curator-hear native/hear.c $(pkg-config --cflags --libs libavformat libavcodec libavutil) -lm
```
