# 0019 The web page needs a password, set at first start

- **Date:** 2026-12-14
- **Decided by:** George (paraphrased, not his exact words)
- **Status:** Accepted

## Decision

The first visit to the curator's web page asks for a password to be set. After that, opening the page needs it. A forgotten password is reset by removing one file from the `/config` folder on the server.

## Intent

George chose this in Claude Code on 14 December 2026, from three options Claude presented: this one, which Claude recommended, an optional password that is off by default, and no login. He gave no further reason. Anyone who can open the page can approve changes to a library, undo them and change settings.

## Consequences

- Installing takes one extra step: setting the password on the first visit.
- Phase 2 designs the first-start and login screens. Phase 3 builds them.
- How the service stores the password and keeps the session is set out in [ARCHITECTURE.md](../ARCHITECTURE.md), section 4.
- Resetting needs access to the server's files, not just to the web page.
