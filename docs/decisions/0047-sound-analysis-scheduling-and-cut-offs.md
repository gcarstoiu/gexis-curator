# 0047 Sound analysis: when it runs, and what counts as sure

- **Date:** 2026-12-17
- **Decided by:** George (paraphrased, not his exact words), in Claude Code, for the schedule; the rest are Claude's calls under [0029](0029-claude-merges-and-carries-on.md), for George's review
- **Status:** Accepted
- **Builds on:** [0046](0046-sound-analysis-with-essentia.md), from [Finding 011](../findings/011-essentia-in-the-image.md)

## Decision

1. **The analysis is scheduled, and the user sets the schedule** (George). The measurement put a first analysis of 100,000 tracks at about 205 CPU hours. In Settings → Sound:
   - **When it runs:** any time (default), between two times the user sets, or paused.
   - **Albums at the same time:** from 1 (default) up to the server's processor count. Each album uses one core and, on a 40-minute track, up to 2.4 GB of memory.
   - **Priority:** lowest (default), or normal. Full power, every core at normal priority, is the user's choice.
2. **Written when the analysis is:** Sure (default), Fairly sure or Every value, one setting for tempo, key, moods and styles. The cut-offs for each level are in Finding 011. Values below the chosen level are shown in the preview, in grey, and not written. (Claude's call.)
3. **What is written, and over what** (Claude's calls):
   - A tempo or key is written only where the file has none. One already there, from a DJ program for example, is kept.
   - Moods are added to the file's moods, and styles to its genres; nothing already there is removed.
   - Styles are worked out per album, from the mean over its tracks, at most 3. Tempo, key and moods are per track.
   - A track longer than 40 minutes isn't analysed. The longest measured, 40 minutes, took 2.4 GB.
   - In ID3v2.3 files, several genres and moods are null-separated: joined with "/", every player of [Finding 012](../findings/012-sound-tags-on-players.md) showed them as one combined genre. The null-separated form is outside the v2.3 standard [UNVERIFIED: the standard wasn't read], so other software may show only the first value. (Added 17 December 2026, after Finding 012.)
4. **How it runs** (Claude's calls):
   - Each album is analysed in a worker process of its own, at the chosen priority, with TensorFlow on one thread. Default threads cost 4.3 times the CPU time for identical results.
   - The curator decodes Opus files with Debian's `opusdec` (opus-tools, about 4 MB with its libraries). Every other file goes to Essentia's own loader, as MTG's models were measured with it; Essentia's loaders crashed on Opus. PyAV, used in the measurement, was dropped: its wheel bundles GPL libraries such as x264, whose source each release would then have to carry too.
   - The analysis is a queue of its own beside the library's other jobs, so a days-long first analysis doesn't hold up matching or writing.
   - Results wait in the preview, as an edit does, and are written by the same apply, with the same undo.
   - An album waiting for the user's review is left until it is matched.
   - No NPU or graphics card is used: the TensorFlow inside Essentia's package (2.5.0) has no code for Intel's OpenVINO or Microsoft's DirectML, checked on 17 December 2026.

## Intent

George asked for the schedule to be the user's: the defaults stay as Claude proposed, but a user who wants to give the analysis the whole server may.

The cut-offs follow Essentia's own description of RhythmExtractor2013's confidence ("good" above 1.5). For the key, agreement between Essentia's profiles separated the doubtful keys better than a single profile's strength did. The sample has no ground truth for any of these values, so the levels are a starting point, to be checked against annotated audio.

## Consequences

- The Jobs page shows the analysis as its own job. While the schedule holds it, the job says when it carries on.
- Changing the priority or the number of albums takes effect from the next album.
