---
title: Library
---

The **Library** page lists the albums of the library shown that are identified: their files name a MusicBrainz release, or you added them from Identify after editing them by hand. An album of disc folders is one album, listed by the folder holding its discs. **New library**, at the top, adds another library.

- **Views:** Albums, Artists, Genres, Years (by decade) and Folders. Each but Artists shows covers or a list; the list's Album, Artist and Year headings sort it too.
- **Sort:** artist then year, album title, newest or oldest first, or recently added.
- **Search:** one box searches album and artist names, genres, folders, track titles and file names, in the whole library. An album found by a track or a file says which, such as "Track 3: Neon".
- **Filters:** **+ Add a condition** narrows the albums shown by what they are (artist, album artist, title, genre, year, folder, format, lossless or lossy, number of tracks, when added: in the last so many minutes, hours, days or weeks, or longer ago than that, and old tags), by their sound (sample rate, bit depth, bit rate, tempo, key and mood: an album counts when one of its tracks does), by what the curator did (cover, lyrics, tempo, key and moods, artist picture, changed by the curator), or by a section of the health report. Every condition must hold; a condition with several values takes any of them. A chip opens its condition to change it, and its × removes it. **Save as…** keeps the conditions under a name in the **Filters** menu of every library, where they can be renamed or deleted; a folder condition only finds albums in the library it was made in. Lyrics, tempo, key, moods and hi-res come from the files themselves: the first check after updating to 0.1.0-rc.8 or later reads every file once more to learn them.
- **What each album could use** shows as small icons on its card, and in the list's **Could use** column.

**Library's actions,** in one row above the albums, **Could use**: **Rename**, **Covers**, **Clean up**, **Sound**, **Lyrics**, **Artist pictures** and **Health check**, each with how many albums need it. They act on the albums shown, after search and filter; once albums are selected (**Select**), on those, in a panel that stays in view while you select. Each acts only on the albums that need it, and its sheet says first what it will do. **Start** is your go-ahead: each album is written as soon as something is found for it. All of them can run at the same time (see [Start, and see what came of it](#start-and-see-what-came-of-it)).

- **Rename:** folder and file names, by the library's names (see [Folder and file names](libraries.md#folder-and-file-names)). It puts disc folders in one folder, numbering each file by its disc (1-01, 2-01); brings an album's tracks from another album's folder; and gives each album of a folder holding two its own folder. Audio files that fit no track stay where they are. It never goes into a folder that holds another album: it then gets one beside it, such as `2001 - Tide (MP3)`; an MP3 copy kept inside the album's folder gets one like that too. Where a folder holds the same album twice, the better copy gets the album's folder, and the other one beside it is offered in **Duplicates**. No tag is touched.
  - Scans, booklets and logs go along with an album that has its folder to itself. From a folder with other albums, only its tracks, their lyrics and a file named cover do.
  - The artist's picture and biography go to the artist's new folder with the last of the artist's albums. If the library's names have no folder for an artist, they stay where they are; a box set's own files stay with the box. The run says how many files stayed.
  - Cue sheets and playlists in the album's folder get the new file names. **Undo** brings the old ones back. A list the curator can't open is left as it is, and named.
  - An album whose files can't get the library's names says why on its page, and isn't counted.
- **Covers:** the front cover of each album, from the first of your cover sources, in the order set in **Settings → Profiles**, that has one for the release its files name. Embedded in its files and saved as `cover.jpg`. Its sheet lists the sources in order before it starts, and names those skipped for want of a key; keys and the order can be changed there.
- **Clean up:** clears tags other programs left (see below).
- **Sound:** tempo, key, moods and styles (see below).
- **Lyrics:** from LRCLIB, once turned on in the library's profile (see below).
- **Artist pictures:** pictures, backgrounds and biographies for the albums' artists (see below).
- **Health check:** plays every file from beginning to end, without a sound, and writes nothing (see below).

**Edit** asks before it closes with changes that aren't saved; **Cancel** throws them away at once.

**Edit together**, with albums selected, changes their album artist, genre or year, and writes it into their files at once.

**An album** opens on a page of its own, as an artist does. The search, the filters, the actions for several albums and **New library** are on Library's list alone. **‹** at the top, or the browser's Back, returns to the same place in the list. The page shows its cover, its tag (**Identified**, or **Edited** for one added by hand), its release, its folder, its sound (format, bit depth and sample rate, bit rate; the range of its tempos, its moods and how many tracks have lyrics) and its tracks, each with its tempo, key, moods and whether it has synced (S) or plain (P) lyrics. A track opens on every tag it has, its audio and loudness, the old tags other programs left, and its lyrics, also those in a file beside it; **Edit this track** opens Edit there. **Edit** and **Identify again** come first.

**For this album**, on the album's page, lists the same actions, each saying what the album has, such as "No front cover yet", "Analysed" or "In 2 disc folders; Rename puts them in one", with its button. **Rename**, **Analyse** and **Find lyrics** do it at once, before anything else that runs, and show what was written: the folder before and now, each track's tempo, key and moods, or what LRCLIB had for each track, with **Undo**. **Clean up…** lists the album's old tags, then **Remove them** removes the ticked ones. **Find a cover…** and **Find a picture…** open the finders below.

**Changes**, on the album's page, lists what was written to the album, newest first, each with when and **Undo**, for as long as the undo records are kept (see [Put back](history.md#put-back)).

An album's sound analysis or lyrics look-up asked for here runs at once, whatever the hours set in **Settings → Sound**.

**Artists:** each album artist with its picture, else its initials, and how many albums it has. With a filter on, only artists with an album it shows. An artist opens its page: its picture, facts, links, biography and credits; how far its albums have got (identified, covers, lyrics, sound); its albums here and the compilations it is on as a track artist; then the rest of its discography from MusicBrainz, asked when the page opens, of the release types chosen with **Release types…** there or in the library's profile (albums, EPs, live albums and compilations at first). **Select albums** selects its albums, for Library's panel to act on; **Find a picture…** finds its picture.

**Old tags,** in Clean up's sheets, lists the tags other programs left in the albums that the curator doesn't read, with how many files have each and what one holds: rip logs, old IDs, tagging dates, an ID3 comment under a description of its own such as iTunNORM. Ticked tags are cleared; what you untick is remembered for the next time. A tag Lyrion, Jellyfin or Plex was seen using says which and how, and starts unticked; the five Lyrion shows even over what the curator writes (ORIGINALYEAR, TXXX:YEAR, UNSYNCEDLYRICS, SETSUBTITLE, GRP1) start ticked, so Lyrion shows the curator's values ([Finding 014](https://github.com/gcarstoiu/gexis-curator/wiki/Finding-014-old-tags-players-read)). Titles, artists, lyrics, moods, loudness, MusicBrainz IDs and the rest are never cleared here.

**Folders**, a view, groups the albums by the folder holding theirs, as they sit on disk. How folders make albums is shown in Identify.

## Edit

**Edit**, on an album of the Library page, a folder in Identify or a finding of the health report, changes an album's tags by hand. It opens on what the files have.

- **The album:** its title, album artist, year and genre. A field its files differ in shows Mixed, and changes only once something is typed; the same goes for several albums edited together.
- **Release:** label, catalogue number, barcode, release date, first release date, country, format, release type, status, language, script, disambiguation, ASIN, and whether it is part of a compilation. A date is typed as a year (2012), or with its month (2012-05) and day (2012-05-04). A month or day needs its year.
- **More:** album artist for sorting, grouping, comments, copyright and web address, written on every track.
- **Identifiers:** the MusicBrainz release, release group and album artist, with a link to the release. They aren't typed: they change by choosing a release in Identify, with Identify again or a pasted release link.
- **Each track:** disc, number, title and artist, and below them its tempo (BPM), key, moods and lyrics. Three quick fills number the tracks in file order, take titles from the file names, or put the album artist on every track.
  - **Key** opens the 24 keys, written as players read them: m for minor, such as Am; **No key** clears it.
  - **Moods** are chips: × removes one, and typing adds one, with the moods the sound analysis uses offered. Several moods are written as values of their own, as the analysis writes them; so are several genres typed with a semicolon between them.
  - **Lyrics** opens an editor. Synced lyrics start each line with its time, [00:12.40]; **Remove the times** makes them plain. Written, they go in the track's lyrics tag and in a `.lrc` (synced) or `.txt` (plain) file beside it, made only where no such file is there already.
  - **All tags** opens every other tag of the track: artist for sorting, tracks on the disc, discs; composer and composer for sorting, lyricist, arranger; disc title, subtitle; ISRC. Below them is what is shown but not edited: the audio (format, length, bitrate, sample rate, bit depth, channels, size), loudness values, the MusicBrainz recording, the AcoustID, and old tags other programs wrote under names the curator doesn't know.
- **The cover:** choose an image from the mounted folders, starting at the album's own, or upload one from this device. JPEG and PNG only. It is embedded in every file and saved as `cover.jpg` (or `cover.png`); the original stays where it is.

**Save** writes the changes into the files at once, and the album's **Changes**, in Library, can undo it. An edit never renames: names are Rename's, in Library. From Identify, the folder then stays there, marked **Edited**, until **Add to Library**.

Fields edited by hand stay as they were set. Identifying the album again leaves them alone. **Undo**, in the album's Changes, returns the files as they were, and the fields count as edited no longer.

An album with a file that can't be read can't be edited with it: **Leave it as it is**, at the top, keeps the file where it is, and editing and identifying skip it from then on.

## From the health report

Each finding of the health report, on Home, has a button for what can be done about it.

- **Edit:** for an album with tags missing or disagreeing, track numbers missing or shared, or no release found.
- **Albums without MusicBrainz IDs:** **Identify** for an album not identified yet, **Open Identify** for one that waits there, **Edit** otherwise.
- **Albums without a front cover:** **Add a cover** opens Edit at the album's folder.
- **Albums split across folders** hold different tracks of one album; two copies of an album are under **Duplicates** instead. **Put together** asks which folder the album goes into; the other folders' files move there at once. A file whose name is taken is kept as "name (2)". A folder emptied by the move is removed only if nothing else is in it. Not in a library that builds a clean copy: its originals are never moved. Identified as the same release, the parts land in one folder of the copy.
- **Names that can't be read:** folders and files whose names were written in an old character set. They are left out until you rename them on the disk; an album with one of them in its folder isn't renamed, moved or copied.
- **Left out:** recycle bins and snapshots of a server, which the curator neither reads nor changes.
- **Files that don't play:** **Choose** says what is wrong with the file.
  - **Move it there** puts it in quarantine, as above. Identify has the list of all of them, with one button.
  - **Leave it, and stop flagging it:** nothing changes on disk. The file moves to "Albums with files left as they are", where **Flag it again** undoes that. Identifying and editing skip one that can't be read, so the rest of its album can be identified and edited; one that can be read stays with its album.
- **Files that play, but are damaged:** players skip a moment in them, some of the end is missing, or a FLAC file no longer matches its own checksum. That can't be repaired; a new copy from the original source would be whole. **Open the album** shows it.
- **Tracks shorter than on their release,** by 20 seconds or more: a file that was cut without a trace, or another version of the track. **Open the album** shows it.
- **Artists written in several ways:** albums of one artist whose tags spell the name differently, which players show as different artists. **Use one name** writes one spelling into the albums that have another.
- **Albums in more than one format:** as when two copies became one album.

Putting folders together changes what an album is, so it is identified again.

## Start, and see what came of it

An action started for several albums, in Library's panel or from Home, runs in its own sheet:

- **Start:** for which albums, what it changes, which services it asks and how long it takes. Clean up's sheet lists the old tags to clear, with ticks.
- **While it runs:** how far it has got and how many were written, with **Stop**. **Close** leaves it running: its button on Library shows how far it has got, and opens the sheet again. A sound analysis waits for its hours, as set in **Settings → Sound**.
- **What came of it:** how many were written, how many had nothing to add, and how many couldn't be written, with the reason. **Try again** takes those once more, such as after a disk is full or a service was busy. **Undo all** puts back every album of the run. Library keeps a line for the run until you have looked, or press **Clear these**.

**Several at the same time.** Start another action while one runs: each album is taken by one action at a time, and by the next as soon as it is free. A renamed album is found again by the actions still to come.

Nothing waits to be written, and nothing is shown before it is written, but for the old tags. The undo record keeps what each file had. A small change of tags is written into the file itself, its old tags saved first; everything else into a copy that then takes the file's place.

Audio files in an album's folder that fit none of its tracks stay where they are, with their lyrics files; they are neither moved nor copied with the album. Covers, booklets and the other files that aren't audio go with it. The next check of the library reads the old folder on its own, and it waits in Identify as a new folder.
