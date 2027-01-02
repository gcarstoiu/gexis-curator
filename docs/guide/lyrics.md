---
title: Lyrics
---

Lyrics are off until you turn them on in the library's profile: **Settings → Profiles → Lyrics from LRCLIB**. Its sheet says first where they come from: LRCLIB, a free, crowd-sourced collection that states no licence for its lyrics, so keeping them in your files is your choice.

With lyrics on, Home's to-do list says how many tracks haven't been looked up; **Find lyrics** (or **Lyrics**, in Library's panel, for the albums shown or selected) asks LRCLIB for each track without synced lyrics, by its title, artist, album and length. What is found is written at once. For one album, **Find lyrics** on its page shows what each track got:
- **synced lyrics** are saved in the track and in a `.lrc` file beside it, with the same name;
- **plain lyrics** are saved in the track and in a `.txt` file;
- lyrics already synced are never changed, whatever lines stand above or between them, and plain ones are replaced only by synced ones;
- instrumental tracks get nothing, and lyrics over 20,000 characters are skipped.

A lyrics file is never written over one already there, and it goes with its track when the curator renames it.

What the players show, checked with their default settings:
- **Plex** shows only the `.lrc` or `.txt` file beside a track, synced where it is a `.lrc`;
- **Jellyfin** shows both, synced, and prefers the file. Lyrics changed inside a track show only after a full metadata refresh;
- **Lyrion** shows the lyrics in the track, with the timestamps as text; with the Music & Artist Information plugin, and Material, they are synced.
