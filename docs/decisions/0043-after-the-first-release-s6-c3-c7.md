# 0043 After the first release: genres and lyrics, then offline Discogs

- **Date:** 2026-12-16
- **Decided by:** George (paraphrased, not his exact words), in Claude Code
- **Status:** Accepted

## Decision

Once the first release is out, the next outcomes are, in this order:

1. **S6, consistent genres**, and **C3, lyrics**: Phases 19 and 20.
2. **C7, offline Discogs**: Phase 21.

They keep their IDs. C3 and C7 move from Could to the front of what follows the first release. Where the work already built can serve them, it is reused, not built again:
- for S6, the edit and preview machinery, and the styles of C1;
- for C3, the lyrics field of Phase 14, and Gexis Player's research on LRCLIB (its Finding 030 and decision 0040);
- for C7, the Discogs plugin of 0031.

## Intent

George ordered what comes after the current work (Phases 13 to 18) on 16 December 2026, while Phase 15 was starting.

## Consequences

- [DEVELOPMENT.md](../DEVELOPMENT.md) numbers them 19 to 21, after the first release, with draft criteria settled when each starts.
- [ROADMAP.md](../../ROADMAP.md) marks each as next, in order.
- Each starts with research, as Phases 15 to 17 did, and its UI is drawn on the canvas first.
