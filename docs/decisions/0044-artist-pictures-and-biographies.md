# 0044 Artist pictures and biographies: where, from which sources, in which order

- **Date:** 2026-12-16
- **Decided by:** George (paraphrased, not his exact words), in Claude Code, on the sources and on ordering them. The layout and the default orders are Claude's calls under [0029](0029-claude-merges-and-carries-on.md), shown to George before building; he raised nothing against the layout.
- **Status:** Accepted
- **Amends:** S7's wording in [ROADMAP.md](../../ROADMAP.md) (the Kodi artist information folder)

## Decision

1. **Where:** each album artist's own folder in the library, the one folder holding that artist's albums and no one else's. These files are written there:
   - `folder.jpg` and `artist.jpg`, the same picture;
   - `fanart.jpg`, a background;
   - `artist.nfo`, Kodi's format, with the facts, the biography and their credits.

   They are written through the preview, with an undo record. An existing file is never replaced. An artist without a folder of its own is left out until its albums are in one.
2. **Sources** (George): fanart.tv, TheAudioDB and Wikimedia Commons for pictures, plus Wikipedia for biographies and MusicBrainz for the facts. Not Plex.
   - fanart.tv takes the user's own key, which George fills in.
   - TheAudioDB takes the user's paid key. Its v2 API refuses the free test key.
   - Commons, Wikipedia and MusicBrainz need no key.
3. **Order** (George): for each kind of picture and text, its sources in an order the user sets, each switched on or off. The first that has something is used, so someone paying for TheAudioDB can put it before Commons.
4. **Default orders** (Claude's calls):

   | Topic | Default order |
   |---|---|
   | Artist picture | fanart.tv, TheAudioDB, Wikimedia Commons |
   | Background | fanart.tv, TheAudioDB |
   | Biography | Wikipedia, TheAudioDB |
   | Album cover | Cover Art Archive, fanart.tv, TheAudioDB |

## Intent

The S7 research (16 December 2026) found that none of Lyrion, Gexis Player, Jellyfin or Plex reads the Kodi artist information folder that S7 names. All four read pictures from the artist's own folder, though under different names, which is why the same picture is written twice.

George chose the sources from Gexis Player's research on providers (its Finding 030, decisions 0040 and 0184), and asked for the order to be the user's, since a user paying for one service may prefer it.

## Consequences

- The keys are sent only in request headers (fanart.tv `api-key`, TheAudioDB `X-API-KEY`), never in an address, and only their last four characters are shown.
- What each source gives is credited:
  - in the preview;
  - on the Library page;
  - in `artist.nfo`, as TheAudioDB's terms and Commons' licences ask.
- Biographies come in English: Wikipedia in English, and TheAudioDB's English text.
- Only JPEG pictures are taken, since the names the players look for end in `.jpg`.
- Libraries that build a clean copy are looked up in the library the copy lands in.
- Gexis Player prefers its own picture sources, so a picture written here shows there only for artists those sources lack. Its biographies come from Lyrion's plugin, which reads `artist.nfo` first.
