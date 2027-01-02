---
title: What’s new
description: What changed in the curator, the newest first.
---

What changed in the curator, the newest first. The first release, 0.1.0, is being prepared; until then, release candidates are listed here.

## Release candidate 42, 2 January 2027

- Programs of your own can use the curator: every call is described on the [API page](https://gcarstoiu.github.io/gexis-curator/api/), and 22 of them are promised to keep working after an update. See [Access](access.md#programs-of-your-own).
- Times and dates look alike on every screen, as 11:42 and 2 January.
- Under **Pick a release**, a release that differs in its tracks no longer says that it differs in their number.
- First start says why a music folder under a system path, such as `/opt`, can't be chosen.
- Refresh no longer reckons too much time for lyrics.

## Release candidate 41, 2 January 2027

- **[History](history.md)**, in the menu, lists everything the curator did, by day, each with its **Undo** for the whole action or for one album.
- Undoing a copy or a move takes along what was done to those albums later, and the question names it first.
- Undoing a copy no longer deletes another recording you put in its place under the same file name.
- An album the curator was stopped on three times is put back as it was.
- Two Undos pressed right after each other both happen.
- A folder no longer fails because MusicBrainz went down at that moment.

## Release candidate 40, 1 January 2027

- One folder the curator can't work out no longer keeps a whole list from being shown; its own row says so.
- In [mixed folders](mixed-folders.md), a live, demo or remix version no longer lands on the plain song by its name alone.
- **Copy all** takes less time and memory.
- Mended: albums missing from a list until something else changed, a wrong number of songs on a mixed folder's row, an Undo that refused for good, and an album that stayed "being edited" until a restart.

## Going back to an older version

Release candidates 39 to 41 can open the data of 42. 38 can too, but may not show its list of folders. 34 and earlier can't: back up `/config` before you [update](install.md#updating).
