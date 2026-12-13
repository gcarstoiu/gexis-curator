# 0014 Extensible through plugins

- **Date:** 2026-12-13
- **Decided by:** George (paraphrased, not his exact words)
- **Status:** Accepted

## Decision

gexis-curator can be extended through plugins, as Gexis Player can. The implementation strategy allows for this from the start. The first release includes both the plugin contract (M17) and installing plugins from the web interface through a reviewed catalogue (M18).

## Intent

George set this in Claude Code on 13 December 2026, when he asked for the phase plan. Claude proposed the catalogue as a Should, after the first release, as in Gexis Player; George chose to make both Must.

## Consequences

- The curator has its own plugin contract, drafted in Phase 1 and frozen before the first release ([DEVELOPMENT.md](../DEVELOPMENT.md#plugins)).
- The first release's own sources and player profiles are written as plugins.
- Roadmap outcomes M17 and M18 are Must.
- A catalogue phase comes before the contract is frozen, so the plugins that prove the contract are installed from it.
