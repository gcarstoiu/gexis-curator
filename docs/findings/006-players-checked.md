# Finding 006 — What Lyrion, Jellyfin and Plex show, checked on running players

- **Date:** 2026-12-15
- **Phase:** `ph-player-profiles`, before the profiles were written
- **Question:** [Finding 005](005-what-players-read.md) read the players' code and Plex users' reports. On running players, what does each show for a track or album with several artists, in each form the curator could write and in each format it writes? Which of 005's [UNVERIFIED] rows hold?

## Method and scope

Run on R2D2 on 15 December 2026, in Docker 29.8.0, with [tools/players](../../tools/players/README.md):

- **Lyrion Music Server 9.1.1** (`lmscommunity/lyrionmusicserver:latest`), default settings.
- **Jellyfin 12.4.0** (`jellyfin/jellyfin:latest`), default library settings, with no internet metadata.
- **Plex Media Server 1.43.6.11212** (`plexinc/pms-docker:latest`), not signed in to a Plex account, with its Personal Media agent, which reads only the files.
- Each container reached only `127.0.0.1` on R2D2 and resolved no names, so none contacted an outside service. Plex's requests to plex.tv failed at the name lookup, as its log shows.

**Albums:** made-up names only, two 30-second tones each. Each form below is one album per format:

| Form | Artist tag | Album artist tag |
| --- | --- | --- |
| Values | two values: Ann Values, Bob Values | Ann Values |
| Duo values | two values: Cat Duo, Dan Duo | the same two values |
| Printed | "Ann Printed feat. Bob Printed", plus ARTISTS with the two names | Ann Printed |
| Printed only | "Ann Plain feat. Bob Plain" | Ann Plain |
| Semicolon | "Ann Semi; Bob Semi" | Ann Semi |
| Duo printed | "Eve Pair & Fay Pair", plus ARTISTS | the same, plus ALBUMARTISTS |
| Compilation | a different artist per track, the compilation flag, release types album and compilation | Various Artists |
| Covers | Ivy Cover; a red cover embedded and a blue `cover.jpg` in the folder | Ivy Cover |
| Live EP | Jay Type; release types ep and live | Jay Type |

**Formats:** MP3 with ID3v2.4 and with ID3v2.3, FLAC, M4A (AAC), Ogg Vorbis, Opus, WavPack, WMA, AIFF, WAV and ALAC, from 30-second tones. Monkey's Audio, Musepack and DSF, which ffmpeg can't write, came from the curator's 1-second fixtures, in the two "values" forms only. Tags were written with mediafile 0.18.0, and the several values with mutagen 1.48.1 as each format stores them: one ID3 frame with several strings (joined with `/` in ID3v2.3), repeated Vorbis comments, several MP4 values, one APEv2 item with null-separated values, several ASF attributes.

**Read:** what each player's own API returns after a full scan. Lyrion: the `titles` and `albums` queries' track artists and album artists, which are its contributor links. Jellyfin: `Artists` and `AlbumArtists` on each item. Plex: a track's `originalTitle` (its artist) and `grandparentTitle` (its album artist), and an album's format tags. The cover is the colour of the image each returns for the album.

## What the checks returned

**Several values in one tag**, as each player showed them. "Apart" means each name on its own, as its own artist.

| Tag family, formats checked | Lyrion 9.1.1 | Jellyfin 12.4.0 | Plex 1.43.6 |
| --- | --- | --- | --- |
| ID3v2.4: MP3, AIFF, WAV, DSF | apart | apart | artist: one name, "Ann Values, Bob Values"; album artist: the first only |
| ID3v2.3: MP3 (values joined with `/`) | one name, "Ann Values/Bob Values" | the same | the same |
| Vorbis comments: FLAC, Ogg Vorbis, Opus | apart | apart | one name, "Ann Values;Bob Values", for both |
| MP4: M4A, ALAC | the first only | apart | the first only |
| APEv2: WavPack, Musepack, Monkey's Audio | apart, all three | apart in WavPack and Musepack; read no tags from the Monkey's Audio file | the first only in WavPack and Musepack; didn't list the Monkey's Audio file |
| ASF: WMA | apart | the first only | the first only |

**One value "Ann Semi; Bob Semi":** Lyrion showed two artists in every format, as its `;` separator setting says (005). Jellyfin and Plex showed one name, "Ann Semi; Bob Semi".

**Printed credit, with or without ARTISTS:** all three showed "Ann Printed feat. Bob Printed" as one name, in every format. None read the ARTISTS or ALBUMARTISTS tags, with default settings.

**Other tags, every format:**

- **Covers:** Lyrion showed the embedded cover; Jellyfin and Plex the folder's `cover.jpg`. Plex attached covers only to the albums from its first scan, the round-1 formats. For albums added in a later scan it attached none within the time checked, even after a forced refresh; the cause wasn't found.
- **Compilation:** all three showed Various Artists as the album artist, and each track's own artist.
- **Release type:** Lyrion showed the first value ("EP", "ALBUM"), except in ID3v2.3 ("EP LIVE") and WMA ("LIVE"). Plex showed every value ("EP Live", "Album Compilation") in MP3 and in FLAC and Ogg, and the first in M4A; for the later-scan albums, none, as with covers. Jellyfin returned no release type.

**One check that misled:** in a first run, with 1-second files, Lyrion left out an Ogg Vorbis file with an embedded cover. Its tag reader gave that file a length of 0 ms. Tried again with 30-second files and a 1.1 MB cover, Ogg Vorbis and Opus files read with their full length. It came from files with almost no audio, not from the cover. The checks above use 30-second files, except Monkey's Audio, Musepack and DSF.

## The curator's own files

Once the profiles were built from the checks above, the curator wrote files for six sets of players, and the three players read them, on 15 December 2026:

- **Each set** was a library of one album in seven formats (MP3, FLAC, M4A, Ogg Vorbis, Opus, WavPack, WMA), its tracks credited to two made-up artists ("Kim Pair feat. Lou Pair") and the album too ("Kim Pair & Lou Pair"). The curator's apply job wrote each album with the forms its players take ([tools/players/curator_written.py](../../tools/players/curator_written.py)).
- **The sets:** Lyrion; Jellyfin; Plex; Lyrion and Plex; Lyrion and Plex with Plex favoured; Lyrion and Jellyfin.
- **Result:** for every set, format, player and tag, the player showed what its profile predicts: 252 of 252 ([predicted.py](../../tools/players/predicted.py)). In particular:
  - Written for Lyrion: Lyrion showed each artist on its own in all seven formats, M4A included, where the curator wrote "Kim Pair; Lou Pair" for Lyrion to split.
  - Written for Jellyfin: Jellyfin showed each artist on its own in six formats. WMA got the credit as printed, since Jellyfin reads only the first of several values there.
  - Written for Plex: all three showed the printed credit.
  - Lyrion and Plex, Lyrion favoured: Lyrion showed each artist on its own in every format. Plex showed every name, run together as one, and in no format only the first.
  - Lyrion and Jellyfin: both showed each artist on its own in five formats. In M4A and WMA, Lyrion did, and Jellyfin showed one name, "Kim Pair; Lou Pair".
- Jellyfin read the rewritten files again only after a full metadata refresh of the library (`/Items/{id}/Refresh` with `ReplaceAllMetadata`). Its library scan alone kept the old tags.

## Not checked

- The Monkey's Audio fixture is a hand-made header with no audio frames. Jellyfin reading no tags from it, and Plex not listing it, say nothing about real Monkey's Audio files.
- Players' settings other than the defaults: Jellyfin's custom delimiters and its option to prefer the ARTISTS tag, Lyrion's separator setting, Plex's Plex Music agent with its "prefer local metadata" option.
- How each player's web pages lay these out. The checks read each player's API, which those pages show.
- Musepack and DSF with more than 1 second of audio.

## Conclusions

- Finding 005's Plex rows hold: Plex shows several artists as one name or only the first, never apart, in every format checked. Its best form is the printed credit.
- New since 005: Lyrion and Jellyfin also disagree, in MP4 (Lyrion reads the first value) and in WMA (Jellyfin reads the first value). In ID3v2.3 none of the three keeps several artists apart, but Lyrion splits `; `.
- Where a player shows "the first only", an artist disappears. "One name" keeps every name visible. A profile must say which, per tag family, and for the album artist where it differs (Plex in ID3v2.4).
- Covers, compilations and release types need no profile: one way of writing them is shown by all three.
- The profiles built from these checks predict what the three players show for the files the curator writes, in every case checked.
