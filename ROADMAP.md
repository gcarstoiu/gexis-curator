# gexis-curator: outcomes roadmap

As of 13 December 2026 · Product owner: George · Single source of truth for scope (moved from the planning doc in claude.ai)

## How to read this

The service is one Docker install with one web interface. It cleans, tags and organises a large music library with minimal supervision, so that any player shows complete, consistent information: Gexis Player, Lyrion, Navidrome, Jellyfin, Plex or Kodi.

- **Outcome**: what a user can do or see once it ships. Not a feature or a component.
- **Must**: without it the service fails its goal. This is the first release.
- **Should**: important, but the first release works without it.
- **Could**: worth having when Must and Should are done.
- **Not now**: deliberately left out, so nobody builds it by accident.
- **Sizing target**: 100,000 tracks, 6,000 albums, 1,000 album artists and 10,000 artists. These are the figures used for the first-scan estimate.
- **Origin**: each outcome names where it came from: the planning conversation of 13 December 2026, or a similar tool listed under Similar tools reviewed. "Conversation" in the Seen in column means that planning conversation between George and Claude; its decisions are recorded in [docs/decisions](docs/decisions/README.md).

## Must have

The first release has 26 outcomes: the 18 Musts, S8 and S13, which George moved in on 16 December 2026 to prove the plugin contract ([0031](docs/decisions/0031-discogs-and-notifications-prove-the-contract.md)), S10, the local MusicBrainz mirror, moved in the same day ([0032](docs/decisions/0032-local-musicbrainz-mirror-now.md)), S3, editing in the browser, moved in later that day ([0040](docs/decisions/0040-edit-in-the-browser-now.md)), and S7, C1, C2 and C10, artist pictures, moods, mixes, tempo and key, moved in that evening ([0042](docs/decisions/0042-home-every-tag-and-sound.md)); on 17 December 2026 George parked C2 and moved C3, lyrics, in ([0048](docs/decisions/0048-lyrics-before-the-release-mixes-parked.md)). They keep their IDs. Together they identify, tag and organise a 100,000-track library safely and with little supervision, all from one web interface.

| ID | Outcome | What the user gets | Seen in |
| --- | --- | --- | --- |
| M1 | One install, one interface | A single Docker stack, such as an Unraid template, with every task and setting in one browser UI | Conversation; [SongKong](https://community.jthink.net/t/other-things-you-can-do-with-songkong/14273) Docker web UI; [beets-flask](https://beets-flask.readthedocs.io/en/latest/) |
| M2 | Nothing changes without a preview | Every proposed tag, artwork and path change is shown before it is written. Each library is set to clean in place or to build a clean copy; originals stay untouched until changes are applied. Copies that land in another library are written the way that library is ([0023](docs/decisions/0023-copies-follow-the-library-they-land-in.md)). A user may choose to have sure matches written when the match ends, without the preview ([0041](docs/decisions/0041-matching-settings.md)) | SongKong Preview and Apply Preview; beets-flask previews; conversation (copy mode, backups) |
| M3 | Undo | Previous tags and file names restored for any folder, even after a restart | SongKong Undo Fixes; beets-flask undo; conversation (beets has no undo) |
| M4 | Unattended matching with a confidence bar | Albums matched against MusicBrainz on tags, track count and durations; only strong matches applied automatically, the rest wait for review. Strong matches are chosen without asking, then applied from the preview ([0021](docs/decisions/0021-sure-matches-wait-in-preview.md)), or when the match ends if the user sets it so; the distance is a setting ([0041](docs/decisions/0041-matching-settings.md)) | [beets](https://docs.beets.io/en/latest/reference/config.html) quiet mode; beets-flask auto-import; Lidarr import matcher |
| M5 | Identify songs by sound | Files with missing or wrong tags identified from AcoustID fingerprints, using the user's own [AcoustID](https://acoustid.org/webservice) key | [Picard](https://picard-docs.musicbrainz.org/en/about_picard/introduction.html); SongKong; conversation (key change on 1 January 2027) |
| M6 | Review queue | Each album not applied automatically shows ranked candidates and why; the user picks one, pastes a MusicBrainz link, or skips | beets-flask; SongKong Match to One Album; Picard |
| M7 | Correct cover art | Front cover from the Cover Art Archive with fallbacks, size and squareness rules, embedded in each file and saved as a folder image by default | Picard; beets [fetchart](https://docs.beets.io/en/latest/plugins/fetchart.html); conversation |
| M8 | Clean folders and file names | One naming template for folders and files, a preview of the resulting paths, and the base folder never deleted | SongKong Rename Files; Picard naming scripts; beets paths |
| M9 | Tags every player reads | MusicBrainz IDs, album artist, sort names, original year, release type, disc and track numbers, multi-value artists, in all common formats. Each format gets its own tag scheme (ID3 for MP3, Vorbis comments for FLAC, Ogg and Opus, MP4 atoms for M4A); ID3v2.3 or ID3v2.4 by choice | Conversation ([Lyrion](https://lyrion.org/reference/getting-the-most-out-of-metadata-in-lyrion/) tag list); Lidarr tag reference |
| M10 | Library health report | Completeness, inconsistencies, unmatched, split and incomplete albums, and missing artwork, before and after a run, without changing anything | SongKong [Status Report](https://community.jthink.net/t/the-songkong-tutorial/11614) |
| M11 | Job report | After each run: what changed, what was skipped and why, and what waits for review | SongKong Fix Songs report; conversation |
| M12 | Runs at library scale | 100,000 tracks go through a resumable, pausable queue that respects each service's rate limit and shows progress and time left per service | Conversation (first-scan estimate) |
| M13 | Incremental runs | Later runs touch only new or changed files; skipped albums are retried, not forgotten | Conversation (beets incremental setting) |
| M14 | Keys and identity in settings | Each user enters their own API keys once; the service identifies itself correctly to every API | Conversation (MusicBrainz and Wikimedia User-Agent rules) |
| M15 | Player profiles for the first four players | Tag conventions such as artist separators and release types set correctly for Gexis, Lyrion, Jellyfin and Plex, and checked with sample files on each. Each library ticks the players that read it, and the curator writes tags all of them read; where they disagree, the user picks which to favour ([0022](docs/decisions/0022-players-that-read-a-library.md)) | SongKong Lyrion profile; decision on first-release players |
| M16 | Licences cleared for public release | Every bundled component's licence is checked and listed before release; AGPL parts are bundled only with their source offered (Essentia, [0046](docs/decisions/0046-sound-analysis-with-essentia.md)), otherwise they stay optional, separate containers | Decision on a public open-source release |
| M17 | Extend with plugins | A documented, versioned plugin contract that the built-in sources and player profiles use. A plugin from another repository adds a source with no change to the service | Gexis Player [plugin contract](https://github.com/gcarstoiu/gexis-player/blob/main/docs/PLUGIN-CONTRACT.md); [decision on plugins](docs/decisions/0014-extensible-through-plugins.md) |
| M18 | Install plugins from the web interface | Plugins found, installed, updated and removed in the web interface, from a catalogue whose listings are reviewed | Gexis Player plugin catalogue; [decision on plugins](docs/decisions/0014-extensible-through-plugins.md) |
| S3 | Edit in the browser | A song's or album's tags and artwork fixed by hand, one album or several together, from a Library page of every album with views, sorting and a search; moved from Should on 16 December 2026 ([0040](docs/decisions/0040-edit-in-the-browser-now.md)) | SongKong Manual Edit; conversation |
| S8 | Second source for missing albums | Albums MusicBrainz lacks matched against Discogs, as a plugin from the catalogue; moved from Should on 16 December 2026 ([0031](docs/decisions/0031-discogs-and-notifications-prove-the-contract.md)) | beets Discogs plugin; SongKong Discogs matching; conversation |
| S10 | Fast scans with a local mirror | An optional local MusicBrainz copy removes the public limit of one request per second; moved from Should on 16 December 2026 ([0032](docs/decisions/0032-local-musicbrainz-mirror-now.md)) | Conversation (up to 18.3 hours of the first scan; 60 hours measured, [Finding 007](docs/findings/007-library-scale.md)); beets [custom server setting](https://docs.beets.io/en/latest/plugins/musicbrainz.html) |
| S13 | Notifications | A message when a long job finishes or albums wait for review, sent through Apprise from inside the curator, as a plugin from the catalogue; moved from Should on 16 December 2026 ([0031](docs/decisions/0031-discogs-and-notifications-prove-the-contract.md)) | Proposed in this document |
| S7 | Artist pictures and biographies | Artist images and bios saved in each artist's own folder, where Lyrion, Gexis Player, Jellyfin and Plex read them, from sources in the user's order (fanart.tv, TheAudioDB, Wikimedia Commons, Wikipedia; [0044](docs/decisions/0044-artist-pictures-and-biographies.md)); moved from Should on 16 December 2026 ([0042](docs/decisions/0042-home-every-tag-and-sound.md)) | Conversation (fanart.tv, TheAudioDB) |
| C1 | Mood and style tags | Moods and detailed styles from on-device audio analysis with Essentia models, each written as a separate tag value; moved from Could on 16 December 2026 ([0042](docs/decisions/0042-home-every-tag-and-sound.md)) | Conversation; essentia-autotagger |
| C2 | Sound-based mixes | Players offer similar-track mixes, through their own tools; moved from Could on 16 December 2026 ([0042](docs/decisions/0042-home-every-tag-and-sound.md)), **parked on 17 December 2026** ([0048](docs/decisions/0048-lyrics-before-the-release-mixes-parked.md)) | Conversation; AudioMuse-AI |
| C10 | Tempo and key | BPM and musical key added from audio analysis; moved from Could on 16 December 2026 ([0042](docs/decisions/0042-home-every-tag-and-sound.md)) | beets autobpm and keyfinder [plugins](https://docs.beets.io/en/latest/plugins/index.html) |

## Should have

Eight outcomes follow the first release: ongoing intake, cleanup tools, richer metadata for browsing, and faster scans. George set what comes first on 16 December 2026 ([0043](docs/decisions/0043-after-the-first-release-s6-c3-c7.md)): S6, consistent genres, and C3, lyrics, then C7, offline Discogs.

| ID | Outcome | What the user gets | Seen in |
| --- | --- | --- | --- |
| S1 | Inbox folders | New music dropped into watched folders is processed automatically, under the same preview and confidence rules | [SongKong](https://community.jthink.net/t/other-things-you-can-do-with-songkong/14273) Monitor Folder; [beets-flask](https://beets-flask.readthedocs.io/en/latest/) multiple inboxes; conversation |
| S2 | Duplicates found and quarantined | Duplicates found by MusicBrainz ID, fingerprint or checksum; a keep rule (bitrate, format, completeness); the other copies moved to a quarantine folder, not deleted | SongKong Delete Duplicates; beets [duplicates](https://docs.beets.io/en/latest/plugins/duplicates.html); [Picard](https://picard-docs.musicbrainz.org/en/about_picard/introduction.html) lists this as something it cannot do |
| S4 | Bulk fix rules | Capitalisation, find and replace, extra spaces and unwanted fields fixed across many files at once | SongKong Auto Edit, Scripter and Meta Grater; beets [plugins](https://docs.beets.io/en/latest/plugins/index.html) |
| S5 | Classical browsing | Composer, work, movement, conductor and orchestra written so players such as [Lyrion 9](https://lyrion.org/getting-started/beginners-guide-to-classical-music-on-lms/) can browse by work | Conversation; SongKong classical options; Picard Classical Extras plugin |
| S6 | Consistent genres | Genres from MusicBrainz and Last.fm, limited to an allowed list and merged into canonical names; **next after the first release: Phase 19** ([0043](docs/decisions/0043-after-the-first-release-s6-c3-c7.md)) | beets lastgenre; Picard genres; conversation |
| S9 | More player profiles | Tag conventions for players beyond the first four (M15), such as Navidrome and Kodi | SongKong Lyrion profile; conversation |
| S11 | Fix broken characters | Text stored with the wrong character encoding is repaired | SongKong Fix Charset Encoding |
| S12 | Volume-levelling tags | ReplayGain values written for players that use them, never applied to the audio itself | Conversation (Lyrion reads ReplayGain; Gexis plays bit-perfect) |

## Could have

Seven outcomes add richer browsing and let the service give back to the open databases, once the core is solid.

| ID | Outcome | What the user gets | Seen in |
| --- | --- | --- | --- |
| C3 | Lyrics | Plain and synced lyrics from LRCLIB saved for players that show them; **in the first release, Phase 17** ([0048](docs/decisions/0048-lyrics-before-the-release-mixes-parked.md)) | Conversation |
| C4 | Bandcamp matching | Albums sold on Bandcamp identified from their release page | [SongKong](https://community.jthink.net/t/other-things-you-can-do-with-songkong/14273) Bandcamp Match; beets beetcamp plugin |
| C5 | Give back to MusicBrainz | Help adding an album that MusicBrainz lacks, pre-filled from the files | SongKong Add Album to MusicBrainz; Picard submit cluster as release |
| C6 | Give back to AcoustID | Fingerprints of confidently matched files submitted to AcoustID | [Picard](https://picard-docs.musicbrainz.org/en/about_picard/introduction.html) fingerprint submission |
| C7 | Offline Discogs | A local copy of the monthly Discogs data dumps, so Discogs matching is not held to its per-minute API limit; **after S6: Phase 21** ([0043](docs/decisions/0043-after-the-first-release-s6-c3-c7.md)) | Conversation |
| C8 | Metadata spreadsheet | All stored metadata exported as a spreadsheet | SongKong Status Report |
| C9 | Power-user terminal | A web terminal for advanced commands | [beets-flask](https://beets-flask.readthedocs.io/en/latest/) |

## Not now

Seven things stay out, so the early releases focus on organising music the user already owns.

- **Downloading or watching for new releases.** That is Lidarr's job; this service organises what is already on disk.
- **Playing or streaming music.** Players such as Gexis, Lyrion, Navidrome and Jellyfin do that.
- **Converting or transcoding audio formats.**
- **Rebuilding an Albunack-style database from AcoustID data.** AcoustID does not support running its lookup server yourself.
- **CD ripping and disc IDs.** Picard already covers this.
- **Naim WAV metadata import and high-resolution release detection.** Not needed for the first releases; worth revisiting now that all common formats are in scope ([0003](docs/decisions/0003-all-common-formats.md)).
- **Commercial or hosted use.** [AcoustID](https://acoustid.org/webservice) and other free tiers allow non-commercial use only.

## Constraints and risks

The most urgent risk is AcoustID's key change on 1 January 2027: fingerprint lookups through beets may stop working that day.

| Risk | Effect | Response |
| --- | --- | --- |
| AcoustID will require a user key for lookups from 1 January 2027 ([AcoustID](https://acoustid.org/webservice)). beets 2.15.0's chroma plugin sends only beets' built-in application key, and pyacoustid 1.3.1 has no user-key parameter on lookups (found by reading their source code) | Fingerprint lookups may fail from that date | M5 calls AcoustID directly with the user's own key |
| Public rate limits set the first-scan time | For the sizing target, MusicBrainz takes up to 18.3 hours and AcoustID about 9.3 hours. These are upper bounds from request counts read in the code, not measured | M12 queue; S10 local mirror; measure on a 100-album sample before release |
| MusicBrainz counts requests per IP address | Other tools on the same connection share the allowance | One scheduler for all calls; a warning when another tool is active |
| Free API tiers are non-commercial | Sharing the tool with other people means each needs their own keys | M14; commercial use stays out of scope |
| No independent accuracy benchmark was found for these taggers | Automatic changes could be wrong without anyone noticing | Measure accuracy on a hand-checked sample of freely licensed albums before trusting auto-apply ([0011](docs/decisions/0011-test-data-freely-licensed-only.md)) |
| Claude Code's rewind does not restore files changed by shell commands ([Claude Code docs](https://code.claude.com/docs/en/checkpointing)) | A buggy script during development could damage real files | Develop against copies; M2 preview and M3 undo |
| Players read different tags. Lyrion's documented list has no MOOD, and Works browsing needs LMS 9.0 ([Lyrion](https://lyrion.org/reference/getting-the-most-out-of-metadata-in-lyrion/)) | Tags may be written that a player never shows | S9 player profiles; test sample files on each target player |
| Essentia and AudioMuse-AI are listed as AGPL-licensed | Obligations apply if they are bundled and distributed | M16 licence check before release; keep them as optional separate containers |

## Similar tools reviewed

SongKong and beets supplied most outcomes. beets-flask showed how a web review flow sits on top of beets.

| Tool | What it is | Outcomes taken |
| --- | --- | --- |
| [SongKong](https://community.jthink.net/t/other-things-you-can-do-with-songkong/14273) (JThink) | Commercial automatic tagger with a Docker web interface ([pricing](https://jthink.net/songkong/buy.jsp)) | M1–M3, M6, M8, M10, M11, M15, S1–S5, S8, S9, S11, C4, C5, C8 |
| [beets](https://docs.beets.io/en/latest/plugins/index.html) 2.15.0 | Open-source command-line library manager and auto-tagger | M4, M7, M8, M13, S2, S4, S6, S8, S10, C10 |
| [beets-flask](https://beets-flask.readthedocs.io/en/latest/) | Open-source web interface and Docker image around beets | M1–M3, M6, S1, C9 |
| [MusicBrainz Picard](https://picard-docs.musicbrainz.org/en/about_picard/introduction.html) | The official MusicBrainz desktop tagger | M5–M8, S2, S5, C5, C6 |
| Lidarr | Collection manager that watches for and downloads releases | M4, M9; downloading stays out of scope |
| [Lyrion Music Server](https://lyrion.org/getting-started/beginners-guide-to-classical-music-on-lms/) | Music server; a target for the tag conventions | M9, M15, S5, S9, S12 |
| AudioMuse-AI, Essentia, LRCLIB | Open-source building blocks for sound analysis and lyrics | C1–C3 |

Sources opened for this document:

- [SongKong: other things you can do](https://community.jthink.net/t/other-things-you-can-do-with-songkong/14273)
- [SongKong tutorial](https://community.jthink.net/t/the-songkong-tutorial/11614)
- [SongKong pricing](https://jthink.net/songkong/buy.jsp)
- [beets configuration](https://docs.beets.io/en/latest/reference/config.html), [plugins](https://docs.beets.io/en/latest/plugins/index.html), [fetchart](https://docs.beets.io/en/latest/plugins/fetchart.html), [duplicates](https://docs.beets.io/en/latest/plugins/duplicates.html), [MusicBrainz plugin](https://docs.beets.io/en/latest/plugins/musicbrainz.html)
- [beets-flask documentation](https://beets-flask.readthedocs.io/en/latest/)
- [Picard introduction](https://picard-docs.musicbrainz.org/en/about_picard/introduction.html)
- [Lyrion metadata reference](https://lyrion.org/reference/getting-the-most-out-of-metadata-in-lyrion/) and [classical guide](https://lyrion.org/getting-started/beginners-guide-to-classical-music-on-lms/)
- [AcoustID web service](https://acoustid.org/webservice)
- [Claude Code checkpointing](https://code.claude.com/docs/en/checkpointing)

## Scope decisions

The open questions from planning were all answered on 13 December 2026. Each answer is a decision record:

- [0001](docs/decisions/0001-public-open-source.md) Public open-source release
- [0002](docs/decisions/0002-first-release-players.md) First-release players: Gexis, Lyrion, Jellyfin and Plex
- [0003](docs/decisions/0003-all-common-formats.md) All common audio formats from the first release
- [0004](docs/decisions/0004-library-mode-per-library.md) Clean in place or build a clean copy, chosen per library
- [0005](docs/decisions/0005-build-on-beets.md) Build on beets as the matching engine
- [0006](docs/decisions/0006-artwork-embedded-and-folder.md) Artwork embedded and saved as a folder image by default
- [0007](docs/decisions/0007-auto-apply-threshold.md) Auto-apply starts at beets' default threshold
- [0008](docs/decisions/0008-musicbrainz-mirror-later.md) Local MusicBrainz mirror in a later release
- [0014](docs/decisions/0014-extensible-through-plugins.md) Extensible through plugins (13 December 2026, after planning)
