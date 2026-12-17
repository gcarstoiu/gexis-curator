# 0049 Lyrics: off until turned on, gaps filled and plain upgraded

- **Date:** 2026-12-17
- **Decided by:** George (paraphrased, not his exact words), in Claude Code, from questions Claude put to him one at a time; points 4 to 7 are Claude's calls under [0029](0029-claude-merges-and-carries-on.md), for George's review
- **Status:** Accepted
- **Builds on:** [0048](0048-lyrics-before-the-release-mixes-parked.md)

## Decision

1. **Off until the user turns it on.** LRCLIB, the free source with synced lyrics, states no licence for its lyrics, and its maintainer hasn't answered the three issues asking. Turning lyrics on says where they come from and that the source states no licence. Then Home offers to find them, and what is found waits in the preview.
2. **Existing lyrics:** tracks without lyrics get them, and plain lyrics are upgraded to synced ones when the source has them. Synced lyrics already in a file are never touched.
3. **No LRCLIB registration for now.** The curator names itself in its User-Agent, which LRCLIB's docs (17 December 2026) give about 90 requests a minute per IP. Registering would need an account in George's name.
4. **Instrumental tracks:** nothing is written. The curator remembers the answer, so it doesn't ask again.
5. **Plain lyrics only at the source:** they fill a gap now. A later run upgrades them to synced (point 2).
6. **Size:** lyrics over 20,000 characters, the editor's cap, are skipped.
7. **Synced lyrics whose timing runs past the end of the track are dropped,** as beets' lyrics plugin does.
8. **Where they go** (George, after [Finding 013](../findings/013-lyrics-on-players.md)): synced lyrics in the track's lyrics tag and in a `.lrc` file beside it; plain ones in the tag and a `.txt` file. No single form reached Lyrion, Jellyfin and Plex: Plex reads only the files beside the track, and Lyrion's own track info only the tag.
9. **How they are written** (Claude's calls, from Finding 013):
   - line timings only, since every player damaged word timings;
   - one lyrics frame in an MP3, since two made Lyrion show none;
   - a lyrics file never replaces one already there, and goes with its track when apply renames it.

## Intent

George wants synced lyrics above all. No legal source was read, and Claude gave no legal view: that limit was a policy of Claude's, not the evidence. Turning lyrics on stays the user's own choice.

## Consequences

- LRCLIB becomes an outside source, asked only once lyrics are on.
- The research of 17 December 2026 is kept outside the repository with the session's notes. A players check comes before the choice of forms.
