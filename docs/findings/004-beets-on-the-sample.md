# Finding 004 — beets 2.15.0 on the test sample

- **Date:** 2026-12-14
- **Phase:** `ph-evidence`, criteria 4 and 5
- **Question:** run over the [test sample](../../tests/sample/README.md), how many requests does beets 2.15.0 send per album to each service? How accurate is it at distance 0.04 and at other thresholds, and how long does it take? Do its matching functions leave the files unchanged?

## Method and scope

Run on R2D2 on 14 December 2026, from 14:06 to 17:52, with [tools/prototype/match_sample.py](../../tools/prototype/match_sample.py).

**Software:**
- beets 2.15.0, with its `musicbrainz` and `chroma` plugins and an empty configuration
- pyacoustid 1.3.1 and Chromaprint's fpcalc 1.6.2
- Python 3.14.10

**For each of the 76 albums:**
- Read the files as beets items.
- Fingerprint each file and look it up in AcoustID through the `chroma` plugin. The lookup used the project's application key ([0015](../decisions/0015-acoustid-application-key.md)) over HTTPS.
- Call `tag_album`. For 45 of the first 46 albums, also call `tag_item` on the first track.
- Nothing was imported. Each file's SHA-1 checksum and modification time were compared before and after.

**Requests:**
- Every request that reached the network was logged with its album, step and answer.
- MusicBrainz requests were meant to be at least 2 seconds apart, because Gexis Player shares the connection. During the run this held only partly (see Time); beets' own limit of 1 request per second always applied.
- A request MusicBrainz refused as busy, after beets' own retries, was sent again every 30 seconds, up to 20 times (40 for the three albums run again).

**Scoring:**
- Each top candidate was judged against [answers.json](../../tests/sample/answers.json): the expected release or an equivalent counts as right ([Finding 003](003-expected-answers.md)).
- At each threshold, an album counts as applied when beets' recommendation is "strong". Every other album would go to review.
- The same candidates were also scored again with the `data_source` penalty set to 0. This needed no further requests.

**Pairing:** whether beets paired each file with the right track was read from AcoustID. On this sample, AcoustID's recording agrees with the answer key for every file (Finding 003). The `chroma` plugin keeps only AcoustID's best result, and only if it scores at least 0.5 and links a recording (`beetsplug/chroma.py`, from line 133). In this run, that left 6 files without one: 5 of 15 on *John Holowach – A Basement Of Broken Dreams* and 1 of 13 on *Dog Park Dissidents – The Pink and Black Album*.

**Changes during the run:**
- `tag_item` was dropped after album 46, so that the run spent time only on what a criterion asks for. One of the 46 was run again later without it.
- Three albums were run again after MusicBrainz refused some of their requests to the end (see below). Their first attempts are kept apart, and the figures below use the second attempts.
- After the run, the spacing was found to be unreliable when beets runs two lookups at once (see below). It was fixed and checked on two albums.

**Not checked:**
- **Other kinds of albums.** The sample is mostly netlabel releases; Finding 002 lists what it doesn't cover.
- **Other dates.** It was one run, on a day when MusicBrainz was very busy. Times on other days will differ.
- **The curator's own AcoustID lookups.** The user key that AcoustID requires from 1 January 2027 wasn't used. After that date, beets 2.15.0's lookups are refused ([Finding 001](001-acoustid-user-keys.md)).
- **Other beets settings,** apart from the `data_source` penalty.
- **Candidates below the top 5,** which were not recorded.

## What the checks returned

### Files (criterion 5)

All 772 files on all 76 albums had the same checksum and modification time after matching as before. `tag_album` and `tag_item` returned candidates without writing to any file.

### Requests per album (criterion 4)

| Service, step | Answered requests per album |
| --- | --- |
| AcoustID, fingerprint lookups | one per file: median 8, 4 to 60; 772 in all, none refused |
| MusicBrainz, `tag_album` | median 7, 3 to 10: 1 release search and a median of 6 release lookups |
| MusicBrainz, `tag_item` (45 tracks) | median 7 per track, 1 to 7: 1 recording search and up to 6 recording lookups |

- **Single tracks:** matching one track cost as many MusicBrainz requests as matching its whole album.
- **Refusals:** MusicBrainz answered 844 requests and refused 2,271 as busy, with HTTP 503. Of those, 1,839 carried the `X-RateLimit-Zone` "global" and 432 "search". Another 16 got no answer.
- **Busy rounds:** 37 albums needed at least one round of sending again, 283 rounds in all.
- **Dropped candidates:** in the first attempt, MusicBrainz refused one request to the end on 2 albums and every request on a third. When one of a source's requests fails, beets 2.15.0 drops all of that source's candidates and only logs an error (`maybe_handle_plugin_error` in `beets/metadata_plugins.py`; the `raise_on_error` setting, off by default, makes it stop instead). Two of the albums were left with 1 candidate instead of 5, and the third with none.

### Which release beets ranks first

- **75 of 76 right:** 67 expected, 8 equivalent.
- **The other one:** *Kellee Maize – Age of Feminine*, whose title tags name the wrong tracks (Finding 003). beets ranked another edition in the same release group first, at 0.2671, just ahead of the right release at 0.2683. AcoustID agreed with the right release on 9 of 11 files and with the pick on 4.
- **Distances:** without the `data_source` penalty, the top candidates' median distance was 0.0013. As shipped, it was 0.1229, and no album came below 0.1079.

### Applied without asking, by threshold

| Threshold | As shipped | Penalty set to 0 | Penalty set to 0, and AcoustID agrees on every file |
| --- | --- | --- | --- |
| 0.02 | 0 | 51, all right | 51, all right |
| **0.04** | **0** | **54, all right** | **54, all right** |
| 0.06 | 0 | 57, all right release | 56, all right |
| 0.08 | 0 | 62, all right release | 61, all right |
| 0.10 | 0 | 63, all right release | 62, all right |
| 0.15 | 53, all right | 69: 68 right release, 1 another edition | 67, all right |
| 0.20 | 63, all right | 70: 69 right release, 1 another edition | 68, all right |
| 0.25 | 67, all right | 70: 69 right release, 1 another edition | 68, all right |

- **The penalty:** beets adds `data_source` when more than one metadata source plugin is loaded and a file's data source differs from the candidate's. Untagged files have none. Loading `chroma` adds the second source, so every candidate gets the penalty. The `musicbrainz.data_source_mismatch_penalty` setting, 0.5 by default, removes it when set to 0 (`beets/metadata_plugins.py` and `beets/autotag/distance.py`).
- **The right release isn't always the right tags.** On the 75 albums where the right release came first, beets paired 739 of 755 files (those with an AcoustID recording) with the right track. Every file was right on 70 albums.
  - On 4 of the other 5, the files have no tags or placeholder titles. Their distance was over 0.5, so they would go to review.
  - The fifth is *.geom*, whose files 03 and 04 hold each other's audio. With the penalty set to 0 it scores 0.0495 and is applied from 0.06, so its two files would get each other's titles.
- **The last column:** this check is not in beets. It was tried offline on the recorded candidates. In beets 2.15.0, AcoustID's evidence doesn't affect the distance ([Finding 001](001-acoustid-user-keys.md)).

### Single tracks (`tag_item`, 45 first tracks)

- **43 right first.**
- **The two misses:**
  - *Vivaldi*: the title tags are shortened. The recommendation was "none", so it would go to review.
  - *Hydra feat. Stereorent – Improvisions*: every title tag reads "tmp". beets picked a recording titled ".tmp" by another artist. As shipped this scored 0.1488, applied from 0.15. With the penalty set to 0 it scored 0.0, applied at every threshold.
- **AcoustID:** it agreed with the top track in all 43 right cases and disagreed in both misses.

### Time

Times are measured per album, from reading the files to the last candidate.

| | Median per album | Longest |
| --- | --- | --- |
| Fingerprints and AcoustID | 2.6 s | 19.7 s |
| `tag_album` | 20.6 s | 693 s |
| `tag_item`, one track | 11.9 s | 100 s |
| The 31 albums with no refused request: `tag_album` | 10.5 s | 12.8 s |

- **Busy periods:** 37 albums waited out MusicBrainz's busy periods, so their times measure MusicBrainz's load more than beets.
- **Threads:** beets 2.15.0 runs each source plugin's candidate search in its own thread (`_yield_from_plugins` in `beets/metadata_plugins.py`). Here those are MusicBrainz and `chroma`, and `chroma`'s lookups also go to MusicBrainz.
- **The spacing during the run:** it wasn't thread-safe, so two requests could go out less than 2 seconds apart. They still went through beets' own MusicBrainz limiter, which allows 1 request per second and is shared by both plugins. So the run's times are faster than a strict 2-second spacing would allow.
- **After the fix:** a run of 2 albums sent 25 MusicBrainz requests, at least 2.0 seconds apart, none refused. `tag_album` took 12.2 s for 7 requests and 6.6 s for 4.

## Conclusions

1. **Criterion 5:** `tag_album` and `tag_item` return candidates without touching the files. The preview (M2) can be built on them.
2. **beets as shipped can't follow [0007](../decisions/0007-auto-apply-threshold.md).** With AcoustID loaded, it applies nothing at 0.04 on this sample. The `data_source` penalty alone keeps every candidate above 0.1. With the penalty set to 0, beets applies 54 of 76 albums at 0.04. All 54 have the right release, and every file AcoustID could check was paired with the right track. On one of them, 5 of 15 files got no AcoustID recording in this run.
3. **Above 0.04, distance alone starts to go wrong in ways fingerprints would catch:** a right release with two files swapped from 0.06, and another edition from 0.15. On the single tracks, a junk title matched a stranger's recording at a distance of 0.0. In each case AcoustID disagreed. With the requirement that AcoustID agrees on every file, every applied album was right up to 0.25 on this sample. That figure was tried offline. beets 2.15.0 doesn't use the evidence, so the curator would have to add it. How is a Phase 1 decision, and the threshold stays George's (0007).
4. **A refused request has to count as a failure, not an empty answer.** beets drops all of a source's candidates when one request fails, and says so only in its log. The curator's job queue needs to retry such requests, or mark the album as not matched, rather than act on what's left.
5. **Cost and time:**
   - AcoustID costs 1 request per file.
   - MusicBrainz costs about 7 requests per album for `tag_album`, and as many again per track for `tag_item`.
   - At the 2-second spacing, that is about 2 seconds per request, so roughly 15 seconds per album with fingerprinting. That excludes MusicBrainz's busy periods, which on this day decided the time.
   - Phase 8's estimate for 100,000 tracks can start from these request counts.
