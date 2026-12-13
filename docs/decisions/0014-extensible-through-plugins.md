# 0014 Extensible through plugins

- **Date:** 2026-12-13
- **Decided by:** George (paraphrased, not his exact words)
- **Status:** Accepted

## Decision

gexis-curator can be extended through plugins, as Gexis Player can. The implementation strategy allows for this from the start.

## Intent

George set this in Claude Code on 13 December 2026, when he asked for the phase plan.

## Consequences

- The curator has its own plugin contract, drafted in Phase 1 and frozen before the first release ([DEVELOPMENT.md](../DEVELOPMENT.md#plugins)).
- The first release's own sources and player profiles are written as plugins.
- Roadmap outcomes M17 (Must) and S14 (Should) are proposed and wait for George's go-ahead.
