---
title: Health check
description: Play every file from beginning to end to find damaged music, see what it found, and put files that don't play in quarantine.
---

The health check plays every music file from beginning to end, without a sound, to find files that are damaged. Use it on a library before you rely on it, and on new music before it goes into one.

## Run it

- **Health check**, in Library's row of actions, works on the albums shown or selected. The sheet says how many files and how much data it reads, and how long that takes. **Start** is the only go-ahead.
- **Check it**, on an album's page, checks that album.
- For music that isn't in the library yet, **Identify** has the same check, before anything is copied: see [Damaged and unreadable files](identify.md#damaged-and-unreadable-files).

Every file is read whole, so a large library takes hours: it is your disks that decide. It goes on beside the other actions, two albums at a time and at low priority, and can be stopped or paused in Jobs. What was played stays known, also after the curator writes or renames the files.

## What it finds

- files that can't be opened;
- files that stop early, or are damaged inside: how much is lost, where, and how likely you would hear it;
- FLAC files that no longer hold what was recorded: each has a checksum of its music.

In FLAC, Apple Lossless and WavPack files, any damage is found. In AAC, Ogg, Opus, WMA and MP3 files, pieces that are lost are found. **What it can't tell:** damage inside WAV, AIFF and DSF files, apart from a file that stops early; a few wrong bytes inside an MP3 or WMA file; and an MP3 that was cut and doesn't say how long it was, unless its release says so.

## What to do with the result

The check writes nothing. Its sheet lists what doesn't play, and apart from those the files that play though they are damaged. That can't be repaired; a new copy from the original source would be whole.

- **Show the albums** opens them in Library.
- **Put them in quarantine…** moves the files that don't play into a folder outside the library (you can change which), each album in a folder named as its own, with a list of what is wrong with each. No player finds them there, and **Undo** brings them back. Where the library builds a clean copy, the files are copied and the originals are left as they are.
- Home's health report keeps the list until the files play, or you say to leave them.
