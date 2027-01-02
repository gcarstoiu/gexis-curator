---
title: History and Undo
description: History lists everything done to the library, newest first, and Undo puts the files back as they were.
---

**History**, in the menu, lists everything done so far, by day, the newest first: what you started, and what a watched folder did by itself. Use it to see what was changed, and to take a change back. Each line says what it was, what came of it, and when. **Show older** reads further back.

![History: what was done today and yesterday, each line with Undo, and one line opened to its four albums.](pictures/history.webp "History, with one action opened to its albums.")

## Undo from History

1. Tap a line to see its albums (or artists). Lines that have nothing to list don't open.
2. Press **Undo**: on the line, for the whole action, or on an album, for that album alone.
3. The sheet asks first, and says what it will do: what the files get back, or how many copies are deleted and where the originals are. It also lists what was done to those albums later, if that goes too, and which albums stay as they are, with why.
4. Press **Undo** to go ahead, or **Cancel**. Progress shows on the line.

![The question before an Undo: how many files of the copy are deleted, that the original stays, and the covers looked up later that are undone too.](pictures/undo.webp "Undo asks first, and lists what goes with it.")

- What you undid stays in the list, with when.
- Where there is no **Undo**, the line says why: no files were changed (as by Identify's look-ups); they were deleted for good; a copy was deleted since as a duplicate; it goes back only with the whole action; its record couldn't be read; or its undo records were cleared in **Settings → Undo**.
- An Undo of anything but a copy or a move, such as Clean up, lyrics or a cover, leaves what was done later as it is where that can be done. Where it can't, the question lists what goes with it.

> [!WARNING]
> **Before you undo a copy or a move**
> It also undoes what was done to those albums afterwards, as the files it was done to go. The question lists it: look whether something you typed is among it.

What an Undo does to the files is under [Put back](#put-back).

## Put back

Each album's **Changes**, on its page in Library, or on its opened row in Identify, lists what was written to that album, newest first, each with when and **Undo**: Identify's **Use**, a run's write, an action of Library (**Rename**, **Covers**, **Clean up**, **Sound**, **Lyrics**), **Refresh**, **Edit**, a copy or a move into the library, putting folders together, one name for an artist, or files set aside in quarantine. The same changes are in [History](history.md).

- **Undo** asks first, then puts back the album's files as they were before that write. A run's sheet offers **Undo all** for every album of the run.
- What was written to an album after that stays: only that one write is taken back, where that can be done. Undoing a copy or a move is the exception: what came after it is undone with it, and listed before you confirm.
- A file changed since by another program is left as it is, and a message names it.
- An album from a [mixed folder](mixed-folders.md) has one **Undo** for its copy, which takes back that album alone.
- Pressed while the job is still writing, the album is put back once it is written.
- With the last album of an artist go the picture and biography the curator wrote for them, if nothing else is in the artist's folder.
- If the disk is full or isn't there, what couldn't be put back stays listed, and **Undo** tries the rest again.
- **Undo of a copy** deletes the copied files, and says how many, with what was added to them since. It refuses if the original isn't in its old folder any more, with the same music: the copy is then the only one. A file you put in the place of a copy, such as a better recording, is yours: it stays, and a message names it.
- If another album has the old folder by now, nothing is moved, and a message says which.
- Nothing the action found waits to be written again: the album is as it was before the action, and Library counts it among the albums that could use that action. Undoing **Use** puts the album back in Identify, sure of its release.

## How long Undo is possible

The undo records are kept until they are cleared. **Settings → Undo** shows the space they use and has **Clear undo records**, which frees that space: the albums written so far can no longer be put back, and their files stay as they are now. Home's **To do** also mentions the space they use.
