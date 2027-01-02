---
title: Identify
---

**Identify** lists every folder the check found, and the release each one is. Its labels are in two lines. **Releases** counts folders: **To do**, then each state, **Not identified**, **Match found**, **Has MusicBrainz ID**, **Pick a release**, **Mixed folders**, **No match**, **Edited** and **In Library**; and, when there are any, **Not copied**, **Damaged**, **Duplicates** and **On their way**. **Tracks** counts single files, when there are any: **Damaged** and **Don’t play**.

**Group by** puts the folders under their **Artist**, as their files' tags name it, or under the **Folder** they sit in. A group's heading says how its folders stand, folds them, ticks them all, and has **Identify N folders** to look up one artist, or one folder, at a time. The browser remembers the choice.

- **Not identified:** **Identify** looks the folder up on MusicBrainz, after a sheet saying how many folders, which services are asked, and roughly how long it takes. Tick several to identify them together. From 24 folders on, four are looked up at once. With an AcoustID key every file is asked about, and AcoustID answers three a second, so 10,000 files take about an hour at the least. Covers aren't looked for here: that is **Covers**, in Library.
- **Match found:** its best release scores at least the library's **Sure enough at**, AcoustID agrees on every file whose fingerprint it knows, and no file is clearly another recording by its title. It still waits for you: **Use** writes the release's tags into the folder's files, at once, and the album moves to Library. Names, covers and the rest are done in Library, where the album's **Changes** can undo it. **Use all**, above the list, takes every folder with a match at once; tick some to use only those.
- **Pick a release:** no release came close enough. The row names the best one. Open it to see why it isn't sure, and the releases it could be, with their scores. The tracks of the release chosen, each with its file, stand beside the releases, or under the one you tap on a phone; **Use** is with them, and says which edition it writes. **Find the release…** looks for another one by hand, as below. **Paste a release link** takes a MusicBrainz release, or a Discogs release once the Discogs plugin is on; the pasted one is then the one chosen. If it can't be looked up, the folder stays as it was, and its row says why.
- **Files changed:** files were added or changed since the folder was identified. **Identify again** looks it up as it is now. **Use** still works from the opened row; **Use all** leaves such folders out.
- **Couldn't be looked up:** a service didn't answer, or didn't for this folder alone, or the curator couldn't work out what the folder holds; its row says which. **Try again** looks once more; nothing was changed. All other folders are listed and copied as ever.
- **No match:** nothing was found. **Find the release…** looks for it by hand. **It holds several albums** has it identified song by song, as a mixed folder. **Edit** sets every tag by hand. **Save** writes them into the files at once; the folder stays in Identify, marked **Edited**, until **Add to Library** moves it there.
- **Mixed folders:** folders that hold songs of many albums. Each opens on a screen of its own; see [below](mixed-folders.md).
- **In Library:** the folders already identified; **Open in Library** goes to the album.

Where the library's music comes from another folder ([Libraries](libraries.md)), the albums are sent on their way from here:
- **Has MusicBrainz ID:** every file of the folder has a MusicBrainz release ID in its tags, so it isn't looked up, and copying changes no tag. The ID isn't checked: if you doubt it, **Identify** in the opened row looks the folder up. **Keep the ID it has** puts it back as it was.
- **Copy all**, under **To do**, takes every album that can go: those with a match, which get its tags, and those with a MusicBrainz ID, which keep theirs. Its sheet says how many of each, where each goes, what stays, and how much there is to copy.
- **On their way:** asked for, and waiting their turn or being copied. Nothing more is needed.
- **Another edition** of an album in the library goes in by itself, into a folder beside it: `2001 - Tide (deluxe edition)`, or with its format or a number in the brackets.
- **Not copied:** it couldn't go, and says why. Nothing of it was changed.
  - A copy of a release the library has already, whatever its folder is called there, is left where it is by itself, under **Kept copies**, if the one there is whole and sounds no worse. One that is better waits here for your choice. The row says so before you copy, and **Copy all** counts these apart.
  - The row then says what both are. **See the one in Library** opens that one, **Leave this one here** takes it off the list, and **Copy it beside that one** takes it along all the same. **Leave the … that are in Library already**, above the list, does so for all of them.
  - Otherwise put right what is in the way, then **Try again**, or **Identify again** where a file has changed. **Try all again…** takes them together.

An opened folder that had something written to it, such as an edit, shows its **Changes**, each with **Undo** (see [Put back](history.md#put-back)).

Under **Pick a release** and **No match**, **Identify all N again…** looks for all the folders shown again, such as after an update that finds more.

A folder that failed because a service was busy or couldn't be reached is tried again with **Identify**. A failed look-up changes nothing: an album keeps its release and what you edited.

**While identifying runs** you can go on by hand. A folder whose release you pick or use, or that you edit, is left alone by the run.

**Files that don't play** are listed under **Don't play**: they can't be opened, and each says why. Files that play though they are damaged, or that stop early, are under **Damaged** (below):
- One that can't be read is left out, and the rest of its folder is identified. One that can be read is identified with its album.
- The files stay where they are, untouched. The curator can't repair them: put a new copy from the original source in their place, then check the library again.
- **Try them again** plays each once more, from beginning to end, for up to a minute; the rest stay as they were until you press it again. Files that play after all leave the list; where one couldn't be read before, its folder is named, with **Identify it again**.

**Don’t play** lists all of them. Each is read again as the list opens, and says what is wrong: it is empty, holds only zeros, ends too soon, is another sort of file than its name says, or the disk failed. A disk's failure may pass; the others are in the file. A file that plays but is of a sort that holds no tags, such as bare AAC, says so and stays where it is. **Put them in quarantine…** puts them together in one folder, where you can look at them:
- It is `Quarantine`, beside the library's folder, unless you choose another outside the libraries. Each file is in a folder named as its album's, and `What is wrong with these files.txt` lists them.
- In a library the curator changes, they are moved there, and each album's **Changes** can undo it. Out of a folder that albums are only copied from, they are copied, as nothing there is ever changed. They are no longer listed then.

**Damaged music** is told before it goes into your library. The labels at the top of Identify count releases in one line and tracks in the other; **Damaged** is in both, and opens the list:
- **Health check…** plays every file of the folder from beginning to end, without a sound, in every format. Loading only listens to the first seconds and looks at the end. For a large folder it takes hours; you can go on identifying meanwhile, and pause it in Jobs.
- Each damaged file says how much of it is lost, where, and how likely you would hear it: **Hardly audible**, **Probably audible**, **Clearly audible**, or that it doesn't play. How likely is an estimate, from how long the gaps are, how many, and how loud the music is there.
- **You choose what happens to damaged releases.** Until then they are only here, not under To do, and aren't copied. For each level, at the top:
  - **Copy anyway** (or **Move anyway**): they go back to To do and are copied as they are.
  - **Set tracks aside:** only the damaged tracks stay behind; the rest of each release is copied.
  - **Set release aside:** the whole release stays behind.
- A release goes by the level of its worst track. **Change** on its row opens it: choose otherwise for the release, or for one track of it. **Go by its level again** undoes that. The numbered squares show which tracks are copied (blue) and which are set aside (amber).
- What you choose for a level also holds for what a later check finds.
- **Set aside** only marks: the music stays where it is. Put a whole copy in a damaged file's place, then check the folder again: the mark goes by itself. **Save the list** gives all of them as a table, to look for whole copies with.
- A file that can't be opened always stays, as nothing can be written to it. In a folder of single tracks, a level only sets the damaged ones aside.
- In Library, a release that came without some of its tracks says so, "11 of 12 tracks", and one with damaged tracks says how many.
- A few wrong bytes inside an MP3 or WMA file can go unnoticed, and in WAV and AIFF only files that stop early are found.

**How folders make albums.** A folder holding audio files is an album, with these exceptions, each said on its row with its choice:
- **Disc folders** (CD1 and CD2, Disc 1 and Disc 2) inside one folder are one album. **Identify each folder on its own** splits them; **Join the discs again** undoes that.
- **A folder holding two albums** is two albums when the files the best release leaves over are another album, both sure enough on their own. **Identify as one album** keeps it whole; **Split into two albums** undoes that.
- **Tracks stored in another album's folder** belong to their own album, found by their fingerprints, or without AcoustID by their tags. **Leave them there** keeps them out; **Move them here** undoes that.
- Audio files that fit no track stay where they are. So does a file that is clearly another song than the track it would be: it gets no other song's tags, and the row says how many such files there are.

Use writes tags only, so the files stay where they are until **Rename**, in Library, puts disc folders in one folder, brings tracks from other folders, and gives each album of a folder its own.

**Same release twice.** When two folders are identified as the same release, such as a FLAC and an MP3 copy, the library's profile says what happens (**Same new folder**, under Names): **Leave one where it is**, the default, uses the better copy (lossless first, then the higher bit rate) and leaves the other as a copy, as it is; **Keep them apart** gives the second its own folder, named after its format, such as 2012 - Paper Lanterns (MP3); **Wait for you** asks on both rows, with **Choose**, before either can be used.

**What Use writes,** from the release:
- titles, artists and album artists with their sort names, track and disc numbers, the release type, label and country, and the MusicBrainz IDs;
- the release date and the first release date, whole; the disc subtitle; composers with the composer's sort name, lyricists, arrangers and remixers; the work's MusicBrainz ID and the ISRC; the catalogue number, barcode, ASIN, status, format (CD, vinyl, digital), script, language and the release's disambiguation;
- conductors, performers with what they play or sing ("Name (violin)"), the orchestra, producers, engineers and mixers; the work, and for a movement the work it belongs to, with the movement's name and number.

What MusicBrainz has no value for, the file keeps; a date's month and day change with its year. ID3v2.3 files don't take the first release's month and day, which that version can't hold; MP4 and WMA files don't take performers, WMA files no movements. The tags are Picard's names, so other programs read them as Picard's; an orchestra is also written as BAND, which Lyrion shows.

What the players show of them ([Finding 015](https://github.com/gcarstoiu/gexis-curator/wiki/Finding-015-musicbrainz-credits-on-players)): Lyrion the composer (sorted by its sort name), conductor, orchestra, disc subtitle and, for classical albums with a composer, the work; Jellyfin the composer and the full release date; Plex the full release or first release date on the album. The rest stays in the files for other programs.

**Identify, in each library's profile (Settings → Profiles):**
- **Sure enough at**, from 75% to 100% (96% unless changed). 100% is a perfect match: every track, length and tag agrees. A lower score asks you to pick a release for fewer folders, but more of the sure ones can be the wrong release: another edition, or another album with the same songs. A higher one asks you about more.
- **Releases that are sure enough:**
  - **Wait for Use**, the default: nothing is written until you use the release in Identify.
  - **Write when identifying ends:** their tags are written as soon as identifying ends, without being shown first, as one job on **Jobs**. A wrong release is written before anyone sees it; each album can still be undone from its **Changes**, in Library.

Both hold from the next time folders are identified; folders identified already stay as they are until they are identified again. Identifying can be paused and resumed on **Jobs**, and carries on after a restart. Each outside service keeps its own limit, shared by every library.


## Find the release by hand

**Find the release…**, on a folder's opened row, opens a sheet with an artist and an album, filled in from the files' tags, or from the folder's name where the tags are empty. **Fill in from** puts in what the tags say, what the folder's name says, or the artist its sound was recognised as.

1. **Correct a name and search.** What you type is for the search alone: the files get the release's own names once you use it. A letter or two wrong is found all the same. With only the artist, the sheet lists all their albums, those with as many tracks as the folder has files first. Bootlegs and promotional releases aren't in that list; they are found by their name.
2. **Choose an album.** The edition that fits the files best is taken, and **N other editions** offers the rest, each with its score. Files without titles make every score low; the sheet says so.
3. **Check the files.** Each track names its file. Tap a file to give the track another one, or none.
4. **Use** writes the release's tags, as Use does everywhere. A file on no track stays where it is. Then the sheet offers the next folder in the list.

After you correct an artist's name, the sheet offers the other folders that name them the same wrong way: one tap identifies those again by the right name. The names you type are kept with a folder until its files change or its release is used.

## What identifying goes by

Identify looks a folder up by the artist and the album in its files' tags. Where a tag says nothing, the name of the folder, such as `Artist/2008 - Album`, and of each file, such as `01 - Title.mp3`, stands in for it. Where that finds nothing sure, it compares every edition of the album found. Where nothing near is found, it goes by the albums the recognised recordings are on, by names spelled slightly differently, and by the folder's own name.
