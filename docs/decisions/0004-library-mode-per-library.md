# 0004 Library mode chosen per library

- **Date:** 2026-12-13
- **Decided by:** George (paraphrased, not his exact words)
- **Status:** Accepted

## Decision

Each library is set either to be cleaned in place or to have a clean copy built from it. Both modes are offered.

## Intent

George chose this from the options presented in planning on 13 December 2026. He gave no further reason.

## Consequences

- Preview before any change (M2) applies in both modes.
- Undo (M3) matters most for in-place cleaning.
- The clean-copy mode needs disk space for a second copy of the library.
