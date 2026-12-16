# Libraries

A library is one music folder and how the curator treats it. All its settings are in Settings → Libraries.

## What it does with the files

- **Clean in place:** changes the files where they are, after a preview. The undo record keeps what each file had.
- **Build a clean copy:** leaves the originals untouched and writes a tidied copy into another folder. The originals are never written to.

**Copying into another library:** when a library's copies go into another library's folder, they are written the way that library is: its players, names and ID3 version. One folder never mixes two styles.

**Changing it later:** both can be changed at any time.
- Albums waiting in the preview are worked out again for the new place, with no new lookups.
- Albums already written stay as they are.
- Put back returns each album the way it was written: a copy is removed, and an album changed in place gets back what it had.

## Folder and file names

The names follow a pattern of fields. The default is:

```
%albumartist%/%year% - %album%/%track% %title%
```

For example, `AAGSF/2009 - Galaxy Sleep/01 Star.mp3`.

**The rules:**
- Folders may use album fields only: `%albumartist%`, `%album%`, `%year%`, `%original_year%`, `%albumtype%`, `%label%`, `%country%`. That way an album is never split across folders.
- The file name may also use `%artist%`, `%title%`, `%track%`, `%tracktotal%`, `%disc%` and `%disctotal%`, and needs `%track%` or `%title%`, so two tracks never get the same name.
- Track and disc numbers are written with two digits.

**Changing the pattern:** albums waiting in the preview take the new names, with no new lookups. Albums already written keep theirs.

## The players that read it

Tags are written so that every ticked player reads them: Gexis Player, Lyrion, Jellyfin and Plex. Gexis Player reads its library through Lyrion.

**Tracks with several artists:** the players read them in different ways.
- Where the ticked players disagree, the library favours one of them. Its sheet says what each other player then shows.
- By default, the first ticked of Gexis Player and Lyrion, then Jellyfin, then Plex, is favoured.

**ID3 version for MP3:**
- ID3v2.4 is the default, and keeps several artists apart.
- ID3v2.3 is for players that read only that version. In it, several artists can't be kept apart, except in Lyrion and Gexis Player.

**Changing the players or the ID3 version:** albums waiting in the preview follow at once. Albums already written keep their tags.

## Several libraries

**Add a library** is on Home and in Settings → Libraries. It asks for the same choices as first start. The new library is shown at once, and nothing is read until it is checked.

With two libraries or more, the library card at the foot of the side menu picks the one that Home, Library, Review, Preview and Jobs show. Picking one reads or writes nothing.

**While a job of a library runs** (a match, an apply or a put back), changes to what it does with the files and to its names wait until the job has finished.
