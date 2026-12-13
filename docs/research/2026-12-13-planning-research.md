# Planning research, 13 December 2026

Everything researched in the planning conversation between George and Claude (claude.ai) on 13 December 2026. Decisions are in [docs/decisions](../decisions/README.md); scope is in [ROADMAP.md](../../ROADMAP.md). This file holds the evidence behind them.

**How to read the figures.** Each figure names its source. Figures marked † came from search-result snippets or third-party pages, not from the provider's own page opened in full; re-check them before building on them. "Code" means Claude read the source of the named package version in its workspace.

## 1. Tools reviewed

| Tool | What it is | Version found | Notes |
| --- | --- | --- | --- |
| beets | Open-source command-line library manager and auto-tagger, MIT | 2.15.0, released 6 Dec 2026 ([PyPI](https://pypi.org/project/beets/)) | Requires Python ≥3.11.5 and <3.16 (package metadata) |
| MusicBrainz Picard | Official MusicBrainz desktop tagger, GPL-2.0-or-later † | 3.0 released Oct 2026; Arch packages 3.0.6 (built 1 Dec 2026), blog's newest point release 3.0.4 † | Not a command-line tagger; batch commands only alongside the GUI †. Picard 2 plugins must be migrated for Picard 3 † |
| SongKong (JThink) | Commercial automatic tagger with an official Docker image and web UI | 12.8 on Homebrew vs 12.9.3 on JThink's forum † | See section 2 |
| Mp3tag | Tag editor, free on Windows, paid on macOS | 3.37; beta 3.37.1 on 5 Dec 2026 † | Tag sources need confirmation per album; not unattended |
| OneTagger | Tagger for electronic/DJ music (Beatport, Traxsource, Juno, Discogs, MusicBrainz, Spotify; Shazam) | 1.7.0, Aug 2023 was the newest release found † | Track-based matching |
| Lidarr | Collection manager that monitors and downloads releases | not checked | Its own wiki says to sort and tag files before importing †; not a tagger |
| beets-flask | Open-source web UI and Docker image around beets | v2.0.0 release candidates on Docker Hub † | Previews, auto-import of good matches, undo of imports, multiple inboxes ([docs](https://beets-flask.readthedocs.io/en/latest/)) |
| Kid3, puddletag, TagScanner, Metadata Remote | Manual tag editors | not checked | For leftovers only |

No independent accuracy benchmark across these tools was found. The search was not exhaustive.

## 2. SongKong

- Official Docker images: `songkong/songkong` (Intel) and `songkong/songkong-arm32`; tested by JThink on Unraid; listed in Unraid Community Apps †.
- Docker quirks †: the web UI file browser sees only the music mount; starting in watch-folder mode turns the web UI off.
- Tiers and prices from [JThink's shop](https://jthink.net/songkong/buy.jsp), sold in GBP, USD or EUR. The page doesn't say which currency applies to which region; no taxes are added.

| Tier | Price | Adds |
| --- | --- | --- |
| Lite | Free | Status report, add album to MusicBrainz, manual edit, preview of other tasks |
| Standard | £35 / $44 / €42 | Auto-identify songs, delete duplicates, rename files, match one album, monitor folder, Meta Grater |
| Premium | £50 / $65 / €60 | Bandcamp match, auto edit, scripter, artist artwork, Naim import, fix charset encoding, acoustic metadata, faster lookups |
| Pro | £99 / $120 / €115 | Commercial use |

- Licence: perpetual, one year of updates, up to three computers; update renewal £11 / $15 / €14 per year.
- Tasks ([JThink forum](https://community.jthink.net/t/other-things-you-can-do-with-songkong/14273)): Fix Songs, Rename Files, Status Report, Delete Duplicates, Apply Preview, Undo Fixes (survives reboot), Manual Edit, Auto Edit, Scripter, Meta Grater, Fix Charset Encoding, Monitor Folder, Match to One Album, Bandcamp Match, Add Album to MusicBrainz, Import Naim WAV Metadata.
- Status report sections ([tutorial](https://community.jthink.net/t/the-songkong-tutorial/11614)): metadata and artwork completeness; basic, MusicBrainz and Discogs inconsistencies; incomplete and split folders and albums; discs missing; one song matched; songs missing; multiple albums.
- **Albunack** †: JThink's own server built from MusicBrainz, Discogs and the full AcoustID database; JThink claims it reconstructs about a million extra albums not linked to MusicBrainz. Vendor claim; not reproducible by us (see section 5).

## 3. Building with Claude Code: limitations found

- [Checkpointing](https://code.claude.com/docs/en/checkpointing): rewind tracks only file edits made through Claude's editing tools. Files changed only by shell commands are not restored; the docs point to Git.
- [Sandboxing](https://code.claude.com/docs/en/sandboxing): off by default; when on, shell commands write only to the start folder and a temp folder; the docs say it is not a security boundary; in auto mode a blocked command can be rerun outside the sandbox without asking.
- Size anchor: beets 2.15.0 plus bundled plugins = 52,110 lines of Python including comments and blanks (counted from the wheel). Debian reported 46,469 lines for beets 2.5.1 †.
- No undo command was found in beets' docs and threads; the beets team advises a backup before importing †.

## 4. Option B (beets) against SongKong

- **Covered by beets or community plugins** ([plugin index](https://docs.beets.io/en/latest/plugins/index.html)): MusicBrainz and Discogs matching; AcoustID fingerprints (chroma); Bandcamp (beetcamp, community); cover art from Cover Art Archive, iTunes, Amazon, AlbumArt and fanart.tv ([fetchart](https://docs.beets.io/en/latest/plugins/fetchart.html)); path templates and inline Python; lastgenre; autobpm (Librosa); keyfinder; [duplicates](https://docs.beets.io/en/latest/plugins/duplicates.html) (delete, move, copy, tag, merge; keys default to MusicBrainz track and album IDs; tiebreak e.g. bitrate); works and parentwork; composers, arrangers, lyricists.
- **To be built (glue):** undo; album watch folders (drop2beets handles singles only); status and job reports; browser editing (the edit plugin opens a text editor); preview UI; charset repair; player profiles.
- **Not available:** Albunack; mood fields (AcousticBrainz frozen since 2022); conductor, orchestra and movement fields (not on beets' path-format page); artist images (only back, spine and disc art via beets-moreart); vendor support.

## 5. Open-source alternatives for the gaps

- **AcoustID.** [acoustid-server](https://github.com/acoustid/acoustid-server) README: only meant to run on acoustid.org; self-hosting unsupported †. `acoustid-index` ships as a Docker image †. The [AcoustID database](https://acoustid.org/database) is public †: fingerprints and their MusicBrainz mapping, CC BY-SA 3.0 (the MusicBrainz mapping can be considered public domain). About 70 million tracks, about 20 million linked to a MusicBrainz recording †.
- **Discogs offline.** Monthly dumps are CC0 †. discogs-xml2db converts to compressed CSVs of about 6.1 GB †; discogs-load (Rust) says the largest compressed file is about 10 GB †.
- **tagbrain** †: self-hosted AcoustID + MusicBrainz tagger in Docker; in development, may break config without migration.
- **Mood and sound.** Essentia (AGPLv3 †) with models for danceability, voice/instrumental, aggressive, happy, party, relaxed (reported accuracies 0.81 happy, 0.89 party, 0.90 relaxed on the authors' test sets †), Discogs-EffNet (400 styles), arousal/valence. Docker images: `mtgupf/essentia` (official †), an Apache-2.0 community container †. essentia-autotagger writes multi-value genre and mood tags with a dry run † (licence not checked). beets-xtractor (MIT †) uses Essentia SVM models now marked deprecated †. AcousticBrainz dumps: 29,460,584 submissions, CC0, collection stopped 2022 †. AudioMuse-AI (AGPL †): Docker, works with Lyrion and others, Librosa + ONNX, tempo/energy/mood and a 200-dimension embedding †; an unofficial Lyrion plugin exists †.
- **Classical.** MusicBrainz relationships hold conductor, performers and works; Picard exposes them with track relationships on †. Classical Extras (Picard plugin) builds work → part → movement and maps ensembles to BAND for Squeezebox †; a Picard 3 port was not confirmed.
- **Artist images and bios.** fanart.tv: looked up by MusicBrainz artist ID; without a personal key only images approved over 7 days ago, with one over 48 hours, VIP about 10 minutes †. TheAudioDB ([free API page](https://www.theaudiodb.com/free_music_api)): free key, 30 requests/min, mostly 1 result per call; Premium $8/month (no currency code shown, region not stated), 100/min; Business 120/min. Storage convention: Kodi's Artist Information Folder, also read by Symfonium and epoupon's Lightweight Music Server †. Where Lyrion reads local artist images: not confirmed.
- **Lyrics.** LRCLIB: open source (MIT †), self-hostable server on SQLite †; rate-limit status conflicts (older docs: none; recent app listing: limited, no parallel requests †).

## 6. What Lyrion reads

From [Lyrion's metadata reference](https://lyrion.org/reference/getting-the-most-out-of-metadata-in-lyrion/) and [classical guide](https://lyrion.org/getting-started/beginners-guide-to-classical-music-on-lms/) (no Lyrion version stated on the pages):

- Canonical keys: TITLE, ALBUM, ARTIST, ALBUMARTIST, BAND, COMPOSER, CONDUCTOR, PERFORMANCE, WORK, GROUPING, SUBTITLE, DISCSUBTITLE, TRACKNUM, DISC, DISCC, YEAR, GENRE, BPM, COMMENT, LYRICS, COMPILATION, RELEASETYPE, sort keys, MusicBrainz IDs, ReplayGain.
- Custom contributor roles can be enabled (e.g. arranger, librettist, remixer). MOOD is not mentioned.
- LMS 9.0 added classical works browsing: COMPOSER (TCOM in MP3), WORK (TIT1 in MP3, without the composer's name), CONDUCTOR, BAND for the orchestra.
- RELEASETYPE is mapped from MusicBrainz album-type tags.
- Not documented on these pages: how multiple artists in one tag are split. A SongKong forum user says Lyrion splits on semicolons †.

## 7. API keys and free-tier limits

| Service | Key | Cost | Limit | Counts per |
| --- | --- | --- | --- | --- |
| [MusicBrainz](https://musicbrainz.org/doc/MusicBrainz_API/Rate_Limiting) | None; meaningful User-Agent required † | Free for non-commercial use † | ~1 request/s per IP on average; above that all requests are refused † | Album |
| [AcoustID](https://acoustid.org/webservice) | Application key; **user key required for lookups from 1 Jan 2027** | Free, non-commercial only | 3 requests/s per user; may slow at busy times; no batched lookups | Track |
| Cover Art Archive | None | Free | Docs conflict: one copy lists a rate-limit error, another says no limits † | Album |
| Discogs | Personal token for search | Free | 60/min authenticated, 25/min without, 60-s moving window †; image downloads 1,000/day per a third-party profile † | Album |
| Last.fm | Free API key | Non-commercial only † | Older terms: 5 requests/s per IP over 5 min †; current intro only warns of suspension for continuous calls † | Album/artist |
| fanart.tv | Free personal key | Free; VIP paid (price not checked) | Rate limits exist, numbers not found † | Artist |
| [TheAudioDB](https://www.theaudiodb.com/free_music_api) | Shared free key | Free; Premium $8/month | 30/min free; 100/min Premium | Artist |
| Wikimedia | None; User-Agent required † | Free | New 2026 limits; "hundreds per hour" unauthenticated, "several thousand" authenticated, per a Wikimedia developer † | Artist |
| LRCLIB | None | Free | Unclear (see section 5) | Track |
| MusicBrainz mirror token | MetaBrainz access token | Free for non-commercial/personal † | Hourly replication packets † | — |

## 8. First-scan estimate

Sizing target from George: 100,000 tracks, 6,000 albums, 1,000 album artists, 10,000 artists.

Per-unit request counts, from beets 2.15.0 code:

- MusicBrainz: one search plus a lookup per result; `search_limit` defaults to 5, so up to 6 per album. chroma adds up to 5 release lookups (`MAX_RELEASES = 5`), up to 11 per album. An album whose files share an album ID gets one lookup and stops there if the match is strong.
- AcoustID: one lookup per track; chroma `auto` defaults to on and fingerprints every imported item.
- Cover Art Archive: a JSON listing then the image, 1–2 per album.
- Last.fm (lastgenre): album stage, then artist fallback cached per artist; at most 7,000.

| Job | Requests | Time at the published limit |
| --- | --- | --- |
| MusicBrainz, album IDs already in tags | 6,000 | 1.7 h |
| MusicBrainz, text search | up to 36,000 | 10.0 h |
| MusicBrainz, search + fingerprint candidates | up to 66,000 | 18.3 h |
| AcoustID | 100,000 | 9.3 h |
| Discogs, every album | up to 36,000 | 10.0 h |
| Last.fm | up to 7,000 | 23 min at 5/s † |
| TheAudioDB free, 1,000 / 10,000 artists | 1,000 / 10,000 | 0.56 h / 5.56 h |
| LRCLIB at 2/s or 1/s (limit unknown) | 100,000 | 13.9 h / 27.8 h |

These are upper bounds from code-derived counts, not measurements. Whether MusicBrainz and AcoustID lookups overlap during an import was not measured; if they don't, the core import takes about 27.6 h. CPU time for fingerprinting and analysis was not estimated.

## 9. beets internals that matter

- Tags via [mediafile](https://pypi.org/project/mediafile/) 0.18.0 (MIT): MP3, AAC, ALAC, Ogg, Opus, FLAC, APE, WavPack, Musepack, Windows Media, AIFF, DSF, WAV.
- `strong_rec_thresh` defaults to 0.04 (`config_default.yaml`).
- The [MusicBrainz plugin](https://docs.beets.io/en/latest/plugins/musicbrainz.html) can point at a custom server (`host`); it needs search indexes; `ratelimit` settings apply only to custom servers.
- In incremental mode, skipped folders are recorded as done unless `incremental_skip_later` is on ([config](https://docs.beets.io/en/latest/reference/config.html)).
- **AcoustID user key:** chroma sends only beets' built-in application key on lookups; your key (`acoustid.apikey`) is used only for submissions. pyacoustid 1.3.1's `lookup()` has no user-key parameter. Not checked: open upstream fixes.

## 10. beets 3.0

- No release date found. The [changelog](https://docs.beets.io/en/latest/changelog.html) mentions 3.0 only in removal notices. GitHub milestones could not be read (fetch-service limit).
- Release cadence: 2.10.0 (19 Apr 2026), 2.11.0 (6 May), 2.12.0 (22 Jun), 2.13.0 (27 Jul), 2.13.1 (29 Jul), 2.14.0 (7 Sep), 2.14.1 (17 Sep), 2.15.0 (6 Dec 2026).
- Planned removals: old import paths moved in 2.4.0 and `beets.ui.decargs` †; filling the single `genre` field (announced 2.7.0); `str`/`bytes` paths in art functions (2.15.0); the older-plugin compatibility layer and the `musicbrainz.searchlimit` spelling (code).
- Reading: 3.0 mainly breaks code using internals or deprecated plugin interfaces. Pin the version; use current interfaces.

## 11. Gexis Player context

Gexis Player takes its library from Lyrion, so Lyrion decides what Gexis can show (section 6). Mood data written to tags won't appear there; AudioMuse-AI through Lyrion is one route for sound-based mixes. ReplayGain tags can be written, but applying gain breaks Gexis's bit-perfect playback.
