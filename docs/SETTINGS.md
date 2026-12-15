# Settings inventory

Every setting the curator has, and its default. Defaults need George's go-ahead ([CLAUDE.md](../CLAUDE.md)). Claude proposes a row, and adds it here only once George has confirmed the default. Started in Phase 1, 14 December 2026. How each setting appears on screen is Phase 2's design.

| Setting | Scope | Default | Confirmed |
| --- | --- | --- | --- |
| Distance below which a match is applied without asking | global | 0.04, beets' strong match | George, 13 December 2026 ([0007](decisions/0007-auto-apply-threshold.md)); to be tuned on measured accuracy in Phase 5 |
| Gap between requests to MusicBrainz | global | 2 seconds; never below 1 second, MusicBrainz's published limit | George, 14 December 2026: leaves half the allowance to other tools on the same connection, such as Gexis Player |
| How long undo records are kept | global | Until the user clears them; the settings show the space undo uses | George, 14 December 2026 |
| Whether a plugin installed from the catalogue starts switched on | global | Off until the user switches it on; built-in plugins are not affected | George, 14 December 2026 |
| Web port | container template: the listening port, as an environment variable, and the host port it is mapped to | 8484 | George, 14 December 2026: 8484 by default, changeable in the container template |
| Whether a plugin placed in the plugins folder starts switched on | global | Off until the user switches it on, as for the catalogue's | Claude's call, 15 December 2026, under [0029](decisions/0029-claude-merges-and-carries-on.md); for George's review at Phase 3's end |
| ID3 version of MP3 files | per library; a clean copy in another library's folder follows that library ([0023](decisions/0023-copies-follow-the-library-they-land-in.md)) | ID3v2.4 | Claude's call, 15 December 2026, under [0029](decisions/0029-claude-merges-and-carries-on.md): beets 2.15.0's own default (`id3v23: no`); for George's review at Phase 6's end |
| Naming template for folders and files | per library, as above | `%albumartist%/%year% - %album%/%track% %title%` | Claude's call, 15 December 2026, under 0029: as the approved design draws it (beets 2.15.0's default is `$albumartist/$album%aunique{}/$track $title`); for George's review at Phase 6's end |
| Cover from the Cover Art Archive | global | Its front cover at 1200 pixels, else 500; used when the shorter side is at least 500 pixels and the sides differ by at most 5%, else the files keep what they have | Claude's call, 15 December 2026, under 0029 (beets 2.15.0's fetchart sets no such rule by default: `minwidth: 0`, `enforce_ratio: no`); for George's review at Phase 6's end |
| Cover file saved in the album's folder | global | `cover.jpg` (`cover.png` for a PNG cover); a folder that already has a cover file keeps it, unless the cover comes from the Cover Art Archive | Claude's call, 15 December 2026, under 0029 (beets 2.15.0 names it `cover` too: `art_filename`); for George's review at Phase 6's end |
