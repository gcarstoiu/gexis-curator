# Decisions

George's decisions are short records, paraphrased in the intent of what he said. Claude's technical decisions get one line each in the technical log below; the reasoning is explained in chat.

## George's decisions

| No. | Date | Decision |
| --- | --- | --- |
| [0001](0001-public-open-source.md) | 2026-12-13 | Public open-source release |
| [0002](0002-first-release-players.md) | 2026-12-13 | First-release players |
| [0003](0003-all-common-formats.md) | 2026-12-13 | All common audio formats |
| [0004](0004-library-mode-per-library.md) | 2026-12-13 | Library mode chosen per library |
| [0005](0005-build-on-beets.md) | 2026-12-13 | Build on beets as the matching engine |
| [0006](0006-artwork-embedded-and-folder.md) | 2026-12-13 | Artwork embedded and in the folder |
| [0007](0007-auto-apply-threshold.md) | 2026-12-13 | Auto-apply threshold |
| [0008](0008-musicbrainz-mirror-later.md) | 2026-12-13 | Local MusicBrainz mirror later |
| [0009](0009-roles-and-working-agreement.md) | 2026-12-13 | Roles and working agreement |
| [0010](0010-repository-name-visibility-licence.md) | 2026-12-13 | Repository name, visibility and licence |
| [0011](0011-test-data-freely-licensed-only.md) | 2026-12-13 | Test data: freely licensed music only |
| [0012](0012-environment-r2d2.md) | 2026-12-13 | Everything built and tested on R2D2 |
| [0013](0013-roadmap-in-repo.md) | 2026-12-13 | Roadmap and to-do in the repository |
| [0014](0014-extensible-through-plugins.md) | 2026-12-13 | Extensible through plugins |
| [0015](0015-acoustid-application-key.md) | 2026-12-13 | A project AcoustID application key |
| [0016](0016-sample-licence-from-musicbrainz.md) | 2026-12-14 | Test sample: MusicBrainz's licence counts when the source states none |
| [0017](0017-sample-excludes-four-countries.md) | 2026-12-14 | Test sample: no albums from Russia, China, Iran or North Korea |
| [0018](0018-write-a-copy-then-swap.md) | 2026-12-14 | Changes are written to a copy, then swapped in |
| [0019](0019-password-at-first-start.md) | 2026-12-14 | The web page needs a password, set at first start |
| [0020](0020-screens-on-gexis-design.md) | 2026-12-14 | The screens build on Gexis Player's design system and work on every screen size |
| [0021](0021-sure-matches-wait-in-preview.md) | 2026-12-14 | Sure matches wait in the preview |
| [0022](0022-players-that-read-a-library.md) | 2026-12-15 | Each library lists the players that read it |
| [0023](0023-copies-follow-the-library-they-land-in.md) | 2026-12-15 | Clean copies follow the library they land in |
| [0024](0024-whole-app-design-approved.md) | 2026-12-15 | The whole-app design is approved, with review layout A |
| [0025](0025-previews-run-on-r2d2.md) | 2026-12-15 | Previews run on R2D2, started by Claude |
| [0026](0026-password-at-least-15-characters.md) | 2026-12-15 | The password is at least 15 characters |
| [0027](0027-login-lasts-until-log-out.md) | 2026-12-15 | A login lasts until the user logs out |
| [0028](0028-new-passwords-checked-for-breaches.md) | 2026-12-15 | New passwords are checked against Have I Been Pwned |
| [0029](0029-claude-merges-and-carries-on.md) | 2026-12-15 | Claude merges and carries on; George hears at each phase's end |

## Technical log (Claude)

One line per decision: date, what was decided, link to the pull request.

| Date | Decision | Pull request |
| --- | --- | --- |
| 2026-12-13 | Phases ordered by what cannot be added later, with fixed IDs, numbered acceptance criteria and numbered findings, as in Gexis Player | [#2](https://github.com/gcarstoiu/gexis-curator/pull/2) |
| 2026-12-13 | The curator has its own plugin contract rather than using beets' plugin system; a curator plugin may carry a beets metadata source | [#2](https://github.com/gcarstoiu/gexis-curator/pull/2) |
| 2026-12-13 | The curator's AcoustID source calls `/v2/lookup` itself, with the application and user keys as headers; pyacoustid's lookup is not used ([Finding 001](../findings/001-acoustid-user-keys.md)) | [#3](https://github.com/gcarstoiu/gexis-curator/pull/3) |
| 2026-12-14 | Test sample rules: where the Internet Archive item states a licence, it must be in the same free-culture family as MusicBrainz's; an item's License.txt counts as its statement; albums whose metadata states the licence are picked first; at most 2 albums per credited artist; no audiobooks; explicit titles and remixes of video-game music left out by hand ([Finding 002](../findings/002-test-sample.md)) | [#5](https://github.com/gcarstoiu/gexis-curator/pull/5) |
| 2026-12-14 | A matcher's pick is scored as expected, equivalent (another release with the same recordings in the same order), another edition (same release group) or wrong ([Finding 003](../findings/003-expected-answers.md)) | [#6](https://github.com/gcarstoiu/gexis-curator/pull/6) |
| 2026-12-14 | The answer key pairs each file with a track first (track tag, title, file name, or by hand), then compares lengths and titles, and checks the pair against AcoustID; sorted lists are no longer compared ([Finding 003](../findings/003-expected-answers.md)) | [#6](https://github.com/gcarstoiu/gexis-curator/pull/6) |
| 2026-12-14 | The prototype measures beets 2.15.0 as shipped (`musicbrainz` and `chroma`, empty configuration), with the project's AcoustID application key over HTTPS, and scores the same candidates again with the `data_source` penalty set to 0; whether each file is paired right is read from AcoustID ([Finding 004](../findings/004-beets-on-the-sample.md)) | [#7](https://github.com/gcarstoiu/gexis-curator/pull/7) |
| 2026-12-14 | The prototype spaces MusicBrainz requests at least 2 seconds apart, each reserving its slot under a lock because beets runs source plugins in threads; a request refused as busy is sent again every 30 seconds, up to 20 times, and one still refused is recorded with its album ([Finding 004](../findings/004-beets-on-the-sample.md)) | [#7](https://github.com/gcarstoiu/gexis-curator/pull/7) |
| 2026-12-14 | beets runs only in worker processes, one per library's settings, restarted when they change; workers propose and never write files, take a slot from the service before each outside request, and run with `raise_on_error` ([ARCHITECTURE.md](../ARCHITECTURE.md), section 1) | [#8](https://github.com/gcarstoiu/gexis-curator/pull/8) |
| 2026-12-14 | Jobs are kept in the service's own database and split into one-album units; one limiter per outside host in the service gives every request a slot, slows all workers on a refusal, and serves the user's own lookups first; no separate message broker ([ARCHITECTURE.md](../ARCHITECTURE.md), section 2) | [#8](https://github.com/gcarstoiu/gexis-curator/pull/8) |
| 2026-12-14 | One SQLite database, written only by the service, holds settings and keys, a file index, jobs, proposals with their evidence, and the undo record: the full tag set as mutagen reads it, images once per checksum, and the audio checksum, saved before any change; beets' library database is not used ([ARCHITECTURE.md](../ARCHITECTURE.md), section 3) | [#8](https://github.com/gcarstoiu/gexis-curator/pull/8) |
| 2026-12-14 | Web stack: an aiohttp service with a JSON API and live updates over a WebSocket, and screens in Svelte built with Vite; chosen because the service is a long-running program with a web front and aiohttp covers server, WebSocket and client in one package, and also matching Gexis Player; every request body checked against a schema; FastAPI and server-rendered htmx were not chosen ([ARCHITECTURE.md](../ARCHITECTURE.md), section 4) | [#8](https://github.com/gcarstoiu/gexis-curator/pull/8) |
| 2026-12-14 | One image from `python:3.14-slim` (Debian 13) with pinned packages, the built screens and Debian's `fpcalc`; amd64 first; `/config` for the database and undo images; runs as `PUID`/`PGID`, never root; a file whose owner can't be kept is left unchanged and reported ([ARCHITECTURE.md](../ARCHITECTURE.md), section 5) | [#8](https://github.com/gcarstoiu/gexis-curator/pull/8) |
| 2026-12-14 | Plugin contract version 0 (draft): a `plugin.json` manifest with contract version, licence, kinds, form, hosts and settings scoped globally or per library; `python` plugins run in workers, `container` plugins over HTTP; nine kinds; plugins propose and never write, and reach outside hosts only through the limiter ([PLUGIN-CONTRACT.md](../PLUGIN-CONTRACT.md)) | [#8](https://github.com/gcarstoiu/gexis-curator/pull/8) |
| 2026-12-14 | Licences of every chosen component checked against GPL-3.0-or-later: none incompatible, none AGPL; GPL-2.0-or-later parts (mutagen, Unidecode, Debian's FFmpeg) are used under GPL-3.0; the list is [THIRD-PARTY.md](../../THIRD-PARTY.md) | [#8](https://github.com/gcarstoiu/gexis-curator/pull/8) |
| 2026-12-15 | The screens are the approved design ported whole into Svelte 5, as in Gexis Player: every screen built, mock data from the design kept per screen, and each element not yet wired marked `data-unwired="<phase id>"` (`grep -rn data-unwired ui/src` lists them); mock-up-only parts are left out; fonts are bundled, so the page fetches nothing from elsewhere | [#10](https://github.com/gcarstoiu/gexis-curator/pull/10) |
| 2026-12-15 | The service reads `CURATOR_PORT` (default 8484), `CURATOR_CONFIG` and `CURATOR_UI`, refuses to run as root, and answers every path outside `/api/` with the screens; the image has no default `PUID` and `PGID`: started as root without them it stops with a message, and with them it drops to that user with `setpriv` | [#10](https://github.com/gcarstoiu/gexis-curator/pull/10) |
| 2026-12-15 | CI runs tier 0 (ruff, mypy strict, the SPDX check, svelte-check with warnings as errors) and tiers 1 and 2 (pytest) on every push and pull request; the image is built from digest-pinned bases, checked to start, answer and run as PUID and PGID, and kept 7 days as a run artifact for previews; a `v*` tag publishes it to GitHub's container registry | [#10](https://github.com/gcarstoiu/gexis-curator/pull/10) |
| 2026-12-15 | Each image build writes the licence list of what it holds (`/app/licences`) and stops on a licence outside the GPL-3.0-compatible list | [#10](https://github.com/gcarstoiu/gexis-curator/pull/10) |
| 2026-12-15 | Access: the password as `scrypt:N:r:p:salt:hash` in `/config/password` (mode 0600), at OWASP's minimum cost, one hash at a time; logins as SHA-256 hashes of random tokens in the database's `sessions` table; every `/api/` path but health, session, setup and login needs a login; the throttle counts wrong passwords for all browsers together, in memory; the service creates its files with umask 077 | [#11](https://github.com/gcarstoiu/gexis-curator/pull/11) |
| 2026-12-15 | The database is created and upgraded by numbered schema steps, recorded in SQLite's `user_version`; a database from a newer curator is refused rather than read | [#11](https://github.com/gcarstoiu/gexis-curator/pull/11) |
| 2026-12-15 | A preview is published on R2D2's one address on its network, found from the default route when it starts, never on 0.0.0.0: Docker's published ports bypass R2D2's input firewall, so the publish address is the only limit; `CURATOR_PREVIEW_ADDRESS=127.0.0.1` keeps a preview on R2D2 | [#10](https://github.com/gcarstoiu/gexis-curator/pull/10) |
| 2026-12-15 | Keys for outside services live in the database's `keys` table; the database and its `-wal` and `-shm` files are set to mode 0600 when it opens; the screens get only whether a key is set and its last four characters; a log filter replaces every known key with `[key]`; requests leave only through `outside.py`'s client, which carries the User-Agent, and a test enforces it | [#12](https://github.com/gcarstoiu/gexis-curator/pull/12) |
| 2026-12-15 | AcoustID user keys: a pasted key is kept once `user/link_status` answers `approved`; connecting uses `user/request_link`, with the screens asking every 3 seconds; a key waiting for approval stays in memory; a link is accepted only if it is an https page on acoustid.org | [#12](https://github.com/gcarstoiu/gexis-curator/pull/12) |
| 2026-12-15 | The AcoustID application key reaches the image as a build secret from the Actions secret `ACOUSTID_APP_KEY` (added by Claude on George's go-ahead, 15 December 2026) and is written to `/app/acoustid-app-key`; builds without the secret, such as pull requests from forks, leave it out; CI checks the file is there and the key isn't in the build history; `CURATOR_ACOUSTID_APP_KEY` overrides the file | [#12](https://github.com/gcarstoiu/gexis-curator/pull/12) |
| 2026-12-15 | The limiter keeps one lane per host: requests someone waits for go first; a refusal doubles the interval (at most 120 seconds) and honours `Retry-After`; other answers bring it a quarter of the way back, snapping to the published limit within 1%; hosts not listed get 1 second; the service's own requests pass through it as an aiohttp client middleware | [#13](https://github.com/gcarstoiu/gexis-curator/pull/13) |
| 2026-12-15 | Workers ask for turns over `multiprocessing.connection` on a Unix socket in a private temporary folder, with a fresh key per start and one connection per thread; jobs and units are database tables; a library's worker process (spawned) lives while the library has work; a unit in progress at a stop is done again at the next start | [#13](https://github.com/gcarstoiu/gexis-curator/pull/13) |
| 2026-12-15 | Plugins: each subfolder of the plugins folder (`/config/plugins` or `CURATOR_PLUGINS`) with a `plugin.json` is read on each listing and checked against contract 0; a failing one is listed with its reason; switches and setting values are database tables (schema 4) holding JSON; secret values are hidden from the log and shown by their last four characters; a plugin's hosts join the limiter at the lower of the two rates | [#14](https://github.com/gcarstoiu/gexis-curator/pull/14) |
| 2026-12-15 | `.cq-hint.cq-ok` and `.cq-hint.cq-warn` keep their colours: the hint's own colour had overridden them, so the design's warning notes showed grey | [#14](https://github.com/gcarstoiu/gexis-curator/pull/14) |
| 2026-12-15 | Changing the password: `POST /api/password` checks the current password first (a wrong one counts towards the shared wait, answered 403), then length, sameness and Pwned Passwords; it ends every login and starts one for this browser; the login middleware renews the cookie only when the handler didn't set it | [#15](https://github.com/gcarstoiu/gexis-curator/pull/15) |
| 2026-12-15 | Libraries come from the folders mounted into the container (`/proc/self/mountinfo`, or `CURATOR_FOLDERS`); an album is a folder; the index keeps size and modification time to find what changed; tags are read in workers with mediafile 0.18.0, the tag layer beets uses; the scheduler gained service-side hooks that give a unit its inputs and keep its results, since workers never open the database | [#16](https://github.com/gcarstoiu/gexis-curator/pull/16) |
