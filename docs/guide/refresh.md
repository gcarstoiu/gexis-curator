---
title: Refresh
description: Refresh asks the sources again for covers, pictures, lyrics and tags that are already there, and writes only what is new.
---

The actions in Library fill gaps: an album with a cover, or a track with synced lyrics, isn't asked about again. **Refresh** asks for everything again, and writes what is new. Use it when sources may have something better than what you have, such as a larger cover or corrected credits.

## Start a refresh

1. Choose how much to refresh:
   - **Refresh all**, at the end of the row of actions in Library, is for the whole library.
   - For some albums, press **Select**, tick them (**Select all** takes all that are shown), then press **Refresh**.
   - An album's page and an artist's page have **Refresh** too.
2. The sheet says what is asked again, of which services, for how many albums, artists or tracks, and about how long it takes. Untick what should stay. A kind that can't be asked is greyed, with the reason, for example lyrics turned off in the library's profile.
3. Tick **Replace what I chose or typed myself too** if you want even those replaced (see below).
4. Press **Refresh**.

![The sheet of Refresh: covers, artist pictures, biographies, lyrics, titles and sound, each with its sources and a tick, and how long it takes.](pictures/refresh.webp "Refresh for the whole library.")

What can be asked again:

| Kind | Asked of |
| --- | --- |
| **Covers** | The cover sources set for the library |
| **Artist pictures** and **Biographies** | The artist sources set for the library |
| **Lyrics** | LRCLIB |
| **Titles, credits and dates** | MusicBrainz, for the release the album already is |
| **Tempo, key, moods and styles** | Worked out from the music on your server; these take longest and are unticked at first |

## What is written and what stays

- **What is new is written;** what is the same isn't touched. Where a source has nothing, or only a smaller picture, yours stays.
- **Covers** are looked for as **Find a cover…** does: the album's own release first, then its other releases, at every source. Another release's cover takes the place of yours only where it is clearly larger.
- **Titles, credits and dates** come from the release the album is already. No file or folder is renamed: **Rename** does that.
- **What you chose or typed yourself** stays: a picture you picked, a tag or lyrics you typed, a picture of your own in the artist's folder. The sheet lists what the sources have instead; **Use this instead** takes it. **Replace what I chose or typed myself too** replaces all of it.
- **Lyrics files** that came with your music are replaced where LRCLIB has others, with **Undo**: the curator can't tell who wrote them. Lyrics with more than twice the lines, as with a translation, stay, and so does a `.txt` file with something else in it, such as notes about the recording.

Lyrics take longest of what is asked: LRCLIB is asked one request at a time, and allows about 90 a minute.

## While it runs and afterwards

You can close the sheet while it runs; it carries on, and **Stop** ends it. It can be opened again from Library, and [Jobs](jobs.md) shows the jobs it takes.

Afterwards the sheet shows what came of each kind (how many are new, the same or kept), each change as before and after with **Undo**, and **Undo all**, for as long as the undo records are kept. The sheet also says which albums no cover was found for, and which service couldn't be asked, with **Find a cover** for each album and **Ask these again** for the service. The changes are in [History](history.md) as well.
