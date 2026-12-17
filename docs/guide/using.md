# Everyday use

The curator works in four steps: check, match, review, apply. The Library page shows every album along the way. Each step that starts a job first shows a short sheet saying what will happen, and starts only when it is confirmed.

## Check the library

**Check the library**, at the top of Home (**Check again** once it has been checked), reads every file's tags, covers and folder, and writes the health report. It changes no file. Later checks read only what is new or changed.

## Home

Home shows the library and its health, from the last check:

- **Health:** five figures, each full when all is well:
  - albums fully tagged;
  - albums identified on MusicBrainz;
  - albums with a front cover;
  - albums in one folder;
  - files that can be read.

  Each says what changed since the check before. Where the preview would improve one, it says what it becomes once the preview is applied.
- **To do:** what waits in the preview and in review, albums to try again, albums a match would take, and what only a person can fix: albums without any tags, albums split across folders, files that can't be read. Each has its button.
- **Upkeep:** what isn't about albums: the AcoustID key, plugin updates from the catalogue, and the space undo records use.
- **Latest changes:** the library's last checks, matches, applies, put-backs and edits.
- **The health report:** one line per check that found something, folded. Each opens on its albums and their buttons. Plugins can add checks of their own.

## Library

The **Library** page lists every album of the library shown, as the last check read it.

- **Views:** Albums, By artist, By genre, By year (by decade) and Folders, as they sit on disk. Each shows covers or a list; the list's Album, Artist and Year headings sort it too.
- **Sort:** artist then year, album title, newest or oldest first, or recently added.
- **Search:** one box searches album and artist names, genres, folders, track titles and file names, in the whole library. An album found by a track or a file says which, such as "Track 3: Neon".
- **Filters:** albums not matched yet (their files don't name a MusicBrainz release), and albums without a cover.
- **An album** opens beside the list, or in its place on a phone. It shows its cover, what matching made of it, its folder and its tracks. Its buttons depend on that: Open in Review, Open the preview, Match it, or Match again.
- **Select** picks several albums. **Match again** matches exactly those, after a sheet saying how many and roughly how long. Anything they wait with in review or the preview is replaced. **Edit together** changes their album artist, genre or year.

## Edit

**Edit**, on an album of the Library page or a finding of the health report, changes an album's tags by hand. It opens on what the files have, or on what already waits in the preview for them.

- **The album:** its title, album artist, year and genre. A field its files differ in shows Mixed, and changes only once something is typed; the same goes for several albums edited together.
- **Release:** label, catalogue number, barcode, release date, first release date, country, format, release type, status, language, script, disambiguation, ASIN, and whether it is part of a compilation. A date is typed as a year (2012), or with its month (2012-05) and day (2012-05-04). A month or day needs its year.
- **More:** album artist for sorting, grouping, comments, copyright and web address, written on every track.
- **Identifiers:** the MusicBrainz release, release group and album artist, with a link to the release. They aren't typed: they change by choosing a release, with Match again or a pasted link in Review.
- **Each track:** disc, number, title and artist. Three quick fills number the tracks in file order, take titles from the file names, or put the album artist on every track. The arrow at the end of a track opens every other tag of it:
  - artist for sorting, tracks on the disc, discs;
  - composer and composer for sorting, lyricist, arranger;
  - disc title, subtitle;
  - BPM, key, mood, ISRC and lyrics.

  Below them is what is shown but not edited: the audio (format, length, bitrate, sample rate, bit depth, channels, size), loudness values, the MusicBrainz recording, the AcoustID, and tags other programs wrote under names the curator doesn't know.

The Library page shows an album's release beside its tracks: label, catalogue number, release date and country, first release, format, barcode, with a link to the release on MusicBrainz.
- **The cover:** choose an image from the mounted folders, starting at the album's own, or upload one from this device. JPEG and PNG only. It is embedded in every file and saved as `cover.jpg` (or `cover.png`); the original stays where it is.
- **Names:** an edit that changes a field the library's folder and file names are made from renames the album's files by them: by default the album, album artist, year, or a track's title or number. The editor shows where the first file goes. A label, a genre or a cover alone moves nothing. Without an album artist, the names take the album's most common track artist.

Nothing is written by Edit. **Add to the preview** works the changes out from the files, and the album waits in the **preview**, marked "Edited by you". There it can be applied, edited again, or have its edit removed, after which it waits as it did before.

Fields edited by hand stay as they were set once applied. A later match of the album leaves them alone. **Put back** returns the files as they were, and the fields count as edited no longer.

An album with a file that can't be read can't be edited until that file is set aside or left as it is.

## From the health report

Each finding of the health report, on Home, has a button for what can be done about it.

- **Edit:** for an album with tags missing or disagreeing, track numbers missing or shared, or no release found by matching.
- **Without MusicBrainz IDs:** **Match it** for an album not matched yet, **Open in Review** for one that waits there, **Edit** otherwise.
- **Without a front cover:** **Add a cover** opens Edit at the album's folder.
- **Split across folders:** **Put together** asks which folder the album goes into. When the preview is applied, the other folders' files move there. A file whose name is taken is kept as "name (2)". A folder emptied by the move is removed only if nothing else is in it. Not in a library that builds a clean copy: its originals are never moved. Matched to the same release, the parts land in one folder of the copy.
- **Files that can't be read:** **Choose** between two things.
  - **Move it aside:** into `.set-aside`, a hidden folder in the library's folder, when the preview is applied. Put back returns it. The curator's checks skip hidden folders; whether a player shows them depends on the player, which wasn't checked.
  - **Leave it:** nothing changes on disk. The file moves to "Left as they are", where **Flag it again** undoes that. Matching and editing skip it, so the rest of its album can be matched and edited.

Putting folders together and setting a file aside each change what an album is, so the next **Match new music** matches it again.

## Match new music

**Match new music** looks up albums on MusicBrainz. It takes:

- albums not matched before;
- albums whose files changed since they were matched or written;
- albums a busy service couldn't finish;
- albums skipped in review.

Before it starts, the sheet says how many albums, which services are asked, and roughly how long it takes: at the pace of the library's last match, or else at the public MusicBrainz's pace.

**How sure a match must be:**
- An album is **sure** when its best release is within the distance set in **Settings → Matching** (0.04 unless changed), and AcoustID agrees on every file whose fingerprint it knows. Distance 0 is a perfect match.
- Sure albums wait in the **preview**, unless Settings → Matching says to apply them when matching ends.
- Every other album waits in **review**.

Nothing is written to a file during a match.

**Settings → Matching:**
- **Sure enough below distance**, from 0 to 0.25. A higher value sends fewer albums to review, but more of those chosen without asking can be the wrong release: another edition, or another album with the same songs. A lower one sends more to review.
- **Matches that are sure enough:**
  - **Wait in the preview**, the default: nothing is written until the preview is applied.
  - **Apply when matching ends:** once the match ends, its sure albums are written without being shown first, as one job on **Jobs** ("Applying sure matches"). A wrong release is written before anyone sees it; each album can still be put back from Jobs. Albums picked in review or edited by hand always wait in the preview.

Both apply from the next match; a match holds to the settings it started with. Albums matched already stay where they wait until they are matched again.

Matching can be paused and resumed on **Jobs**, and carries on after a restart. Each outside service keeps its own limit, shared by every library.

## Review

Each album in review shows its candidates, ranked, with why: the distance, the track count and lengths, and the fingerprints. For each album:

- **pick** a candidate, which sends it to the preview;
- **paste a link** to a MusicBrainz release, or to a Discogs release once the Discogs plugin is on;
- **skip** it, and it is asked again in the next match.

An album that failed because a service was busy or couldn't be reached can be tried again with **Retry now**.

## Preview

The preview shows every change, album by album, before anything is written:

- tags, from and to;
- the cover, and where it comes from;
- the new folder and file names.

Untick an album to leave it out, or send it back to review to pick another release.

**Apply** writes the ticked albums. Its sheet says how many albums and files are written. Each file is written as a copy first, then swapped in, and the undo record keeps what each file had. An album whose files changed since it was matched is not applied: match it again.

## Artist pictures and biographies

Home's to-do list says how many album artists have no picture or biography yet; **Find them** looks them up, after a sheet saying how many and from which sources. An artist is looked up when:
- its albums carry its MusicBrainz artist;
- they sit in one folder of its own, such as `Example Duo/`, holding no one else's albums;
- a picture or `artist.nfo` is missing there.

An artist spread over several folders is left out until its albums are in one, which matching and applying them does.

Each picture and text comes from the first source in **Settings → Services and keys → Sources, in order** that has it (see [Services and keys](services.md)). What is found waits in the **preview**, under **Artists**, with its source and licence. Applying it writes into the artist's folder:
- `folder.jpg` and `artist.jpg`, the same picture: Jellyfin and Plex look for the first, Lyrion and Gexis Player for the second;
- `fanart.jpg`, a background, when one was found;
- `artist.nfo`, with the biography and its credits, read by Jellyfin and Lyrion's Music & Artist Information plugin.

A file already there is never replaced. On the Library page's **By artist** view, an artist's name opens its picture, facts, biography and credits, and **Put back** removes what the curator wrote, each file only while it is unchanged. Gexis Player shows its own picture sources first, so a picture written here shows there only for artists they lack.

## Tempo, key, moods and styles

Home's to-do list says how many albums haven't been analysed; **Analyse** works out each track's tempo and key from its sound, on your own server, after a sheet saying how many albums, roughly how long at your settings, and that nothing is written yet. Nothing is sent anywhere. Moods (happy, sad, relaxed, aggressive, party, danceable, acoustic, electronic, instrumental) and about 400 styles need the mood and style models, which you download once in **Settings → Sound** (see [Services and keys](services.md)).

What is found waits in the **preview**, as an album's edit does, with a **Sound** tab listing each track's values:
- a tempo or key is written only to a file that has none, in standard notation for the key ("Am");
- moods are added to the file's moods, and up to three styles to its genres; nothing already there is removed;
- a value the analysis isn't sure enough of is shown in grey and not written. **Settings → Sound → Written when the analysis is** sets how sure: Sure, Fairly sure or Every value.

In ID3v2.3 MP3s, which have no mood frame, moods go in a user text frame named MOOD, and several genres or moods are kept apart by a null character, the one form Lyrion, Jellyfin and Plex all show as separate genres. A track longer than 40 minutes isn't analysed.

What the players show, checked with their default settings:
- **Tempo:** Lyrion. Jellyfin and Plex have no tempo field.
- **Key and moods:** none of the three; they stay in the files for other software.
- **Styles:** as genres in all three, except in M4A files, where Lyrion and Plex show only a file's first genre.

The analysis is slow: measured on a six-core desktop processor, about 9 seconds of processor time per track with the models, 4 without. **Settings → Sound** sets:
- **When it runs:** any time, between two times you choose each day, or paused;
- **Albums at the same time:** each album uses one processor core and, on very long tracks, up to 2.4 GB of memory;
- **Priority:** lowest, so playing and transcoding on the same server come first, or normal.

It runs beside matching and writing, which don't wait for it, and carries on after a restart. The **Jobs** page shows it with Pause and Cancel, and says when its hours hold it.

## Lyrics

Lyrics are off until you turn them on in **Settings → Services and keys → Lyrics from LRCLIB**. Its sheet says first where they come from: LRCLIB, a free, crowd-sourced collection that states no licence for its lyrics, so keeping them in your files is your choice.

With lyrics on, Home's to-do list says how many tracks haven't been looked up; **Find lyrics** asks LRCLIB for each track without synced lyrics, by its title, artist, album and length. What is found waits in the **preview**, with a **Lyrics** tab showing each track's result and the text:
- **synced lyrics** are saved in the track and in a `.lrc` file beside it, with the same name;
- **plain lyrics** are saved in the track and in a `.txt` file;
- lyrics already synced are never changed, and plain ones are replaced only by synced ones;
- instrumental tracks get nothing, and lyrics over 20,000 characters are skipped.

A lyrics file is never written over one already there, and it goes with its track when the curator renames it.

What the players show, checked with their default settings:
- **Plex** shows only the `.lrc` or `.txt` file beside a track, synced where it is a `.lrc`;
- **Jellyfin** shows both, synced, and prefers the file. Lyrics changed inside a track show only after a full metadata refresh;
- **Lyrion** shows the lyrics in the track, with the timestamps as text; with the Music & Artist Information plugin, and Material, they are synced.

## Put back

On **Jobs**, each apply job has a report: the albums written, those not applied and why, and the covers saved.

- **Undo** puts back one album, or every album of the job.
- A file changed since it was written is left as it is, and the report says which.

The undo records are kept until they are cleared, in Settings → Undo, which shows the space they use.

## Covers

- **From the Cover Art Archive:** the release's front cover at 1200 pixels, else at 500. It is used only when its shorter side is at least 500 pixels and its sides differ by at most 5%.
- **Otherwise** the files keep the cover they have.
- **Where it goes:** the cover is embedded in each file and saved in the album's folder as `cover.jpg` (or `cover.png`). A folder's own cover file is kept, unless the cover comes from the Cover Art Archive.
