# Finding 009 — Artist pictures and biographies on running players

- **Date:** 2026-12-16
- **Phase:** `ph-artist-info`, criterion 4
- **Question:** the curator writes an artist's `folder.jpg` and `artist.jpg` (the same picture), `fanart.jpg` and `artist.nfo` into the artist's own folder ([0044](../decisions/0044-artist-pictures-and-biographies.md)). Which of them does each player show?

## Method and scope

Run on R2D2 on 16 December 2026, in Docker 29.9.3, with [tools/players](../../tools/players/README.md) as in [Finding 006](006-players-checked.md). Each player reached only `127.0.0.1` and resolved no names:
- Lyrion Music Server 9.1.1, default settings, no plugins;
- Jellyfin 12.4.0, a music library with no internet metadata;
- Plex Media Server 1.43.6.11212, not signed in, with its Personal Media agent.

**The library**, made up for the check: two artists, each with one album of two 30-second tones (MP3 and FLAC) in `<Artist>/<year> - <album>/`.
- **Ivy Portrait**: its folder holds what the curator writes. That is a red 600 × 600 `folder.jpg` and the same `artist.jpg`, a blue 1280 × 720 `fanart.jpg`, and an `artist.nfo` in Kodi's format with a made-up biography.
- **Jon Plain**: nothing beside its album folder.

**Read**, after a full scan, by `artists_read.py`. Each picture's colour is the players tool's `colour.py`:
- Lyrion: the `artists` query with tag `4` (its `portraitid`), and the picture at `/contributor/<portraitid>/`;
- Jellyfin: each artist's Primary and Backdrop images and its Overview;
- Plex: each artist's `thumb`, `art` and `summary`.

## What the check returned

| | Lyrion 9.1.1 | Jellyfin 12.4.0 | Plex 1.43.6 |
| --- | --- | --- | --- |
| Ivy Portrait: picture | red (the curator's) | red | red |
| Ivy Portrait: background | not read by Lyrion | blue (`fanart.jpg`) | blue |
| Ivy Portrait: biography | not shown by Lyrion itself | the `artist.nfo` biography | none |
| Jon Plain | nothing | nothing | nothing |

## Not checked

- Lyrion's Music & Artist Information plugin, which the S7 research says reads `artist.nfo`; and so Gexis Player's biographies, which come through it.
- Gexis Player itself: it asks its own picture sources first, so the curator's picture shows there only for artists they lack.
- Which of `folder.jpg` and `artist.jpg` Plex took: both were the same red picture.
- Plex signed in, with its own online agents.

## Conclusions

- What the curator writes reaches all three players' pictures, and Jellyfin's and Plex's backgrounds, from the artist's own folder. That is the layout 0044 chose over the Kodi artist folder.
- Biographies reach Jellyfin only, among the three as configured. Lyrion needs its plugin, and Plex reads no NFO for music. This matches the S7 research.
