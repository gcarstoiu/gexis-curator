# Approved interface design

The first release's screens as George approved them on 15 December 2026 ([0024](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0024-whole-app-design-approved)). They were copied from the Claude Design canvas "Curator screens" the same day. The canvas's link is kept outside the repository.

This folder is a reference for building the screens. Nothing in it is built or shipped. The files render only in Claude Design, which supplies `support.js` and the `x-dc` runtime; on GitHub they read as markup.

## The screens

All in [screens](screens). Each was drawn at desktop width (1280 px); the whole app was also shown at tablet (834 px) and phone (390 px) widths.

| File | Screen |
| --- | --- |
| `App.dc.html` | The shell: sidebar, top bar, toasts, and the mock-up strip that reaches first start, log in, and a job running, paused, busy or finished. It loads the screens below. |
| `Home.dc.html` | Home: what needs the user, matching new music, the last runs and the libraries |
| `Main.dc.html` | Review queue, layout A: the queue beside the album (`layout="split"`) |
| `AlbumDetail.dc.html` | One album in the review: candidates and files |
| `Preview.dc.html` | Preview: the list of proposed changes first, then one album; Apply all only on the list ([0021](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0021-sure-matches-wait-in-preview)) |
| `Jobs.dc.html` | Jobs and the job report |
| `Health.dc.html` | Library health report |
| `Settings.dc.html` | Settings: libraries (mode, where the tidied files end up, the players that read each one), matching, services and keys, undo, and access |
| `Plugins.dc.html` | Plugins and the catalogue |
| `Start.dc.html` | First start and log in |

`Main.dc.html` also holds the two review layouts that were not chosen: B (`layout="focus"`) and C (`layout="table"`). Only A is built.

## Reading a file

- The markup uses `{{ }}` bindings, `sc-if` and `sc-for`.
- `dc-import` places another file of this folder; `x-import` places a design-system component.
- The logic is the `class Component extends DCLogic` script at the end, whose `renderVals()` gives the values the markup binds.
- [curator.css](screens/curator.css) holds the components made for the curator, all prefixed `cq-`: the checkbox (`cq-check`), the preview list (`cq-plist`, `cq-prow`), the from → to strip (`cq-flow`), setting rows with choices (`cq-setrow`, `cq-choices`), the review queue, and the mock-up strip and notes.

## Mock-up only

These are not part of the product:

- the dashed strip marked "Mock-up only" at the top of the shell;
- the dashed notes and hints (`cq-mocknote`, `cq-mockhint`);
- every figure marked mock.

Album names, tags, candidates, distances and fingerprints come from the freely licensed [test sample](../tests/sample/README.md) and Phase 0's results ([Finding 004](https://github.com/gcarstoiu/gexis-curator/wiki/Finding-004-beets-on-the-sample)). Library counts are mock, sized like the 76-album sample.

## Still open

- Setting rows with an amber dot (a `?` in their `marks`) are not decided: the ID3 version for MP3, and which player is favoured when a library's ticked players disagree on tracks with several artists ([0022](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0022-players-that-read-a-library)). George decides them before the phase that builds them.
- Not drawn yet: the sheets for changing the other settings, and adding a library. They are drawn on the canvas and shown to George before the phase that builds them.

Changes George approves on the canvas are copied here in the same pull request.

Approved since:

- 15 December 2026: the refusal messages of first start and log in (`Start.dc.html`).
- 15 December 2026: the AcoustID key sheet in Settings → Services and keys (`Settings.dc.html`), and first start's AcoustID step connecting through acoustid.org or checking a pasted key (`Start.dc.html`), with `cq-modal--tall` and `.cq-btn.cq-warn` added to `curator.css`. The dashed chips standing in for AcoustID's answers are mock-up only.

- Canvas versions 183 to 201 (`ph-first-release`, decisions [0071](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0071-actions-as-recipes) and [0073](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0073-library-folders-and-matches) to [0078](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0078-tracks-go-to-their-album)): the whole app as one prototype (`Proto.dc.html`): Actions with recipes, Waiting for you, Library → Folders and matches, Review's candidates, scores as percentages, and the profile settings Sure enough at and Same new folder; and the folders view alone, with each case it shows (`MatchingB.dc.html`). George asked on 21 December 2026 for all of it to be built.

Changed since, as Claude's calls for George's review at Phase 3's end ([0029](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0029-claude-merges-and-carries-on)):

- `Plugins.dc.html`: each plugin from the plugins folder has a Settings sheet with its switch, the hosts it contacts and its declared settings; a folder that can't be loaded is listed with the reason.
- `.cq-hint.cq-ok` and `.cq-hint.cq-warn` in `curator.css`: hints marked good or as a warning show teal or amber; the hint's own colour had made them grey.
- `Settings.dc.html`: the sheet for changing the password, from Settings → Access.
- `Health.dc.html`: the page built from the report, a card per check, with the states not checked yet and checking (Phase 4); its `stage` property shows the first check, or the page as approved, after an apply.
- `Home.dc.html` and `App.dc.html`: a check of the library running and finished.
- George, 16 December 2026, from a phone: Review starts with its list on phones and tablets (one pane at a time) instead of an open album; checkbox choices sit in two columns on phones so the boxes line up; the tick is centred in its box.
- Canvas versions 77 to 83 (Phase 12, [0040](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0040-edit-in-the-browser-now)): fixing by hand what matching can't, from the health report (`K-ByHand.dc.html`); the Library page with its views, sort, search, filters, Edit and several albums at once (`Library.dc.html`, shown by `K-Library.dc.html` and `K-Library-phone.dc.html`); the folder explorer for a library's folder, where copies go and a cover (`Explorer.dc.html`, in `Picks.dc.html`, shown by `K-Explorer.dc.html` and `K-Explorer-phone.dc.html`). Settings no longer explains amber dots, as none is left; the checkbox's tick is centred, as built in pull request #38.
- Canvas version 100 (Phase 14, [0042](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0042-home-every-tag-and-sound)): every tag shown and editable, the Library page's release and Edit's groups (`EveryTag.dc.html`, shown by `K-EveryTag.dc.html` and `K-EveryTag-phone.dc.html`).
- Canvas versions 101 and 102 (Phase 15, [0042](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0042-home-every-tag-and-sound)): artist pictures and biographies on the Library page, the sheet before looking them up, and an artist in the preview (`ArtistInfo.dc.html`, shown by `K-ArtistInfo.dc.html` and `K-ArtistInfo-phone.dc.html`); fanart.tv's key in Settings → Services and keys (`K-Fanart.dc.html`, in `Settings.dc.html`).
- Canvas version 98 (Phase 13, [0042](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0042-home-every-tag-and-sound)): Home with the health report inside, three options (`HomeOptions.dc.html`, shown by `K-HomeA.dc.html` to `K-HomeC-phone.dc.html`). George chose A.
- Canvas versions 94 and 95 (`ph-first-release`, [0041](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0041-matching-settings)): Settings → Matching's two settings, the distance below which a match is sure enough (`K-Threshold.dc.html`) and what sure matches do (`K-Sure.dc.html`), both in `Settings.dc.html`.
- Canvas version 75: AcoustID as one entry in Settings, its sheet asking how to give the key ([0039](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0039-acoustid-one-entry); `K-AcoustID.dc.html`).
- Canvas version 74: the curator's icon, three options; George picked A, a record and its tag ([0038](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0038-unraid-template-icon-and-candidate); `K-Icon.dc.html`, built as `ui/public/icon.svg`).
- Canvas versions 70 and 72 (`ph-first-release`): Add a library, what a library does with the files and where copies go, its folder and file names, and the sidebar's card picking the library shown ([0037](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0037-libraries-changed-through-sheets); `K-Libraries.dc.html`). `curator.css` again matches the screens' styles below their header, with the chevrons of [0035](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0035-say-what-happens-first) and the library card's.
- Canvas version 68: every action that starts a job, writes, puts back or removes says what happens first, and only what acts looks like it acts ([0035](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0035-say-what-happens-first); `K-Overviews.dc.html`). The screens' SettingRow draws its chevron only on a row that opens something, unlike the design system's.
- Canvas version 67: first start ends on Ready, Open the curator first and Check the library now second ([0034](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0034-first-start-opens-without-a-check); `Start.dc.html`, `App.dc.html`, Home's just-set-up state in `Home.dc.html`); setting rows in Settings and the plugin sheets have 8 px between them, as George asked (`Settings.dc.html`, `Plugins.dc.html`).
- `Settings.dc.html` (canvas version 66, [0032](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0032-local-musicbrainz-mirror-now)): Settings → Services and keys chooses the MusicBrainz server, the public one or a mirror by its address, checked before it is saved. Also (canvas versions 64 and 65, [0033](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0033-no-password-at-home)): Settings → Access asks for the password at home unless turned off; turning it off asks for the current password in a sheet that says what it means; a device let in at home shows "This device" instead of Log out.
- `AlbumDetail.dc.html` (Phase 10, canvas versions 61 and 62, under [0031](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0031-discogs-and-notifications-prove-the-contract)): with a second source switched on, each candidate says where it comes from, and a Discogs release's fingerprints read as not comparable. The canvas's Phase 10 frames also draw the paste dialog naming the sources, a source that failed, and the notifier's sheet with Send a test message.
- `Plugins.dc.html` (Phase 9, canvas versions 59 and 60, under [0030](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0030-a-plugin-catalogue)): the catalogue as read, with Check again and a line when a copy is refused or can't be reached; each tile's author and source; the notice before a first install; Update and Remove only on plugins from the catalogue; withdrawn and blocked rows; plugins added by hand marked so. Its `tab` and `strip` properties open the catalogue with the mock-up strip of its states.
- `.cq-app .cq-btn--primary` in `curator.css` gives primary buttons the dark text their style sets (merged with #12 on 15 December 2026). A reset rule had given them the page's light text on the light accent, about 1.5:1 contrast.

## Design system

The screens build on Gexis Player's design system ([0020](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0020-screens-on-gexis-design)), namespace `designsystem-0d24b8`, in [screens/ds](screens/ds/designsystem-0d24b8):

- `styles.css` and `tokens/`: colours, type, sizes, radii, motion and the brand tokens, unchanged.
- `components.js`: the five components the screens import (Toggle, Artwork, SectionLabel, Icon and SettingRow), copied unchanged from the design system's bundle.

Not copied: the rest of the bundle (Gexis Player's panel components and its demo screens), and the fonts. The mock-ups load Nunito Sans and IBM Plex Mono from Google Fonts. The wordmark's Bricolage Grotesque is in Gexis Player's repository, under the SIL Open Font Licence 1.1.
