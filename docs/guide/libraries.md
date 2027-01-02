---
title: Libraries
---

A library is one music folder and how the curator treats it.

- **Its profile** says how its files are written and what is looked up for them. Several libraries can share one. Profiles are in **Settings → Profiles**.
- **What is the library's own:** its folder, what happens to the files there, the folder they are moved or copied into, and its watched folder. These are in **Settings → Libraries**, beside the profile it uses.

## Profiles

A profile holds:

- the players that read them, the one favoured for tracks with several artists, and the ID3 version for MP3;
- the folder and file names;
- how close a match must be to be chosen without asking, and what sure matches do;
- the limits for [mixed folders](#mixed-folders);
- the sources asked for pictures, biographies and covers, in order, and whether lyrics are looked up;
- how sure the sound analysis must be before a value is written;
- the release types artist pages list.

**Making profiles:**
- **New profile** and **Make a copy** start from an existing profile, with every setting the same.
- A profile can be renamed.
- A profile can be removed. While libraries use it, **Remove** asks which profile they use instead. The last profile stays, as every library needs one.

**Changing a profile** changes every library that uses it. Albums with changes waiting to be written are worked out again, with no new look-ups. Albums already written stay as they are. Matching's settings are used from the next match.

**Which profile a library uses** is its **Profile** row in Settings → Libraries. Another one works its waiting albums out again in the same way.

**Libraries made before profiles** each got a profile of their own, named after them, holding their settings as they were.

## What happens to the files

- **Clean in place:** changes the files where they are, when you use a release or start an action. What each file had is kept for Undo.
- **Move into another folder:** each identified album moves into another folder, named by the library's pattern. What isn't identified stays where it is.
- **Build a clean copy:** leaves the originals untouched, and works on a copy of each identified album in another folder. That needs room for both.

**With another folder, that folder is the library.** Library, its actions, Duplicates and the health report are about the albums there, and every action works on them, as often as you like. Identify lists the folders of the old one.

- **Albums that are ready:** once the old folder is loaded, Identify says how many albums are ready to go, such as those whose files named their release from the start, and Library says so too. **Move all** (or **Copy all**), in Identify, opens a sheet with each album's folder now and after, how much there is to copy, and how much room there is. Nothing goes before you say so.
- **Albums still to identify:** use a release in Identify, and the album goes at once, with its tags written.
- **A folder edited by hand** stays where it is, with its new tags, until you add it: **Add to Library** opens the same sheet for it. With a clean copy the original isn't written to: the copy is made at once, and waits in Identify under the new folder.
- **What goes with an album:** its covers, booklets, scans, lyrics files and whatever else its folder holds, and the files in its artist's own folder, such as a picture or a biography. From a folder with other albums, only its tracks, their lyrics and a file named cover. **Jobs** counts them by kind. An album without a cover arrives without one; **Covers**, in Library, finds it. A music file that can't be read, or that fits no track of the album's release, stays behind. The sheet says beforehand how many there are, and which. After a copy, **Library** lists them for as long as they are only in the old folder.
- **An album whose folder is there already stays** where it is. Identify lists it under **Not copied** (or **Not moved**), with why. Put right what is in the way, then **Try again**; or leave it there.
- **Two mounts:** when the two folders are mounted separately, each file is copied and checked before the old one goes, so a large library takes a while. The slower of the two disks sets the pace. On Unraid's array that is mostly writing: its documentation gives 20 to 40 MB a second for the default write mode, and 40 to 120 for Turbo Write (Settings → Disk Settings → Tunable (md_write_method)), for which every disk spins ([Arrays](https://docs.unraid.net/unraid-os/using-unraid-to/manage-storage/array/overview), read on 25 December 2026). On one mount an album takes a moment. The sheet says which it is.
- **Undo**, in an album's Changes, moves it back, or deletes its copy. A copy is deleted only while its original is still in the old folder, with the same music: if it isn't, the copy stays, and a message says why. What was written to it since has to be undone first.

**Into another library's folder:** the albums become that library's. They show there, and are written the way it is: its players, names and ID3 version. One folder never mixes two styles.

**Changing it later:** it is each library's own, under **What happens to the files** in Settings → Libraries. Two libraries that share a profile can differ.
- While no album has gone, the library can be its old folder again, or use another new one.
- Once albums are in the new folder, the library stays there. The ones still to go can be moved instead of copied, or the other way round.
- **Clean in place** then lets go of the old folder: the curator forgets it, and what is still in it stays on disk as it is.
- Albums with changes waiting to be written are worked out again for the new place, with no new look-ups.

**Libraries that built a clean copy before this** are brought over when the new version starts: the copies' folder is the library, under the same name, and the originals' folder is where its albums come from. No file is touched.

## When the music isn't there

If a check finds no music in a library that had albums, nothing is forgotten: the pages say that its folder is empty and ask whether its disk or share is connected. Nothing is moved or copied into it meanwhile, and jobs wait and carry on by themselves once it is back.

- **Check again** looks once more.
- **It really is empty** forgets the albums the curator knew. No file is touched.

## Mixed folders

A folder can hold songs of many albums; [Mixed folders](mixed-folders.md) says what Identify makes of it. Where the songs go that make up no album is set in **Settings → Libraries**, under **Single songs**: each into its own album (at first), into one collection, or by artist. In Identify you can choose another way for any of them.

Three limits are part of the library's profile, in **Settings → Profiles**, under Mixed folders:

- **Show an album from:** 3 songs at first. With fewer, they are single songs. A lower number lists more albums you have only a little of.
- **Albums with less than this last:** half at first. Complete albums are listed first, and those with less than this of their tracks after all others.
- **A song is unsure below:** 80% at first. That is how well its sound must match, unless its tags name the same song. A lower score asks you less often, and lets more wrong songs through.

They hold at once, with nothing looked up again. What was written already stays as it is. A watched folder, and a folder the library's music comes from, follow the library's settings.

## Watched folder

A library can watch a folder for new music, such as where downloads or rips land: **Watched folder** in its settings. The folder must be inside a mounted folder, outside every library's, and writable. The curator looks there every minute, 5 minutes, 15 minutes or hour (5 at first).

- A new album is checked and identified once its files have stopped changing for 2 minutes, and its folder's listing hasn't changed for 2 minutes either, so a copy still under way is left alone.
- A sure release waits in Identify for Use, or is written when identifying ends, as the library's profile says. For the others, you pick the release in Identify.
- Once its release is used, the album is tagged and moved into the library's folder by its names, players and ID3 version. The emptied folder is removed; the watched folder itself never is. **Undo**, in its Changes, moves it back and returns its tags.
- A file there that can't be opened is named under the watched folder. It is tried again when something changes there, or once a day.
- Until then it stays in the watched folder. So does an album whose folder already exists in the library: it is never merged.
- The watched folder shows in the library picker as **Incoming for** the library, with its own Home, Identify and Library; the library's Home lists its new albums among the to-dos.
- Turning it off leaves the albums there as they are and drops what waits for them. It is refused while an album moved in can still be put back.

## Folder and file names

The names follow a pattern of fields. The default is:

```
%albumartist%/%year% - %album%/%track% %title%
```

For example, `AAGSF/2009 - Galaxy Sleep/01 Star.mp3`.

**The rules:**
- Folders may use album fields only: `%albumartist%`, `%album%`, `%year%`, `%original_year%`, `%albumtype%`, `%label%`, `%country%`. That way an album is never split across folders.
- The file name may also use `%artist%`, `%title%`, `%track%`, `%tracktotal%`, `%disc%` and `%disctotal%`, and needs `%track%` or `%title%`, so two tracks never get the same name.
- In a folder's name, `%albumartist%` is the first credited artist of an album credited to several: "X presents Y" is filed under `X/`. The tags, and `%albumartist%` in a file's name, keep the whole credit. Albums credited to Various Artists stay under `Various Artists/`.
- Each disc of an album is numbered from 1. On an album of several discs, a name without `%disc%` starts with the disc: `2-01 Title`.
- Track and disc numbers are written with two digits.

**Changing the pattern:** albums with changes waiting to be written take the new names, with no new lookups. Albums already written keep theirs.

## The players that read it

Tags are written so that every ticked player reads them: Gexis Player, Lyrion, Jellyfin and Plex. Gexis Player reads its library through Lyrion.

**Tracks with several artists:** the players read them in different ways.
- Where the ticked players disagree, the library favours one of them. Its sheet says what each other player then shows.
- By default, the first ticked of Gexis Player and Lyrion, then Jellyfin, then Plex, is favoured.

**ID3 version for MP3:**
- ID3v2.4 is the default, and keeps several artists apart.
- ID3v2.3 is for players that read only that version. In it, several artists can't be kept apart, except in Lyrion and Gexis Player.

**Changing the players or the ID3 version:** albums with changes waiting to be written follow at once. Albums already written keep their tags.

## Several libraries

**Release types**, in each profile under Artist pages, sets the release types an artist's page lists from MusicBrainz: albums, EPs, singles, broadcasts or other, and those that are also live, compilations, soundtracks, remixes, DJ-mixes, mixtapes, demos, spoken word or field recordings. A release shows when its type and everything else it is are ticked, so a live album needs Albums and Live. **Unofficial releases too** adds those that came out only as bootlegs, promotions or pseudo-releases. Albums, EPs, Live and Compilations are ticked at first.

**New library** is on the Library page, and in the list of libraries. It asks in three steps:
1. a profile;
2. where the music is, and what happens to the files there: cleaned in place, moved into another folder you pick, or copied there;
3. a name.

Its last step offers:
- **Load and identify:** adds the library, reads every file, then looks up on MusicBrainz each folder whose files don't name a release yet. It carries on with the browser closed. A release is written only when you use it, unless the profile writes sure releases when identifying ends.
- **Load only:** adds the library and reads every file. Nothing is looked up or changed. Albums whose files already name their MusicBrainz release show in Library; the rest wait in Identify.
- **Back:** returns to the folder. Closing the window before this step's end adds no library.

**While it loads,** Home, Identify and Library show how far it is, and nothing else: first the folders found so far, then how many are read and about how long is left. They open as usual once every file is read. Jobs, Settings and Plugins work meanwhile, and so does another library. You can close the page: loading carries on.

**If the library's folder can't be read,** as when its share isn't mounted, the check fails and says so. What the curator knows of the library stays as it was.

**Removing a library:** **Remove**, beside its name in **Settings → Libraries**, makes the curator forget it: what was read and found for it, its health report, its jobs, its watched folder and its undo records. No music file is touched. It is gone from every page at once, and its folder can be added again straight away; its records are cleared in the background. What only reads or looks things up stops by itself; while albums are being written, wait until that job has finished. Its profile stays, and so do your keys and settings, also after the last library.

**The library shown:** Home, Identify, Library and Jobs show one library.
- On a computer it is named at the top of the side menu.
- On a phone it is named in the top bar, beside the page.
- Tapping it lists every library, with **New library** and **Library settings**.
- Picking one reads or writes nothing.

**While a job of a library runs** (a match, an apply or a put back), changes to its profile wait until the job has finished.
