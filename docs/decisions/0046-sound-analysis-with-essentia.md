# 0046 Tempo, key, moods and styles with Essentia, inside the image

- **Date:** 2026-12-16 and 17
- **Decided by:** George (paraphrased, not his exact words), in Claude Code, from options Claude put to him one at a time
- **Status:** Accepted
- **Amends:** M16 in [ROADMAP.md](../../ROADMAP.md), and the first release's criterion 1 in [DEVELOPMENT.md](../DEVELOPMENT.md) ("AGPL components are not bundled"); builds on [0045](0045-mood-and-style-models-downloaded-by-the-user.md)

## Decision

1. **Essentia does the analysis, inside the curator's image.** Tempo comes from RhythmExtractor2013 and key from KeyExtractor, each with its confidence. Moods and styles come from MTG's models, run through essentia-tensorflow as MTG published them.
2. **AGPL parts may be bundled** when their source is offered. Each release carries Essentia's source, as it carries the Debian sources ([0036](0036-debian-sources-with-each-release.md)), and the curator links to it.
3. **Results come first, then speed and size:**
   - The image may grow, past the 1.25 GB George accepted for the librosa route.
   - The CPU time is measured on the test sample before building. If the measurements call for it, the analysis jobs are scheduled so they don't overload the server's CPU.
4. **What is written:**
   - **Styles:** as extra genre values.
   - **Moods:** written, in the MOOD tag, or TMOO in ID3v2.4 MP3s. In libraries writing ID3v2.3 MP3s, they go in a user text frame, TXXX:MOOD.
   - **Key:** in standard notation ("Am"). Camelot or Open Key can be added later without changing what is written.
   - A key or tempo the analysis isn't confident about is shown as doubtful in the preview and not written (Claude's call, from the measurement's confidence figures).
5. **MTG's models** are downloaded by each user, never bundled (0045).

## Intent

George's aim is good results, not fast ones. Essentia is the established toolkit, and MTG's models give the results MTG measured only through Essentia's own audio preparation. Re-creating that preparation (the librosa and ONNX route) couldn't be shown to match.

George chose B after an overview of five approaches:
- A, librosa and ONNX in the image;
- B, Essentia in the image;
- C, Essentia in its own container;
- D, AudioMuse-AI;
- E, only freely licensed models.

The measurement of 16 December 2026 is behind it: librosa agreed with Essentia on 70% of tempos and 74% of keys, near misses included.

## Consequences

- Anyone who runs a modified curator as a network service must offer its source, as the AGPL requires. Using the curator unmodified isn't affected.
- Essentia publishes only development builds for Python 3.14, so an exact build is pinned, tested and upgraded on purpose.
- THIRD-PARTY.md lists Essentia and TensorFlow with their licences.
