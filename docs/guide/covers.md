---
title: Covers
description: Find front covers for many albums at once or choose one for a single album, and where a cover is written.
---

The curator finds front covers for albums that have none, and lets you choose one for any album. There are two ways: **Covers** for many albums at once, and **Find a cover…** for one album.

## Covers, for many albums

**Covers**, in Library's panel, works on the albums shown or selected. Home's **To do** also lists it, with how many albums are without a cover; tapping it opens Library.

1. Select the albums, or use those shown, and choose **Covers**.
2. The sheet says how many albums, which cover sources are asked and in what order, and which are skipped for want of a key and what that costs. Keys and the order can be changed there: see [Services and keys](services.md#sources-in-order).
3. **Start** is the only go-ahead. Each album's cover is written as soon as it is found; the sheet counts how far it is, and you can close it while it goes on.
4. When it is done, the sheet says what was written, what wasn't and why. **Undo** puts back everything it wrote, and each album's **Changes** puts back one.

![The sheet of Covers before it starts: the sources in order, for which albums, what changes, how long it takes and how it is undone.](pictures/action.webp "The sheet of Covers, before anything is asked or written.")

For each album, the sources are asked in your order, and the first that has a good cover is used. A cover is looked for by the MusicBrainz release the album's files name; an album whose files name none gets nothing, so identify it first.
- **Cover Art Archive:** the release's front cover, at 1200 pixels, else at 500, else the original. Where the release's is under 1000 pixels on its shorter side, the front cover of the album's release group is used instead if it has a quarter more pixels.
- **fanart.tv and TheAudioDB:** where their keys are set, by the album's release group.
- A cover is used only if its shorter side is at least 500 pixels and its sides differ by at most 5%.
- A cover takes the place of the one the album has only if it shows another picture at least as large, or the same picture at least a fifth larger. A smaller cover never replaces one.

Otherwise the files keep the cover they have, and the sheet says why nothing was used.

## Find a cover…, for one album

**Find a cover…**, on an album's page in Library and beside the cover in Edit, asks every source at once: the Cover Art Archive (the release's front, back and booklet, then its release group's front), fanart.tv and TheAudioDB where their keys are set, and the pictures in the album's own folder. The web is asked too, once you set how in **Settings → Services and keys**.

All they offer shows in one grid, largest first, each with its size, source and what it is. One smaller than 500 pixels, or not square, is marked.

- From an album's page, choose a cover and **Write this cover**. It is written at once, and the album's **Changes** can undo it.
- From Edit, **Use this cover** goes back to Edit, and the cover is written with **Save**.
- **Upload one** takes a picture of your own. **Or a picture's address, copied from a page** with **Fetch it** takes one from the web.

A cover you chose or uploaded is kept: **Covers** doesn't replace it.

## Where the cover goes

The cover is embedded in each file and saved in the album's folder as `cover.jpg` (or `cover.png`). A cover file already there is replaced, and the old one is kept for Undo. Of `cover.jpg` and `cover.png`, only one is left in the folder.
