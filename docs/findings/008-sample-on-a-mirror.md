# Finding 008 — The test sample matched against a local MusicBrainz mirror

- **Date:** 2026-12-16
- **Phase:** `ph-mirror`, criterion 3; also `ph-matching`, criterion 5, and `ph-scale`, criterion 4
- **Question:** against George's own MusicBrainz mirror, how long does the curator take per album, how many requests does it send each service, and are the albums it chooses without asking still right?

## Method and scope

Run from R2D2 on 16 December 2026, 16:53 to 16:57 UTC, by `sample_mirror.py` through the service's API, on the code of pull request #48 (a worktree fixed at that commit).

- **The mirror:** MetaBrainz's musicbrainz-docker on George's Unraid server, reached over the home network; its address stays out of the repository. Its database import finished on 16 December 2026, 11:06 UTC. Its search indexes were loaded the same afternoon from MetaBrainz's prebuilt Solr archives, and warmed by one search before the run.
- **The sample:** a copy of the 76 freely licensed albums of [Finding 002](002-test-sample.md), scored against the expected answers of [Finding 003](003-expected-answers.md), as [Finding 004](004-beets-on-the-sample.md) scored beets' candidates.
- **The curator:** a fresh service on `127.0.0.1`, the mirror set in Settings → Services and keys, which checked a lookup and a search before saving it. Threshold 0.04 ([0007](../decisions/0007-auto-apply-threshold.md)). The curator's limiter gives a mirror no gap.
- **Left out:** AcoustID, since the curator has no user key yet; so "sure" here means the distance alone. The Cover Art Archive stayed on, as it is by default: the public one, at its own pace.

## What the run returned

**Checking the library:** 5 seconds for the 76 albums.

**Matching:** one pass, 16:53:48 to 16:57:26 UTC, 218 seconds for 76 albums: **2.9 seconds an album**. No album failed; no service refused a request.

| Requests | In all | An album |
| --- | --- | --- |
| The mirror | 446 | 5.9 |
| The Cover Art Archive (`coverartarchive.org`) | 30 | |
| The Internet Archive (`archive.org`, and the 27 image hosts it redirected to) | 29 + 29 | |

The Cover Art Archive is asked only for an album chosen without asking whose files don't all carry a cover. Its requests are in the 218 seconds; the run doesn't time them apart.

**What it chose:**

| | Albums | Right release | Another release counted right | Wrong |
| --- | --- | --- | --- | --- |
| Sure, waiting in the preview | 53 | 49 | 4 | 0 |
| Waiting in review (the top candidate) | 23 | 14 | 3 | 6 |

Against Finding 004's run (the public MusicBrainz, 14 December 2026), one album changed sides: *5 Minutes to Midnight* scored 0.0345 then and 0.0494 now, with a release counted as right at the top. Every other album chose the same way. Why its distance changed wasn't looked into; the two runs asked different copies of MusicBrainz, the public one on 14 December and the mirror's, imported on 16 December from a data dump whose date wasn't recorded.

## The estimate for 100,000 tracks

[Finding 007](007-library-scale.md) gave 14.5 seconds an album against the public MusicBrainz at one request every 2 seconds, 17.2 with AcoustID: about 50 hours for 12,500 albums, 60 with AcoustID.

Against this mirror, at 2.9 seconds an album with the Cover Art Archive's requests included, 12,500 albums take **about 10 hours**. With AcoustID's 2.7 seconds an album (Finding 007), about 19.5 hours. That is an extrapolation from 76 albums, of 8 files at the median; it assumes the mirror answers a large library as fast as it answered these.

## Not checked

- AcoustID with a user key, against the mirror.
- A library larger than the sample against the mirror, and the mirror under load from other programs.
- Keeping the mirror current: its database follows MusicBrainz by replication, but its search indexes don't. musicbrainz-docker's README says to rebuild them regularly or to set up live indexing.

## Conclusions

- A local mirror takes a match from about 14.5 to about 2.9 seconds an album: a first run of 100,000 tracks from days to an evening and a night.
- Every album the curator chose without asking was right, as in Finding 004: Phase 5's accuracy (criterion 5) holds, with one album fewer chosen without asking.
- The mirror answered every request; no album needed a second pass.
