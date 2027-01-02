---
title: Artist pictures and biographies
---

Home's to-do list says how many album artists have no picture or biography yet; **Find them** looks them up, after a sheet saying how many and from which sources. An artist is looked up when its albums carry its MusicBrainz artist, and either:
- they sit in one folder of its own, such as `Example Duo/`, holding no one else's albums, and a picture or `artist.nfo` is missing there; or
- it is credited on an album with other artists (see below).

An album credited to several artists, such as one artist presenting another, is filed under the first credited artist (see [Folder and file names](libraries.md#folder-and-file-names)), so an artist's collaborations share its folder. An artist whose albums are still in several folders is left out until they are in one, which **Rename**, in Library, does. Various Artists, which MusicBrainz credits compilations to, is never looked up.

Each picture and text comes from the first source, in the order the library's profile sets in **Settings → Profiles**, that has it (see [Services and keys](services.md)). **Artist pictures**, in Library's panel, does the same for the albums shown or selected. Its sheet lists the sources before it starts, and names those skipped for want of a key and what that costs; keys and the order can be changed there. What is found is written at once into the artist's folder, and its page shows each picture and text with its source and licence:
- `folder.jpg` and `artist.jpg`, the same picture (only `artist.jpg` where tracks lie directly in the artist's folder, as they would show `folder.jpg` as their cover): Jellyfin and Plex look for the first, Lyrion and Gexis Player for the second;
- `fanart.jpg`, a background, when one was found;
- `artist.nfo`, with the biography and its credits, read by Jellyfin and Lyrion's Music & Artist Information plugin.

A look-up never replaces a file already there. A picture you choose by hand takes the place of one the curator wrote; of a picture of your own, only if you tick **Put this one in their place**. Yours is then kept, and **Put back** brings it back. On the Library page's **Artists** view, an artist opens its page with its picture, facts, biography and credits, and **Put back** removes what the curator wrote, in whichever folder it is now, each file only while it is unchanged; what was found doesn't wait to be written again, and the next **Artist pictures** looks the artist up again. Gexis Player shows its own picture sources first, so a picture written here shows there only for artists they lack.

**An album credited to several artists**, such as Duets by two bands, shows each of them under its title, with their picture, else their initials; each opens that artist's page. In **Artists**, the album counts under each of them. **Shown with this album** names the artist whose picture and biography go with the album: the first credited, until **Change** picks another. Their picture and biography are written into the album's folder as `artist.jpg` and `artist.nfo`, never `folder.jpg`, which many players read as the album's cover, and never over a file of your own. Each credited artist is looked up by their own MusicBrainz artist, also one without a folder of their own: what is found is kept in the curator, and written only into the albums shown with them.

An artist's page shows its **Picture** and **Biography**, each with where it comes from and **Change**: every service's pictures, as Find a picture… shows them, and every biography found, the one shown marked; **Save** makes the ticked ones the ones shown, written again where they were written. **Put back** removes what was written for the artist, in its own folder and in the albums shown with it.

**Look for**, at the top of **Find a picture…**, changes the name that is looked for. When an artist is several, such as two names joined by "&", each name is a tap away; any other can be typed. MusicBrainz says which artists have that name: pick one, or look by the name alone. What you choose is written for the artist whose page you came from.

**The web** can be searched too, once you set how in Settings → Services and keys. **Or paste a picture's address** takes one you found yourself.

**Find a picture…** on an artist's page asks every source at once for its pictures, and for backgrounds under **Background**, and shows all they offer in one grid, largest first, with each one's size and source; Wikimedia Commons' keep their author and licence. A source without its key or switched off says so. The one chosen is written into the artist's folder at once, and **Put back** on the artist's page removes it; **Upload one** takes a picture of your own. Whatever it was, it is written as JPEG.
