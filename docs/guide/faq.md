---
title: FAQ
description: Short answers to what people ask most about the curator, with a link to the page that has the rest.
---

Short answers. The guide has the rest.

## What it is and whether it is for me

### What does the curator do?

It looks up each folder of your music on MusicBrainz, writes the right tags into the files, and can then name folders and files, add covers, artist pictures, lyrics, tempo and key, and find damaged files. It runs as a web page on your own server. Each action says what it will do before it starts, and what it writes can be undone. See [Identify](identify.md).

### Is the curator a music player?

No. It changes the files, and your players read them: Gexis Player, Lyrion, Jellyfin and Plex. Each library has a list of the players that should read it, and tags are written so that every ticked player reads them. The curator plays a file only without a sound, to find out whether it is damaged. See [Libraries](libraries.md#the-players-that-read-it).

### Which audio formats does it handle?

It reads MP3, FLAC, Ogg, Opus, M4A and MP4, AAC, WAV, AIFF, WMA, APE, WavPack, Musepack and DSF files. A file of a kind it can't write to is reported with the reason, and what was written to its album is put back. A bare AAC file holds no tags, so it stays as it is. How much damage it can find depends on the format: see [Health check](health.md#what-it-finds).

### Is it free?

Yes. It is free software, under version 3 or later of the GNU General Public License, and it needs no account of its own. Some outside services it asks, such as MusicBrainz, need no key; a few ask for one, and TheAudioDB's is paid. See [Services and keys](services.md).

## Your files

### Does it change my files without asking?

No, unless you set it to. Identify shows the release it found, and writes its tags only when you press **Use**; every action in Library says what it will do and waits for **Start**. Checking the library only reads. The exception is a profile you set to **Write when identifying ends**: it writes sure releases without showing them first. See [Identify](identify.md#identify-in-the-librarys-profile).

### Can I keep my original files untouched?

Yes. Choose **Build a clean copy** for the library: the curator leaves the originals alone and works on a copy of each identified album in another folder. That needs room for both, and the originals may be mounted read-only. The other two ways, **Clean in place** and **Move into another folder**, change or move the originals. See [Libraries](libraries.md#what-happens-to-the-files).

### Does it rename or move my folders?

Only when you ask. **Use** in Identify writes tags and leaves names alone; **Rename** in Library gives folders and files the names of the library's pattern. Files are moved or copied into another folder only in a library set to do that, and only once you say so. See [Library](library.md#librarys-actions).

### Can I undo what it did?

Yes, in most cases. **History** lists everything done, and each line has **Undo**; an album's **Changes** undoes one write to it. The sheet says first what the files get back. The undo records keep what each file had before, so a tag edit, a cover, lyrics, a rename, a move and a copy can all be taken back. See [History and Undo](history.md).

### What can't Undo bring back?

Copies you delete in **Duplicates**: only a backup brings those back. Also not undone: albums after you press **Clear undo records** in **Settings → Undo**, or after you remove a library or let go of a library's old folder. A file another program changed since is left as it is, and a message names it. Keep a backup of anything you couldn't replace. See [History and Undo](history.md#how-long-undo-is-possible).

## Identifying

### Why did my album get no match?

**No match** means MusicBrainz had nothing for the folder. The curator goes by the artist and album in the tags, then by the folder's and the files' names, and by fingerprints if an AcoustID key is set. Use **Find the release…** to search by hand, **Edit** to set the tags yourself, or **It holds several albums** if the folder is a mix. See [Identify](identify.md#the-states).

### Why does it ask me to pick a release?

**Pick a release** means no release scored high enough to be chosen without asking. The threshold is **Sure enough at**, 96% at first. Open the row to see the releases it could be, with their scores, and the tracks of each beside your files. Choose one and press **Use**. A lower threshold asks less often, and lets more wrong releases through. See [Identify](identify.md#the-states).

### What if it chose the wrong release?

Undo it: the album's **Changes** in Library, or its opened row in Identify, puts the files back as they were, and the album returns to Identify. Then choose another with **Find the release…** or **Paste a release link**. The release may be another edition of the same album: the sheet offers the other editions, each with its score. See [Identify](identify.md#find-the-release-by-hand).

### Why does identifying take so long?

The public MusicBrainz is asked once every 2 seconds, so a large library takes days the first time, longer when MusicBrainz is busy. With an AcoustID key every file is asked about too, and AcoustID answers three a second. Identifying carries on with the browser closed, and can be paused in **Jobs**. See [Services and keys](services.md#musicbrainz).

### Can I make it faster?

Yes, with your own MusicBrainz mirror, such as MetaBrainz's musicbrainz-docker. The curator then asks as fast as the mirror answers, with no gap between requests. Build the mirror's search indexes first, then give its address under **MusicBrainz server**; **Check and save** tests it. Albums already identified keep their results. See [Services and keys](services.md#musicbrainz).

### Do I need an AcoustID key?

No, but files with wrong or missing tags can't be identified without one. AcoustID recognises a file by its sound. Without a key, the curator identifies from the tags, the track count and the lengths. **Connect with AcoustID** does it in two taps, or you can paste a key. It can be added later, in **Settings → Services and keys**. See [Services and keys](services.md#acoustid).

### What is a mixed folder?

A folder that holds songs of many albums: whole albums side by side, single songs, or both. Identify lists it as **Mixed folder** and sorts it on a screen of its own, group by group, and nothing is written until you confirm a group. Each group has its answers chosen already, and you can change any. See [Mixed folders](mixed-folders.md).

### How does it deal with an album on several discs?

Disc folders such as CD1 and CD2 inside one folder are one album. **Identify each folder on its own** splits them, and **Join the discs again** undoes that. **Rename** in Library then puts the discs in one folder and numbers each file by its disc, such as 1-01 and 2-01. See [Identify](identify.md#how-folders-make-albums).

## Library

### Why isn't my album in Library?

Library lists only identified albums. One that is still in Identify, or whose folder was not copied or moved yet, is not there. An album you edited by hand stays in Identify, marked **Edited**, until you press **Add to Library**. Where the library builds a clean copy or moves albums, Library shows the albums of the new folder. See [Library](library.md).

### Why has my album no cover?

The curator looks for a cover by the MusicBrainz release the album's files name, so an album that isn't identified gets none. It also uses only a cover at least 500 pixels on its shorter side and nearly square. Use **Find a cover…** on the album's page to choose from every source, or to upload your own. See [Covers](covers.md).

### Why are there no lyrics?

Lyrics are off until you turn them on, in **Settings → Profiles → Lyrics from LRCLIB**. LRCLIB states no licence for its lyrics, so keeping them in your files is your choice. Once it is on, **Lyrics** in Library finds them; lyrics already synced are never changed, and a lyrics file is never written over one already there. See [Lyrics](lyrics.md).

### Can I change how folders and files are named?

Yes. In **Settings → Profiles → Folder and file names**, a pattern of fields sets them; by default an album goes in a folder named by its artist, then year and title. A change applies to albums waiting to be written; albums already written keep their names until you press **Rename** in Library. See [Libraries](libraries.md#folder-and-file-names).

## Players

### Why doesn't my player show the key, moods or tempo?

Most players have no field for them. Checked with their default settings, Lyrion shows the tempo, and none of the three shows key or moods; they stay in the files for other software. Styles show as genres in all three. Jellyfin and Plex have no tempo field. See [Tempo, key, moods and styles](sound.md#what-the-players-show).

### Why doesn't my player show the lyrics?

Each one reads them in its own way. Checked with default settings, Plex shows only the file beside the track; Jellyfin shows both and prefers the file, and lyrics changed inside a track show only after a full metadata refresh; Lyrion shows the lyrics in the track, synced with the Music & Artist Information plugin and Material. See [Lyrics](lyrics.md#what-the-players-show).

## Damaged and duplicate music

### How do I find damaged files, and can they be repaired?

Run **Health check** in Library, or in Identify for music not yet in the library. It plays every file whole, without a sound, and writes nothing. It can't repair anything: a new copy from the original source would be whole. **Put them in quarantine…** moves files that don't play to a folder outside the library, and **Undo** brings them back. See [Health check](health.md).

### What counts as a duplicate, and which copy is kept?

The same MusicBrainz release with the same tracks, in more than one folder. Another edition is not a duplicate. The copy to keep is chosen for you: every track first, then lossless, then the higher resolution or bit rate, then one already in Library. Tap another copy to keep it instead, or choose **Keep both**. See [Duplicates](duplicates.md).

### Can I undo deleting a duplicate?

No. **Delete** removes every file in the folder, not only the music, and only a backup brings them back. It works only once you tick **I understand these files can't be brought back**. Just before each copy goes, the curator checks that the kept copy is there and can be read. See [Duplicates](duplicates.md#delete).

## Keys, access and privacy

### Do I need any keys?

None is needed to start. An AcoustID key lets it identify files by their sound. fanart.tv's key is free with an account, and TheAudioDB's is paid. Without either, covers come from the Cover Art Archive and artist pictures from Wikimedia Commons only, and no artist backgrounds are found. Keys stay on your server. See [Services and keys](services.md).

### What does the curator send to outside services?

Requests to the services it asks: MusicBrainz, AcoustID, the Cover Art Archive, Wikimedia, and fanart.tv, TheAudioDB, LRCLIB and web search once you set them up, plus GitHub for plugins. Tempo, key and moods are worked out on your server and sent nowhere. The full list, and what each gets, is on [Install](install.md#what-it-contacts).

### Does it ask for a password at home?

Yes, by default. **Ask for the password at home** in **Settings → Access** is on by default. Switch it off, with the current password, and devices on your home network are let in without one, when they open the curator by its number address or a home name. Anything else, a VPN too, is still asked. See [Access](access.md#at-home).

### What if I forget the password?

Remove the file `password` from the curator's data folder, then open the page and set a new one. Every login ends, and the libraries, the changes waiting to be written and the undo records are kept. It needs at least 15 characters. See [Access](access.md#a-forgotten-password).

### Can other programs use the curator?

Yes: a dashboard, a home automation or a script can read what the curator knows, start a check or Identify, use a match and undo an action. The calls are described on the [API page](https://gcarstoiu.github.io/gexis-curator/api/), with those marked that keep working after an update. See [Access](access.md#programs-of-your-own).

## Running it

### How do I install it, and on what?

As one Docker container on a 64-bit x86 machine; the image is built for `linux/amd64` only, so not for an ARM board. Mount a data folder and your music folders, set `PUID` and `PGID` to the user and group that own the music, and open port 8484 in a browser. [Install](install.md) has a Compose file and the `docker run` line.

### Can it run on Unraid or another NAS?

Yes, where the NAS runs Docker containers on x86-64: the container needs a folder for its data, your music folders mounted in, and the user and group numbers that own them. Copying between two mounts is limited by the slower disk, which on Unraid's array is mostly writing. See [Install](install.md#what-you-need).

### Why doesn't it show my music folder?

Only folders mounted into the container can be chosen, and not every path: mounts at or under paths such as `/proc`, `/etc`, `/var`, `/tmp` and `/usr` are left out, and so is the data folder. Mount the music at a path such as `/music` or `/mnt/music`, then open the page again. See [Install](install.md#folders).

### Why can't it write to my music folder?

Either the folder belongs to another user than the one `PUID` and `PGID` name, or it is mounted read-only. The message says "the curator may not write there" or "the folder is read-only". Set the right numbers, or remove `:ro`, or choose **Build a clean copy**, which works with read-only originals. See [Install](install.md#if-the-page-doesnt-open).

### How do I update it, and can I go back?

Pull the new version's image and recreate the container with the same folders; the database is upgraded when it starts, and waiting changes and undo records are kept. Back up the data folder first: an older version may not open a database a newer one has upgraded, so going back can need that backup. See [Install](install.md#updating).

### How do I move it to another server?

Copy the data folder, and start the container there with it. Each library is kept by its folder's path, so mount the music at the same paths as before. If a library's folder is empty or missing, nothing is forgotten: Home asks whether its disk is connected. Back up first. See [Install](install.md#folders).

## When something goes wrong

### The page doesn't open. What do I check?

`docker ps` shows `healthy` beside the container once it is up; it checks itself every 30 seconds, so wait a minute. `docker logs gexis-curator` says why it stopped: a missing or non-numeric `PUID` or `PGID`, a `PUID` of 0, or a data folder the user can't write to. See [Install](install.md#if-the-page-doesnt-open).

### What does it mean when the library's folder is empty or isn't there?

The curator asks whether its disk or share is connected, and forgets nothing. A job that needs the folder waits and carries on by itself once it is back. **Check again** looks once more. **It really is empty** forgets the albums the curator knew, and touches no file. See [Libraries](libraries.md#when-the-music-isnt-there).

### A job is waiting. Why?

Its row in **Jobs** says for what: the library's folder isn't there, a service asked it to wait or is busy, another job has the same albums, the sound analysis's hours haven't come, or the disk is full. Most carry on by themselves. A job waiting for room on the disk needs **Resume**. See [Jobs](jobs.md#a-job-that-waits).

### What happens if the disk fills up while it writes?

The job pauses, and the album it was on is put back as it was, with a message saying so. Free some space, then press **Resume**. If something couldn't be put back, it stays listed, and **Undo** in the album's **Changes** tries the rest. A clean copy needs room for the originals and the copies. See [Jobs](jobs.md#a-job-that-waits).
