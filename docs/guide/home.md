---
title: Home
description: Home shows the library in figures, what is waiting to be done, and the health report of the last check.
---

Home shows how the library stands, as of the last check. Open it to see what the library holds, what is waiting for you and which albums have problems. **Open Identify**, at the top, goes to where new music starts, and **Check the library** reads the library again.

On a phone, **Now**, **To do** and **Health** come first, then the figures.

![Home: tiles with albums, tracks, hours of music and size on disk, cards for formats and sample rates, and beside them the jobs running now and what is left to do.](pictures/home.webp "Home, while covers are looked up. The music in the pictures of this guide is made up.")

## The library

The figures fill the page. At the top are tiles: albums, tracks, how much music there is (in hours, or minutes for a small library), its size on disk, and the share that is lossless and the share that is hi-res (more than 16 bits or above 48 kHz). Below them are cards:

- **Formats**, **Sample rate**, **Bit depth** (lossless tracks) and **Bit rate** (lossy tracks).
- **Tempo**, with the median, and **Key**: every key from C up to B, major above the line and minor below. Keys written in other notations (8A, 1m, A minor) count under their key.
- **Moods**: a profile in which each point is the share of analysed tracks with that mood, with opposite moods facing each other.
- **Lyrics**: synced, plain only, instrumental (the lyrics look-up or the sound analysis found no voice), found but not written yet, not found, and not looked up yet. It also gives the share of the tracks with words that have lyrics.
- **Covers and pictures**: albums with a front cover, in their files or their folder, and album artists with a picture in their folder.
- **Years**: albums by decade.

Tap a bar, a column, a point or a mood to open Library with the albums it counts. Tempo, key and mood come from the sound analysis. Tracks the check hasn't read in full yet are read at the next check, and a card says how many. Until the first album is in Library, the cards say when they will show.

## What is happening and what to do

- **Now** shows every job running, with how far it has got, and the watched folder if the library has one, with how often it is looked at. **Jobs** opens the [Jobs](jobs.md) page.
- **To do** lists what waits, in this order:
  1. The albums waiting in **Identify**, and why: with a match (for **Use**), to pick a release for, mixed folders, with no match, that couldn't be looked up, edited by hand, not identified yet. It opens Identify.
  2. Albums identified but still to be copied or moved into the library.
  3. Under **Of the albums in Library**, each action of Library, with what its tile there says for the same albums: **Rename**, **Covers**, **Clean up**, **Sound**, **Lyrics**, **Artist pictures** and **Health check**. One opens Library with that action's sheet, which says what it does before anything starts. An action with nothing to do says **All done**, and one the library's profile has turned off says so.
  4. What only a person can fix: albums that weren't copied or moved into the library, damaged releases to decide about, new albums in the watched folder, albums without any tags, albums split across folders, files that don't play.
  5. What isn't about albums: adding the AcoustID key, plugin updates from the catalogue, and the space the undo records use.
- **Health** shows how many albums pass every check, and each check with how many albums or files it found, or **none**. A check that found something has an amber dot; select it to open its section in the report below.

**Waiting for you**, under the top bar of every page (at the bottom of the screen on a phone), shows how many albums wait in Identify. It isn't shown on Identify itself.

## The health report

The report below the figures has one line per check that found something, folded. Each opens on its albums, with a button for each where something can be done (for example **Edit**, **Identify**, **Add a cover**, **Put together**, **Choose**, **Use one name**, **Open the album**). Checks that found nothing are listed in one line. A check that couldn't run says so. Plugins can add checks of their own; those say which plugin they come from.

Two more kinds of line can appear: folders and names the check couldn't read, and folders it left out on purpose (recycle bins and snapshots; **Show them**, under the library's name, opens that line).

## Check the library

**Check the library**, at the top of Home (**Check again** once it has been checked), reads every file's tags, covers and folder, and writes the health report. It changes no file. A sheet says first what will be read and about how long it takes. The folders a library's music comes from are read too.

A check also runs by itself after albums are written or put back, so Home stays current; [Jobs](jobs.md) shows it. Later checks read only what is new or changed. After an update that keeps more about each file, the next check reads those files once more, and the sheet says how many.

As it reads a file, the check plays its first seconds, without a sound, and looks for its end, so that a file that can't be opened or stops early is known before anything is done with it. The **Health check** in Library plays every file whole; see [Health check](health.md).
