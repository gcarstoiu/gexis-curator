---
title: Tempo, key, moods and styles
description: Analyse your tracks on your own server for tempo, key, moods and styles, and set when and how fast the analysis runs.
---

The curator can work out each track's tempo and key from its sound, and with extra models its moods and styles, and write them into the files. It runs on your own server; nothing is sent anywhere.

## Analyse albums

- **Sound**, in Library's panel, works on the albums shown or selected. Home's **To do** lists **Sound** too, with how many albums aren't analysed yet; tapping it opens Library. The sheet says how many albums, and roughly how long it takes at your settings. **Start** is the only go-ahead.
- **Analyse**, on one album's page, does the same for that album and shows what was written. One album asked for like this runs at once, whatever the hours set below.

What is found is written at once, and each album's **Changes** can undo it.

**Moods** (happy, sad, relaxed, aggressive, party, danceable, acoustic, electronic, instrumental) and about 400 styles need the mood and style models, which you download once in **Settings → Sound → Mood and style models** (see [Services and keys](services.md#mood-and-style-models)). Without them, tempo and key still work.

## What is written

- a tempo or key is written only to a file that has none, in standard notation for the key ("Am");
- moods are added to the file's moods, and up to three styles to its genres; nothing already there is removed;
- a value the analysis isn't sure enough of is not written. **Written when the analysis is**, in the library's profile (**Settings → Profiles**, under Sound), sets how sure: **Sure**, **Fairly sure** or **Every value**. **Sure** is chosen at first.

In ID3v2.3 MP3s, which have no mood frame, moods go in a user text frame named MOOD, and several genres or moods are kept apart by a null character, the one form Lyrion, Jellyfin and Plex all show as separate genres. A track longer than 40 minutes isn't analysed. An album waiting in Identify isn't analysed until it is dealt with.

## What the players show

Checked with their default settings:
- **Tempo:** Lyrion. Jellyfin and Plex have no tempo field.
- **Key and moods:** none of the three; they stay in the files for other software.
- **Styles:** as genres in all three, except in M4A files, where Lyrion and Plex show only a file's first genre.

## How fast it runs

The analysis is slow: measured on a six-core desktop processor, about 9 seconds of processor time per track with the models, 4 without. **Settings → Sound** sets:

- **When it runs:** **Any time**, **Between** two times you choose each day (01:00 and 07:00 at first; it stops at the end and carries on the next time), or **Paused**, which lets the album in progress finish first.
- **Albums at the same time:** 1 at first. Each album uses one processor core. The sheet says how much memory the number you choose takes: 7 at once took 6.5 GB when measured. More than your processor has cores for makes it little faster.
- **Priority:** **Lowest** (at first), so playing and transcoding on the same server come first, or **Normal**.

It runs beside identifying and writing, which don't wait for it, and carries on after a restart. The **Jobs** page shows it with **Pause** and **Cancel**, how many albums it does at once and which, and says when its hours hold it. It takes an album another action is on once that is done.
