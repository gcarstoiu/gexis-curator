# 0022 Each library lists the players that read it

- **Date:** 2026-12-15
- **Decided by:** George (paraphrased, not his exact words)
- **Status:** Accepted

## Decision

Instead of one player profile, each library lists the players that read it, as checkboxes. The curator writes tags that every ticked player reads. Where they disagree, the settings say which player shows the tags correctly and what the others show, and the user picks which player to favour.

## Intent

George asked on the design canvas how the profiles differ, and whether setting Lyrion would break Plex or Jellyfin. [Finding 005](../findings/005-what-players-read.md) showed that most tags can be written one way all three read, and that tracks with several artists are the exception. He then chose this in Claude Code on 15 December 2026, from two options Claude presented: this one, which Claude recommended, and one profile per library as planned. He gave no further reason.

## Consequences

- M15's player profiles stay, one plugin per player. The curator combines the profiles of the players a library ticks ([PLUGIN-CONTRACT.md](../PLUGIN-CONTRACT.md)).
- The only disagreement found so far is tracks with several artists when Plex reads the same folder as Lyrion, Gexis Player or Jellyfin. Which side is favoured by default is not decided yet.
- Gexis Player reads its library through Lyrion, so ticking it gives the same tags as Lyrion.
- Phase 7 checks the combined tags in each ticked player.
