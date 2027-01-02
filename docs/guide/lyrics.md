---
title: Lyrics
description: Turn on lyrics from LRCLIB, find them for many albums or one, where they are saved, and what players show.
---

The curator can look up lyrics for your tracks on LRCLIB and save them in the files, synced where LRCLIB has them. This page covers turning lyrics on, finding them, and what players show.

## Turn lyrics on

Lyrics are off until you turn them on in the library's profile: **Settings → Profiles → Lyrics from LRCLIB**. Its sheet says first where they come from: LRCLIB, a free, crowd-sourced collection that states no licence for its lyrics, so keeping them in your files is your choice. **Turn on** switches them on, **Turn off** stops looking them up. Until then, Library's **Lyrics** says **Turned off in the library's profile**.

Nothing is looked up until you start it.

## Find lyrics

- **Lyrics**, in Library's panel, works on the albums shown or selected. Home's **To do** lists **Lyrics** too, with how many albums have tracks not looked up; tapping it opens Library. The sheet says how many albums, which service is asked and about how long it takes (LRCLIB is asked about 90 times a minute). **Start** is the only go-ahead; what is found is written at once, and the sheet's **Undo** puts back all of it.
- **Find lyrics**, on one album's page, does the same for that album and shows what each track got.

For each track without synced lyrics, LRCLIB is asked by its title, artist, album and length, then again without the album. What is found:

- **synced lyrics** are saved in the track and in a `.lrc` file beside it, with the same name;
- **plain lyrics** are saved in the track and in a `.txt` file;
- lyrics already synced are never changed, whatever lines stand above or between them, and plain ones are replaced only by synced ones;
- instrumental tracks get nothing, and lyrics over 20,000 characters are skipped.

A lyrics file is never written over one already there, and it goes with its track when the curator renames it. Each album's **Changes** can undo what was written.

## What the players show

Checked with their default settings:
- **Plex** shows only the `.lrc` or `.txt` file beside a track, synced where it is a `.lrc`;
- **Jellyfin** shows both, synced, and prefers the file. Lyrics changed inside a track show only after a full metadata refresh;
- **Lyrion** shows the lyrics in the track, with the timestamps as text; with the Music & Artist Information plugin, and Material, they are synced.
