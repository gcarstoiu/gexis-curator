# 0007 Auto-apply threshold

- **Date:** 2026-12-13
- **Decided by:** George (paraphrased, not his exact words)
- **Status:** Accepted

## Decision

Matches are applied automatically only when beets rates them strong, starting at beets' default distance of 0.04 (about 96% similarity).

## Intent

George chose this from the options presented in planning on 13 December 2026. He gave no further reason. Claude recommended starting from beets' default and tuning it on measured accuracy.

## Consequences

- The threshold is tuned after measuring accuracy on the hand-checked test sample (0011).
- Everything below the threshold goes to the review queue (M6).
