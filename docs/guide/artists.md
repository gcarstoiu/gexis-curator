---
title: Artist pictures and biographies
description: Find pictures, backgrounds and biographies for your artists, where they are written, and the artist pages in Library.
---

The curator can find a picture, a background and a biography for each of your album artists, and write them into the artist's folder, where Jellyfin, Plex, Lyrion and Gexis Player look for them. This page covers finding them for many artists, choosing them for one, and the artist pages.

## Find them for many artists

**Artist pictures**, in Library's panel, looks up the artists of the albums shown or selected. Home's **To do** lists **Artist pictures** too, with how many artists are without a picture; tapping it opens Library.

1. Select the albums, or use those shown, and choose **Artist pictures**.
2. The sheet lists the artists, the sources in the order the library's profile sets, and the sources skipped for want of a key and what that costs. Keys and the order can be changed there: see [Services and keys](services.md#sources-in-order).
3. **Start** is the only go-ahead. What is found is written at once into the artist's folder; each picture and text comes from the first source that has it.
4. When it is done, the sheet says what was written and what wasn't. **Put back** removes what was written.

An artist is looked up when its albums carry its MusicBrainz artist, and either:
- they sit in one folder of its own, such as `Example Duo/`, holding no one else's albums, and a picture or `artist.nfo` is missing there; or
- it is credited on an album with other artists (see below).

An album credited to several artists, such as one artist presenting another, is filed under the first credited artist (see [Folder and file names](libraries.md#folder-and-file-names)), so an artist's collaborations share its folder. An artist whose albums are still in several folders is left out until they are in one, which **Rename**, in Library, does. Various Artists, which MusicBrainz credits compilations to, is never looked up.

## What is written

- `folder.jpg` and `artist.jpg`, the same picture (only `artist.jpg` where tracks lie directly in the artist's folder, as they would show `folder.jpg` as their cover): Jellyfin and Plex look for the first, Lyrion and Gexis Player for the second;
- `fanart.jpg`, a background, when one was found;
- `artist.nfo`, with the biography and its credits, read by Jellyfin and Lyrion's Music & Artist Information plugin.

Only JPEG pictures are written; whatever a source gives is converted. Gexis Player shows its own picture sources first, so a picture written here shows there only for artists they lack.

A look-up never replaces a file already there. A picture you choose by hand takes the place of one the curator wrote; of a picture of your own, only if you tick **Put this one in their place**. Yours is then kept, and **Put back** brings it back.

## The artist's page

In Library, the **Artists** view lists the artists; an artist opens its page with its picture, facts, biography and credits, how far its albums have got, its albums in your library, and the releases MusicBrainz lists that you don't have.

- **Picture** and **Biography** each show where they come from, with **Change**. It lists every service's pictures, as **Find a picture…** shows them, and every biography found, the one shown marked; **Save** makes the ticked ones the ones shown, written again where they were written.
- **Find a picture…** asks every source at once for its pictures, and for backgrounds under **Background**, and shows all they offer in one grid, largest first, with each one's size and source; Wikimedia Commons' keep their author and licence. A source without its key or switched off says so. The one chosen is written into the artist's folder at once (**Write this picture** or **Write this background**). **Upload one** takes a picture of your own, and **Or a picture's address, copied from a page** takes one from the web. Whatever it was, it is written as JPEG.
- **Refresh** asks again for what is already there: see [Refresh](refresh.md).
- **Put back** removes what the curator wrote, in whichever folder it is now, each file only while it is unchanged; what was found doesn't wait to be written again, and the next **Artist pictures** looks the artist up again.
- **Select albums** selects the artist's albums in Library.
- **Release types…** sets which of the artist's other releases, from MusicBrainz, the page lists. A release shows when its type and everything else it is are ticked, so a live album needs Albums and Live. Unofficial releases (bootlegs, promotions and pseudo-releases) show only if you tick **Unofficial releases too**. Albums, EPs, Live and Compilations are ticked at first. It is set in the library's profile, under **Artist pages → Release types**.
- **Use one name…** appears when the artist's albums write its name in several ways, so that players show several artists. It writes the name you choose as the artist and album artist on the albums that have another; folders keep their names until **Rename**, and Undo puts the names back.

**Look for**, at the top of **Find a picture…**, changes the name that is looked for. When an artist is several, such as two names joined by "&", each name is a tap away; any other can be typed. MusicBrainz says which artists have that name: pick one, or look by the name alone. What you choose is written for the artist whose page you came from.

**The web** can be searched too, once you set how in **Settings → Services and keys**.

## An album credited to several artists

An album credited to several artists, such as a split release by two bands, shows each of them under its title, with their picture, else their initials; each opens that artist's page. In **Artists**, the album counts under each of them.

**Shown with this album** names the artist whose picture and biography go with the album: the first credited, until **Change** picks another. Their picture and biography are written into the album's folder as `artist.jpg` and `artist.nfo`, never `folder.jpg`, which many players read as the album's cover, and never over a file of your own. Each credited artist is looked up by their own MusicBrainz artist, also one without a folder of their own: what is found is kept in the curator, and written only into the albums shown with them.
