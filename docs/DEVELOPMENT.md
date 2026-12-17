# Development

How the work towards the first release is split into phases, and how each phase lands. Roles and what needs George's go-ahead: [CLAUDE.md](../CLAUDE.md) and [0009](decisions/0009-roles-and-working-agreement.md). Scope: [ROADMAP.md](../ROADMAP.md). The approach follows [Gexis Player's](https://github.com/gcarstoiu/gexis-player/blob/main/docs/DEVELOPMENT.md), adapted.

**Status:** accepted on 13 December 2026 ([#2](https://github.com/gcarstoiu/gexis-curator/pull/2)). Phase 0 started the same day, on George's go-ahead.

## How phases work

- **Ordered by what cannot be added later.** Undo has to exist before the first write, the plugin contract before features are built on it, and measured accuracy before anything is applied automatically. Screens and wording can change at any time.
- **Each phase has an ID** (`ph-…`) that never changes. Other documents refer to a phase by its ID. Numbers follow the order: a phase that comes later has a higher number. Closed phases keep their numbers, and a number left behind is not reused.
- **A phase is done when every acceptance criterion can be shown** through "How to check" steps George follows, not when the code looks finished. Criteria marked *draft* are settled with George when the phase starts.
- **One phase at a time**, started on George's go-ahead. HANDOFF.md names the phase in progress and what is left.
- **One change per pull request**, each leaving `main` working. George sees a change running before it is released.
- **Findings** record what a measurement or a code reading returned, with its scope and method, apart from conclusions: `docs/findings/NNN-title.md`, numbered.
- **A settings inventory** lists every setting and its default. Claude proposes a row and adds it only after George confirms, since defaults need his go-ahead. It starts in Phase 1.

## Plugins

The curator can be extended through plugins, as Gexis Player can ([0014](decisions/0014-extensible-through-plugins.md)).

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

1. **The curator has its own plugin contract; beets' plugin system is not it.** beets' plugins are configured once per process, while each library has its own mode and settings ([0004](decisions/0004-library-mode-per-library.md)). Several extension points below are not beets concepts at all: player profiles, report checks and notifications.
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

## Phases to the first release

### Phase 0 — Evidence before code

**ID:** `ph-evidence` · **Covers:** M4, M5, M12; decisions [0007](decisions/0007-auto-apply-threshold.md) and [0011](decisions/0011-test-data-freely-licensed-only.md)

**Complete on 14 December 2026.** Started on 13 December 2026. Criterion 1: [Finding 001](findings/001-acoustid-user-keys.md). Criterion 2: 76 albums proposed in [tests/sample](../tests/sample/README.md), found as [Finding 002](findings/002-test-sample.md) describes, with MusicBrainz's licence accepted where the source states none ([0016](decisions/0016-sample-licence-from-musicbrainz.md)) and albums from Russia, China, Iran or North Korea taken out ([0017](decisions/0017-sample-excludes-four-countries.md)); approved by George on 14 December 2026. Criterion 3: [Finding 003](findings/003-expected-answers.md) and [answers.json](../tests/sample/answers.json). Criteria 4 and 5: [Finding 004](findings/004-beets-on-the-sample.md).

**Why first.** AcoustID requires a user key for lookups from 1 January 2027, and beets 2.15.0 sends only its own application key on lookups (`beetsplug/chroma.py`, lines 43 and 120–121, re-checked on 13 December 2026). No independent accuracy benchmark was found, and the first-scan times are upper bounds read from code ([research](research/2026-12-13-planning-research.md), sections 1 and 8). How matching is built depends on all three.

**Acceptance (draft)**

1. A finding on AcoustID user keys: whether beets or pyacoustid upstream has or plans user-key lookups, and what the curator does from 1 January 2027 if not.
2. A proposed sample of about 100 freely licensed albums, each in MusicBrainz with AcoustID fingerprints, with licence, source and checksums recorded.
3. A hand-checked answer for each album: the MusicBrainz release it should match.
4. A prototype runs beets 2.15.0 over the sample with every outgoing request logged. A finding reports requests per album for each service, accuracy at distance 0.04 and at other thresholds, and the time taken.
5. The prototype shows whether beets' matching functions (`tag_album` and `tag_item` in `beets/autotag/match.py`) return candidates without writing files. The preview (M2) depends on this: `beet import --pretend` only lists the files it would import (`beets/importer/session.py`, line 200).

The audio stays out of Git; the list, the answers and a download script go in. The prototype is for measuring, not the start of the product.

**Needs George:** the sample list; the project AcoustID application key, asked once criterion 1 is done.

### Phase 1 — Architecture

**ID:** `ph-architecture` · **Covers:** M2, M3, M12, M14; the plugin contract's first draft

**Complete on 14 December 2026,** started the same day on George's go-ahead. Criterion 1: [ARCHITECTURE.md](ARCHITECTURE.md), with George's [0018](decisions/0018-write-a-copy-then-swap.md) and [0019](decisions/0019-password-at-first-start.md). Criterion 2: [PLUGIN-CONTRACT.md](PLUGIN-CONTRACT.md). Criterion 3: [THIRD-PARTY.md](../THIRD-PARTY.md). Criterion 4: [SETTINGS.md](SETTINGS.md). All four were merged in pull request [#8](https://github.com/gcarstoiu/gexis-curator/pull/8).

**Acceptance (draft)**

1. Technical decisions logged and explained in chat: the service layer around beets; how beets runs, given one global configuration per process and settings that differ per library; a job queue with one rate limiter per outside service, shared by every library and job, since MusicBrainz counts requests per IP address; storage for proposals, settings and the undo record; the web stack; one Docker image.
2. `docs/PLUGIN-CONTRACT.md` at version 0: the extension points, the manifest, settings and switch, and the two forms.
3. Every chosen dependency's licence checked against GPL-3.0 (M16 started).
4. The settings inventory started, each proposed default marked for George.

**Needs George:** the defaults in the inventory; anything that changes how users' files are written.

### Phase 2 — Interface design

**ID:** `ph-design` · **Covers:** the screens of M1, M2, M6, M10, M11, M12, M14 and M18, and the Plugins settings

**Complete on 15 December 2026,** started on 14 December 2026 on George's go-ahead. Criterion 1: the screens on the Claude Design canvas. Criterion 2: George approved the whole-app design, with review layout A ([0024](decisions/0024-whole-app-design-approved.md)); the files are in [design](../design/README.md). Criterion 3 was met in Phase 3: every screen is built, and each part not yet wired is marked with the phase that wires it.

**Acceptance (draft)**

1. Design options in Claude Design for each first-release screen: health report, review queue, preview, job progress and report, settings with keys and plugins, and the plugin catalogue for finding, installing, updating and removing plugins.
2. George picks and approves. The approved export is committed under `design/` for reference.
3. The whole approved design is built, wired phase by phase, with parts not yet wired marked in the code, as in Gexis Player.

**Needs George:** every choice in this phase.

### Phase 3 — Foundations

**ID:** `ph-foundations` · **Covers:** M1, M12, M14, M16

**Complete on 15 December 2026,** started the same day on George's go-ahead. Criteria 1, 2 and 7, and the whole approved design built with the parts not yet wired marked (Phase 2, criterion 3): #10. Criterion 4: #11, merged into #10. Criterion 3: #12. Criterion 5: #13. Criterion 6: #14. Changing the password, the last screen part marked for this phase: #15. From #13 on, Claude merged ([0029](decisions/0029-claude-merges-and-carries-on.md)).

**Acceptance (draft)**

1. CI on GitHub Actions runs test tiers 0 to 2 on every pull request.
2. A Docker image is built on GitHub, for releases and for previews of a branch, and starts with the approved interface's shell.
3. API keys are entered once in settings, stored outside Git and never logged. Every outgoing request names the app in its User-Agent.
4. The web page asks for a password at first start, and needs it afterwards ([0019](decisions/0019-password-at-first-start.md)).
5. The job queue holds each service to its published limit, and a job interrupted by a restart carries on.
6. A plugin placed in the plugins folder is found and listed with its switch, and its settings appear.
7. Each source file starts with an SPDX `GPL-3.0-or-later` line, and CI generates the dependency licence list.

**Needs George:** where previews run, so he can check changes: on R2D2, started by Claude ([0025](decisions/0025-previews-run-on-r2d2.md)).

### Phase 4 — Library health report

**ID:** `ph-health-report` · **Covers:** M10; groundwork for M13

**Why here.** It only reads, so the first result in the interface comes without any risk to files.

**Complete on 15 December 2026,** started the same day; George said to start. Criteria 2 and 3: #16 (libraries, the file index and the scan). Criteria 1 and 4: #17 (the report's checks under the plugin contract) and the screens in the last pull request of the phase. Claude merged them ([0029](decisions/0029-claude-merges-and-carries-on.md)).

**Acceptance (draft)**

1. A scan of a copy of the test library shows completeness, inconsistencies, unmatched, split and incomplete albums, and missing artwork, as designed.
2. A test shows that no file changed: checksums before and after match.
3. A second scan reads only files that are new or changed.
4. Each report section is a check under the plugin contract, and a check from a test plugin appears in the report.

### Phase 5 — Matching and the review queue

**ID:** `ph-matching` · **Covers:** M4, M5, M6 and the preview half of M2

Nothing is written to files in this phase.

**Merged on 15 December 2026** (pull request #19). **Complete on 16 December 2026:** criterion 5 from the sample matched against George's MusicBrainz mirror ([Finding 008](findings/008-sample-on-a-mirror.md)): all 53 albums chosen without asking were right, as all 54 were in Finding 004, with one album fewer chosen. AcoustID was off for want of a user key.

**Acceptance (draft)**

1. Albums are matched against MusicBrainz on tags, track count and durations. Matches within the threshold (0.04, or the value Phase 0 supports, per 0007) are chosen without asking and wait in the preview ([0021](decisions/0021-sure-matches-wait-in-preview.md)). The rest go to the review queue.
2. AcoustID lookups use the user's own key.
3. The review queue shows ranked candidates and why; the user picks one, pastes a MusicBrainz link, or skips.
4. The preview shows every proposed tag, artwork and path change per album.
5. Accuracy on the sample, scored as in [Finding 004](findings/004-beets-on-the-sample.md), is at least what the curator's scoring gave when tried on that finding's recorded results.
6. The MusicBrainz and AcoustID sources are plugins under the contract.

### Phase 6 — Apply and undo

**ID:** `ph-apply-undo` · **Covers:** M2 (apply), M3, M7, M8, M9; decisions [0003](decisions/0003-all-common-formats.md), [0004](decisions/0004-library-mode-per-library.md) and [0006](decisions/0006-artwork-embedded-and-folder.md)

**Why together.** No code writes a user's file before recording what it replaces.

**Complete** (15 December 2026, pull request #20), carried on from Phase 5 under [0029](decisions/0029-claude-merges-and-carries-on.md).

**Acceptance (draft)**

1. Applying writes tags in each format's own scheme, with ID3v2.3 or ID3v2.4 by choice for MP3, for every format mediafile 0.18.0 lists. Generated test files cover formats the sample lacks.
2. Artwork is embedded and saved in the album folder by default, with the size and squareness rules.
3. One naming template for folders and files, with the resulting paths previewed. The base folder is never deleted.
4. Undo restores tags and names for any folder, including after a restart. The audio data stays the same throughout, by checksum.
5. Both library modes work: in place, and building a clean copy with the originals untouched. Copies that land in another library's folder are written with that library's settings ([0023](decisions/0023-copies-follow-the-library-they-land-in.md)).

**Needs George:** the default naming template and tag choices.

### Phase 7 — Player profiles

**ID:** `ph-player-profiles` · **Covers:** M9, M15; decision [0002](decisions/0002-first-release-players.md)

**Merged on 15 December 2026** (pull request #22), under [0029](decisions/0029-claude-merges-and-carries-on.md). Criterion 1: the four profiles are built-in plugins. Criteria 2 and 3: Claude checked Lyrion 9.1.1, Jellyfin 12.4.0 and Plex 1.43.6 in Docker ([Finding 006](findings/006-players-checked.md)); the files the curator wrote for six sets of players showed in every player as the profiles predict. George's own look at the players, which the criteria ask for, is offered in the Phase 7 report.

**Acceptance (draft)**

1. Profiles for Gexis Player, Lyrion, Jellyfin and Plex, each a plugin.
2. Sample files written with each profile show correctly in that player, checked by George. Gexis Player takes its library from Lyrion ([research](research/2026-12-13-planning-research.md), section 11), so its check runs through Lyrion.
3. A library that ticks several players ([0022](decisions/0022-players-that-read-a-library.md)) gets tags every one of them shows correctly. Where they can't agree, as [Finding 005](findings/005-what-players-read.md) found for several artists with Plex, the favoured player's form is written and the settings say what the others show; checked on each ticked player, including what Plex shows for several artists.

**Needs George:** where Jellyfin and Plex run for these checks. If Plex needs an account, that is a new outside service. Which player is favoured by default when ticked players disagree on several artists.

### Phase 8 — Library scale

**ID:** `ph-scale` · **Covers:** M11, M12, M13

**Merged on 15 December 2026** (pull request #23), under [0029](decisions/0029-claude-merges-and-carries-on.md). Criterion 1: 100,000 generated tracks matched against a stand-in for MusicBrainz, paused, restarted and followed per service ([Finding 007](findings/007-library-scale.md)). Criterion 2: a later match takes only new, failed, skipped and changed albums. Criterion 3: each match job's report counts what that run did. Criterion 4: the estimate for 100,000 tracks follows from Phase 0's measurements on the sample. **Complete on 16 December 2026:** the sample timed again with this phase's counts per service, against George's MusicBrainz mirror since the public one kept refusing ([Finding 008](findings/008-sample-on-a-mirror.md)): 2.9 seconds an album, about 10 hours for 100,000 tracks.

**Acceptance (draft)**

1. A 100,000-track run can be paused and resumed, and shows progress and time left per service. It is tested with generated files and recorded service answers, since the freely licensed sample has about 100 albums.
2. Later runs touch only new or changed files, and skipped albums are retried (beets' `incremental_skip_later`, research section 9).
3. A job report after every run: what changed, what was skipped and why, and what waits for review.
4. A finding gives the time measured on the sample and how the estimate for 100,000 tracks follows from it.

### Phase 9 — Plugins from the web interface

**ID:** `ph-plugin-catalogue` · **Covers:** M18

**Complete on 16 December 2026** (pull request #24). George asked for its three decisions to be taken as Claude's calls under 0029, for his review at the phase's end: [0030](decisions/0030-a-plugin-catalogue.md) records them and the catalogue's shape. Criterion 1: [gexis-curator-plugins](https://github.com/gcarstoiu/gexis-curator-plugins), its first listing taken through pull requests #1 to #4. Criterion 2: the Plugins page lists, installs, updates and removes, checked in a browser against the real catalogue. Criterion 3: a changed byte and an older serial were each refused, and the page said why.

**Decisions come before anything is built**, as in Gexis Player's catalogue phase ([its ADR-0168](https://github.com/gcarstoiu/gexis-player/blob/main/docs/decisions/0168-a-plugin-catalogue.md)): the catalogue's format and how it is signed; what a plugin needs to be listed, and who reviews it; how the service lists, installs, updates and removes plugins; and whether plugins in container form are installed from the interface or by the user.

**Acceptance (draft)**

1. A catalogue of plugin listings: each listing is added by pull request and reviewed before it is published as part of a signed index.
2. The web interface lists the catalogue's plugins, and installs, updates and removes them, as designed in Phase 2.
3. An index whose signature does not check out is refused, and the interface says why.

**Needs George:** whether the catalogue is shared with Gexis Player's (`gcarstoiu/gexis-plugins`) or separate; who reviews listings; whether plugins from outside the catalogue can still be added by hand.

### Phase 10 — Plugin contract proven and frozen

**ID:** `ph-plugin-contract` · **Covers:** M17

**Complete on 16 December 2026** (code in pull request #25; catalogue listings gexis-curator-plugins #6 and #7, serial 5). Criterion 1: [PLUGIN-CONTRACT.md](PLUGIN-CONTRACT.md) at version 1 and `tests/unit/test_contract_doc.py`. Criterion 2: Discogs, installed from the published catalogue, gave real candidates: a pick by a pasted Discogs link (11 tracks, distance 0.149), and a Discogs candidate joining MusicBrainz's for an album MusicBrainz wasn't sure of. Criterion 3: Notifications, installed from it, sent a test message to a local Gotify server. Criterion 4: version 1 is frozen. George chose the plugins that prove it: Discogs (S8) and notifications through Apprise or Gotify inside the curator's container (S13), both in the first release ([0031](decisions/0031-discogs-and-notifications-prove-the-contract.md)).

**Acceptance**

1. `docs/PLUGIN-CONTRACT.md` at version 1, derived from the built-in plugins, with a test that fails when the document and the code differ.
2. Discogs, from a separate repository and installed from the catalogue, adds a metadata source with no change to the service.
3. The notifier, a plugin of a different kind, from a separate repository and installed from the catalogue, works the same way.
4. Then the contract is frozen; later changes make version 2. The container form is left out of version 1, as nothing proves it ([0031](decisions/0031-discogs-and-notifications-prove-the-contract.md)).

**Needs George:** a Discogs personal access token for the live check.

### Phase 11 — A local MusicBrainz mirror

**ID:** `ph-mirror` · **Covers:** S10 ([0032](decisions/0032-local-musicbrainz-mirror-now.md))

**Started on 16 December 2026**, the day George moved S10 into the first release. **Complete the same day:** criterion 1 in Settings → Services and keys (the sheet checks a lookup and a search before saving), criterion 2 by the limiter giving a mirror no gap, and criterion 3 in [Finding 008](findings/008-sample-on-a-mirror.md): the test sample against George's mirror, 2.9 seconds an album, every album chosen without asking right.

**Acceptance (draft)**

1. A setting chooses the public MusicBrainz (the default) or a mirror by its address; the curator checks that the mirror answers lookups and searches before saving it, and says why when it doesn't.
2. Against a mirror, requests go at the pace the mirror allows, not the public limit, and every other rule stays: the User-Agent, refusals slowing the lane, failures failing the album.
3. The test sample matched against George's mirror (musicbrainz-docker, v-2026-12-03.0) gives Phase 5's accuracy run (criterion 5), with each service's requests and time, for Finding 007's estimate.

**Needs George:** his mirror's address on the home network once its search indexes are built.

### Phase 12 — Albums and editing in the browser

**ID:** `ph-edit-in-browser` · **Covers:** S3 ([0040](decisions/0040-edit-in-the-browser-now.md))

**Started on 16 December 2026**, the day George moved S3 into the first release, from designs drawn on the canvas first (versions 77 to 83).

**Built on 16 December 2026**, in pull requests #39 (the folder explorer), #40 (the Library page, with #41 fixing its tests' types), #42 (Edit) and #43 (putting albums together, and files that can't be read). Each criterion below was shown on generated libraries, in tests with real workers and in a browser at desktop and phone widths. **Complete on 16 December 2026:** George reviewed the calls in 0040 the same day, naming the page Library (#44) and agreeing with the rest.

**Acceptance (draft)**

1. A folder explorer chooses a library's folder, where its copies go and a cover image, only inside the mounted folders. A library is any folder in them, never one inside another library or holding one.
2. A Library page lists every album of the library shown, from the index: by album, artist, genre, year or folder, as covers or a list, sorted, and searched across album and artist names, track titles and file names. An album opens with its state, folder and tracks.
3. Edit changes an album's tags, its tracks' tags and its cover by hand, alone or several albums together. Each change goes to the preview like a match's, is written with an undo record, and stays when the album is matched again.
4. From the health report, an album with no release found opens in Edit, an album split across folders is put together, and a file that can't be read is set aside or no longer flagged; each through the preview.
5. Each part is checked end to end in a browser, on generated libraries, at desktop and phone widths.

### Phase 13 — Home with the health report

**ID:** `ph-home-health` · **Covers:** M5, M11 on Home ([0042](decisions/0042-home-every-tag-and-sound.md))

**Started on 16 December 2026**, when George chose option A of three drawn on the canvas (version 98).

**Built on 16 December 2026** in pull request #55, checked in a browser at desktop and phone widths on a generated library. Complete once George has seen it in release candidate 6.

**Acceptance (draft)**

1. Home shows, as drawn in option A:
   - the library's facts;
   - five health meters, each with what changed since the last check and what the preview would bring;
   - what to do, each with its action, and upkeep;
   - the latest changes;
   - the full health report, folded one line per check, each opening on its albums and their fixes.
2. Health leaves the menu, and its old address opens Home at the report. Check again is on Home.
3. Checked in a browser at desktop and phone widths, on generated libraries.

### Phase 14 — Every tag shown and editable

**ID:** `ph-every-tag` · **Covers:** S3, widened ([0042](decisions/0042-home-every-tag-and-sound.md))

**Drawn on 16 December 2026** (canvas version 100) and **built the same day** in pull request #56, checked in tests with the real workers and in a browser at desktop and phone widths.

**Acceptance (draft)**

1. An album's release information and every other tag its files carry are shown on the Library page, for the album and for each track, with a link to the release on MusicBrainz. The release information covers label, catalogue number, country, dates, format, status, type, barcode and disambiguation.
2. Every tag can be edited in Edit, for the album and for each track, except those 0042 keeps read-only:
   - the audio's own properties;
   - identifiers, which change by choosing a release;
   - loudness values.
3. Each change goes to the preview and is written with an undo record, as Phase 12's edits are.
4. Drawn on the canvas before it is built, and checked in a browser at both widths.

### Phase 15 — Artist pictures and biographies

**ID:** `ph-artist-info` · **Covers:** S7 ([0042](decisions/0042-home-every-tag-and-sound.md))

**Started on 16 December 2026**, from research ([0044](decisions/0044-artist-pictures-and-biographies.md)). Built on 16 December 2026: the fanart.tv key (#58); the look-up, TheAudioDB's key and the order of sources (#60, #61); album covers in that order (#62); writing and putting back the files (#63); the screens (#64): Home's to-do, the preview's Artists, and the artist on the Library page. Checked end to end in a browser against the live services. **Criterion 4 met** in [Finding 009](findings/009-artist-files-on-players.md): Lyrion, Jellyfin and Plex show the picture, Jellyfin and Plex the background, Jellyfin the biography. **Complete on 16 December 2026**, for George's review.

**Acceptance**

1. Each album artist's picture, background and biography come from fanart.tv, TheAudioDB, Wikimedia Commons and Wikipedia, looked up by its MusicBrainz artist. For each topic the user sets the order of sources. Each source's credit and licence is kept and shown.
2. They are saved in the artist's own folder, where the library's players read them (`folder.jpg`, `artist.jpg`, `fanart.jpg`, `artist.nfo`), through the preview, with an undo record, never replacing a file.
3. The Library page and the preview show them, with their credits.
4. What each player shows is checked on running players.

### Phase 16 — Tempo, key, moods and styles

**ID:** `ph-sound-analysis` · **Covers:** C10, C1 ([0042](decisions/0042-home-every-tag-and-sound.md))

**Started on 16 December 2026**, from research and a measurement of the tools on the test sample; George chose Essentia inside the image ([0046](decisions/0046-sound-analysis-with-essentia.md)), with MTG's models downloaded by each user ([0045](decisions/0045-mood-and-style-models-downloaded-by-the-user.md)). Measured in [Findings 010](findings/010-tempo-and-key-tools.md) and [011](findings/011-essentia-in-the-image.md); the schedule and cut-offs are [0047](decisions/0047-sound-analysis-scheduling-and-cut-offs.md).

**Complete on 17 December 2026** (pull requests #68 to #71): criterion 3 in Finding 011 and 0047, criterion 4 in [Finding 012](findings/012-sound-tags-on-players.md).

**Acceptance**

1. Tempo and key are measured from the audio with Essentia on the user's own server, each with its confidence, and written to the BPM and key tags (standard notation) through the preview. Doubtful values are shown, not written.
2. Moods and styles come from MTG's models through Essentia, after the user has downloaded them; styles are written as extra genre values, moods to the MOOD tag (TXXX:MOOD in ID3v2.3 MP3s), through the preview.
3. The CPU time and memory are measured on the test sample, in a finding; the analysis is scheduled so it doesn't overload the server if the measurements call for it.
4. What each player shows is checked on running players.

### Phase 17 — Lyrics

**ID:** `ph-lyrics` · **Covers:** C3 · numbered 20 until 17 December 2026, when George moved it before the next release and parked sound-based mixes ([0048](decisions/0048-lyrics-before-the-release-mixes-parked.md))

**Started on 17 December 2026**, from research. Synced lyrics come first (George).

**Acceptance** (settled from research on 17 December 2026; [0049](decisions/0049-lyrics-off-until-turned-on.md))

1. Off until the user turns it on, saying first where lyrics come from and that LRCLIB states no licence for them.
2. Plain and synced lyrics from LRCLIB, for tracks without synced lyrics, wait in the preview and are written with an undo record: synced ones in the tag and a `.lrc` file, plain ones in the tag and a `.txt` file. Synced lyrics already there are never touched.
3. What each player shows is checked on running players ([Finding 013](findings/013-lyrics-on-players.md)).

**Built on 17 December 2026** in pull request #76.

### Phase 18 — First release

**ID:** `ph-first-release` · **Covers:** M1, M16 · numbered 12 when it started, 13 from 16 December 2026 when Phase 12 came before it, and 18 from that evening when Phases 13 to 17 did ([0042](decisions/0042-home-every-tag-and-sound.md))

**Started on 16 December 2026**, beside Phase 11 while George's mirror imports: everything that doesn't need the mirror. Library settings ([0037](decisions/0037-libraries-changed-through-sheets.md)): adding a library, its mode and copy folder, its names, and the library shown, all changeable.

**Criterion 2 met on 16 December 2026:** the user guide, [docs/guide](guide/README.md). It covers installing, first start, everyday use, libraries, services and keys, plugins and access, and was checked against the code that day.

**Criterion 1 met on 16 December 2026**, in [THIRD-PARTY.md](../THIRD-PARTY.md):
- Every part that runs in the curator's own process is under a licence compatible with GPL-3.0.
- The Debian packages ship beside it as an aggregate (GPL-3.0, section 5), all from Debian's main area, and none under the AGPL.
- Each build lists all three kinds of part. The release carries the Debian sources ([0036](decisions/0036-debian-sources-with-each-release.md)).

**Acceptance (draft)**

1. Every bundled component's licence is listed and compatible with GPL-3.0. AGPL components are bundled only with their source offered beside the release (Essentia, [0046](decisions/0046-sound-analysis-with-essentia.md)); none other is.
2. Documentation for installing and using it: keys, first run, library modes and plugins.
3. George checks a release candidate end to end, plugins installed from the catalogue included. Release candidate 6 comes once Phases 13 to 17 are built (0042), Phase 17 now being lyrics ([0048](decisions/0048-lyrics-before-the-release-mixes-parked.md)).
4. The release is built on GitHub and published.

**Needs George:** the Unraid check (waiting since 13 December 2026); whether to try a copy of his own library, only with his consent, since the tests use freely licensed music only (0011).

## After the first release

George ordered the first of them on 16 December 2026 ([0043](decisions/0043-after-the-first-release-s6-c3-c7.md)). Each starts with research, its UI drawn on the canvas first, and reuses what is built where it can.

### Phase 19 — Consistent genres

**ID:** `ph-genres` · **Covers:** S6

**Acceptance (draft, settled when the phase starts):** genres from MusicBrainz and Last.fm, limited to an allowed list and merged into canonical names, written through the preview with an undo record.

### Phase 21 — Offline Discogs

**ID:** `ph-offline-discogs` · **Covers:** C7

**Acceptance (draft, settled when the phase starts):** a local copy of Discogs' monthly data dumps, so Discogs matching isn't held to its per-minute limit. Builds on the Discogs plugin ([0031](decisions/0031-discogs-and-notifications-prove-the-contract.md)).

### Not numbered yet

Not numbered until George orders them. The candidates from ROADMAP.md: inbox folders (S1), duplicates (S2), bulk rules (S4), classical browsing (S5), Discogs (S8), more player profiles (S9), the local MusicBrainz mirror (S10), broken characters (S11), ReplayGain (S12) and notifications (S13). Nine of the thirteen Should outcomes fit an extension point in the table above; S3, S7, S8, S10 and S13 have since moved into the first release, with C1, C2 and C10.

#### Parked: sound-based mixes

**ID:** `ph-sound-mixes` · **Covers:** C2 · numbered 17 until George parked it on 17 December 2026 ([0048](decisions/0048-lyrics-before-the-release-mixes-parked.md)); its research of that day found the players' own routes: Bliss for Lyrion, Plex's sonic analysis, AudioMuse-AI for Jellyfin

**Acceptance (draft, settled from research when the phase starts)**

1. A sound-analysis service the user runs, such as AudioMuse-AI, is connected by its address, checked before it is saved.
2. Its analysis of a library is started and followed from the curator.
3. Similar-track mixes reach the players that can use them; the guide says which.

## Test tiers

| Tier | When | What |
| --- | --- | --- |
| 0 Static | Every pull request | Linting, formatting, type checks |
| 1 Unit | Every pull request | Service logic, plugin loading, tag mapping |
| 2 Integration | Every pull request | Matching against recorded service answers; tag writing and undo on generated files of every format |
| 3 Accuracy | Before each release, and when matching changes | The hand-checked sample against the live services, within their limits |
| 4 Players | Before each release | Files written with each profile, read by each player |

Two rules: CI never calls a live service, and no test touches a real library.
