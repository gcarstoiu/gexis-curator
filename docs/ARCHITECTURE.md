# Architecture

How the curator is built: the technical decisions of Phase 1 (`ph-architecture`), with the reasoning and the evidence for each. Each also has one line in the [technical log](decisions/README.md). What users see and how their files are written still need George's go-ahead ([CLAUDE.md](../CLAUDE.md)).

## 1. How beets runs: one worker process per library

**Decision.** The service is one long-running process. It holds the libraries, jobs, proposals, settings, the undo record and every limit on outside services. beets runs only in worker processes that the service starts:

- **One library per worker:** a worker is set up for one library's settings when it starts, loads beets and its plugins once, and runs that library's matching jobs.
- **Settings changes:** when a library's settings change, its worker is stopped and a new one started for the next job.
- **Workers only propose:** a worker returns candidates and proposed changes to the service as data. It never writes to a user's file. Changes are written once the user, or the threshold, approves them, with the undo record saved first (decision 3).
- **No direct requests:** a worker doesn't talk to an outside service on its own. Before each request it asks the service for a slot, so one limit per service holds across every library and job (decision 2).
- **beets stops on errors:** workers run beets with `raise_on_error` on, so a request that fails stops the step instead of silently dropping a source's candidates.
- **The curator scores on top of beets:** fingerprint evidence from the curator's own AcoustID source is checked against beets' candidates, because beets 2.15.0 ignores it.

**Why.** Checked in beets 2.15.0's code on 14 December 2026, and in [Finding 004](findings/004-beets-on-the-sample.md):

- beets has one global configuration per process (`beets/__init__.py`, line 51). Its matching reads it directly, for example the strong-match threshold.
- beets loads its plugins once per process and never again (`load_plugins`, `beets/plugins.py`, line 562).
- The list of metadata sources, the lookup of a source by name, and each source's `data_source` penalty are cached for the life of the process (`@cache`, `beets/metadata_plugins.py`, lines 47, 55 and 162). A changed setting wouldn't reliably take effect in a running process.
- Libraries have different settings ([0004](decisions/0004-library-mode-per-library.md)): mode, where copies go, naming, the players that read them ([0022](decisions/0022-players-that-read-a-library.md)), and which plugins are on. Copies that land in another library take that library's settings ([0023](decisions/0023-copies-follow-the-library-they-land-in.md)).
- When one request fails, beets drops all of that source's candidates and only logs an error. `raise_on_error` makes it stop instead (`maybe_handle_plugin_error`, `beets/metadata_plugins.py`, line 64).
- beets runs each source's candidate search in its own thread (`_yield_from_plugins`, line 80). So limits have to be enforced where the requests leave, not per call.
- In beets 2.15.0, AcoustID evidence doesn't change a candidate's distance, and loading a second source adds a penalty to every candidate (Finding 004).

**Not chosen:**

- **One process that switches beets' settings per job:** the caches above mean a switch wouldn't reliably take effect.
- **Calling beets' internals with settings passed in, without its configuration:** the matching functions read the global configuration themselves. Working round that means patching internals, while [0005](decisions/0005-build-on-beets.md) has the code use beets' current interfaces.

**As built in Phase 5:**

- A match job's unit is one album folder. The worker reads it with beets' `Item.from_path`, asks AcoustID for each file's recordings when the user has a key, and runs `tag_album` with beets' MusicBrainz source only, `raise_on_error` on (`matching.py`). It keeps the top 5 candidates: release, title, artist, year, country, label, format, track count, distance, each penalty's weight, and how many files AcoustID agrees on, with each file's pairing.
- **Sure** means the top candidate is within 0.04 and AcoustID agrees on every file it has a recording for: the rule Finding 004 tried on Phase 0's results. Without a user key no lookups are made, and distance decides. Everything else waits for review.
- For a sure or chosen release, the worker works out the changes in memory: beets applies the release to its own items, and the curator compares 16 fields before and after; the new path comes from the naming template; the Cover Art Archive is asked for a front cover when the album lacks one. Nothing is written.
- Every request the worker sends, beets' included, passes one hook on urllib3: it sets the curator's User-Agent, waits for the host's turn and reports the answer. A request beets still can't get answered after its own 6 retries fails the album, which the next match tries again.
- A pick or a pasted link runs on a second worker for the library (`<id>:you`), so it doesn't wait behind a long match.

**For users:** a changed library setting applies from that library's next job. Starting a worker took 0.18 seconds in each of three runs, and 58 MB of memory: importing beets 2.15.0 and loading its MusicBrainz plugin on R2D2 on 14 December 2026. Libraries can run jobs side by side, but they share MusicBrainz's single allowance, so together they finish no faster than one after the other. Phase 2's design of the job screen should show this.

## 2. The job queue and the limits on outside services

**Decision.**

- **Jobs live in the service's own database** (decision 3), not in a separate message broker.
  - A job is one run over one library, such as a scan, a match or an apply. It is split into units of one album.
  - Each unit's state is saved when the unit finishes. A paused or interrupted job carries on from the next unfinished album, including after a restart (M12; Phase 3, criterion 5).
- **One scheduler in the service** hands units to each library's worker, one unit at a time per worker. Pausing stops it handing out units; the unit in progress finishes.
- **One limiter per outside host, in the service.**
  - Every request, from a worker or from the service itself, first asks the limiter for a slot, and reports the answer back afterwards.
  - Workers ask over a local socket, using Python's standard library (`multiprocessing.connection`).
  - Inside a worker, the request is held where it leaves, below beets' threads, as the Phase 0 prototype did ([Finding 004](findings/004-beets-on-the-sample.md)).
- **The limits for the first release's services:**

  | Service | Limit | Source |
  | --- | --- | --- |
  | MusicBrainz | at most 1 request per second per IP, the published limit; Phase 0 used 2 seconds because Gexis Player shares the connection | [Rate limiting](https://musicbrainz.org/doc/MusicBrainz_API/Rate_Limiting), opened 14 December 2026; default 2 seconds ([SETTINGS.md](SETTINGS.md)) |
  | AcoustID | 3 requests per second per user key | [Web service](https://acoustid.org/webservice), opened 13 December 2026 ([Finding 001](findings/001-acoustid-user-keys.md)) |
  | Cover Art Archive, and the archive.org hosts its images are redirected to | 1 request per second per host, and slower on refusals | [API](https://musicbrainz.org/doc/Cover_Art_Archive/API), opened 14 December 2026: it states no limit ("currently no rate limiting rules"), but lists HTTP 503 for exceeded limits |
  | AcoustID's key methods, `user/request_link` and `user/link_status` | 1 request when a key is pasted or a link requested, then 1 every 3 seconds while a link waits | [Web service](https://acoustid.org/webservice), opened 15 December 2026: limited per IP address, no figure given |
  | Pwned Passwords ([0028](decisions/0028-new-passwords-checked-for-breaches.md)) | 1 request each time a password is set | [API v3](https://haveibeenpwned.com/API/v3), opened 15 December 2026: no authorisation required; no rate limit was found in the parts read |

- **A refused request slows everyone down.** A refusal (HTTP 503 or 429) widens that host's interval for every worker, honouring `Retry-After`, and the interval narrows again gradually. In Phase 0, MusicBrainz refused 2,271 requests in its busy periods; sending again at full speed only adds to them.
- **A request still refused after the retries fails its unit.** It never counts as an empty answer (decision 1). The album is marked as not matched because the service was busy, and is retried in a later pass (M13: skipped albums are retried, not forgotten).
- **Requests the user is waiting for go first.** A lookup from the review screen, such as a pasted MusicBrainz link, gets the next slot, ahead of background jobs.
- **Time left per service (M12)** is counted, not guessed. It is each remaining unit's expected requests per service times that service's current interval. In Phase 0 that was about 7 MusicBrainz requests per album and 1 AcoustID request per file. The figure is corrected by what the job has measured so far.

**Why.**

- MusicBrainz counts requests per IP address. Libraries and jobs therefore share one allowance, and only a limiter shared by all of them can keep to it.
- beets runs its sources' searches in threads (decision 1), so the limit is enforced where each request leaves.
- Phase 0 showed long busy periods on MusicBrainz, and showed beets dropping candidates silently when a request failed (Finding 004).
- A queue kept in the service's own database keeps the single image simple (M1).

**Not chosen:**

- **A separate broker,** such as Redis with Celery or RQ: another program to run, configure and update inside the one image, for a queue that one service can keep in its own database.
- **Each worker keeping its own limit:** workers for different libraries would together exceed the per-IP allowance.
- **A local proxy that enforces the limits:** over HTTPS, a forwarding proxy sees encrypted connections, each carrying many requests, not the requests themselves, unless it decrypts them.

**For users:**

- A paused or interrupted job carries on where it stopped.
- A busy service slows a job down rather than failing it. Albums that couldn't be matched because a service was busy are retried by themselves.
- The review screen stays responsive during a long job.
- The time left is shown per service. The screen is designed in Phase 2.

**As built in Phase 3** (criterion 5):

- `limits.py`: one lane per host, with the intervals in the table above; any other host, such as each archive.org image host, gets 1 second. A request someone waits for goes first. A refusal doubles the host's interval, up to 120 seconds, and honours `Retry-After` in either of its forms. Each answer that isn't a refusal brings the interval a quarter of the way back, and it snaps back to the published limit once within 1% of it.
- The service's own requests (Pwned Passwords, AcoustID's key methods) pass through the limiter as a client middleware of `outside.py`'s client, and count as requests someone waits for.
- `slots.py`: workers ask for a turn over a Unix socket in a folder only the service's user can open, with a key made fresh at each start. Each thread of a worker has its own connection, so a thread waiting for its turn holds up no other.
- `jobs.py` and `worker.py`: jobs and units are tables in the database (schema 3). A unit's result or error is saved when it finishes. One worker process per library is started for its job and stopped once that library has no more work. At a restart, a job still marked running carries on from its first unfinished unit; the unit that was in progress is done again. A failed unit fails alone, and the job carries on. Pausing and cancelling take effect after the unit in progress.
- The kinds of job come with the phases that need them, starting with the scan in Phase 4. Until then the job screens keep their mock data, marked for Phase 4. Time left per service is counted once real jobs run.

**As built in Phase 8:**

- Each worker's slot client counts the requests a unit asks for, per host, and sends them back with the unit's result; the scheduler adds them to the job's (`job_requests`, schema 10). Units are found by state through an index, so the next unit of a 10,000-album job is one lookup.
- The jobs list gives an unfinished job, per service: requests done, those left at the job's own average per album, the limiter's gap now, and the time left. A host that refused a request in the last 30 seconds is busy, with no time left given. The job's own time left comes from the pace of its last 20 albums.

## 3. Storage: settings, jobs, proposals and the undo record

**Decision.** One SQLite database, through Python's standard library (`sqlite3`), in the service's data folder.

- **One writer:** only the service writes to it. Workers send their results to the service and never open the database.
- **Readers don't block it:** pages being read use SQLite's write-ahead log.
- **What it holds:**
  - **Libraries and settings,** global and per library, including API keys (M14). Keys are never written to a log, never sent back to the browser in full, and the file is readable only by the service's user. Encrypting them with a key kept beside them would add little.
  - **An index of every file:** its path, size, modification time and the tags last read.
    - Later runs compare size and time to find new or changed files (M13).
    - The health report (M10) reads the index, not the disks.
  - **Jobs and their one-album units** (decision 2).
  - **Proposals** (M2, M6): for each album, these are kept, so the review screen can say why one candidate ranks above another:
    - the ranked candidates, each with its distance, each penalty and AcoustID's agreement, as Phase 0 recorded them
    - the chosen candidate
    - for each file, the proposed tag, artwork and path changes
  - **The undo record** (M3), saved and committed before a file is changed:
    - the file's path before the change, and after it
    - every tag the file carried, as the tag library underneath beets (mutagen) reads it, including tags the curator neither changes nor models
    - embedded images, stored once per distinct image, by checksum, in a folder beside the database, since an album's cover is usually in every track
    - a checksum of the audio data, so that undo can confirm the audio is unchanged (Phase 6, criterion 4)
- **Undo scope:** undo works per file, album, folder or job, including after a restart. How long undo records are kept is a setting: by default, until the user clears them ([SETTINGS.md](SETTINGS.md)).
- **beets' own library database isn't used.** Workers read the files directly, as the Phase 0 prototype did, and return data.
- **As built in Phase 4, part 1:**
  - A library is a folder mounted into the container. The service offers the mount points in `/proc/self/mountinfo`, apart from the root, the system's and its own `/config`; `CURATOR_FOLDERS` lists them instead, for running outside a container.
  - An album is a folder holding audio files. The index (`files`, schema 5) keeps each file's size, modification time, format, length, tags as mediafile names them, embedded images and any read error. `folders` keeps each folder's cover file, if it has one named cover, folder, front, album or albumart.
  - A scan walks the library in the service, reading listings and sizes only, forgets files that are gone, and queues the folders with new or changed files. When a folder's turn comes, the service gives the worker the names to read; the worker reads them with mediafile and returns the entries. Size and modification time decide what changed.
  - On the 76-album test sample on R2D2, 15 December 2026: the first scan read 772 files in 76 units in 1.5 seconds, none unreadable; the second read none. Every file's SHA-256, size and modification time were the same afterwards.
- **As built in Phase 4, part 2:** every check of a library is followed by a report job in the same library's turn. Its one unit gets the whole index and the switched-on `report_check` plugins, runs the curator's checks (`checks.py`) and then the plugins', and returns the report: the tiles' figures, one section per check, and how each album with a finding is named (its most common album and artist tags, else its folder). The latest 21 reports are kept (`reports`, schema 6), so a report can be compared with the one before.

- **As built in Phase 6:**
  - `writing.py` finds where each format keeps its audio and what surrounds it. A write copies the file, lets mediafile change the copy, compares the audio's SHA-256 and swaps the copy in. For Ogg, the audio is compared page by page without page numbers and checksums, because mutagen renumbers pages when a tag grows.
  - The undo record (`undo`, schema 8) is what a file had before and after its audio, byte for byte, with each image found whole in it kept once in `undo-images/`. Undo rebuilds the file around the audio it carries now. On the 13 generated test files, one per format mediafile 0.18.0 lists, undo gave every file back byte for byte.
  - Workers hand each record to the service over the slot socket and wait until it is kept, then make the change. Apply and undo are jobs in the library's queue, one album per unit. An album is checked whole first: its files' tags are as they were when matched, every file can be laid out, and no new name is taken. A failure half way puts back what was written.
- **As built in Phase 7:**
  - Each proposed file carries its artist credit, printed and as names, and the artist tags it has now. The artist and album artist changes are worked out from them with the forms the library's players take, in the worker when matching and in the service when the players change, so the preview follows a change of players without asking MusicBrainz again.
  - `several.py` reads and writes several values in those two tags with mutagen, per format; the stale check before applying reads every value.
- **As built in Phase 8:**
  - Each album's name and each proposal's summary are kept with their rows, so a list of 10,000 albums reads neither the whole index nor every file's changes; work on one album reads only that album.
  - A proposal keeps a checksum of its album's files as the index read them; a later match takes the album again only if it changed.

**Why.**

- One file and no server suits the single image (M1). Backing up means copying one folder. SQLite allows one writer alongside many readers.
- Undo has to cover the whole tag, not only the fields the curator changes. mediafile writes through mutagen, and saving as ID3v2.3 converts every frame of the tag (`update_to_v23`, called from `MediaFile.save`, `mediafile/__init__.py`, lines 260 to 266). Restoring only the changed fields wouldn't give the original back.
- Proposals keep the evidence because Phase 0 showed that distance alone misleads on some albums. The review screen needs the penalties and AcoustID's agreement to show why (M6).
- beets' library database has a schema owned by beets and nothing for proposals or undo. One store for everything keeps a single source of truth.

**Not chosen:**

- **PostgreSQL or another database server:** another program in the image.
- **Plain JSON files:** no transactions, so a stop in the middle of an update could lose a unit's state or an undo record.
- **A copy of every file before it is changed:** an exact undo, but it doubles the library's disk use.

**For users:**

- There is one data folder to back up.
- Undo works after restarts, for anything from one file to a whole job.
- Undo uses disk space for old tags and images. The sizes are measured in Phase 6. Records are kept until the user clears them, and the settings show how much space they use ([SETTINGS.md](SETTINGS.md)).

**How a file is written:** George decided on 14 December 2026 ([0018](decisions/0018-write-a-copy-then-swap.md)). The new tags are written into a copy, the audio is checked as unchanged, and the copy replaces the original in one step. Writing in place was not chosen. mutagen 1.48.1 rewrites the original file in place, moving the audio inside it when a tag grows or shrinks (`move_bytes`, `insert_bytes` and `delete_bytes`, `mutagen/_util.py`, lines 723 to 830), so a stop in the middle could damage it.

## 4. The web stack

**Decision.** The same stack as Gexis Player:

- **The service:** a Python program on [aiohttp](https://github.com/aio-libs/aiohttp). It serves a JSON API, live updates over a WebSocket, and the screens as static files.
  - The scheduler, the limiters and the socket the workers talk to (decisions 1 and 2) run as tasks in the same program.
- **The screens:** written in [Svelte](https://svelte.dev) and built with [Vite](https://vite.dev) when the image is built. The browser loads them once, and afterwards talks only to the JSON API.
  - Phase 2's approved designs are built in it.

Checked on PyPI and npm on 14 December 2026:

| Package | Latest version | Released | Licence |
| --- | --- | --- | --- |
| aiohttp | 3.14.5 | 2026-10-11 | Apache-2.0 and MIT; supports Python 3.10 to 3.14, with builds for 3.14 |
| svelte | 5.61.0 | 2026-12-13 | MIT |
| vite | 8.4.3 | 2026-12-14 | MIT |
| @sveltejs/vite-plugin-svelte | 7.3.3 | 2026-12-03 | MIT |

Versions are pinned when the code is written, in Phase 3, and upgraded on purpose. Step 7 of this phase checks each licence against GPL-3.0.

**Why.**

Weighed on what this service needs. George asked on 14 December 2026 whether the choice came from fit or from familiarity; the first version of this section led with familiarity.

- **The service is a long-running program with a web front, not a web application.** It runs the scheduler, the limiters, the workers' socket and the worker processes for as long as it is up (decisions 1 and 2).
  - With aiohttp, the program owns its event loop and serves the web pages from it.
  - FastAPI runs inside a separate server (uvicorn), which owns the process. Started with more than one server worker, it would start the scheduler more than once.
- **One package covers what the service needs:** a web server, WebSockets for live updates (job progress and time left per service, M12), and an HTTP client.
  - The client is needed to call `container` plugins (PLUGIN-CONTRACT.md) and for the service's own requests.
  - FastAPI 0.168.1 has no client. It requires Starlette, AnyIO, Pydantic, typing-inspection, annotated-doc and opentelemetry-api, and needs uvicorn to run (PyPI, 14 December 2026). aiohttp 3.14.5 requires 7 small packages.
- **What FastAPI does better:** it checks requests against declared models and documents the API automatically. The API's only client in the first release is the curator's own screens, so the documentation adds little yet.
  - The checking does matter, because the API approves changes to users' files. So every request body is checked against a declared schema before use, whatever the framework (Phase 3).
- **Svelte, on the screens' needs:**
  - It compiles to plain JavaScript with a small runtime, which keeps long lists light, such as a review queue or a 6,000-album library.
  - Its reactive state suits updates pushed over a WebSocket.
  - React's larger ecosystem of ready-made components doesn't outweigh that for screens this size.
- **Also, second:** it is Gexis Player's stack (its `ui/package.json` and `THIRD-PARTY.md`). Gexis Player builds its screens the same way from designs approved in Claude Design, so its build and preview routines carry over. That helps, but on its own it wouldn't decide the choice.

**Not chosen:**

- **FastAPI with uvicorn,** version 0.168.1, MIT. Its request checking and API documentation are real strengths. But it would put a long-running program inside a web server built for request handling, with more packages and no HTTP client. See the reasoning above.
- **Pages rendered on the server, with htmx:** less JavaScript tooling. But the review queue (comparing candidates, picking one, pasting a link) and live progress need more interaction than that gives easily, and none of the existing work uses it.
- **React:** a larger runtime, and no earlier work in these projects.

**Access** ([0019](decisions/0019-password-at-first-start.md), George, 14 December 2026). The first visit sets a password. After that, every page and API call needs a login, except the login itself and the health check.

- **The password** is kept only as a salted scrypt hash, from Python's standard library (`hashlib.scrypt`), in `/config/password`. Removing that file resets it. It is at least 15 characters ([0026](decisions/0026-password-at-least-15-characters.md)), and one found in Have I Been Pwned's Pwned Passwords is refused ([0028](decisions/0028-new-passwords-checked-for-breaches.md)).
  - The cost is OWASP's minimum for scrypt (Password Storage Cheat Sheet, read on 15 December 2026): N=2^17, r=8, p=1, about 128 MiB per hash. One hash took 0.24 seconds on R2D2, in each of three runs on 15 December 2026. Only one hash runs at a time.
- **A login gives a session cookie** that scripts on the page can't read and other sites can't send (`HttpOnly`, `SameSite=Strict`). It lasts until the user logs out ([0027](decisions/0027-login-lasts-until-log-out.md)): only a SHA-256 hash of its token is kept, in the database, and the cookie is renewed on each visit, because Chrome caps a cookie's life at 400 days.
- **Failed logins are slowed down,** to hold off guessing: from the fifth wrong password in a row, each try waits 30 seconds, for every browser together.
- **Changing the password** (Settings → Access) asks for the current one, counted with wrong logins, then applies first start's rules. It ends every other login and gives this browser a new one.
- **Request bodies** must be JSON with exactly the declared keys and types (`body.py`).
- **Keys for outside services** (Phase 3, criterion 3) are entered once and kept in the database's `keys` table, one per service.
  - The database and its `-wal` and `-shm` files are readable by the service's user only: mode 0600, set each time it opens.
  - The screens never get a key back in full, only whether one is set and its last four characters.
  - No key is logged. Every log record passes a filter that replaces any stored key, the application key and a key waiting for approval with `[key]`, tracebacks included. A test sends keys through every path and checks the log.
  - No key goes in a URL. AcoustID's keys travel in its `Acoustid-App-Key` and `Acoustid-User-Key` headers, as its page asks (read on 15 December 2026).
  - A pasted AcoustID user key is kept only once AcoustID's `user/link_status` answers `approved` for it; for a key it doesn't know, it answers `unknown`. Connecting uses `user/request_link` instead. Its answer holds a new key and an acoustid.org page where the user approves it. The screens ask every 3 seconds until the key is approved, declined or its time runs out. A key waiting for approval is held in memory only. Both methods were tried with the curator's application key on 15 December 2026.
  - The curator's own AcoustID application key ([0015](decisions/0015-acoustid-application-key.md)) ships in the image, as `/app/acoustid-app-key`. The build gets it from the repository's encrypted Actions secret `ACOUSTID_APP_KEY` as a build secret, so it stays out of Git and of the image's build history, and CI checks both. `CURATOR_ACOUSTID_APP_KEY` overrides it; previews pass it from R2D2's `.env`, which Git ignores.
- **Every outgoing request names the curator** in its User-Agent. Requests leave only through the one client `outside.py` makes, which carries it; a test fails if another module makes a client or imports another HTTP library.
- **The workers' socket** (decision 2) is local to the container and isn't reachable from the network.

**For users:** nothing changes in what they see; that is Phase 2's design. Screens load once and then update live, with job progress and review items appearing without a reload. Installing takes one extra step: setting the password.

## 5. The Docker image

**Decision.**

- **Where it's built:** one image, built on GitHub and published to GitHub's container registry (Phase 3).
- **Two build stages:**
  - The first builds the screens with Node (decision 4).
  - The final image is the official `python:3.14-slim` (Debian 13, "trixie"). It holds the service, beets 2.15.0 and the other Python packages at pinned versions, the built screens, and Chromaprint's `fpcalc` from Debian's `libchromaprint-tools` package. Node is not in the final image.
- **Architecture:** amd64 for the first release. The Python image also exists for arm64, so adding it later is a build setting plus a test run.
- **Folders:**
  - `/config` holds the database, the undo record's images and the logs. It is kept across updates, and it is the one folder to back up.
  - Each library's music folder is mounted by the user and chosen in the settings. A library cleaned in place needs write access to its folder. A clean-copy library can be mounted read-only, with a separate writable folder for the copy ([0004](decisions/0004-library-mode-per-library.md)).
- **Never root:** the service runs as the user and group given in the container's settings (`PUID` and `PGID`).
  - A changed file keeps the original's permissions ([0018](decisions/0018-write-a-copy-then-swap.md)).
  - A file whose owner the service can't keep is left unchanged, and the job report lists it with the reason. This happens when the file belongs to a user other than the service's.
- **One web port,** 8484 by default ([SETTINGS.md](SETTINGS.md)). Both port numbers can be changed in the container template:
  - the port the service listens on, through an environment variable
  - the host port it is mapped to

  On a network where the container gets its own address, such as Unraid's custom networks, there is no mapping, and the listening port is the one users open (George, 14 December 2026).
- **The service is the container's main process.** It starts and stops the workers. When the container stops, the album in progress is abandoned, and the job resumes from it at the next start (decision 2). Docker's health check asks the service for its status.

Checked on 14 December 2026:

- Docker Hub's `python:3.14-slim` was last updated on 11 December 2026, for amd64, arm64 and other architectures.
- Debian 13 packages `libchromaprint-tools` 1.5.1-7, which provides `fpcalc` (packages.debian.org).

**Why.**

- Python 3.14 is what Phase 0 measured on. beets 2.15.0 supports Python 3.11.5 up to, but not including, 3.16.
- The Debian variant is the official image's default, and Debian packages `fpcalc`.
  - Phase 0 used `fpcalc` 1.6.2, and the image has 1.5.1.
  - Phase 3 checks, offline, that both give the same fingerprints for the sample's 772 files. If they don't, `fpcalc` is built from Chromaprint's own release instead.
- **Not running as root:** the service changes users' files, so a bug in it shouldn't have root's reach over the system.
- **Keeping ownership:** [0018](decisions/0018-write-a-copy-then-swap.md) has a changed file keep its owner. When the service can't keep the owner, writing anyway would hand the file to another user, so the file is left alone and the job report shows why.
- **Node only for the build:** the image is smaller and has fewer packages to keep patched.

**Not chosen:**

- **Alpine Linux:** smaller, but it uses a different C library (musl), for which some Python packages are built differently, and the official image's default is Debian.
- **Running as root, as many images do:** handling ownership is simpler, but a bug would have full reach.
- **Separate containers for the service and the workers:** workers are processes of the same program, and M1 asks for a single install.

**For users:**

- Installing means one container, for example from an Unraid template.
- It needs four things set: the `/config` folder, each library's folder, the web port, and the user and group IDs.
- A file the service can't change without changing its owner is left alone and listed, with the reason, in the job report.
- The first release runs on amd64.

## 6. The plugin contract

Version 0, a draft, is in [PLUGIN-CONTRACT.md](PLUGIN-CONTRACT.md). It follows the approach in [DEVELOPMENT.md](DEVELOPMENT.md#plugins) and Gexis Player's contract:

- **Plugins propose and never write.** Their requests go through the service's limiter, to hosts they name in their manifest.
- **Two forms:** `python` runs in the workers; `container` is called over HTTP.
- **Nine kinds,** each derived from a built-in part of the first release where there is one.
- **Each source runs in beets without its `data_source` penalty,** and the curator weighs sources and evidence itself ([Finding 004](findings/004-beets-on-the-sample.md)).
