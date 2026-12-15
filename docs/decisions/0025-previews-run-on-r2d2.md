# 0025 Previews run on R2D2, started by Claude

- **Date:** 2026-12-15
- **Decided by:** George (paraphrased, not his exact words)
- **Status:** Accepted

## Decision

A branch's preview runs in Docker on R2D2. Claude starts it from the image GitHub built for that branch, with a fresh copy of the test sample, and George opens it on R2D2 at `http://localhost:8484`.

## Intent

George chose this in Claude Code on 15 December 2026, when giving the go-ahead for Phase 3. Claude offered three options: this one, which Claude recommended; his Unraid server, with George updating a preview container himself; and both, R2D2 for each change and Unraid for release candidates. He gave no further reason.

## Consequences

- George has nothing to set up for a preview. Claude resets the test copy and reads the logs.
- The preview is reached only on R2D2 itself: its firewall lets in only SSH (Claude's notes, 28 October 2026).
- The preview never sees a real library: only a copy of the 76-album test sample ([0011](0011-test-data-freely-licensed-only.md)), kept under `~/projects/scratch`.
- Unraid-specific behaviour, such as permissions and the template, is not seen in previews. Whether to check releases on Unraid is still George's open question ([0012](0012-environment-r2d2.md)).
