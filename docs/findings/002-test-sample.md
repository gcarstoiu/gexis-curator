# Finding 002 — A freely licensed test sample

- **Date:** 2026-12-14
- **Phase:** `ph-evidence`, criterion 2
- **Question:** can about 100 freely licensed albums be found that are in MusicBrainz, have AcoustID fingerprints on every track, and can be downloaded without an account?

## Method and scope

Run on 13 and 14 December 2026 with the scripts in [tools/sample](../../tools/sample):

1. `collect_candidates.py` looked up 20 licence addresses in MusicBrainz: CC0 1.0, Public Domain Mark 1.0, and CC BY and CC BY-SA 2.0, 2.5, 3.0 and 4.0, each with `https://` and `http://`. It kept the releases MusicBrainz links to one of them as their licence. For each release, it read the recordings and links. A release qualified if it had a "download for free" link to an Internet Archive item, and AcoustID's `/v2/track/list_by_mbid` returned at least one fingerprint for every recording. MusicBrainz was asked once every 2 seconds, because Gexis Player uses the same connection. AcoustID was asked with the project's application key ([0015](../decisions/0015-acoustid-application-key.md)).
2. `check_archive.py` read each qualifying item through the Internet Archive's [metadata API](https://archive.org/developers/md-read.html), once a second, with the User-Agent its [page for automated tools](https://archive.org/developers/bots.html) asks for. An item passed if one audio format had as many files as the release has tracks, with lengths within 3 seconds of MusicBrainz once both lists are sorted. It also recorded the licence the item's metadata states, and, where that states none, the licence addresses in the item's License.txt, if it has one.
3. `select_sample.py` picked the sample by fixed rules and a fixed random seed.
4. For [0017](../decisions/0017-sample-excludes-four-countries.md), the 89 picked releases were looked up in MusicBrainz again. Each credited artist (on the album and on every track) and each label was placed in a country, walking up from cities and regions. The archive items' descriptions were also searched for the four countries, their main cities, and Cyrillic and Chinese script.

Only free-culture licences were searched. Non-commercial and no-derivatives licences were left out, as the cautious reading of [0011](../decisions/0011-test-data-freely-licensed-only.md).

Not checked:

- Country-specific licence addresses, such as `/licenses/by-sa/3.0/us/`. Of eight tried by hand, six are in MusicBrainz, with 2 to 29 releases each and 61 in all. They were not collected.
- CC BY 1.0, CC BY-SA 1.0 and other free licences, such as the Free Art License.
- Download sources other than the Internet Archive.
- Items that hold only a ZIP archive (6), which can't be checked without downloading them.
- Releases with fewer than 4 tracks (410 that qualified).
- The tags inside the files, which are known only after downloading. The prototype records them (criterion 4).
- Whether another MusicBrainz release also fits an album's files. That is criterion 3.
- Where the artists come from on the 32 kept albums whose artists MusicBrainz places nowhere. For these, only the label and the archive description were checked.
- Whether Zhang Li and Quinn McCarthy are other names of Tom Fahy. MusicBrainz records no link, and Discogs' API needs an account token, which was not used.

## What the checks returned

| Step | Releases |
| --- | ---: |
| Linked in MusicBrainz to one of the 20 licence addresses | 16,823 |
| With a "download for free" link to an Internet Archive item | 805 |
| …and a fingerprint for every recording | 707 |
| …and at least 4 tracks | 297 |
| The item holds the album: as many audio files as tracks, lengths within 3 seconds | 250 |
| …and the item states a licence of the same family as MusicBrainz | 202 |
| …or states none, accepted under [0016](../decisions/0016-sample-licence-from-musicbrainz.md) | +45 = 247 |
| Eligible, after the exclusions below | 185 |
| Picked, at most 2 per credited artist | 89 |
| Removed under [0017](../decisions/0017-sample-excludes-four-countries.md): from Russia, China, Iran or North Korea | −13 = **76** |

- **Run:** the collection took about 9.5 hours, overnight. MusicBrainz or AcoustID refused 89 requests (HTTP 429 or 503), and every one succeeded on retry. On the morning of 14 December, MusicBrainz also answered several single lookups with "currently busy".
- **Failed the archive check (47 of 297):** a different number of files (13); the item states a non-free licence (10); lengths differ (8); ZIP only (6); item not found (6); no audio files (4).
- **Licences:** for 10 of the 297 items, the archive states a non-commercial or no-derivatives licence where MusicBrainz records a free-culture one (BY-NC-ND 6, BY-NC-SA 3, BY-ND 1). Of the 250 items that hold the album, 45 state no licence in their metadata, and 3 state a different family (CC0 against the Public Domain Mark twice; BY-SA against BY once). 8 of the 45 have a License.txt, and each states the same licence as MusicBrainz for every track (CC BY-SA 3.0 each time).
- **Exclusions between 247 and 185:** 7 releases share an Internet Archive item with another release; 10 have no usable files; 4 are over 1 GB; 25 are marked Audiobook in MusicBrainz; and 16 were left out by hand. Of those 16, 12 have sexual or obscene titles or artist names, which don't belong in a public repository. The other 4 are remixes of video-game music, whose compositions the remixers' licence can't cover. Their IDs are in `select_sample.py`.
- **Concentration:** under the stricter licence rule and before the hand exclusions, one artist accounted for 66 of 166 eligible albums, and another for 14.
- **Countries ([0017](../decisions/0017-sample-excludes-four-countries.md)):** 13 albums removed, all with a Russian link. 6 have an artist MusicBrainz places in Russia; one of them is a compilation on a Polish label with 1 Russian artist among 12. 3 are on a Russian label, one of them by a Belgian artist. 3 are by Lena Selyanina, whom MusicBrainz places in Finland (born in Russia) and the archive calls Russian. 1 is credited "Russia / Ukraine" in its description. George decided the borderline cases. No album was linked to China, Iran or North Korea. Of the 76 kept, 32 have no artist country in MusicBrainz. None of their labels is in the four countries, and none of their descriptions mentions them.
- **Multi-disc:** 3 of the 805 releases with an Internet Archive download have more than one disc. None passed. One is a single 89-minute file for 32 tracks, one is ZIP only, and one is a 23-disc set of 2,551 tracks, 2,548 of them without fingerprints.

**The proposed sample:** [tests/sample](../../tests/sample/README.md).

| | |
| --- | --- |
| Albums, tracks, size | 76 albums, 772 tracks (4 to 60 per album, median 8), 9.5 GB |
| Credited artists | 60, plus 8 albums credited to Various Artists (2 marked Compilation in MusicBrainz) |
| Artists' countries in MusicBrainz | 18 countries, most often the United States, Germany, the United Kingdom and Finland; no artist country on 32 albums |
| Files | MP3 56 (53 as uploaded, 3 the archive's copies of WAVE uploads), FLAC 10, FLAC 24-bit 4, Ogg Vorbis 6 |
| Licences | CC BY 34, CC BY-SA 39, CC0 3 |
| Who states the licence | The archive item's metadata and MusicBrainz 63; MusicBrainz and the item's License.txt 8; MusicBrainz only 5 |
| Release type in MusicBrainz | Album 63, EP 12, not set 1 |
| Release country in MusicBrainz | Worldwide 69, United States 3, Europe 1, Germany 1, not set 2 |
| Release dates | 1990s 3, 2000s 43, 2010s 23, 2020s 6, none 1 |
| Names outside ASCII | 7 (accents, Greek, Japanese, symbols) |
| Multi-disc | none |

## Conclusions

1. Under the strict rules (the archive item and MusicBrainz both state the licence, and at most 2 albums per artist), this source gives 76 albums, not about 100. Every eligible album up to the per-artist cap was taken, so 76 is the most those rules allow. Reaching more meant loosening a rule. The options were 3 albums per artist (81), trusting MusicBrainz's licence when the archive states none (89), or both (95); allowing tracks without fingerprints was a fourth. George chose to trust MusicBrainz ([0016](../decisions/0016-sample-licence-from-musicbrainz.md)), which added 13 albums to make 89. For 8 of those 13, the item's License.txt states the same licence; 5 rest on MusicBrainz alone, whose licence the archive contradicted for 10 of 297 items. George then had the albums from Russia, China, Iran or North Korea taken out ([0017](../decisions/0017-sample-excludes-four-countries.md)), leaving 76.
2. The sample is mostly netlabel releases: digital, released worldwide, from the 2000s and 2010s. The accuracy the prototype measures applies to albums like these. It says nothing about multi-disc sets, CD rips of commercial albums or large classical sets. [0011](../decisions/0011-test-data-freely-licensed-only.md) already notes that the tests don't cover real-library messiness.
3. Multi-disc matching can't be measured with this source. It needs another source of test data.
4. MusicBrainz's licence link doesn't always match what the download source states. So where the archive states a licence, only albums where both agree are kept, and the list records who states each album's licence.
5. Without the per-artist cap, one artist would make up about a third of the sample, and the accuracy figure would largely measure that artist's uploads.
