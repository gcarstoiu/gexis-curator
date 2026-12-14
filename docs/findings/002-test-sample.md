# Finding 002 — A freely licensed test sample

- **Date:** 2026-12-14
- **Phase:** `ph-evidence`, criterion 2
- **Question:** can about 100 freely licensed albums be found that are in MusicBrainz, have AcoustID fingerprints on every track, and can be downloaded without an account?

## Method and scope

Run on 13 and 14 December 2026 with the scripts in [tools/sample](../../tools/sample):

1. `collect_candidates.py` looked up 20 licence addresses in MusicBrainz: CC0 1.0, Public Domain Mark 1.0, and CC BY and CC BY-SA 2.0, 2.5, 3.0 and 4.0, each with `https://` and `http://`. It kept the releases MusicBrainz links to one of them as their licence. For each release, it read the recordings and links. A release qualified if it had a "download for free" link to an Internet Archive item, and AcoustID's `/v2/track/list_by_mbid` returned at least one fingerprint for every recording. MusicBrainz was asked once every 2 seconds, because Gexis Player uses the same connection. AcoustID was asked with the project's application key ([0015](../decisions/0015-acoustid-application-key.md)).
2. `check_archive.py` read each qualifying item through the Internet Archive's [metadata API](https://archive.org/developers/md-read.html), once a second, with the User-Agent its [page for automated tools](https://archive.org/developers/bots.html) asks for. An item passed if one audio format had as many files as the release has tracks, with lengths within 3 seconds of MusicBrainz once both lists are sorted. It also recorded the licence the item states.
3. `select_sample.py` picked the sample by fixed rules and a fixed random seed.

Only free-culture licences were searched. Non-commercial and no-derivatives licences were left out, as the cautious reading of [0011](../decisions/0011-test-data-freely-licensed-only.md).

Not checked:

- Country-specific licence addresses, such as `/licenses/by-sa/3.0/us/`. Of eight tried by hand, six are in MusicBrainz, with 2 to 29 releases each and 61 in all. They were not collected.
- CC BY 1.0, CC BY-SA 1.0 and other free licences, such as the Free Art License.
- Download sources other than the Internet Archive.
- Items that hold only a ZIP archive (6), which can't be checked without downloading them.
- Releases with fewer than 4 tracks (410 that qualified).
- The tags inside the files, which are known only after downloading. The prototype records them (criterion 4).
- Whether another MusicBrainz release also fits an album's files. That is criterion 3.

## What the checks returned

| Step | Releases |
| --- | ---: |
| Linked in MusicBrainz to one of the 20 licence addresses | 16,823 |
| With a "download for free" link to an Internet Archive item | 805 |
| …and a fingerprint for every recording | 707 |
| …and at least 4 tracks | 297 |
| The item holds the album: as many audio files as tracks, lengths within 3 seconds | 250 |
| …and the item states a licence of the same family as MusicBrainz | 202 |
| Eligible, after the exclusions below | 150 |
| Picked, at most 2 per credited artist | **76** |

- **Run:** the collection took about 9.5 hours, overnight. MusicBrainz or AcoustID refused 89 requests (HTTP 429 or 503), and every one succeeded on retry. On the morning of 14 December, MusicBrainz also answered several single lookups with "currently busy".
- **Failed the archive check (47 of 297):** a different number of files (13); the item states a non-free licence (10); lengths differ (8); ZIP only (6); item not found (6); no audio files (4).
- **Licences:** for 10 of the 297 items, the archive states a non-commercial or no-derivatives licence where MusicBrainz records a free-culture one (BY-NC-ND 6, BY-NC-SA 3, BY-ND 1). Of the 250 items that hold the album, 45 state no licence, and 3 state a different family (CC0 against the Public Domain Mark twice; BY-SA against BY once).
- **Exclusions between 202 and 150:** 3 releases share an Internet Archive item with another release; 4 have no usable files; 4 are over 1 GB; 25 are marked Audiobook in MusicBrainz; and 16 were left out by hand. Of those 16, 12 have sexual or obscene titles or artist names, which don't belong in a public repository. The other 4 are remixes of video-game music, whose compositions the remixers' licence can't cover. Their IDs are in `select_sample.py`.
- **Concentration:** before the hand exclusions, one artist accounted for 66 of the 166 eligible albums, and another for 14.
- **Multi-disc:** 3 of the 805 releases with an Internet Archive download have more than one disc. None passed. One is a single 89-minute file for 32 tracks, one is ZIP only, and one is a 23-disc set of 2,551 tracks, 2,548 of them without fingerprints.

**The proposed sample:** [tests/sample](../../tests/sample/README.md).

| | |
| --- | --- |
| Albums, tracks, size | 76 albums, 765 tracks (4 to 60 per album, median 8), 9.7 GB |
| Credited artists | 59, plus 9 albums credited to Various Artists (3 marked Compilation in MusicBrainz) |
| Files | MP3 57 (53 as uploaded, 4 the archive's copies of WAVE uploads), FLAC 10, FLAC 24-bit 4, Ogg Vorbis 5 |
| Licences, as the archive states them | CC BY 40, CC BY-SA 32, CC0 4 |
| Release type in MusicBrainz | Album 62, EP 13, not set 1 |
| Release country in MusicBrainz | Worldwide 67, United States 3, Europe 1, Germany 1, Luxembourg 1, not set 3 |
| Release dates | 1990s 1, 2000s 40, 2010s 28, 2020s 6, none 1 |
| Names outside ASCII | 7 (accents, Cyrillic, Japanese) |
| Multi-disc | none |

## Conclusions

1. Under these rules the sample has 76 albums, not about 100. Every rule was applied, and every eligible album up to the per-artist cap was taken, so 76 is the most these rules allow from this source. Reaching 100 means loosening a rule: 3 albums per artist; trusting MusicBrainz's licence when the archive states none; or allowing tracks without fingerprints. The first weakens how varied the sample is. The second relies on a licence statement that the archive contradicted for 10 of 297 items. The third weakens the fingerprint test (M5).
2. The sample is mostly netlabel releases: digital, released worldwide, from the 2000s and 2010s. The accuracy the prototype measures applies to albums like these. It says nothing about multi-disc sets, CD rips of commercial albums or large classical sets. [0011](../decisions/0011-test-data-freely-licensed-only.md) already notes that the tests don't cover real-library messiness.
3. Multi-disc matching can't be measured with this source. It needs another source of test data.
4. MusicBrainz's licence link doesn't always match what the download source states, so the sample records the archive's statement and keeps only albums where both agree.
5. Without the per-artist cap, one artist would make up about a third of the sample, and the accuracy figure would largely measure that artist's uploads.
