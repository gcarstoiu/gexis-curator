# Finding 003 — Expected answers for the test sample

- **Date:** 2026-12-14
- **Phase:** `ph-evidence`, criterion 3
- **Question:** for each album in the [test sample](../../tests/sample/README.md), which MusicBrainz release should a matcher pick, and which recording is each file?

## Method and scope

Run on 14 December 2026 with [tools/sample/check_answers.py](../../tools/sample/check_answers.py), on the 76 albums as downloaded. Every file's SHA-1 checksum matched [albums.json](../../tests/sample/albums.json).

1. **Expected release:** the release each album was sampled from. Its MusicBrainz entry links the Internet Archive item the files come from ([Finding 002](002-test-sample.md)).
2. **Other releases a matcher could pick:** three routes, with one MusicBrainz request every 2 seconds.
   - the releases holding the album's first recording, since any release holding all its recordings holds that one
   - the other releases in its release group
   - a search by title, and by artist unless the album is credited to Various Artists

   Each release found with as many tracks was looked up in full:
   - **equivalent:** the same recordings in the same order. The files can't tell it from the expected release.
   - **lookalike:** the same number of tracks with lengths within 3 seconds, but other recordings. Decided by hand.
   - **different:** anything else.
3. **Files against tracks:** each file's tags and length were read with mediafile 0.18.0, the tag library beets 2.15.0 uses. Each file was paired with a track:
   - by its track tag, when every file has a different one
   - else by title, when each file's title equals exactly one track's title
   - else by file name

   Each pair's length and title were then compared.
4. **Fingerprints:** each file's fingerprint was computed with Chromaprint's fpcalc 1.6.2 and looked up in AcoustID with pyacoustid 1.3.1 and the project's application key ([0015](../decisions/0015-acoustid-application-key.md)). The check was that AcoustID links the file to the recording it was paired with.
5. **By hand:** every flag from steps 2 to 4 was reviewed. The decision and the reason are in the script's `REVIEWED` table and in each album's note in [answers.json](../../tests/sample/answers.json).

Not checked:

- Releases none of the three routes finds, such as a compilation that holds some of the tracks under other titles. If the prototype picks one, its results show it.
- Listening. No file was listened to. Which recording a file holds rests on AcoustID and on the lengths.
- Where AcoustID's links come from. Users submit them, often by tagging files like these against MusicBrainz, so a link can repeat a mistake in MusicBrainz's track order. Where tags and AcoustID disagreed, the lengths agreed with AcoustID every time.
- Whether MusicBrainz's own data is right, beyond these comparisons. For example, MusicBrainz spells one track "Dusrt", where the file's tag says "Dust.ar".

## What the checks returned

**Other releases in MusicBrainz**

| | Releases | Albums |
| --- | ---: | ---: |
| Equivalent: the same recordings in the same order | 18 | 15 |
| Lookalike, judged equivalent by hand | 1 | 1 (also among the 15) |
| Another edition in the release group, with another track list | 7 | 5 |
| No other release found by any route | | 53 |

- All 19 equivalent releases are in the album's own release group. One album has 3.
- The lookalike is on *Josh Woodward – The Shade from Our Trees*. It has the same tracks, except that track 9 points to a second MusicBrainz recording of the same song.
- The routes also found releases that differ: 162 by search, 11 by first recording and 7 by release group. A release is counted once for each route that found it.

**Files against tracks**

| | |
| --- | --- |
| Files | 772 on 76 albums, one per track on every album |
| Paired by | track tag 65 albums, title 5, file name 5, by hand 1 |
| Largest length gap per album | at most 1.1 s on 72 albums, 1.9 to 2.8 s on 3, 3.9 s on 1 |
| Titles | 739 of 772 files match MusicBrainz's title, by tag or, where there is no title tag, by file name |
| Tags on every file | title, artist, album and track number on 68 albums; some on 4; none on 4 |
| MusicBrainz IDs in the files | none: no file carries an album or recording ID |

The 33 titles that don't match are on 8 albums:

- **Wording (23 on 6 albums):**
  - shortened titles, such as "Spring Mvt 1 Allegro" for the Vivaldi movements
  - numbers written as digits
  - two swapped letters
  - an added track artist
  - "RMX" for "remix"
  - the placeholder "tmp" in every title tag of one album, whose file names carry the titles
- **Another track's title (9 on 2 albums):**
  - On *Kellee Maize – Age of Feminine*, the title tags of tracks 4 to 10 name other tracks of the album. AcoustID and the lengths put the audio in MusicBrainz's order, which is also the order of the track tags.
  - On *.geom*, files 03 and 04 hold each other's audio, going by their tags and names: AcoustID and the lengths put 03.mp3 at track 4. This album is paired by hand.
- **MusicBrainz's spelling (1):** "Dusrt" on *.geom*.

The 3.9-second gap is track 1 of *Aerotrio*. Its Ogg file is shorter than MusicBrainz's length. The same item's FLAC and MP3 copies of the track are not. The album has no tags.

**Fingerprints**

All 772 files: AcoustID links each file to the recording it was paired with.

- **757 files:** that is the only recording AcoustID links.
- **12 files:** AcoustID also links a recording on another release.
- **3 files on 2 albums** (*I Kong – The Forgotten Man*, *Open Goldberg Variations*): AcoustID also links another track of the same album. For these 3, AcoustID alone can't tell the two tracks apart; the track tags and the lengths decide.

**Against Finding 002.** Finding 002's archive check compared lengths after sorting both lists. That can't see a gap at a track's own position, nor two tracks swapped. It passed *Aerotrio*, whose track 1 is 3.9 seconds out, and *.geom*, whose tracks 3 and 4 are 10.5 seconds out when paired by their tags.

## Conclusions

1. The expected release for each album is the one it was sampled from. For 15 albums, one or more other releases are equally right, since they hold the same recordings in the same order. The prototype scores a pick as expected, equivalent, another edition (same release group, another track list) or wrong.
2. The files carry no MusicBrainz IDs. So the prototype measures matching from tags, lengths and fingerprints, not beets' shortcut through embedded IDs. Clearing IDs before matching changes nothing on this sample, and one run is enough.
3. On 2 albums, 9 title tags name another track of the album, and 4 albums have no tags at all. These are where the tags alone would mislead a matcher, or give it nothing to go on.
4. Comparing sorted lists hid two mismatches that pairing first then comparing shows. Later checks pair first.
