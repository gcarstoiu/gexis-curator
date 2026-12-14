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
- Libraries have different settings ([0004](decisions/0004-library-mode-per-library.md)): mode, naming, player profile, and which plugins are on.
- When one request fails, beets drops all of that source's candidates and only logs an error. `raise_on_error` makes it stop instead (`maybe_handle_plugin_error`, `beets/metadata_plugins.py`, line 64).
- beets runs each source's candidate search in its own thread (`_yield_from_plugins`, line 80). So limits have to be enforced where the requests leave, not per call.
- In beets 2.15.0, AcoustID evidence doesn't change a candidate's distance, and loading a second source adds a penalty to every candidate (Finding 004).

**Not chosen:**

- **One process that switches beets' settings per job:** the caches above mean a switch wouldn't reliably take effect.
- **Calling beets' internals with settings passed in, without its configuration:** the matching functions read the global configuration themselves. Working round that means patching internals, while [0005](decisions/0005-build-on-beets.md) has the code use beets' current interfaces.

**For users:** a changed library setting applies from that library's next job. Starting a worker took 0.18 seconds in each of three runs, and 58 MB of memory: importing beets 2.15.0 and loading its MusicBrainz plugin on R2D2 on 14 December 2026. Libraries can run jobs side by side, but they share MusicBrainz's single allowance, so together they finish no faster than one after the other. Phase 2's design of the job screen should show this.

## 2. The job queue and the limits on outside services

**Decision.**

- **Jobs live in the service's own database** (decision 3), not in a separate message broker.
  - A job is one run over one library, such as a scan, a match or an apply. It is split into units of one album.
  - Each unit's state is saved when the unit finishes. A paused or interrupted job carries on from the next unfinished album, including after a restart (M12; Phase 3, criterion 4).
- **One scheduler in the service** hands units to each library's worker, one unit at a time per worker. Pausing stops it handing out units; the unit in progress finishes.
- **One limiter per outside host, in the service.**
  - Every request, from a worker or from the service itself, first asks the limiter for a slot, and reports the answer back afterwards.
  - Workers ask over a local socket, using Python's standard library (`multiprocessing.connection`).
  - Inside a worker, the request is held where it leaves, below beets' threads, as the Phase 0 prototype did ([Finding 004](findings/004-beets-on-the-sample.md)).
- **The limits for the first release's services:**

  | Service | Limit | Source |
  | --- | --- | --- |
  | MusicBrainz | at most 1 request per second per IP, the published limit; Phase 0 used 2 seconds because Gexis Player shares the connection | [Rate limiting](https://musicbrainz.org/doc/MusicBrainz_API/Rate_Limiting), opened 14 December 2026; the default goes to the settings inventory |
  | AcoustID | 3 requests per second per user key | [Web service](https://acoustid.org/webservice), opened 13 December 2026 ([Finding 001](findings/001-acoustid-user-keys.md)) |
  | Cover Art Archive, and the archive.org hosts its images are redirected to | 1 request per second per host, and slower on refusals | [API](https://musicbrainz.org/doc/Cover_Art_Archive/API), opened 14 December 2026: it states no limit ("currently no rate limiting rules"), but lists HTTP 503 for exceeded limits |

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
- **Undo scope:** undo works per file, album, folder or job, including after a restart. How long undo records are kept is a setting, and its default goes to George with the settings inventory.
- **beets' own library database isn't used.** Workers read the files directly, as the Phase 0 prototype did, and return data.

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
- Undo uses disk space for old tags and images. The sizes are measured in Phase 6. How long records are kept is a default George decides.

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

- **The same stack as Gexis Player** (its `ui/package.json` and `THIRD-PARTY.md`), whose interface is built the same way from designs approved in Claude Design. Its build and preview routines, and the lessons from them, carry over.
- **One asyncio program:** aiohttp runs the web server, the WebSocket and the background tasks together. That suits a scheduler and limiters that live inside the service.
- **Live updates:** job progress and the time left per service (M12) are pushed as they change, so pages don't need reloading.
- **One API for everything:** the screens use only the JSON API, so tests and later plugins use the same interface.

**Not chosen:**

- **FastAPI with uvicorn,** version 0.168.0, MIT. It is widely used and documents its API automatically, but it would be a second stack beside Gexis Player's, with more dependencies, for no gain this service needs.
- **Pages rendered on the server, with htmx:** less JavaScript tooling. But the review queue (comparing candidates, picking one, pasting a link) and live progress need more interaction than that gives easily, and none of the existing work uses it.
- **React:** a larger runtime, and no earlier work in these projects.

**For users:** nothing changes in what they see; that is Phase 2's design. Screens load once and then update live, with job progress and review items appearing without a reload.
