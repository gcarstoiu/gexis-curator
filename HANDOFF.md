# Handoff

As of 17 December 2026.

## Where we are

- Planning finished in claude.ai chat on 13 December 2026. It covered the options reviewed, the [outcomes roadmap](https://github.com/gcarstoiu/gexis-curator/wiki/Roadmap#outcomes), the scope decisions ([0001](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0001-public-open-source)–[0008](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0008-musicbrainz-mirror-later)) and the working agreement ([0009](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0009-roles-and-working-agreement)–[0013](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0013-roadmap-in-repo)).
- The public repository [gcarstoiu/gexis-curator](https://github.com/gcarstoiu/gexis-curator) was created on 13 December 2026 with GitHub's GPL-3.0 licence file ([0010](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0010-repository-name-visibility-licence)). George merged the setup pull request [#1](https://github.com/gcarstoiu/gexis-curator/pull/1) on 13 December 2026.
- The service is in `src/gexis_curator` and its screens in `ui`; Phase 0's scripts for the test sample are in `tools/sample`.
- George continues the discussion in Claude Code on R2D2. There, on 13 December 2026, he decided that go-aheads given in Claude Code count ([0009](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0009-roles-and-working-agreement)) and that the project is built and tested on R2D2, not C3PO ([0012](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0012-environment-r2d2)).

## Working on R2D2

Git has no HTTPS credentials on R2D2. Push through gh's credential helper, for that command only:

```fish
git -c credential.helper= -c 'credential.helper=!gh auth git-credential' push -u origin <branch>
```

## Next

The phases are in [Roadmap](https://github.com/gcarstoiu/gexis-curator/wiki/Roadmap), accepted in pull request [#2](https://github.com/gcarstoiu/gexis-curator/pull/2). **Phase 0 (`ph-evidence`) is complete** (13 to 14 December 2026). **Phase 1 (`ph-architecture`) is complete** (14 December 2026, pull request #8). **Phase 2 (`ph-design`) is complete** (14 to 15 December 2026): George approved the whole-app design on 15 December 2026 ([0024](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0024-whole-app-design-approved)), in pull request #9, which George merged the same day. **Phase 3 (`ph-foundations`) is complete** (15 December 2026, pull requests #10 to #15). From #13 on, Claude merges and carries on, and George hears at each phase's end ([0029](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0029-claude-merges-and-carries-on)). **Phase 4 (`ph-health-report`) is complete** (15 December 2026, pull requests #16 to #18). **Phase 5 (`ph-matching`) is complete** (merged on 15 December 2026 in pull request #19; its accuracy run on 16 December 2026, [Finding 008](https://github.com/gcarstoiu/gexis-curator/wiki/Finding-008-sample-on-a-mirror)). **Phase 6 (`ph-apply-undo`) is complete** (15 December 2026, pull request #20); the preview gets it once Phase 5's accuracy run, which reads the preview's music folder, has ended. **Phase 7 (`ph-player-profiles`)** was merged on 15 December 2026 (pull request #22); George's own look at the players (criteria 2 and 3) is offered in its report. **Phase 8 (`ph-scale`) is complete** (merged on 15 December 2026 in pull request #23; the sample timed against a mirror on 16 December 2026, Finding 008). **Phase 9 (`ph-plugin-catalogue`) is complete** (16 December 2026, pull request #24): George asked for its three decisions to be taken as Claude's calls, recorded in [0030](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0030-a-plugin-catalogue) for his review. **Phase 10 (`ph-plugin-contract`) is complete** (16 December 2026, pull request #25; catalogue listings #6 and #7, serial 5). **Phase 11 (`ph-mirror`) is complete** (16 December 2026): George moved S10 into the first release ([0032](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0032-local-musicbrainz-mirror-now)), and his mirror on his Unraid server (musicbrainz-docker, its address outside the repository) matched the test sample at 2.9 seconds an album, every album chosen without asking right ([Finding 008](https://github.com/gcarstoiu/gexis-curator/wiki/Finding-008-sample-on-a-mirror)). The run's files are in `~/projects/scratch/curator-runs` (`ph11-*`). The first release is now Phase 18 (`ph-first-release`): Phase 12 came before it, then Phases 13 to 17 ([0042](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0042-home-every-tag-and-sound), below). Between phases, on 16 December 2026, George asked for:

- first start to end without starting anything ([0034](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0034-first-start-opens-without-a-check), pull request #28);
- every action to say what happens before it starts, and only what acts to look like it acts ([0035](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0035-say-what-happens-first)).

**Phase 12 (`ph-edit-in-browser`)** started on 16 December 2026, when George gave the go-ahead to build what he had asked to be drawn: editing in the browser (S3), a Library page and a folder explorer ([0040](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0040-edit-in-the-browser-now)). The designs are canvas versions 77 to 83, copied into `design/screens`. It lands in four pull requests:

1. the folder explorer: a library's folder, where copies go, first start; a library can be any folder inside a mount (pull request #39, merged);
2. the Library page: views, sort, search, filters, the album's panel, Match again for chosen albums, and Open in Review or the preview at the album (pull request #40, merged; #41 fixed its tests' types after it was merged with CI failing);
3. Edit: hand edits as preview entries (`edited`), covers from the folders or uploaded, Edit together, the preview's Edit again and Remove the edit, and the health report's buttons (pull request #42, merged);
4. Put together, and files that can't be read: set aside into `.set-aside`, or left as they are and skipped by matching and editing (pull request #43).

**Phase 12 is complete** (16 December 2026). George reviewed Claude's calls in [0040](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0040-edit-in-the-browser-now) the same day: he named the page Library (pull request #44) and agreed with the rest. His look at it in use comes with the next release candidate, on Unraid.

**Phases 13 to 17** come before the first release, from George's decisions of 16 December 2026, evening ([0042](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0042-home-every-tag-and-sound)), after his check of rc.5:
- 13, `ph-home-health`: Home takes in the health report (option A, canvas version 98). Built in #55: Health left the menu, and `/health` opens Home at the report.
- 14, `ph-every-tag`: every tag shown and editable, but for the audio's properties, identifiers and loudness values (Claude's calls, for his review). Built in #56: Edit's Release, More and Identifiers groups, every tag of a track behind its arrow, and the release on the Library page.
- 15, `ph-artist-info` (S7): built in #58 and #60 to #64 ([0044](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0044-artist-pictures-and-biographies)): fanart.tv, TheAudioDB (paid key), Wikimedia Commons and Wikipedia, each topic's sources in the user's order; files in each artist's own folder through the preview. Complete: Finding 009 showed Lyrion, Jellyfin and Plex reading the picture, Jellyfin and Plex the background, Jellyfin the biography.
- 16, `ph-sound-analysis` (C10, C1): George chose Essentia inside the image ([0046](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0046-sound-analysis-with-essentia)) and MTG's models downloaded by each user ([0045](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0045-mood-and-style-models-downloaded-by-the-user)); measured on the test sample (Findings 010 and 011). On 17 December 2026 George asked for the schedule to be the user's ([0047](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0047-sound-analysis-scheduling-and-cut-offs)). Built in #68 (Essentia and opus-tools in the image; Essentia's and its libraries' sources attached to each release), #69 (the analysis on its own queue, several albums at once at the chosen priority and hours, through the preview) and the screens' pull request (Settings → Sound, Home's Analyse, the preview's Sound tab, the Jobs page). Complete: the players check (criterion 4) is Finding 012, and #71 writes several genres and moods null-separated in ID3v2.3, the only form all three players showed apart.
- 17, `ph-lyrics` (C3): George moved it here on 17 December 2026 and parked sound-based mixes, which had been 17, until he takes them up again ([0048](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0048-lyrics-before-the-release-mixes-parked)). Mixes research: `~/projects/scratch/curator-ph17-research`, `curator-bliss-moods`, `curator-gexis-plugins`. Lyrics built the same day in #76 (0049, Finding 013): off until turned on, LRCLIB, synced in the tag and a .lrc file, plain in the tag and a .txt file. Then rc.6, for George's test on Unraid.

**Release candidate 6** was tagged on 17 December 2026 (09afa27) for George's test on Unraid. His first findings that day, fixed in #78 (drawn on the canvas page "rc.6 findings"):
1. The models' download showed "Downloading" with no progress, and was slow on his server: now one unit per file, the row counting files and megabytes, 0.25 s between files instead of 1 s. Why it was slower on his server than the 22 s measured here wasn't found.
2. No job showed its progress: "Running now" on Home and Jobs, each job's bar, count, current albums and time left.
3. The number of albums at the same time wasn't centred.
4. Look-ups for a selection of albums: "Look up…" in the Library's selection bar and album panel. Chosen albums are done again, and join a run in progress (Claude's calls, [0051](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0051-look-ups-for-chosen-albums)).
- Release candidate 6 comes once all of them are built. It also carries #52, the fixes from his check of rc.5: the page held still behind sheets, and the phone's bottom band, unconfirmed until he checks it on his phone.

**Release candidate 7** was tagged on 17 December 2026 (327f688) with those fixes, for George's test on Unraid. The same day:

- George chose to replace album 33 of the test sample, whose files state CC BY-NC-ND: [0052](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0052-sample-album-replaced), #79. The second run's files are in `~/projects/scratch/curator-replace33`.
- George asked for filters in the Library that Look up can then act on, an Artists view with pictures and a page per artist, and Look up for a whole artist. He chose conditions saved by name, with many fields (folder and covers among them), and an artist page listing its albums in the library and then the rest of its discography from MusicBrainz. Drawn on the canvas page "Filters and artists" (version 127), approved by George, and built in #80 ([0053](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0053-library-filters-and-artist-pages)). The check now reads every file's rate, depth, lyrics, tempo, key and moods (schema 21), so the first check after updating reads every file again once. Release candidate 8 carries it, for George's test on Unraid. The browser walk-through's files are in `~/projects/scratch/curator-filters-e2e`.
- George then asked for the wiki's "Working on it" pages to be Markdown files in the repository again: this file, CLAUDE.md, LESSONS.md, TODO.md, docs/DEVELOPMENT.md and docs/REVIEW.md ([0054](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0054-working-documents-back-in-the-repository)). Decisions, findings, the roadmap, the guide and the reference pages stay on the wiki.
- George's first findings on rc.8, the same evening: the condition sheet didn't scroll, and the Jobs page's "Open the report" seemed to open nothing (the report opened out of view). Both fixed in #82, with every dialog now scrolling when it is taller than the window. He also asked for finer times for Added (minutes and hours), a setting for the release types on artist pages, and a rename of the chosen albums' files in Look up. He chose the release types ticked at first (Albums, EPs, Live, Compilations); drawn on the canvas page "rc.8 findings" (version 133), approved, built in #83 ([0055](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0055-rc8-findings-added-release-types-new-names)) and carried by release candidate 9. He asked what the artist look-up downloads besides the picture: the facts from MusicBrainz, a background and a biography, written as `artist.nfo` (Phase 15).
- George's findings on rc.9, the same night ([0056](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0056-rc9-findings-disc-numbers-watched-folder-old-tags)):
  - the sheet confirming an artist's files stayed on screen: it waited for the artist list, which checked every artist's folder on the service's only thread. Fixed in #84;
  - two single-disc albums reported with tracks missing that MusicBrainz shows complete: cause not yet found; George was asked for the report's line for them. Found on the way: matching numbered several discs straight through (beets' default), which the check read as gaps. George chose each disc numbered from 1, file names on several discs starting with the disc (1-01); the check now accepts both numberings and says why a track counts as missing;
  - tempo, key, moods and lyrics not seen anywhere (they were behind each track's arrow in Edit), a watched folder for new music, a Home that shows the state of things (three options asked for), and clearing tags no player uses. George chose: a watched folder's albums matched and moved into the library when applied; only tags the curator doesn't know offered for clearing. Drawn on the canvas page "rc.9 findings" (version 136), waiting for his pick of Home and his approval.
  - built ahead of the screens, on branch `feat/rc9-old-tags`: the service side of clearing old tags (listed for chosen albums, an edit's `clean`, written on apply, returned by Put back), Home's facts (`/api/libraries/{id}/facts`), and the check keeping tempo, key and moods as values, the bit rate and old tags' names (read version 3: the first check after updating reads every file once more).

**Phase 18 (`ph-first-release`)** started on 16 December 2026 as Phase 12, beside Phase 11, at George's request: everything that doesn't need the mirror. Done so far:

- the library settings ([0037](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0037-libraries-changed-through-sheets)), in which a clean copy's duplicate tracks were found and fixed;
- licences: pull request #30, [0036](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0036-debian-sources-with-each-release), and the section below;
- the user guide, [Guide](https://github.com/gcarstoiu/gexis-curator/wiki/Guide), and a README that no longer says planning;
- from George's look at rc.3 and rc.4: folders the curator makes take the library's permissions (#47), the preview's Artwork tab shows covers (#49), and, at his request, the threshold and what sure matches do are settings in Settings → Matching, with the app's texts no longer citing development records ([0041](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0041-matching-settings), #51; Claude's calls there wait for his review).

Still open in Phase 18:

- an Unraid template from simple.folders (branch `list-gexis-curator` there, merged once 0.1.0 is out) and the curator's icon ([0038](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0038-unraid-template-icon-and-candidate));
- George's end-to-end check of release candidate `v0.1.0-rc.5` (16 December 2026; it carries Phase 12 and everything from his looks at rc.3 and rc.4: #47, #49, #51), on Unraid with the template, plugins from the catalogue included;
- the release itself: tagging `v0.1.0` publishes the image on GitHub's container registry and attaches the Debian sources ([0036](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0036-debian-sources-with-each-release)). It is public, so it waits for George's go-ahead.

Phase 0's results, which Phase 1 builds on:

- Criterion 1 is [Finding 001](https://github.com/gcarstoiu/gexis-curator/wiki/Finding-001-acoustid-user-keys): the curator calls AcoustID itself with an application key and the user's key, and doesn't wait for beets or pyacoustid. beets 2.15.0's lookups work until 31 December 2026.
- The project's AcoustID application key ([0015](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0015-acoustid-application-key)) is in `.env` on R2D2, which Git ignores, until Phase 3 settles how it ships.
- Criterion 2: 76 freely licensed albums in [tests/sample](https://github.com/gcarstoiu/gexis-curator/blob/main/tests/sample/README.md), approved by George on 14 December 2026 (pull request #5); [Finding 002](https://github.com/gcarstoiu/gexis-curator/wiki/Finding-002-test-sample) says how they were found. Strict rules on licences and on albums per artist gave 76. George chose to accept MusicBrainz's licence where the source states none ([0016](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0016-sample-licence-from-musicbrainz)), which made 89. He then had the 13 albums from Russia, China, Iran or North Korea taken out ([0017](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0017-sample-excludes-four-countries)). All 13 had a Russian link. The sample has no multi-disc album.
- The audio is downloaded with `tools/sample/download.py`, never committed. On R2D2 it goes in `~/projects/scratch/curator-audio`. The collector's and checker's working files are in `~/projects/scratch/curator-sample`, and the answer checker's in `~/projects/scratch/curator-answers`.
- Criterion 3: the expected answers are in [tests/sample/answers.json](https://github.com/gcarstoiu/gexis-curator/blob/main/tests/sample/answers.json), and [Finding 003](https://github.com/gcarstoiu/gexis-curator/wiki/Finding-003-expected-answers) says how they were checked. 15 albums have other MusicBrainz releases that count as right. No file carries MusicBrainz IDs. George merged pull request #6 on 14 December 2026.
- Criteria 4 and 5: [Finding 004](https://github.com/gcarstoiu/gexis-curator/wiki/Finding-004-beets-on-the-sample), from `tools/prototype`. beets' matching functions leave files unchanged. beets ranks the right release first for 75 of 76 albums, but as shipped with AcoustID loaded it applies nothing at 0.04, because of the `data_source` penalty. With that penalty set to 0, it applies 54 albums at 0.04, all right. Above 0.04, the errors are ones AcoustID would catch, but beets 2.15.0 ignores AcoustID's evidence. When one request fails, beets drops all of a source's candidates and only logs it.
- The prototype's working files are in `~/projects/scratch/curator-prototype`: `full` is the run, `full/superseded-*.jsonl` are the three albums' first attempts, and `spacing-trial` checks the fixed spacing.
- George merged pull request #7 (criteria 4 and 5) on 14 December 2026 and gave the go-ahead for Phase 1 the same day.

Phase 1 work, written up in [Architecture](https://github.com/gcarstoiu/gexis-curator/wiki/Architecture):

1. Done: how beets runs. It runs in worker processes, one per library; workers propose and never write files.
2. Done: the job queue, kept in the service's own database, with one limiter per outside host shared by all libraries and jobs.
3. Done: storage, one SQLite database written only by the service. George decided that changes are written to a copy, then swapped in ([0018](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0018-write-a-copy-then-swap)).
4. Done: the web stack, as Gexis Player's (aiohttp, Svelte and Vite).
5. Done: the Docker image (python:3.14-slim, never root, /config for data). George decided the web page needs a password set at first start ([0019](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0019-password-at-first-start)).
6. Done: the plugin contract at version 0 (docs/PLUGIN-CONTRACT.md).
7. Done: the licence check ([Third-party](https://github.com/gcarstoiu/gexis-curator/wiki/Third-party)). No licence is incompatible with GPL-3.0-or-later, and none is AGPL.
8. Done: the settings inventory ([Settings](https://github.com/gcarstoiu/gexis-curator/wiki/Settings)), started with the threshold from 0007 and four defaults George confirmed on 14 December 2026: 2 seconds between MusicBrainz requests, undo records kept until cleared, catalogue plugins off until switched on, and web port 8484.

George merged pull request #8 on 14 December 2026, and gave the go-ahead for Phase 2 the same day.

Phase 2 work, on branch `phase-2/design`: design options in Claude Design for each first-release screen, with mock data only. George picks every option.

- The canvas is "Curator screens" in Claude Design. Its link is in `docs/SESSIONS.local.md`, never in the repository. It builds on Gexis Player's design system ([0020](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0020-screens-on-gexis-design)), and the new components are in the canvas's `curator.css`.
- First screen: the review queue, with three layouts. A puts the queue beside the album, B shows one album at a time, and C is table first with the album in a sheet. Each is shown at desktop, tablet and phone widths. Every frame is interactive, and a strip marked as mock-up only jumps to the hard cases. George approved A with the whole app.
- George leaned towards A on 14 December 2026, but asked for a fuller view of the whole application, at a higher level of finish, before committing to anything.
- The same canvas now has a "Whole app" page, a navigable prototype with layout A as the review screen. It has Home, Review, Preview, Jobs with the job report, Health, Settings, Plugins with the catalogue, first start and log in, at desktop, tablet and phone widths, plus an overview frame for each screen. A mock-up strip reaches first start, log in, and a job running, paused, busy or finished.
- The design raised a product question: should sure matches be written straight away or held in the preview? George decided they wait in the preview ([0021](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0021-sure-matches-wait-in-preview)).
- On 15 December 2026 George reviewed the whole app with comments on the canvas, and said more would follow; the mock-ups are updated as they come. The comments aren't sent to Claude, so they are read on request and stay open on the canvas. The first six were applied:
  - the preview opens on the full list of 54 sure matches (the real Phase 0 figures);
  - Apply all appears only on that list;
  - albums are ticked with checkboxes, a new component, rather than toggles;
  - a clean-copy library sets where its copies go.
  - each library card shows where its tidied files end up (from → to), with the two modes as choices in the card; first start picks the copy folder from the folders mounted with write access.
- Two of them led to decisions: each library ticks the players that read it ([0022](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0022-players-that-read-a-library)), and copies that land in another library are written the way that library is ([0023](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0023-copies-follow-the-library-they-land-in)). [Finding 005](https://github.com/gcarstoiu/gexis-curator/wiki/Finding-005-what-players-read) has the evidence: only tracks with several artists differ between the players, when Plex reads the same folder as the others. The research's copies of the players' source files are in `~/projects/scratch/curator-tag-research`.
- On 15 December 2026 George approved the prototype as it stands, with more polishing to come while the screens are built ([0024](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0024-whole-app-design-approved)). The review queue is layout A; B and C are not built.
- The approved files are in [design](https://github.com/gcarstoiu/gexis-curator/blob/main/design/README.md): the ten screen files, `curator.css`, and the design system's tokens and the five components the screens import. The bundle's other parts are left out: Gexis Player's panel components and demo screens, which carry sample artist names. The canvas index is left out too, because it holds a claude.ai link.
- Changes are still drawn on the canvas first; approved ones are copied into `design/` in the same pull request. Not drawn yet: the sheets for changing a setting and adding a library.

Phase 3 work: parts 1 and 2 were merged in #10 on 15 December 2026; part 3 is on branch `phase-3/keys`. George chose on 15 December 2026 that previews run on R2D2, started by Claude ([0025](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0025-previews-run-on-r2d2)).

- Part 1 (criteria 1, 2 and 7), pull request #10:
  - the service skeleton in `src/gexis_curator`;
  - the screens in `ui`: the whole approved design ported into Svelte, with every part not yet wired marked `data-unwired="<phase id>"`;
  - CI for tiers 0 to 2 (`.github/workflows/tests.yml`);
  - the image (`Dockerfile`, `.github/workflows/image.yml`), kept 7 days per branch run;
  - the licence line on every source file, and the licence lists each image build writes.
- The screens were ported by Sonnet agents, one per screen group, from a shared brief (`~/projects/scratch/curator-port-brief.md`), then checked by Claude: every visible string and class against the design, and screenshots at 1280, 834 and 390 px from headless Firefox (profile and caches in `~/projects/scratch/ffhome`).
- A preview: `tools/preview.sh` downloads the branch's image, copies the test sample to `~/projects/scratch/curator-preview/music`, and starts it at R2D2's address on the home network, port 8484 (George asked on 15 December 2026 to open previews from other devices; [0025](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0025-previews-run-on-r2d2) is amended). Docker's published ports bypass R2D2's input firewall, so the script publishes on that one address, never 0.0.0.0, and the address stays out of the repository. `tools/preview.sh --stop` stops it.
- Development environment: `~/projects/scratch/curator-dev-venv` (Python 3.14, `pip install -e '.[dev]'`). The screens' packages were installed with `npm install --cache ~/projects/gexis-build-cache/npm --logs-max=0`.
- Part 2 (criterion 4), pull request #11 on branch `phase-3/access`, merged by George into `phase-3/foundations` on 15 December 2026, so #10 now holds both parts: the password at first start and log in, as George decided on 15 December 2026: at least 15 characters ([0026](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0026-password-at-least-15-characters)), logged in until log out ([0027](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0027-login-lasts-until-log-out)), new passwords checked with Have I Been Pwned ([0028](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0028-new-passwords-checked-for-breaches)). He approved the refusal messages drawn on the canvas the same day; they are copied into `design/`.
  - The flows were checked end to end in headless Firefox, driven over WebDriver BiDi by `~/projects/scratch/curator-e2e/bidi.py` (script `access_flow.txt`): every message, the wait after five wrong passwords, log out, and log in again.
  - After a password is set, a reload during the rest of first start lands on Home. First start's other steps are wired with the phases that build them.
- Part 3 (criterion 3), pull request #12 on branch `phase-3/keys`: keys for outside services and the User-Agent.
  - Keys live in the database's `keys` table (`keys.py`), never logged (a log filter scrubs them), never in a URL, shown to the screens only by their last four characters.
  - The AcoustID user key (`acoustid.py`): a pasted key is checked with `user/link_status`; connecting uses `user/request_link`, and the screens ask every 3 seconds until the user approves it on acoustid.org. Both were tried against AcoustID with the project's application key on 15 December 2026; approving needs an acoustid.org account, so George checks that part.
  - George approved the key sheet in Settings and first start's AcoustID step as drawn on 15 December 2026; they are copied into `design/`.
  - The AcoustID application key ships in the image: George agreed on 15 December 2026 that Claude adds it as the Actions secret `ACOUSTID_APP_KEY` (done the same day); the build passes it as a build secret, and CI checks it is in the image and not in the build history. R2D2's Docker has no buildx, so images with build secrets build only on GitHub.
  - Primary buttons now show the dark text their style sets: a reset rule from the design gave them light text on the accent, about 1.5:1 contrast. The fix is in `design/` and on the canvas too; listed for George in the pull request.
  - End-to-end checks: `~/projects/scratch/curator-e2e/keys_service.py` runs the service against a stand-in for AcoustID (ports 8486 and 8487), driven by `keys_flow.txt` and `poll_stop.txt`; `keys_real.txt` runs against the real AcoustID on port 8488.
- George merged #12 on 15 December 2026 and decided that Claude merges its own pull requests and doesn't wait for him within a phase; he hears at each phase's end ([0029](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0029-claude-merges-and-carries-on)). The primary-button colour change went in with #12.
- Part 4 (criterion 5), pull request #13 on branch `phase-3/jobs`: the limiter (`limits.py`), the slot socket for workers (`slots.py`), the job queue and scheduler (`jobs.py`) and the worker process (`worker.py`). No kind of job ships yet: the scan comes in Phase 4, so the job screens' markers now say `ph-health-report` (and Home's Match new music, `ph-matching`). Tests run real worker processes with kinds from `tests/integration/kinds_for_tests.py`.
- Part 4 was merged in #13 on 15 December 2026, by Claude ([0029](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0029-claude-merges-and-carries-on)).
- Part 5 (criterion 6), pull request #14 on branch `phase-3/plugins`: `plugins.py` reads each `plugin.json` in the plugins folder against contract 0; the Plugins page lists them with their switch, a Settings sheet with their settings, and refused folders with the reason. The built-in rows and the catalogue stay the design's, marked for their phases. Example plugins in `tests/plugins` are copied into each preview.
- Calls Claude made in George's place this phase, for the Phase 3 report ([0029](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0029-claude-merges-and-carries-on)):
  - the plugin sheet and the not-loaded row on the Plugins page, drawn on the canvas (version 47) and built;
  - a plugin placed in the folder starts switched off ([Settings](https://github.com/gcarstoiu/gexis-curator/wiki/Settings));
  - hints marked as a warning or as good now show amber or teal, as the design's classes ask; they were grey, on approved screens too (first start's Not now note, the Plugins notes).
  - the change-password sheet: the current password first, then first start's rules and messages; changing it logs out every other browser, and this one stays logged in.
- Part 5 was merged in #14, by Claude.
- Part 6, pull request #15 on branch `phase-3/password`: the sheet for changing the password (Settings → Access), drawn on the canvas (version 49) and built. Nothing in the screens is marked `ph-foundations` any more.
- The Phase 3 report went to George on 15 December 2026, with the calls above for him to confirm or reverse.

Phase 4 work:

- Part 1 (criteria 2 and 3), pull request #16 on branch `phase-4/scan`: libraries from the mounted folders (`library.py`), the file index (schema 5) and the scan, whose units read new or changed files in the library's worker (`scan.py`, with mediafile). The scheduler's `Hooks` let the service prepare each unit and keep its result. Tests make tiny MP3 and FLAC files on the spot (`tests/integration/audio_for_tests.py`). On the sample copy the scan changed no file (checksums, sizes and times compared) and a second scan read nothing; `~/projects/scratch/curator-e2e/sample_scan.py` runs it through the API.
- Part 1 was merged in #16, by Claude.
- Part 2 (criteria 1 and 4), pull request #17 on branch `phase-4/report`: each check is followed by a report job; the curator's checks are in `checks.py` (no tags, some tags missing, albums that disagree with themselves, missing or shared track numbers, split across folders, without MusicBrainz IDs, without a front cover, files that can't be read), and switched-on `report_check` plugins run after them; `tests/plugins/short-tracks` is the example. On the sample copy: 68 of 76 albums complete, 0 with MusicBrainz IDs, 4 untagged (the design's Phase 0 figures), and 76 without a front cover, since no folder holds a cover file. `~/projects/scratch/curator-e2e/sample_report.py` prints it.
- Part 2 was merged in #17, by Claude.
- Part 3 (criterion 1), pull request #18 on branch `phase-4/screens`: the screens. First start's library step offers the mounted folders, adds the library and starts its first check; a browser with a password but no library carries on at that step. Home, the sidebar and Jobs show the library and its check (`ui/src/lib/library.svelte.js` asks for jobs every 2 seconds while one runs); the Health page is built from the report. Checked end to end in headless Firefox on the sample copy (`~/projects/scratch/curator-e2e/health_flow.txt`), at 1280 and 390 px.
- Calls Claude made in George's place in Phase 4, for the Phase 4 report ([0029](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0029-claude-merges-and-carries-on)):
  - the Health page redrawn to be built from the report (canvas version 51): a card per check with findings, three albums and a link for the rest, a line naming the checks that found nothing, and two new states, not checked yet and checking; the figures compare with the previous check; the title-tag tile and card wait for fingerprints (Phase 5), and comparing with before an apply waits for applying (Phase 6);
  - the checks' names, notes and messages (`src/gexis_curator/checks.py`), and what a cover is taken to be: one embedded in every file and a file named cover, folder, front, album or albumart in the folder;
  - a running and a finished check drawn on Home and in the shell (version 51); on Jobs a check's report job is part of the check;
  - a library is named after its folder; first start's folders say whether they are writable but not their size, and say so when no folder, or no other writable one for copies, is mounted;
  - long section labels wrap on narrow screens instead of running off them;
  - adding a second library (Home's tile, Settings) waits for the library settings in Phase 6.
- Not tested until the first release: publishing to GitHub's container registry from a `v*` tag. A new package there may start private; making it public can't be undone, so that is George's call at the first release.

Phase 5 work, pull request #19 on branch `phase-5/matching`, merged by Claude while the accuracy run went on:

- Matching (`matching.py`, in workers): beets' `tag_album` with its MusicBrainz source, `raise_on_error` on; AcoustID lookups with the user's key, through `fpcalc`; the curator's rule for sure (within 0.04, AcoustID agreeing on every file it knows); changes worked out in memory; the Cover Art Archive asked for a front cover when a file lacks one. A urllib3 hook gives every request the User-Agent and the limiter's turn; `kill -USR1 <worker>` dumps a worker's stacks to the service log.
- Proposals (`proposals.py`, schema 7): sure, review, picked, up to date, skipped, failed, working. A pick or a pasted link runs on the library's second worker (`<id>:you`), whose requests go first.
- MusicBrainz and AcoustID are built-in plugins (`src/gexis_curator/builtin_plugins`), listed first on the Plugins page.
- Screens: the review queue (layout A) and the preview, built from proposals; Home, the sidebar and Jobs show matching; Settings → Matching shows the values in use.
- Accuracy on the sample (criterion 5): `~/projects/scratch/curator-e2e/sample_match.py` matches the sample copy through the API, up to three passes, and scores against `tests/sample/answers.json`. On 15 December 2026 MusicBrainz was shedding load (HTTP 503, zones `global` and `search-shed`), so the run was slow and many albums failed for a pass.
- Calls Claude made in George's place in Phase 5, for the Phase 5 report:
  - the review queue's reasons and notes are worded from the data (the design's were written per album), with two new states: a release being looked up, and a service that was busy; a pasted address that isn't a release is refused in place;
  - without the user's AcoustID key no lookups are made, and distance alone decides what is sure;
  - a refused service is asked at most every 30 seconds, as the design's busy state says;
  - the Cover Art Archive is asked only when a file lacks a cover; a cover every file carries is kept and saved to the folder;
  - the naming template as drawn, with a missing part named Unknown;
  - Settings → Matching shows the values in use, read-only until the settings sheets are drawn;
  - the preview's Apply buttons say applying comes next (Phase 6).

Phase 6 work, pull request #20, merged by Claude on 15 December 2026:

- Writing (`writing.py`, in workers): each format's audio is found from its own layout; a write copies the file, changes the copy's tags with mediafile, compares the audio's SHA-256 and swaps the copy in (0018). Undo rebuilds a file from the bytes it had around its audio. The generated test files, one per format mediafile 0.18.0 lists, are in `tests/fixtures/free/silence` (`make.sh`, `make_rare.py`).
- The undo record (`undo.py`, schema 8): kept by the service before each change, through the slot socket's `undo.keep` call; images once each in `undo-images/` beside the database. Undone records are forgotten.
- Apply and undo (`applying.py` in workers, `apply.py` in the service): jobs in the library's queue, one album per unit, an album whole or not at all. Covers from the Cover Art Archive at 1200 pixels, else 500. Clean copies follow the library they land in (0023).
- Screens, as drawn on the canvas (version 53): Apply in the preview; on Jobs, the running or finished apply, its report with undo per album or for the job; Settings → Undo with the space used and clearing after asking.
- Checked on R2D2, 15 December 2026, on a copy of the four test albums matching was sure of (44 files): applied from the browser, every file's audio was unchanged and all 476 tag changes were as proposed; after undo, all 44 files were the same byte for byte under their old names. The undo record for the four albums took 445 KB, 355 KB of it images. Three of them were then matched again with M9's tags: sort names, original year, release type, several artists and the MusicBrainz track and artist IDs were proposed, applied and read back from the files. The test service and copy are in `~/projects/scratch/curator-apply`.
- Calls Claude made in George's place in Phase 6, for the Phase 6 report:
  - ID3v2.4 for MP3 by default, beets' own default; the naming template as drawn; Cover Art Archive covers used at 500 pixels or more and within 5% of square, else the files keep theirs; `cover.jpg` in the folder ([Settings](https://github.com/gcarstoiu/gexis-curator/wiki/Settings));
  - the tags written: M9's list (sort names, original year, release type, several artists, MusicBrainz IDs) plus the compilation flag, label and country;
  - an album is applied whole or not at all, and is refused, with nothing written, when a file changed since the match, a name is taken, or a file can't be written safely;
  - what else the album's folder holds moves with it (copied, in a clean copy), but never a subfolder with audio, and nothing from the library's own folder; emptied old folders go, never the library's own;
  - undo leaves a file that changed after it was written, and says so;
  - the apply job's report, undo per album, a finished apply in the current-job card, and the question before clearing undo, drawn on the canvas first;
  - the ID3 version and naming template are per-library values with no screen yet, until the libraries' settings sheets are drawn.

Phase 7 work, pull request #22, merged by Claude on 15 December 2026:

- Checked first: Lyrion 9.1.1, Jellyfin 12.4.0 and Plex 1.43.6 in Docker on R2D2, on mock albums with made-up names, reaching only `127.0.0.1` and resolving no names ([Finding 006](https://github.com/gcarstoiu/gexis-curator/wiki/Finding-006-players-checked), [tools/players](https://github.com/gcarstoiu/gexis-curator/blob/main/tools/players/README.md)). Plex ran unsigned, with no Plex account. Lyrion and Jellyfin disagree too, on M4A and WMA; Plex never shows several artists apart.
- Profiles (`builtin_plugins/{gexis-player,lyrion,jellyfin,plex}`): data-only `player_profile` plugins, as the contract now describes. `profiles.py` combines a library's ticked players per tag and family; `several.py` writes several values per format.
- Proposals keep each file's artist credit, so a change of players, favoured player or ID3 version reshapes the preview at once (`players.py`, schema 9). The Cover Art Archive became a built-in plugin whose switch works.
- Screens, drawn on the canvas first (version 57): Settings → Libraries on the real libraries, players ticked there, a sheet to favour one player where they disagree and one for the ID3 version; first start offers the service's players; the profiles are one Plugins row without a switch.
- Checked on R2D2, 15 December 2026: the curator wrote one album in seven formats for each of six sets of players; in all three players, all 252 results (set, format, player, tag) were as the profiles predict. In headless Firefox, ticking players, favouring one and changing the ID3 version reshaped the album in the preview, with no overflow at phone width. The players and their files are in `~/projects/scratch/curator-players`, the local runs in `~/projects/scratch/curator-ph7`.
- Calls Claude made in George's place in Phase 7, for the Phase 7 report:
  - where the ticked players disagree, the library favours one player, picked in a sheet that says what each other player then shows; the approved design had a two-way choice, "Kept apart" or "As printed", drawn when only Plex was thought to differ;
  - by default the first ticked of Gexis Player and Lyrion, Jellyfin, Plex ([Settings](https://github.com/gcarstoiu/gexis-curator/wiki/Settings));
  - for the favoured player's form, the one that loses the fewest artists in the others, and each tag decided on its own;
  - the four profiles always on, one Plugins row with no switch; the Cover Art Archive's switch now stops cover lookups;
  - the preview shows several values joined with " · ", so they read apart from one value "A; B";
  - albums already applied keep their tags when the players change; only albums not yet applied follow;
  - checking in Docker on R2D2 without a Plex account; a Plex check by George needs one;
  - changing a library's mode, copy folder and names, and adding a second library: built in `ph-first-release` ([0037](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0037-libraries-changed-through-sheets)).

Phase 8 work, pull request #23, merged by Claude on 15 December 2026:

- Requests are counted per unit and host in the worker's slot client and kept per job (schema 10); the jobs list gives each unfinished job its services' requests done and left, pace and time left, and the Jobs page shows them as the approved design draws them, with "slowed down" while a host refuses.
- Work per album reads only that album; album names and proposal summaries are kept with their rows (schema 11, 12); while a job runs, the screens ask for the proposals' counts, and for the list only when it changed and a page shows it.
- A later match takes only new, failed, skipped and changed albums, by a checksum of each album's files kept with its proposal; each match job's report counts that run.
- Checked on R2D2 with [tools/scale](https://github.com/gcarstoiu/gexis-curator/tree/main/tools/scale): 100,000 generated tracks, matched against a stand-in for MusicBrainz at 0.5 seconds of the curator's own time per album, paused, restarted and followed in the browser ([Finding 007](https://github.com/gcarstoiu/gexis-curator/wiki/Finding-007-library-scale)). The generated library and its database are in `~/projects/scratch/curator-scale`.
- The estimate for 100,000 tracks from Phase 0's measurements: about 60 hours against the public MusicBrainz at the 2-second gap, more than the 18.3 hours decision 0008 gave from planning.
- The sample is being timed again against MusicBrainz from a git worktree at the phase's code (`~/projects/scratch/curator-runs/ph8`, service on 8492, data in `~/projects/scratch/curator-local/match-config-4`); it also gives Phase 5's accuracy (criterion 5). Phase 5's first accuracy run stalled on Claude's working tree (LESSONS) and was stopped.
- Calls Claude made in George's place in Phase 8, for the Phase 8 report: none on users' files or defaults. On screen: the services table and job report as drawn; a "slowed down" state while a service refuses, as drawn; the report lists at most 50 skipped albums, then says how many more.

Phase 9 work, pull request #24, merged by Claude on 16 December 2026:

- George asked on 16 December 2026 that Phase 9's three decisions be taken as Claude's calls and listed for his review at its end ([0030](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0030-a-plugin-catalogue)): a catalogue of the curator's own, separate from Gexis Player's; George merges each listing on Claude's review note; plugins added by hand stay, with no upload.
- The catalogue is [gcarstoiu/gexis-curator-plugins](https://github.com/gcarstoiu/gexis-curator-plugins), local clone `~/projects/gexis-curator-plugins`: listings, the authors' guide, the pull request check (`pull_request_target`, main's tools, the curator's own package check from `tools/curator-ref`), and `tools/publish.sh`. Like Gexis Player's catalogue, it has a repository Actions policy allowing `pull_request_target` for `check.yml` only. Publish after a merge with `CURATOR_CATALOGUE_GNUPGHOME=~/projects/gexis-curator-catalogue-key tools/publish.sh`.
- The curator's catalogue key (Ed25519; master `4926 374F 1D0E 5873 2104 8622 6B02 5D63 0339 3EE8`, signing subkey `C24D 3571 B575 3AD2 F03D C2DE 42E3 6ADB B2C0 BF1E`): R2D2 keeps only the subkey, in `~/projects/gexis-curator-catalogue-key`. The master and its revocation certificate wait in `~/projects/gexis-curator-catalogue-key-for-george` for George to keep elsewhere.
- In the curator: `packages.py` (what a package may hold, the same check in both places), `catalogue.py` (the signed index read, refused or kept; install, update, remove; withdrawn and blocked), schema 13, `gpgv` in the image, and the Plugins page as drawn (canvas versions 59 and 60).
- The sample is [gcarstoiu/gexis-curator-sample-plugins](https://github.com/gcarstoiu/gexis-curator-sample-plugins) (`sample-short-tracks`, 0.1.0 and 0.2.0). It was listed, updated, blocked and withdrawn through catalogue pull requests #1 to #4, serials 1 to 4. The end state is withdrawn, so users are offered none of the samples.
- Checked on R2D2, 16 December 2026, in headless Firefox on a made-up library (`~/projects/scratch/curator-ph9`, flows in `~/projects/scratch/curator-e2e/*_flow.txt`):
  - against the real catalogue: install after the notice, arriving off; switched on, it ran in the next check; update to 0.2.0, keeping its switch; blocked, so off, the switch greyed, 409 from the service, and not run in the next check;
  - against a stand-in serving the real signed serials: withdrawn after a block stays off until switched on by hand; a changed byte refused, with and without an earlier good copy; an older serial refused; no overflow at 390 px.
- GitHub served the previous `catalogue.json` for a few minutes after serial 4 was published, as Gexis Player's catalogue found. The curator read serial 3's own signature and accepted that copy again; serial 4 reaches it on a later read.
- Calls Claude made in George's place in Phase 9, for the Phase 9 report: the three decisions and the shape in 0030; the notice before a first install, adapted from Gexis Player's with a line saying a plugin runs with the curator's access to the music folders; a block also turns the plugin's own switch off, so lifting a block doesn't switch it back on; the catalogue read daily by the service itself, a request to GitHub once a day; container plugins not offered until Phase 10, and then started by the user.

Phase 10 work, pull request #25:

- George chose on 16 December 2026: Discogs (S8) and notifications through Apprise or Gotify inside the curator's container (S13) prove the contract, and both join the first release ([0031](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0031-discogs-and-notifications-prove-the-contract)). Claude took Apprise, which reaches Gotify among many others.
- Contract version 1 ([Plugin contract](https://github.com/gcarstoiu/gexis-curator/wiki/Plugin-contract)), with `tests/unit/test_contract_doc.py` pinning it to the code: the python form only; folder plugins of the kinds the service runs; `contacts` for hosts a plugin's settings name; unknown fields refused. Built-ins and test fixtures speak contract 1.
- Metadata sources from plugin folders (`matching.py`): loaded by beets from their folder, asked only when MusicBrainz has no sure match, candidates named by source; picks from any source. Notifiers (`notify.py`): a worker of their own, told when a check, match, apply or undo finishes, a test message, the last result kept (schema 14).
- The plugins: [gexis-curator-discogs](https://github.com/gcarstoiu/gexis-curator-discogs) (local `~/projects/gexis-curator-discogs`; beets' Discogs plugin subclassed so failures fail and a token is required; carries python3-discogs-client 2.11, oauthlib, python-dateutil) and [gexis-curator-notify](https://github.com/gcarstoiu/gexis-curator-notify) (local `~/projects/gexis-curator-notify`; Apprise 2.4.0 with requests-oauthlib, oauthlib, click, markdown), each with a 0.1.0 release whose package rebuilds byte for byte from its tag.
- Checked on R2D2, 16 December 2026, in headless Firefox (`~/projects/scratch/curator-ph10`, flows `notify_flow.txt` and `discogs_flow.txt`), against a stand-in catalogue signed with a throwaway key that lists the real releases: both installed from it; Notifications sent a test message to a local Gotify server (Docker container `curator-check-gotify`, 127.0.0.1:8499, data in `~/projects/scratch/curator-ph10/gotify`), showed a refused token without the token, and sent "Library checked" after a check; Discogs, switched on without a token, was asked after MusicBrainz and failed both made-up albums with "Discogs needs your personal access token", shown in review as "A source failed".
- Found and fixed: a package read with one `read()` arrived in pieces (LESSONS); Discogs' release IDs are numbers in beets, so a pick of one was refused; errors on screen named exceptions; the review's busy chip showed for any failure.
- Completed after merging: George merged gexis-curator-plugins #5 (the tools for contract 1) as admin; Discogs and Notifications were listed (#6, #7) and published as serial 5. Installed from the real catalogue on R2D2, Notifications sent a test message to Gotify; with George's Discogs token (in `~/projects/scratch/discogs.token`, never in git or chat), a pick by a pasted Discogs link found the release (11 tracks, distance 0.149), and an album MusicBrainz wasn't sure of got a Discogs candidate beside MusicBrainz's. Discogs' authenticated limit, read from its own header, is 60 requests a minute. The public MusicBrainz dropped most connections that day.
- Phase 5's accuracy run (the sample, from a worktree on 8492) was stopped on 16 December 2026 after three passes in about 13 hours: 9 sure, 7 for review, 60 failed on MusicBrainz refusals; all 772 files unchanged. It is run again against George's mirror in Phase 11.
- Calls Claude made in George's place in Phase 10, for the Phase 10 report: Apprise rather than Gotify alone; the container form out of contract 1; Discogs asked only without a sure MusicBrainz match ([Settings](https://github.com/gcarstoiu/gexis-curator/wiki/Settings)); a Discogs release sure only when no file's fingerprint is known; covers only for MusicBrainz releases; the notifier's events and their defaults; a test message from a switched-off notifier; the canvas frames (versions 61, 62).

Phase 11 work, branch `phase-11/mirror`:

- Decision 0032 (S10 into the first release); decision 0033: George asked for a setting to stop asking for the password at home. Built as Settings → Access, "Ask for the password at home", asked by default; stopping asking needs the current password; home is a request straight from a private address, never one carrying a proxy header; a device let in that way shows "This device" instead of Log out (canvas versions 64, 65). The curator's own settings have a table now (schema 15).
- George's mirror: MetaBrainz's musicbrainz-docker (v-2026-12-03.0) on his Unraid server through Compose Manager Plus, project folder `/boot/config/plugins/compose.manager/projects/musicbrainz`, data on the `temp` pool (`/mnt/temp/appdata/musicbrainz`, an SSD). The first import stopped on a half-made database from an earlier run; `recreatedb.sh` (with `PGPASSWORD` from the db container) is importing from the downloaded dumps. Next on his side: start everything, then build the search indexes (`docker compose exec indexer python -m sir reindex`), which beets' searches need.

## Licences for the first release (Phase 18, criterion 1)

- THIRD-PARTY.md is complete for the first release, as of 16 December 2026.
- **Each image build writes three lists:** `/app/licences/python.json`, `debian.json` (new, from `tools/debian_licences.py`) and `screens.json`.
  - The screens' licence files are in `/app/licences/screens/`.
  - `SOURCES.txt` says where every part's source is.
- **The release job** (`image.yml`, `publish`, on a `v*` tag) attaches `gexis-curator-<version>-debian-sources.tar` to the tag's GitHub release ([0036](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0036-debian-sources-with-each-release), Claude's call for George's review):
  - it is built by `tools/debian_sources.py`;
  - it makes a draft release if none exists.

  This path has not run yet, because nothing has been tagged. The download itself was tried in full on R2D2: 154 source packages, 631.2 MB, each checked against its `.dsc`.
- **Open:** the MIT notices of `is-reference` and `locate-character` (TODO).

## Waiting for George

- On 16 December 2026 George confirmed two of Claude's calls, the ID3v2.4 default and the favoured player for several artists, so Settings has no amber dot left ([Settings](https://github.com/gcarstoiu/gexis-curator/wiki/Settings)).
- From the Phase 3 report: confirming or reversing Claude's calls (listed above), and connecting a real AcoustID account on the preview, the one step of part 3 only George can run. Work doesn't wait for these ([0029](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0029-claude-merges-and-carries-on)).
- From the Phase 7 report: looking at the curator's files in the players (criteria 2 and 3). Lyrion and Jellyfin can be opened on R2D2's address; Plex's own page needs a Plex account to sign in, a new outside service, so that one is George's to decide. Which player is favoured by default became Claude's call (above).
- For Phase 11: the mirror's import to finish, its search indexes built, and its address on the home network.
- Tool changes to gexis-curator-plugins need George's admin merge: its listing check refuses them by design, and the auto-mode check refuses Claude's bypass.
- From the Phase 9 report: confirming or reversing the calls in [0030](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0030-a-plugin-catalogue); keeping the catalogue key's master off R2D2; for Phase 10, which plugins prove the contract.
- Whether to add a check on Unraid to the release checklist. Proposed on 13 December 2026, because all testing happens on R2D2.

## Facts checked on 13 December 2026

- beets 2.15.0 was released on 6 December 2026 under the MIT licence. It requires Python 3.11.5 or later and below 3.16.
- beets uses mediafile 0.18.0 (MIT) for tags. It lists 13 formats: MP3, AAC, ALAC, Ogg, Opus, FLAC, APE, WavPack, Musepack, Windows Media, AIFF, DSF and WAV.
- beets' default strong-match threshold is a distance of 0.04.
- beets' chroma plugin sends only beets' built-in AcoustID application key on lookups. pyacoustid 1.3.1 has no user-key parameter on lookups. AcoustID will require a user key for lookups from 1 January 2027.
- Six places in the beets 2.15.0 code are marked for removal or change in 3.0.0, including the compatibility layer for older plugins. No release date for 3.0 was found.
- First-scan estimate for 100,000 tracks: MusicBrainz up to 18.3 hours, AcoustID about 9.3 hours. These are upper bounds from request counts read in the code, not measurements.

## Where things are

See the table in [README.md](https://github.com/gcarstoiu/gexis-curator/blob/main/README.md).
