# Finding 007 — The curator at 100,000 tracks

- **Date:** 2026-12-15
- **Phase:** `ph-scale`, criteria 1 and 4
- **Question:** can a run over 100,000 tracks be paused, resumed and followed per service, and what limits its time? What does the time measured on the sample give for 100,000 tracks?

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

**The full run.** One match job took the 9,399 albums left (601 were matched in the runs above), from 19:14:19 to 20:33:54 UTC: 79.6 minutes, with a pause, a restart and two spells of refusals inside it. It asked the stand-in 18,822 times, about 2 per album. Of the 10,000 albums, 9,998 were sure; the 2 that failed were refused in the spells below.

- **Pause:** paused at 4,700 albums; the album in progress finished (4,701), and in the next 10 seconds nothing more was handed out. Resumed, it carried on to the end.
- **Restart:** the service was stopped at 228 albums and started again; the job carried on from its next album, with no new job. After the restart the job did 9,170 albums in 4,631 seconds, 0.505 seconds each.
- **Refusals:** for about 25 seconds the stand-in answered every request with HTTP 503. The first build showed no change on the Jobs page, because a host with no gap kept no gap when refused; the curator now counts a host as busy for 30 seconds after a refusal, and the page showed "slowed down", the reason, and "unknown" as the service's time left.
- **The screens** at 10,000 proposals: the proposals list 235 ms (6.2 MB), its counts alone 59 ms (110 bytes), the jobs list 2 ms. Planning a later match took 232 ms and took only the 2 failed albums.

**The database** at 10,000 proposals and 100,000 files: 285 MB. A proposal's chosen changes take about 19.8 KB for 10 tracks, its candidates about 2.5 KB.

## The estimate for 100,000 tracks

From Phase 0's run on the sample ([Finding 004](004-beets-on-the-sample.md)): a median of 7 MusicBrainz requests per album, one AcoustID lookup per file, a median of 8 files per album. With this phase's 0.5 seconds of the curator's own time per album, and the limits as set (MusicBrainz every 2 seconds, AcoustID 3 a second):

| Per album | |
| --- | --- |
| AcoustID: 8 lookups at 3 a second | 2.7 s |
| MusicBrainz: 7 requests at 2 seconds | 14 s |
| The curator's own work | 0.5 s |
| In all, one after the other | 17.2 s |

At 8 tracks an album, 100,000 tracks are 12,500 albums: about 60 hours, or 50 without AcoustID, while MusicBrainz isn't refusing. Every busy spell adds to that: on Finding 004's day, MusicBrainz refused 2,271 requests and answered 844.

This is more than the 18.3 hours that decision 0008 gave as an upper bound for MusicBrainz alone; that figure came from request counts read in the code during planning, before anything was measured.

## Not checked yet

- The sample against the public MusicBrainz with this phase's counts per service: started on 15 December 2026, while MusicBrainz was refusing most requests (the curator's gap stood at 30 seconds), and not finished. The sample was timed against a local mirror instead on 16 December 2026 ([Finding 008](008-sample-on-a-mirror.md)).
- AcoustID and the Cover Art Archive at this scale: the stand-in serves only MusicBrainz.
- Libraries on network storage, where reading 100,000 files may be slower than on R2D2's local disk.

## Conclusions

- A run of 100,000 tracks can be paused, resumed and restarted, and shows each service's progress, as criterion 1 asks.
- The curator's own time is not what limits a run: 0.5 seconds per album of its own work, against about 14 seconds of MusicBrainz requests at the 2-second gap. A first run of 100,000 tracks takes days, not hours, against the public MusicBrainz; a local copy (S10) is what would change that.
- Lists of 10,000 albums need what each row shows kept with the row; reading every album's details to list them was the cost that grew with the library twice over.
