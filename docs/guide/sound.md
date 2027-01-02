---
title: Tempo, key, moods and styles
---

Home's to-do list says how many albums haven't been analysed; **Analyse** (or **Sound**, in Library's panel, for the albums shown or selected) works out each track's tempo and key from its sound, on your own server, after a sheet saying how many albums, and roughly how long at your settings. Nothing is sent anywhere. Moods (happy, sad, relaxed, aggressive, party, danceable, acoustic, electronic, instrumental) and about 400 styles need the mood and style models, which you download once in **Settings → Sound** (see [Services and keys](services.md)).

What is found is written at once. For one album, **Analyse** on its page shows what was written:
- a tempo or key is written only to a file that has none, in standard notation for the key ("Am");
- moods are added to the file's moods, and up to three styles to its genres; nothing already there is removed;
- a value the analysis isn't sure enough of is not written. **Written when the analysis is**, in the library's profile, sets how sure: Sure, Fairly sure or Every value.

In ID3v2.3 MP3s, which have no mood frame, moods go in a user text frame named MOOD, and several genres or moods are kept apart by a null character, the one form Lyrion, Jellyfin and Plex all show as separate genres. A track longer than 40 minutes isn't analysed.

What the players show, checked with their default settings:
- **Tempo:** Lyrion. Jellyfin and Plex have no tempo field.
- **Key and moods:** none of the three; they stay in the files for other software.
- **Styles:** as genres in all three, except in M4A files, where Lyrion and Plex show only a file's first genre.

The analysis is slow: measured on a six-core desktop processor, about 9 seconds of processor time per track with the models, 4 without. **Settings → Sound** sets:
- **When it runs:** any time, between two times you choose each day, or paused;
- **Albums at the same time:** each album uses one processor core. The sheet says how much memory the number you choose takes: 7 at once took 6.5 GB when measured. More than your processor has cores for makes it little faster;
- **Priority:** lowest, so playing and transcoding on the same server come first, or normal.

It runs beside identifying and writing, which don't wait for it, and carries on after a restart. The **Jobs** page shows it with Pause and Cancel, how many albums it does at once and which, and says when its hours hold it. It takes an album another action is on once that is done. One album asked for from its panel runs at once, whatever the hours.
