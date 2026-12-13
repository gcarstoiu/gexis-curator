# 0008 Local MusicBrainz mirror later

- **Date:** 2026-12-13
- **Decided by:** George (paraphrased, not his exact words)
- **Status:** Accepted

## Decision

The first release uses the public MusicBrainz API. A local mirror comes in a later release (S10).

## Intent

George chose this from the options presented in planning on 13 December 2026. He gave no further reason.

## Consequences

- A first scan of 100,000 tracks can take up to 18.3 hours on MusicBrainz alone (upper bound from code-derived request counts, not measured).
- The job queue (M12) must make that wait visible and resumable.
