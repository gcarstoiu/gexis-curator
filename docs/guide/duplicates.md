---
title: Duplicates
description: Find the same release in more than one folder, choose which copy to keep, and delete the others from disk.
---

A release that is in more than one folder takes room twice, and shows twice in your players. Duplicates lists such releases and lets you keep the best copy and delete the rest. It is in two places:
- **Library → Duplicates**, in the same row as the actions, for albums that are in Library more than once;
- **Identify → Duplicates**, a chip, for folders that are a release Library has already, and for two folders in Identify that are the same release.

**The same release** is the same MusicBrainz release with the same tracks. Another edition is another release, and a song that is also on a compilation isn't a duplicate.

## Choose what to keep

The copy to keep is chosen for you: every track first, then lossless, then the higher resolution or bit rate, then one that is in Library already. Each copy shows **Keep**, **Delete**, or **Can't go**, with what it has and what it lacks.

![Duplicates: one release in two folders, the first marked Keep and the second Delete, each with its format, tracks and size.](pictures/duplicates.webp "Two copies of one release, the one to keep chosen.")

- Tap another copy to keep it instead. Of three or more copies, tap each you want to keep.
- A track known not to play counts as missing, and is named on its copy; a **Health check** before finds what is damaged inside.
- What a copy has that the kept one lacks is said on it, and files only it has can move into the kept one first: tick **Move … into the copy kept first**.
- **Keep both** (or **Keep all 3**) leaves them and stops listing them until another copy turns up. In Identify, the **Kept copies** chip lists them again; in Library, **List them again** does.
- A copy that couldn't be compared is listed, and can't be deleted. Where a file couldn't be read, no copy is chosen to go until you tap the one you want to keep.

## Delete

**Delete … copies…** asks first, listing each folder that goes with its files and size, and what it means: the players no longer find the files after their next scan, a playlist that holds one of these tracks points at a file that is gone, and the folder's own **Changes** go with it. **Every file in the folder goes, not only the music.** A file the curator can't delete, read-only or in use, stays where it is, and a message names it.

> [!WARNING]
> **Delete can't be undone**
> Only a backup brings the files back.

It works only once you tick **I understand these files can't be brought back**. Just before each copy goes, the curator checks that the kept one is there and can be read, and that nothing has changed. If anything has, that copy isn't touched and a message says why.

Delete isn't offered in a folder the curator can't write to, a watched folder, or the folder a library's music comes from.
