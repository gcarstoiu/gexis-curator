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
