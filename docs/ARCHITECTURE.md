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
