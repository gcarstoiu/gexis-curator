# 0037 Libraries are added, changed and switched through sheets

- **Date:** 2026-12-16
- **Decided by:** Claude, under [0029](0029-claude-merges-and-carries-on.md), for George's review at the end of `ph-first-release`. These touch how users' files are written, so each is listed in that report.
- **Status:** Accepted

## Decision

1. **Add a library** opens a sheet with first start's library step: the folder, what it does with the files, where copies go, and the players. It is on Home and in Settings → Libraries.
   - The new library is shown at once. Nothing is read until it is checked.
   - A copy may land in another library's folder; it then follows that library's settings ([0023](0023-copies-follow-the-library-they-land-in.md)).
2. **What a library does with the files, and where copies go,** can be changed at any time in Settings → Libraries.
   - **Albums waiting in the preview** are worked out again for the new place, with no new lookups.
   - **Albums already written** stay as they are, and Put back returns each one the way it was written: a copy is removed, and an album changed in place gets its old tags and names back.
3. **The folder and file names** can be changed in Settings → Libraries.
   - The rules: folders may use album fields only (album artist, album, year, original year, release type, label, country), so an album is never split. The file name needs `%track%` or `%title%`, so two tracks never share a name.
   - Albums waiting in the preview take the new names, with no new lookups. Albums already written keep theirs.
4. **Changes wait while a job runs.** A match, pick, apply or put back of the library holds these changes back until it has finished, because its units read them as they run.
5. **Switching libraries.** With two libraries or more, the sidebar's library card picks the one that Home, Review, Preview, Jobs and Health show. The choice is kept in the browser, and picking reads or writes nothing.

## Why

- `ph-first-release` asks for every library setting to be changeable before the first release. The approved design drew them, but they couldn't be changed.
- The design showed two libraries on Home but had no way to act on the second.
- Reworking the preview without new lookups follows how Phase 7 changed the players (no new requests).
- Put back has to follow how an album was written: undoing an earlier copy by the library's new mode would have written to the originals.

## Consequences

- Each proposed file change now keeps what its name is made from, so a new template renames it without asking again. Proposals made before this have no such record, and keep their paths.
- An apply records whether it wrote in place or as a copy; Put back reads that.
- Drawn on the canvas first (versions 70 and 72), as `design/screens/K-Libraries.dc.html`.
- Found while checking this work: a clean copy also copied the album's tracks a second time, under their old names. Fixed in the same pull request (LESSONS.md).
