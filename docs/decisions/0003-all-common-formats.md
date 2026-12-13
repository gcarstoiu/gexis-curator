# 0003 All common audio formats

- **Date:** 2026-12-13
- **Decided by:** George (paraphrased, not his exact words)
- **Status:** Accepted

## Decision

The first release handles all common audio formats, not only MP3.

## Intent

George chose this from the options presented in planning on 13 December 2026. He gave no further reason.

## Consequences

- Tags are written in each format's own scheme: ID3 for MP3, Vorbis comments for FLAC, Ogg and Opus, MP4 atoms for M4A (M9).
- beets' tag library, mediafile 0.18.0, lists 13 formats, which covers this.
- High-resolution release detection may be worth revisiting; it stays Not now for the first releases.
