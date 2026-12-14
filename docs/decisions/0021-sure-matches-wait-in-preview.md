# 0021 Sure matches wait in the preview

- **Date:** 2026-12-14
- **Decided by:** George (paraphrased, not his exact words)
- **Status:** Accepted

## Decision

When a match is sure enough (below the threshold of [0007](0007-auto-apply-threshold.md)), the curator chooses it without asking, but does not write it. It waits in the preview with every other proposed change until the user applies it. One action applies all of them.

## Intent

George chose this in Claude Code on 14 December 2026, from three options Claude presented: this one, which Claude recommended; a per-library setting that holds them by default; and writing them straight away. The question arose while designing the preview screen in Phase 2. The roadmap said both that nothing changes without a preview (M2) and that strong matches are applied automatically (M4). He gave no further reason.

## Consequences

- M2 holds as written: no file is written before its changes have been shown.
- M4's "applied automatically" now means chosen without asking, and then applied from the preview.
- A first scan of a large library ends with one apply step for the user.
- There is no setting for writing sure matches straight away. Adding one later would be a new decision.
