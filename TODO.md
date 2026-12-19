# To do

Open tasks, split between George and Claude. Tick an item when it is done; remove ticked items in the next weekly review.

## George

- [x] Merge the setup pull request (#1).
- [x] Decide on the plugin outcomes: M17 and M18, both Must.
- [x] Review the phase plan (#2).
- [x] Give the go-ahead for Phase 0 (`ph-evidence`).
- [x] Give the go-ahead for Phase 1 (`ph-architecture`): 14 December 2026, after Phase 0's last pull request (#7) was merged.
- [x] Decide how changes are written into music files: to a copy, then swapped in ([0018](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0018-write-a-copy-then-swap)).
- [x] Decide whether the web page needs a login: a password set at first start ([0019](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0019-password-at-first-start)).
- [x] Confirm the first defaults in the settings inventory ([Settings](https://github.com/gcarstoiu/gexis-curator/wiki/Settings)).
- [x] Give the go-ahead for Phase 2 (`ph-design`): 14 December 2026, after Phase 1's pull request (#8) was merged.
- [x] Decide whether sure matches are written straight away or wait in the preview: they wait ([0021](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0021-sure-matches-wait-in-preview)).
- [x] Decide where previews run, before Phase 3 (`ph-foundations`): on R2D2, started by Claude ([0025](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0025-previews-run-on-r2d2)).
- [x] Decide whether to add a check on Unraid to the release checklist: the first release ships an Unraid template, and George checks the candidate on his server ([0038](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0038-unraid-template-icon-and-candidate)).
- [ ] Check a release candidate on Unraid with the template, end to end, plugins from the catalogue included (`ph-first-release`, criterion 3): `v0.1.0-rc.5`, out on 16 December 2026, carries Phase 12, the permissions fix (#47), the preview's covers (#49) and the matching settings (#51).
- [ ] Review Claude's calls in [0041](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0041-matching-settings): both matching settings global, the threshold from 0 to 0.25, a match holding to the settings it started with, and only its sure albums applied when it ends.
- [x] Review Claude's calls in [0040](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0040-edit-in-the-browser-now): hand edits kept when matched again, a library inside a mount, read-only folders only building a copy, edits renaming only when a naming field changes, names falling back to the track artist, hand-chosen covers at any size: George agreed on 16 December 2026, and named the page Library.
- [x] Check and merge the Phase 3 pull request #10, which held parts 1 and 2: merged 15 December 2026.
- [x] Approve the AcoustID key sheet and first start's AcoustID step: approved as drawn, 15 December 2026.
- [x] Decide how the AcoustID application key reaches the image: Claude added it as an Actions secret, 15 December 2026.
- [x] Check and merge the Phase 3 pull request #12 (part 3: keys and the User-Agent): merged 15 December 2026.
- [ ] Connect a real AcoustID account on the preview (the one step of part 3 only George can run); asked in the Phase 3 report.
- [ ] Read the Phase 3 to 9 reports and confirm or reverse the calls Claude made in George's place ([0029](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0029-claude-merges-and-carries-on)); they are listed in HANDOFF.md, and Phase 9's three in [0030](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0030-a-plugin-catalogue).
- [x] Merge gexis-curator-plugins pull request #5 as admin: merged 16 December 2026.
- [x] Make a Discogs personal access token and save it on R2D2: done 16 December 2026.
- [x] Finish the local MusicBrainz mirror's import and search indexes, and give Claude its address (Phase 11): 16 December 2026; the address stays outside the repository.
- [ ] Keep the mirror's search indexes current: replication updates its database but not its search indexes (musicbrainz-docker's README: rebuild them regularly, or set up live indexing). Claude can walk through it.
- [ ] Keep the curator's catalogue key off R2D2: its master and revocation certificate are in `~/projects/gexis-curator-catalogue-key-for-george` (see its README.txt); once they are kept elsewhere, that folder is deleted.
- [ ] Merge listings in [gexis-curator-plugins](https://github.com/gcarstoiu/gexis-curator-plugins) once Claude's review note is on them ([0030](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0030-a-plugin-catalogue)); none from other authors yet.
- [x] Decide whether to register a project AcoustID application key: yes ([0015](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0015-acoustid-application-key)).
- [x] Register gexis-curator at acoustid.org and pass Claude the application key.
- [ ] Get personal test keys when Claude asks for them: AcoustID user key, Discogs token, Last.fm API key, fanart.tv personal key.
- [x] Decide how a library's tag style is set: it ticks the players that read it ([0022](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0022-players-that-read-a-library)).
- [x] Decide what happens to clean copies that land in another library: they follow it ([0023](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0023-copies-follow-the-library-they-land-in)).
- [x] Approve UI design options once Claude prepares them: the whole-app design, with review layout A ([0024](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0024-whole-app-design-approved)).
- [x] Merge the Phase 2 pull request (#9) and give the go-ahead for Phase 3 (`ph-foundations`): 15 December 2026.
- [x] Decide which player is favoured when ticked players disagree on several artists: Claude's call in Phase 7, the first ticked of Gexis Player and Lyrion, Jellyfin, Plex, for review.
- [ ] Look at the curator's files in the players (Phase 7, criteria 2 and 3); say whether to sign Plex's check server in to a Plex account.
- [x] Local MusicBrainz copy on Unraid (S10): resumed on 16 December 2026; installed, importing (decision 0032 moved S10 into the first release).
- [x] Choose how big the test sample is: 89 albums, MusicBrainz's licence accepted where the source states none ([0016](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0016-sample-licence-from-musicbrainz)).
- [x] Decide which countries' albums stay out of the test sample: Russia, China, Iran, North Korea ([0017](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0017-sample-excludes-four-countries)).
- [x] Approve the test sample of 76 albums ([tests/sample](https://github.com/gcarstoiu/gexis-curator/blob/main/tests/sample/README.md)): pull request #5, merged on 14 December 2026 (`ph-evidence`).
- [x] Say when release candidate 15 is tagged, with the Review fix (#108): tagged at George's word, 19 December 2026.
- [x] Say when release candidate 16 is tagged, with the credits check (#110) and the ranking by fingerprints (#111): tagged at George's word, 19 December 2026.
- [ ] Review Claude's calls in [0070](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0070-library-profiles): Settings → Libraries keeping each library's own folders, existing libraries getting a profile each, Add a library moving to Library and the list, copy profiles asking each library where its copies go, a profile removed only while unused.
- [ ] Review Claude's calls in [0068](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0068-rc14-findings-review-and-page-errors): the page error's message, decades in full when two read alike, a style named once.

## Claude

- [ ] Settings a profile could hold later (0070, George's choice to leave them for now): the album cover (embedded, cover.jpg or both), whether credits, works and movements are filled, which old tags Look up starts with ticked.
- [ ] Run the test sample with AcoustID on to measure the ranking with fingerprints (0069) against Finding 004: needs an AcoustID key on R2D2, which only the image's build has now.
- [x] Jobs' put-back message says "1 album go back to their tags" for a group of one album: fixed with the credits check (#110).
- [x] Change the cover… in the preview's album (George's rc.13 findings): built.
- [x] A check by itself after changes are applied, and Look up's old tags said plainly (George's rc.13 findings, 0065): built.
- [x] Tags a player reads start unticked among the old tags, saying which player shows them (0065, Finding 014); the five Lyrion shows over the curator's start ticked (George, 19 December 2026).
- [ ] Old tags in Ogg, Opus and APEv2 files go by the FLAC results (Finding 014 checked FLAC and MP3 only); names only foobar2000 writes weren't checked (its page refused the fetch).
- [x] From George's diagnostics, 18 December 2026: sound results held while lyrics or an apply touched the album are proposed by themselves once the album is free; a pick reuses its match's AcoustID answers.
- [x] The preview says what still runs on its albums, with Wait in the Apply sheets (0066): built.
- [ ] See the preview's note with a sound analysis running and its time left, on a setup with Essentia (rc.14 on George's server).
- [x] More of what MusicBrainz gives, steps 1 and 2 (0067, Finding 015): built.
- [ ] Show the new credits (conductor, performers, producer, engineer, mixer, work, movement) in Edit and the album's tags; draw it first.
- [ ] A refresh from MusicBrainz for albums matched before 0067, without matching them again (George to decide).
- [ ] The movement total: MusicBrainz's release answer doesn't carry it; would need the parent work's own lookup.
- [ ] With the scale library (Phase 8's fixture): measure how often the screens read the albums and proposals lists while a match runs. George's diagnostics showed about 1,600 album-list and 1,500 proposal-list reads in an afternoon on 15 albums.
- [ ] Find a cover…: try it against the real services with George's keys on rc.13 (the Cover Art Archive's thumbnails' sizes, fanart.tv's and TheAudioDB's album covers by release group); only stand-ins have answered so far.
- [x] Each refusal the service gives says what happened, why and what to do (`message`), and every screen shows its failures in the error toast (decision 0061, third part): 18 December 2026.
- [ ] Find a second address for zlib 1.2.12 for `tools/essentia_sources.py`, checked against the same checksum: zlib.net served the rc.11 and rc.13 publishes a file that failed it once; the tool now asks three times. Not at that path on 18 December 2026: GitHub's zlib releases, SourceForge (libpng), sources.buildroot.net, Alpine's distfiles, OSUOSL's BLFS.
- [ ] Settings → Libraries hides Watched folder, without saying why, for a library that builds a copy. If that is why George couldn't find it (rc.11 findings), say why where the row would be, drawn on the canvas first.
- [ ] A worker started before debugging is switched on keeps writing at Info until it stops (0061): hand it the level as it changes, if a long job's Debug entries are wanted at once.
- [x] Create the public `gexis-curator` repository and open the setup pull request (approved by George on 13 December 2026; pull request #1).
- [x] Propose the phase plan, with plugins planned in (#2).
- [x] Find freely licensed albums in MusicBrainz with AcoustID fingerprints; propose a sample, with licences and sources (`ph-evidence`; 76 albums, [Finding 002](https://github.com/gcarstoiu/gexis-curator/wiki/Finding-002-test-sample)).
- [x] Record the hand-checked MusicBrainz release for each sample album (`ph-evidence`, criterion 3; [Finding 003](https://github.com/gcarstoiu/gexis-curator/wiki/Finding-003-expected-answers)).
- [x] Check beets and pyacoustid upstream for AcoustID user-key support on lookups (deadline 1 January 2027; `ph-evidence`).
- [x] Prototype beets 2.15.0 on the sample with request logging; report requests per album and match accuracy (`ph-evidence`; [Finding 004](https://github.com/gcarstoiu/gexis-curator/wiki/Finding-004-beets-on-the-sample)).
- [x] Propose the architecture: service layer, job queue with per-service rate limits, undo storage, plugin contract draft (`ph-architecture`; [Architecture](https://github.com/gcarstoiu/gexis-curator/wiki/Architecture)).
- [x] Set up CI on GitHub Actions: tests and linting (`ph-foundations`, pull request #10).
- [x] List every dependency's licence and check it against GPL-3.0 (roadmap M16; `ph-architecture`, `ph-first-release`): THIRD-PARTY.md, 16 December 2026; the Debian sources ship with each release ([0036](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0036-debian-sources-with-each-release)).
- [x] Find the MIT notices of `is-reference` and `locate-character`, which ship no licence file, and ship them with the screens: neither source repository has one either, so the MIT text with their author ships from `ui/licences/` (THIRD-PARTY.md).
- [x] Prepare UI design options for the first screens, starting with the review queue and the library health report (`ph-design`; approved as [0024](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0024-whole-app-design-approved), files in [design](https://github.com/gcarstoiu/gexis-curator/blob/main/design/README.md)).
- [ ] After each curator change to `packages.py` or the manifest check, move `tools/curator-ref` in gexis-curator-plugins to it, so a listing is checked by the code curators run.
- [x] Draw the sheets for changing a setting and adding a library, before the phase that builds them: the password sheet in Phase 3, the favoured player and the ID3 version in Phase 7, and the library's mode, copy folder and names, and Add a library, in `ph-first-release` ([0037](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0037-libraries-changed-through-sheets)).
- [x] Phase 12, part 1: the folder explorer for a library's folder, where copies go and first start; libraries inside a mount ([0040](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0040-edit-in-the-browser-now)).
- [x] Phase 12, part 2: the Library page, with Match again for chosen albums.
- [x] Phase 12, part 3: Edit, covers from the folders or uploaded, Edit together, the health report's buttons.
- [x] Phase 12, part 4: Put together, and files that can't be read (set aside, or left as they are).
