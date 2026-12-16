# 0040 Editing in the browser, a Library page and a folder explorer, before the first release

- **Date:** 2026-12-16
- **Decided by:** George (paraphrased, not his exact words), in Claude Code. The calls listed below were Claude's, under [0029](0029-claude-merges-and-carries-on.md); George reviewed them on 16 December 2026, naming the page himself and agreeing with the rest.
- **Status:** Accepted

## Decision

S3, editing in the browser, moves into the first release. With it come:

- **Edit on the health report:** an album with no release found is edited by hand; an album split across folders is put together; a file that can't be read is set aside or no longer flagged.
- **A Library page:** every album of the library shown.
  - Views: Albums, By artist, By genre, By year and Folders, as covers or a list.
  - A sort, and a search across album and artist names, track titles and file names.
  - Filters for albums not matched and those without a cover.
  - An album opens with its state, folder and tracks.
- **Several albums at once:** edited together (album artist, genre, year), or matched again.
- **A folder explorer** wherever a folder or a cover image is chosen: a library's folder, where its copies go, and a cover for an album without one.

The work is Phase 12 (`ph-edit-in-browser`); the first release becomes Phase 13 (18 since [0042](0042-home-every-tag-and-sound.md)). Every change made by hand goes to the preview first, like a match's, and is written with an undo record.

## Intent

George first asked for mock-ups for fixing by hand what the health report shows and matching can't fix. He then asked for a page showing every album of a library to explore and edit, with several views, sorting and a search. Next came a folder explorer for adding a library and for picking an album's cover when it has none. He also asked for Claude's two suggestions (a Folders view, and editing several albums at once) to be drawn in. He renamed the editor's action to plain Edit. Once all of it was drawn on the canvas (versions 77 to 83), he gave the go-ahead to build it.

## Claude's calls, reviewed by George

1. ~~The page is named Albums~~: George named it **Library** on 16 December 2026, reversing this call. It shows one library, the one the sidebar's card names. It is second in the menu.
Calls 2 to 7 George agreed with on 16 December 2026.

2. **What is edited by hand stays edited.** Matching the album again later leaves the fields changed by hand as they are.
3. **A library can be any folder inside a mounted one.** Until now it could only be a whole mounted folder. It can never be a folder inside another library, or one holding another library.
4. **A library on a folder mounted read-only can only build a clean copy.** The screens already said so; the service now refuses it as well.
5. **An edit renames an album only when it changes what its names are made from.** That means the album, album artist, year, or a track's title, number, disc or artist. Changing only a genre or a cover moves no file. Once a naming field changes, every file of the album is renamed by the library's names, so the album stays in one folder.
6. **Without an album artist, an edited album's names take its most common track artist.** Otherwise a loose album would be filed under "Unknown". The tags themselves aren't changed by this.
7. **A cover chosen by hand is used at any size.** The rule of at least 500 pixels and square applies only to covers fetched from the Cover Art Archive. The explorer warns when an image isn't square.

## Consequences

- The roadmap lists S3 in the first release, with its ID kept.
- The designs are in `design/screens`: K-ByHand, K-Library and Library, K-Explorer, Explorer and Picks.
- Settings no longer explains amber dots: none is left since the defaults were confirmed.
