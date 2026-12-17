# Finding 012 — Tempo, key, moods and styles on running players

- **Date:** 2026-12-17
- **Phase:** `ph-sound-analysis`, criterion 4
- **Question:** the sound analysis writes a tempo to the BPM tag, a key in standard notation to the key tag, moods to the MOOD tag (TXXX:MOOD in ID3v2.3) and styles as extra genres ([0046](../decisions/0046-sound-analysis-with-essentia.md)). Which of them does each player show, in each format, and are several moods and genres kept apart?

## Method and scope

Run on R2D2 on 17 December 2026, in Docker 29.9.3, with [tools/players](../../tools/players/README.md) as in [Finding 006](006-players-checked.md). Each container published its ports on `127.0.0.1` only and used `127.0.0.1` as its name server. Every request to an outside host in their logs failed: Lyrion's and Plex's at the name lookup ("Couldn't resolve IP address", "Could not resolve host", HTTP -6), and Jellyfin's one, for its plugin list, with "Resource temporarily unavailable".
- Lyrion Music Server 9.1.1 (`lmscommunity/lyrionmusicserver:9.1.1`), default settings, no plugins.
- Jellyfin 12.4.0 (`jellyfin/jellyfin:latest`, digest `fea863d0…`), a music library with no internet metadata, otherwise default library options.
- Plex Media Server 1.43.6.11212 (`plexinc/pms-docker:latest`, digest `78be67b5…`), not signed in, with its Personal Media agent.

**The files:** the curator's 1-second silence fixtures (`tests/fixtures/free/silence`), and 30 seconds of silence made by the same `make.sh` commands with `-t 30`, since LESSONS says to check players with files of a realistic length. One album per format and length, by a made-up artist, one track each: MP3 with ID3v2.4, MP3 with ID3v2.3, FLAC, M4A (AAC) and Ogg Vorbis.

**How they were tagged:** with the curator's own code on `main` (commit `ef68c80`; `several.py`, `applying.py` and `analysis.wanted()` are unchanged in `4e1099c`), mediafile 0.18.0 and mutagen 1.48.1. Each file got an album, artist, title, track and the genre "Rock" with mediafile. Then `analysis.wanted()` (as it was then), given a sure tempo of 122.4, the key A minor in all three profiles, the moods Happy and Party and the style Indie Rock, gave the changes. `applying._edit()`, the function apply writes with, wrote them. Read back with `several.read()`, mediafile and mutagen, before any player saw them:

| Format | BPM | Key | Moods | Genres |
| --- | --- | --- | --- | --- |
| MP3, ID3v2.4 | TBPM `122` | TKEY `Am` | TMOO, two values: Happy, Party | TCON, two values: Rock, Indie Rock |
| MP3, ID3v2.3 | TBPM `122` | TKEY `Am` | TXXX:MOOD, one value `Happy/Party` | TCON, one value `Rock/Indie Rock` |
| FLAC, Ogg Vorbis | BPM `122` | INITIALKEY `Am` | two MOOD fields | two GENRE fields |
| M4A | tmpo 122 | `----:com.apple.iTunes:initialkey` `Am` | `----:com.apple.iTunes:MOOD`, two values | ©gen, two values |

**Read:** after a full scan, every field each player's API returns for the tracks:
- Lyrion, over its JSON-RPC: `titles` and `songinfo` asked for every tag letter (a–z, A–Z, 0–9), `genres` and `albums`;
- Jellyfin: `/Items` for tracks and albums with every value of `ItemFields` its OpenAPI document lists, each track's `/Items/{id}`, `/MusicGenres`, and the library's options from `/Library/VirtualFolders`;
- Plex: `/library/sections/1/all` for artists, albums and tracks, `/library/metadata/{ratingKey}` for each, and the section's `genre`, `mood` and `style` filters for each type.

Where a player showed nothing for a tag, its data model was checked as well: its API schema or database, and for Lyrion its code.

## What the check returned

The 1-second and 30-second files gave the same answers on every player, except that Lyrion left out the 30-second Ogg Vorbis file (below). The Ogg row for Lyrion is the 1-second file.

**BPM**

| Format | Lyrion 9.1.1 | Jellyfin 12.4.0 | Plex 1.43.6 |
| --- | --- | --- | --- |
| MP3 ID3v2.4, MP3 ID3v2.3, FLAC, Ogg Vorbis, M4A | 122, in `bpm` of `titles` and `songinfo` | none | none |

**Key**: none of the three showed it, in any format.

**Moods**: none of the three showed them, in any format. Whether several moods stay apart could not be seen.

**Genres**

| Format | Lyrion 9.1.1 | Jellyfin 12.4.0 | Plex 1.43.6 |
| --- | --- | --- | --- |
| MP3 ID3v2.4 | two genres, Rock and Indie Rock | two genres | two genres, on the track and the album |
| MP3 ID3v2.3 | one genre, "Rock/Indie Rock" | one genre, "Rock/Indie Rock" | one genre, "Rock/Indie Rock" |
| FLAC | two genres | two genres | two genres |
| Ogg Vorbis | two genres | two genres | two genres |
| M4A | Rock only | two genres | Rock only, on the track and the album |

The fields read: Lyrion's `genres` and `genre_ids` in `titles` and `songinfo`; Jellyfin's `Genres` and `GenreItems`; Plex's `Genre` on each track and album. Each player's list of genres (`genres`, `/MusicGenres`, Plex's "By Genre") held three: Indie Rock, Rock and Rock/Indie Rock.

**What was checked where a player showed nothing**

- **Lyrion:** `titles` and `songinfo` returned no field for a key or a mood, with every tag letter asked for. Its database's `tracks` table has a `bpm` column and none for a key or mood, and a dump of `library.db` has no "Happy" or "Party". A case-sensitive search of its code (`/lms/Slim`, `/lms/Plugins`) for INITIALKEY, TKEY, TMOO and MOOD found nothing. Its tag reader, Audio::Scan, run on the files inside the container, did return TKEY, TMOO, INITIALKEY and MOOD with their values. Lyrion reads the tags and doesn't keep them.
- **Jellyfin:** `BaseItemDto` in its OpenAPI document has no property for a tempo, key or mood. No item answer, with every field, held "122", "Am", "Happy" or "Party"; `Tags` was empty. In `jellyfin.db`, `BaseItems` has no such column, `ItemValues` held only the artist and the genres, and a dump has no "Happy", "Party", "initialkey" or "bpm".
- **Plex:** the track, album and artist answers had `Genre` and no attribute for a tempo, key or mood. The section has a "By Mood" filter and a "By Style" filter; both had no entries for artists, albums or tracks. In a copy of its database, the `tags` table held only genres (and Plex's own optimisation presets), no table's schema mentions bpm, tempo or musical key, and the words "Happy" and "Party" are in neither the database nor its write-ahead log.

**Separator settings, not the defaults.** Checked after the reads above:
- Lyrion, with its "multiple items" separators (`splitList`) set from `;` to `; /` and a full rescan: the ID3v2.3 file showed two genres, Rock and Indie Rock. M4A still showed Rock only. Lyrion's genres go through `splitTag`, which splits on each separator in that setting. For M4A, Audio::Scan itself returned only the first ©gen value, "Rock".
- Jellyfin, with `UseCustomTagDelimiters` switched on (its default list is `/`, `|`, `;`, `\`) and a full metadata refresh: the ID3v2.3 files showed two genres, and "Rock/Indie Rock" left its genre list.
- Plex: no such setting was looked for.

**Lyrion left out the 30-second Ogg Vorbis file.** Its scanner found 10 files and kept 9. The Ogg file's row in `tracks` has no content type, length or tags. Audio::Scan, run inside the container, read every tag from that file but gave it a length of 0 ms. On the same 30 seconds of silence before tagging it gave 1,011 ms; on the 1-second file, 1,000 ms. The 30 seconds of silence hold 3,398 bytes of Vorbis audio. In Finding 006, 30-second Ogg tones were read at their full length. Jellyfin and Plex read the file at 30 seconds.

## ID3v2.3: two other ways of carrying two genres

A second run the same day, on fresh players with the same images and default settings (Lyrion's `splitList` was `;`, Jellyfin's `UseCustomTagDelimiters` off), read with the same calls. Three 30-second MP3s of silence, ID3v2.3, each with the tempo and key as above:

| Form | TCON as written | TXXX:MOOD as written |
| --- | --- | --- |
| `/` (what the curator writes now) | one value, "Rock/Indie Rock" | one value, "Happy/Party" |
| `; ` | one value, "Rock; Indie Rock" | one value, "Happy; Party" |
| null-separated | two values, Rock and Indie Rock, saved with mutagen's `save(v2_version=3, v23_sep=None)` | two values, Happy and Party, saved the same way |

**Byte check**, before any player saw them. All three tags have version 2.3.0 in their header, and mutagen read them as ID3v2.3. Every frame was stored as UTF-16 with a byte order mark (encoding 1). In the null-separated file:
- the TCON body is `01 ff fe 52 00 6f 00 63 00 6b 00 00 00 ff fe 49 00 6e 00 …`: "Rock", a two-byte null, then "Indie Rock" with its own byte order mark;
- the TXXX body is the description "MOOD", then "Happy", a two-byte null, and "Party";
- mutagen and `several.read()` read two genres and two moods.

The `/` and `; ` files hold one string in each frame.

**What the players showed**:

| ID3v2.3 form | Lyrion 9.1.1 | Jellyfin 12.4.0 | Plex 1.43.6 |
| --- | --- | --- | --- |
| `/` | one combined, "Rock/Indie Rock" | one combined | one combined |
| `; ` | two apart | one combined, "Rock; Indie Rock" | two apart, on the track and the album |
| null-separated | two apart | two apart | two apart, on the track and the album |

None showed only the first genre. The fields read were the same as above: Lyrion's `genres` and `genre_ids` in `titles` and `songinfo`, Jellyfin's `Genres` and `GenreItems`, and Plex's `Genre` on each track and album. The `/` row repeats the first run's answer on the new players. Each player's genre list held Rock and Indie Rock, and "Rock/Indie Rock" from the `/` file. Jellyfin's list also held "Rock; Indie Rock".

**Reading too early gave wrong answers in two places.** Read straight after their scans:
- Plex gave the tracks no `Genre` while the albums had theirs. Its activity "Updating Metadata" was still running, and when it ended, the tracks had the genres in the table.
- Jellyfin's `/MusicGenres` lacked "Rock; Indie Rock" at first, though the track and album had it. It listed it on a later read.

Jellyfin's clean name for both "Rock/Indie Rock" and "Rock; Indie Rock" is "rock indie rock". Filtering its tracks by either genre returned both files.

**Lyrion's reader on the new files.** Audio::Scan returned the null-separated TCON as two values, Rock and Indie Rock. For the null-separated TXXX:MOOD it returned only the first value, "Happy". For the `; ` file it returned each frame as one string. No player shows moods, so this was checked in the reader only.

## Not checked

- Formats other than these five: Opus, WavPack, WMA, AIFF, WAV, ALAC, Monkey's Audio, Musepack and DSF. So the APEv2 and ASF moods and genres (MOOD, WM/Mood, WM/Genre) were not checked on players.
- Players' settings other than the defaults, except the two separator settings above. In particular: Plex signed in, with its online Plex Music agent or any analysis of its own; Lyrion and Jellyfin plugins.
- Gexis Player, and other software that reads these tags.
- How each player's web pages or apps lay these out. The check read each player's API.
- Files the players had scanned before the curator rewrote them. Here the files were tagged before the first scan. Finding 006 found Jellyfin needs a full metadata refresh to see rewritten tags.
- The `; ` and null-separated forms in ID3v2.4 files, in other formats, or for the artist tags.
- How other software reads null-separated values in ID3v2.3 frames, which the ID3v2.3 standard doesn't provide for [UNVERIFIED: the standard's text was not read in this session].
- The null-separated form with each player's separator settings changed.
- A key in another notation, and a tempo that isn't a whole number.
- Ogg Vorbis files with sound and real music lengths in Lyrion, beyond Finding 006's 30-second tones.

## Conclusions

- **Tempo** reaches Lyrion only, in every format checked. Jellyfin and Plex have no tempo field.
- **Key and moods** reach none of the three players as configured. Lyrion's tag reader returns them, but Lyrion keeps neither. Jellyfin's and Plex's data models have no key field. Plex has a mood field, but its Personal Media agent fills it with nothing from the files. What the curator writes there stays in the files for other software.
- **Styles as extra genres** are shown apart by all three in ID3v2.4, FLAC and Ogg Vorbis. In M4A, Lyrion and Plex show only the first genre, the one the file already had, so the styles added after it don't show there. That matches Finding 006's MP4 row for artists.
- **ID3v2.3:** with default settings, all three show the joined value as one genre, "Rock/Indie Rock". It appears as a genre of its own in each player's genre list, next to Rock and Indie Rock. With their separator settings changed, Lyrion and Jellyfin show the genres apart.
- **Other ID3v2.3 forms:** the null-separated form was the only one all three players showed as two genres with default settings. "; " was shown apart by Lyrion and Plex, and as one combined genre by Jellyfin. "/", the form the curator writes now, was shown as one combined genre by all three. None of the forms made a player drop a genre.
- Lyrion's reader kept only the first of two null-separated moods in TXXX:MOOD. No player shows moods, so this matters only to software that does.
- Moods in TXXX:MOOD or TMOO make no difference on these three players, since none shows moods.
- Lyrion misread the length of the 30-second silent Ogg file and left it out. That comes from the test file, not the tags: Lyrion's reader read every tag from it. Checks of Lyrion with Ogg files need files with sound, such as Finding 006's tones, not long silence.
- A read straight after a scan can miss what Plex and Jellyfin finish later: Plex's track genres, and Jellyfin's genre list. Player checks should wait for each player's background work to end before reading.

## What the curator takes from it

From pull request #71, the curator writes several genres and moods in ID3v2.3 files null-separated, the one form all three players showed apart. It was "/" before (Claude's call under [0029](../decisions/0029-claude-merges-and-carries-on.md), for George's review; [0047](../decisions/0047-sound-analysis-scheduling-and-cut-offs.md)). An artist's several values in ID3v2.3 are left as Finding 006 settled them. The guide says which players show what.

The scripts are in `tools/players` (`sound_make_files.py`, `sound_make_v23_forms.py`, `sound_read_tags.py`, `sound_settings_check.py`).

