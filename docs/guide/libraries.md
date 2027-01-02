---
title: Libraries
description: Libraries, their profiles, what happens to their files, watched folders, folder and file names, players, and adding and removing libraries.
---

A library is one music folder and how the curator treats it. You need this page to add a library, to change how its files are written, or to move or copy its albums into another folder.

- **Its profile** says how its files are written and what is looked up for them. Several libraries can share one. Profiles are in **Settings → Profiles**.
- **What is the library's own:** its folder, what happens to the files there, the folder they are moved or copied into, how single songs are filed, and its watched folder. These are in **Settings → Libraries**, beside the profile it uses. **Remove**, beside the library's name, forgets it.

## Profiles

A profile holds:

- the players that read the files, the one favoured for tracks with several artists, and the ID3 version for MP3;
- the folder and file names, and what happens when two folders are identified as one release (**Same new folder**);
- how close a match must be to be chosen without asking (**Sure enough at**, 96% at first), and what sure matches do (**Releases that are sure enough**);
- the limits for [mixed folders](#mixed-folders);
- the sources asked for pictures, biographies and covers, in order, and whether lyrics are looked up;
- how sure the sound analysis must be before a value is written;
- the release types artist pages list.

![A profile in Settings: the players that read the files, tracks with several artists, the ID3 version for MP3.](pictures/profile.webp "A profile, in Settings.")

**Making profiles:**
- **New profile** and **Make a copy** start from an existing profile, with every setting the same, under a name you give. **New library** offers the same as **A new profile**.
- **Rename** changes a profile's name.
- **Remove…** removes a profile. While libraries use it, it asks which profile they use instead. The last profile stays, as every library needs one. A removed profile's settings can't be brought back.

**Changing a profile** changes every library that uses it. Albums with changes waiting to be written are worked out again, with no new look-ups. Albums already written stay as they are. Matching's settings are used when folders are next identified.

**Which profile a library uses** is its **Profile** row in Settings → Libraries. Another one works its waiting albums out again in the same way.

**While a job of a library runs,** its names, players, ID3 version and what happens to its files can't be changed: identifying, a look-up, writing or an undo reads them as it goes. The page says so and points to Jobs. A paused job that has already done part of its albums blocks the change too, until it is resumed and finished, or cancelled.

## What happens to the files

Each library has one of three ways of treating its files:

- **Clean in place:** changes the files where they are, when you use a release or start an action. What each file had is kept for Undo.
- **Move into another folder:** each identified album moves into another folder, named by the library's pattern. What isn't identified stays where it is.
- **Build a clean copy:** leaves the originals untouched, and works on a copy of each identified album in another folder. That needs room for both.

It is chosen when the library is added, and changed in **Settings → Libraries → What happens to the files**.

**With another folder, that folder is the library.** Library, its actions, Duplicates and the health report are about the albums there, and every action works on them, as often as you like. Identify lists the folders of the old one.

- **Albums that are ready:** once the old folder is loaded, Identify says how many albums are ready to go, such as those whose files named their release from the start, and Library says so too. **Move all** (or **Copy all**), in Identify, opens a sheet with each album's folder now and after, how much there is to copy, and how much room there is. Nothing goes before you say so.
- **Albums still to identify:** use a release in Identify, and the album goes at once, with its tags written.
- **A folder edited by hand** stays where it is, with its new tags, until you add it: **Add to Library** opens the same sheet for it. With a clean copy the original isn't written to: the copy is made at once, and waits in Identify under the new folder.
- **What goes with an album:** its covers, booklets, scans, lyrics files and whatever else its folder holds, and the files in its artist's own folder, such as a picture or a biography. From a folder with other albums, only its tracks, their lyrics and a file named cover. **Jobs** counts them by kind. An album without a cover arrives without one; **Covers**, in Library, finds it. A music file that can't be read, or that fits no track of the album's release, stays behind. The sheet says beforehand how many there are, and which. After a copy, **Library** lists them for as long as they are only in the old folder.
- **An album whose folder is there already stays** where it is. Identify lists it under **Not copied** (or **Not moved**), with why. Put right what is in the way, then **Try again**; or leave it there.
- **Two mounts:** when the two folders are mounted separately, each file is copied and checked before the old one goes, so a large library takes a while. The slower of the two disks sets the pace. On Unraid's array that is mostly writing: its documentation gives 20 to 40 MB a second for the default write mode, and 40 to 120 for Turbo Write (Settings → Disk Settings → Tunable (md_write_method)), for which every disk spins ([Arrays](https://docs.unraid.net/unraid-os/using-unraid-to/manage-storage/array/overview), read on 25 December 2026). On one mount an album takes a moment. The sheet says which it is.
- **Undo**, in an album's Changes, moves it back, or deletes its copy. A copy is deleted only while its original is still in the old folder, with the same music: if it isn't, the copy stays, and a message says why. What was written to the album since is undone with it, and listed before you confirm: see [History and Undo](history.md).

**Into another library's folder:** the albums become that library's. They show there, and are written the way it is: its players, names and ID3 version. One folder never mixes two styles. **New library** then adds no library: the albums go into the one that is there.

**Changing it later:**
- While no album has gone, the library can be its old folder again, or use another new one.
- Once albums are in the new folder, the library stays there. The ones still to go can be moved instead of copied, or the other way round.
- **Clean in place** then lets go of the old folder (the button says **Keep only** the library's folder): the curator forgets it, and what is still in it stays on disk as it is. The sheet says how many albums' changes can't be undone any more after that.
- Albums with changes waiting to be written are worked out again for the new place, with no new look-ups.

## When the music isn't there

If a check finds no music in a library that had albums, nothing is forgotten: Home, Library and Identify say that its folder is empty (or isn't there) and ask whether its disk or share is connected. Nothing is moved or copied into it meanwhile: a job that needs it waits, and carries on by itself once it is back.

- **Check again** looks once more.
- **It really is empty** (or **It is gone for good**) forgets the albums the curator knew. No file is touched.

## Mixed folders

A folder can hold songs of many albums; [Mixed folders](mixed-folders.md) says what Identify makes of it. Where the songs go that make up no album is set in **Settings → Libraries**, under **Single songs**:

- **Each in its own album:** every track goes to its album's folder, with that album's tags. This is the choice at first. A song that MusicBrainz has on no album stays where it is until you choose another way for it.
- **One collection:** one collection by Various Artists, in the folder they are in.
- **One folder for each artist:** each artist gets a folder called Loose tracks.

In Identify you can choose another way for any of them. What was written already stays as it is.

Three limits are part of the library's profile, in **Settings → Profiles**, under Mixed folders:

- **Show an album from:** 3 songs at first, from 2 to 10. With fewer, they are single songs. A lower number lists more albums you have only a little of.
- **Albums with less than this last:** half at first (a quarter, half, three quarters or all). Complete albums are listed first, and those with less than this of their tracks after all others.
- **A song is unsure below:** 80% at first, from 50% to 100% in steps of 5. That is how well its sound must match, unless its tags name the same song. Unsure songs wait for your yes. A lower score asks you less often, and lets more wrong songs through.

They hold at once, with nothing looked up again. What was written already stays as it is. A watched folder, and a folder the library's music comes from, follow the library's settings.

## Watched folder

A library can watch a folder for new music, such as where downloads or rips land: **Watched folder** in its settings, **Watch a folder for new music**. The folder must be inside a mounted folder, outside every library's, and writable. The curator looks there every minute, 5 minutes, 15 minutes or hour (5 at first).

- A new album is checked and identified once its files have stopped changing for 2 minutes, and its folder's listing hasn't changed for 2 minutes either, so a copy still under way is left alone.
- A sure release waits in Identify for Use, or is written when identifying ends, as the library's profile says. For the others, you pick the release in Identify.
- Once its release is used, the album is tagged and moved into the library's folder by its names, players and ID3 version. The emptied folder is removed; the watched folder itself never is. **Undo**, in its Changes, moves it back and returns its tags.
- A file there that can't be opened is named under the watched folder. It is tried again when something changes there, or once a day.
- Until then it stays in the watched folder. So does an album whose folder already exists in the library: it is never merged.
- The watched folder shows in the library picker as **Incoming for** the library, with its own Home, Identify and Library; the library's Home lists its new albums among the to-dos.
- Turning it off leaves the albums there as they are and drops what waits for them. Changing it to another folder does the same. Both are refused while an album moved in can still be put back (put it back, or clear the undo records in **Settings → Undo**), and while a job of the watched folder is under way.

## Folder and file names

The names follow a pattern of fields. In **Settings → Profiles → Folder and file names**, tap a field to add it, and the sheet shows what the pattern gives. **Back to the default** restores this one:

```
%albumartist%/%year% - %album%/%track% %title%
```

For example, `Example Band/2009 - Paper Lanterns/01 Opening.mp3`.

**The rules:**
- Folders may use album fields only: `%albumartist%`, `%album%`, `%year%`, `%original_year%`, `%albumtype%`, `%label%`, `%country%`. That way an album is never split across folders.
- The file name may also use `%artist%`, `%title%`, `%track%`, `%tracktotal%`, `%disc%` and `%disctotal%`, and needs `%track%` or `%title%`, so two tracks never get the same name.
- In a folder's name, `%albumartist%` is the first credited artist of an album credited to several: "X presents Y" is filed under `X/`. The tags, and `%albumartist%` in a file's name, keep the whole credit. Albums credited to Various Artists stay under `Various Artists/`.
- Each disc of an album is numbered from 1. On an album of several discs, a name without `%disc%` starts with the disc: `2-01 Title`.
- Track and disc numbers are written with two digits.
- A field with no value leaves its place empty; a folder or file name left with nothing becomes `Unknown`.

**Changing the pattern:** albums with changes waiting to be written take the new names, with no new lookups. Albums already written keep theirs until **Rename**, in Library, gives them the new pattern.

## The players that read it

Tags are written so that every ticked player reads them: Gexis Player, Lyrion, Jellyfin and Plex. Gexis Player reads its library through Lyrion. At least one player stays ticked.

**Tracks with several artists:** the players read them in different ways.
- Where the ticked players disagree, the library favours one of them. Its sheet (**Tracks with several artists**) says what each other player then shows.
- By default, the first ticked of Gexis Player and Lyrion, then Jellyfin, then Plex, is favoured.

**ID3 version for MP3:**
- ID3v2.4 is the default, and keeps several artists apart.
- ID3v2.3 is for players that read only that version, such as some car stereos. In it, several artists can't be kept apart, except in Lyrion and Gexis Player.

**Changing the players or the ID3 version:** albums with changes waiting to be written follow at once. Albums already written keep their tags.

## Adding a library

**New library** is on the Library page, in **Settings → Libraries**, and in the list of libraries (tap the library's name at the top of the side menu). It asks in three steps:
1. a profile: one that exists, or **A new profile**, a copy of the one chosen;
2. where the music is (**Browse**), and what happens to the files there: cleaned in place, moved into another folder you pick, or copied there. Both folders must be chosen among the mounted folders: see [Install](install.md#folders);
3. a name, and a summary of what the library will do.

Its last step offers:
- **Load and identify:** adds the library, reads every file, then looks up on MusicBrainz each folder whose files don't name a release yet. It carries on with the browser closed. A release is written only when you use it, unless the profile writes sure releases when identifying ends.
- **Load only:** adds the library and reads every file. Nothing is looked up or changed. Albums whose files already name their MusicBrainz release show in Library; the rest wait in Identify.
- **Back:** returns to the folder. Closing the window before this step's end adds no library.

**While it loads,** Home, Identify and Library show how far it is, and nothing else: first the folders found so far, then how many are read and about how long is left. They open as usual once every file is read. Jobs, Settings and Plugins work meanwhile, and so does another library. You can close the page: loading carries on. If loading is paused, **Resume** carries on.

**If the library's folder can't be read,** as when its share isn't mounted, the check fails and says so. What the curator knows of the library stays as it was.

## Removing a library

**Remove**, beside its name in **Settings → Libraries**, makes the curator forget it: what was read and found for it, its health report, its jobs, its watched folder and its undo records. No music file is touched. The sheet counts what goes first, and says how many albums can't be undone any more, and which artists have a picture of yours put in place of your own that can't be put back afterwards.

It is gone from every page at once, and its folder can be added again straight away; its records are cleared in the background. What only reads or looks things up stops by itself; while albums are being written, wait until that job has finished, or pause it in Jobs. Its profile stays, and so do your keys and settings, also after the last library.

## The library shown

Home, Identify, Library and Jobs show one library.
- On a computer it is named at the top of the side menu.
- On a phone it is named in the top bar, beside the page.
- Tapping it opens **Show a library**, which lists every library, with **New library** and **Library settings**.
- Picking one reads or writes nothing.
