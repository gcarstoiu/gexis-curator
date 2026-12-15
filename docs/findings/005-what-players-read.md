# Finding 005 — What Lyrion, Jellyfin and Plex read from tags

- **Date:** 2026-12-15
- **Phase:** `ph-design`, while designing the library settings
- **Question:** where do the first-release players ([0002](../decisions/0002-first-release-players.md)) read the same tags differently? Would files written for one of them show wrongly in another reading the same folder?

## Method and scope

Read on 15 December 2026, from the players' own code where it is public:

- **Lyrion:** branch `public/9.1` of [slimserver](https://github.com/LMS-Community/slimserver/tree/public/9.1); the last release from it is 9.1.1, of 17 June 2026 (its Changelog9). Read: `Slim/Utils/Prefs.pm`, `Slim/Music/Info.pm` (`splitTag`), the tag maps in `Slim/Formats/`, `Slim/Schema.pm`, `Slim/Schema/Contributor.pm`, `Slim/Schema/Album.pm`, `Slim/Music/Artwork.pm`, and `src/id3.c` of Audio-Scan 1.11 from [slimserver-vendor](https://github.com/LMS-Community/slimserver-vendor/tree/public/9.1).
- **Jellyfin:** tag `v12.4`, the latest release, of 26 October 2026 (GitHub releases API). Read: `MediaBrowser.Providers/MediaInfo/AudioFileProber.cs`, `MediaBrowser.Model/Configuration/LibraryOptions.cs`, the web client's English strings, the [music documentation](https://jellyfin.org/docs/general/server/media/music/), and ATL 7.18 (`ID3v2.cs`, `VorbisTag.cs`), the tag library Jellyfin pins. v10.11.11 has the same tag options and defaults.
- **Plex Media Server:** closed source. The current Linux release is 1.43.6.11212, of 23 November 2026 (`plex.tv/api/downloads/5.json`). support.plex.tv refused the requests (HTTP 403). Read instead: Plex's [release-notes thread](https://forums.plex.tv/t/plex-media-server/30447) and user threads on its forum.

Nothing was tested on files in a running player. The Plex facts from users are marked [UNVERIFIED]. Not checked: Plex's support articles; how Plex shows several ID3v2.4 artist values, the ARTISTS tag, the compilation flag and its artwork order; whether a Lyrion role could read ARTISTS; MP4 multiple values in Lyrion and Jellyfin; how Jellyfin's MusicBrainz provider uses the IDs.

## What the checks returned

**Several artists on one track**

| | Several values in one tag (ID3v2.4, repeated Vorbis fields) | One string such as "A; B" | ARTISTS tag (as MusicBrainz Picard writes it) |
| --- | --- | --- | --- |
| Lyrion 9.1 | Each value becomes its own artist (`splitTag` returns an array as it is) | Split on `;`: the setting `splitList` defaults to `;` and takes a list (`Prefs.pm`, line 178) | Not in any tag map read |
| Jellyfin 12.4 | Read, through ATL | Not split by default: `UseCustomTagDelimiters = false` (`LibraryOptions.cs`, line 38); when switched on, it splits on `/`, `\|`, `;` and `\`, apart from a whitelist | Read only when `PreferNonstandardArtistsTag` is on; default off (line 37) |
| Plex 1.43 | Shown joined, as one name "A;B", for FLAC [UNVERIFIED: forum users, 2025]. Multiple values are confirmed for genres and release type in ID3v2.4 since 1.40.0.7775 (19 December 2023, release notes) | Not split [UNVERIFIED: forum users] | No evidence found |

Plex's feature request for better multi-artist support is still open, with 529 votes ([forum](https://forums.plex.tv/t/better-support-for-albums-and-tracks-with-multiple-artists/116658)).

**Other tags**

- **Genres:** several GENRE values are read by all three. A string "Rock; Pop" is split only by Lyrion.
- **Release type:** Lyrion reads `RELEASETYPE`, with the MusicBrainz album-type tags mapped onto it, and `COMPILATION`. Jellyfin's `AudioFileProber` reads no release-type tag. Plex has read MusicBrainz release-type tags since its 30 June 2022 release notes.
- **ID3 versions:** Lyrion and Jellyfin read ID3v2.2 to v2.4, and turn v2.4's null-separated values into several values. Jellyfin deliberately does not split v2.3 values joined with `/`, and its docs recommend v2.4.
- **MusicBrainz IDs:** Lyrion matches an artist by ID before name and pairs names with IDs by position. Jellyfin stores only the first ID of each kind. Plex uses embedded release IDs (release notes, 1.25.6.5545).
- **Artwork:** Lyrion uses the embedded cover first, then a cover or folder image in the folder. Jellyfin uses a folder or cover image first, then the first embedded cover. Plex: a file in the folder first [UNVERIFIED: forum users, 2021, conflicting reports].

**In the test sample:** 11 of the 76 albums have more than one artist credited, on 18 of 772 tracks or on the whole album (3 albums), per MusicBrainz's data for the sample's releases. For example, "My Piano Sings, Part 4" on Public Domain is credited to "Tryad feat. Joana Smith".

## Conclusions

- Genres, release type, the compilation flag, MusicBrainz IDs, ID3v2.4 and the same cover both embedded and in the folder can be written one way that all three read.
- The one conflict found is tracks with several artists. Several separate values suit Lyrion and Jellyfin, but Plex shows them as one name [UNVERIFIED]. A display string plus ARTISTS suits Plex, but Lyrion and Jellyfin, by default, show one artist with the whole string.
- So when one folder is read by Plex and another of the three, no form of artist tags is shown correctly by all of them. The user picks which one to favour ([0022](../decisions/0022-players-that-read-a-library.md)).
- Phase 7's checks on running players settle the [UNVERIFIED] Plex rows.
