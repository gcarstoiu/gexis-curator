# 0018 Changes are written to a copy, then swapped in

- **Date:** 2026-12-14
- **Decided by:** George (paraphrased, not his exact words)
- **Status:** Accepted

## Decision

When the curator changes a music file, it writes the new tags into a copy, checks that the audio is unchanged, and then replaces the original with the copy in one step. It does not rewrite the original file in place.

## Intent

George chose this in Claude Code on 14 December 2026, from two options Claude presented: this one, which Claude recommended, and writing in place as beets does. He gave no further reason.

## Consequences

- A stop in the middle of a write never damages the original. mutagen 1.48.1, which beets uses, rewrites a file in place and moves the audio inside it when a tag grows or shrinks ([ARCHITECTURE.md](../ARCHITECTURE.md), section 3).
- Writing needs free space for one file at a time.
- The changed file is a new file on disk. The service copies its ownership and permissions across. Another name hard-linked to the old file, such as a download client's copy, keeps the old version.
- It matters most for libraries cleaned in place ([0004](0004-library-mode-per-library.md)). In clean-copy mode, only the copy is ever written.
- Phase 6 tests it: the audio checksum is the same before and after a write and after an undo.
