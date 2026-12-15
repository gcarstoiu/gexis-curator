# Finding 007 — The curator at 100,000 tracks

- **Date:** 2026-12-15
- **Phase:** `ph-scale`, criteria 1 and 4
- **Question:** can a run over 100,000 tracks be paused, resumed and followed per service, and what limits its time? How long does the sample take against MusicBrainz, and what does that give for 100,000 tracks?

## Method and scope

Run on R2D2 on 15 December 2026, with [tools/scale](../../tools/scale), on the code of pull request #23.

- **The library:** 10,000 albums of 10 tracks, 100,000 MP3 files of 1 second of silence (823 MB), with made-up names, written in 29 seconds by `make_library.py`.
- **MusicBrainz:** a stand-in on `127.0.0.1` (`fake_mb.py`) answering beets' release search and release lookup for those albums, from one real search and one real release recorded from MusicBrainz as templates (two requests). The curator's limiter gave it no gap, so what is measured is the curator's own time, not MusicBrainz's. AcoustID and the Cover Art Archive were off.
- **The curator:** run in-process by `run_scale.py`, with its screens served on `127.0.0.1` for a headless Firefox to follow.

## What the runs returned

**Checking the library** (scan, then the health report): 100,000 files read in 59 seconds, 10,000 units, none failed; the report took 1 second.

**Matching, before and after this phase's changes,** 300 albums each:

| Code | Per album |
| --- | --- |
| As merged in Phase 7 | 0.647 s |
| With each album's work reading only that album from the index | 0.503 s |

Each album took one search and one release lookup from the stand-in; MusicBrainz itself returns up to five candidates, each looked up ([Finding 004](004-beets-on-the-sample.md): about 7 requests per album).

**What the screens ask for,** on 100,000 indexed files and 601 proposals:

| Request | Before | After |
| --- | --- | --- |
| The proposals list | 560 ms, 373 KB | 43 ms |
| The jobs list, with each service's progress | | 2 ms |
| The libraries | | 23 ms |

Before, the list read the whole index to name the albums and every proposal's full changes, about 20 KB each. While a job runs, the screens now ask for the proposals' counts every 2 seconds, and for the list only when it has changed and a page shows it.

**The database** at 1,209 proposals: 66 MB. A proposal's chosen changes take about 19.8 KB for 10 tracks, its candidates about 2.5 KB; at 10,000 albums that is about 225 MB of proposals.

## Not checked yet

- The full run of 10,000 albums with a pause and a restart (below, once it ends).
- The sample against MusicBrainz with this phase's counts per service (below, once Phase 5's accuracy run has ended, so the two don't share MusicBrainz's limit).
- AcoustID and the Cover Art Archive at this scale: the stand-in serves only MusicBrainz.
- Libraries on network storage, where reading 100,000 files may be slower than on R2D2's local disk.

## Conclusions

- The curator's own time is not what limits a run: 0.5 seconds per album of its own work, against about 14 seconds per album of MusicBrainz requests at the 2-second gap (7 requests).
- Lists of 10,000 albums need what each row shows kept with the row; reading every album's details to list them was the one cost that grew with the library twice over.
