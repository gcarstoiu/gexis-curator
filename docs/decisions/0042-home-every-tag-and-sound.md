# 0042 Health inside Home, every tag shown and editable, and artist pictures, moods, mixes, tempo and key in the first release

- **Date:** 2026-12-16
- **Decided by:** George (paraphrased, not his exact words), in Claude Code. The read-only exceptions below are Claude's calls under [0029](0029-claude-merges-and-carries-on.md), made at George's invitation to contradict him, for his review.
- **Status:** Accepted

## Decision

1. **Home takes in the health report**, as drawn in option A (canvas version 98):
   - five health meters;
   - what to do, beside the latest changes;
   - the full report folded below, one line per check.

   Health leaves the menu.
2. **Every tag is shown and can be edited.** That includes the release information that matching writes but no screen shows now, for the album and for each track.
3. **Four outcomes move into the first release**, keeping their IDs:
   - S7, artist pictures and biographies;
   - C1, mood and style tags;
   - C2, sound-based mixes;
   - C10, tempo and key.
4. **Release candidate 6 comes once all of it is built.** It carries the fixes from George's check of rc.5 (#52) too.

## Intent

George picked option A from three drawn on the canvas, judging that the first thing a user wants on opening the curator is:
- the library;
- what changed lately;
- what is left to do, upkeep included;
- the library's health.

A separate health screen isn't needed.

He found the release information hidden and wants all of the metadata visible and editable. He saw no field that should be read-only, and invited Claude to say otherwise.

## Claude's calls, for George's review

What stays read-only, and why:

- **The audio's own properties** are shown but not editable. These are format, length, bitrate, sample rate, bit depth, channels and file size. They describe the audio and aren't tags, so writing them would change nothing true.
- **MusicBrainz and AcoustID identifiers** are shown, with a link to the release. They change only by choosing a release (Review's pasted link, or Match again), never by typing. A mistyped identifier would point every player and every later match at another release, and nothing would show the mistake.
- **Loudness values** (ReplayGain, R128) are shown but not editable. They are measured from the audio, and a number typed by hand changes how loud a player plays the track.

Everything else the files carry is editable. That covers:
- titles, names and sort names;
- dates, label, catalogue number, barcode, country, format, status, type and disambiguation;
- genre, comments and lyrics;
- composer, lyricist, arranger and grouping;
- BPM, key and mood.

## Consequences

The new phases come before the first release, which becomes Phase 18 ([DEVELOPMENT.md](../DEVELOPMENT.md)):
- 13, Home with the health report;
- 14, every tag;
- 15, S7;
- 16, C10 and C1;
- 17, C2.

The first release's rule stands: no AGPL component inside the curator's image. Essentia and AudioMuse-AI were recorded in planning as AGPL-licensed, so C1 and C2 are designed around that rule, from research done when their phases start.

S7 needs a new outside service, and C1 may need models downloaded from outside. Which ones is decided in their phases, each as Claude's call for George's review, like the threshold of [0041](0041-matching-settings.md).
