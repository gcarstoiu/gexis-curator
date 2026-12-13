# 0015 A project AcoustID application key

- **Date:** 2026-12-13
- **Decided by:** George (paraphrased, not his exact words)
- **Status:** Accepted

## Decision

gexis-curator registers its own AcoustID application key, and the key ships with the curator.

## Intent

George chose this in Claude Code on 13 December 2026, from the options in [Finding 001](../findings/001-acoustid-user-keys.md). Claude recommended it: AcoustID's web service page says the application key belongs to the developer and ships with the application, and borrowing beets' key would identify the wrong application (M14).

## Consequences

- George registers the application at acoustid.org, because registering needs his sign-in. He registered it on 13 December 2026 as gexis-curator 0.1.0, and AcoustID accepted the key the same day.
- Each user supplies only their own AcoustID user key.
- AcoustID's free service is for non-commercial use, which matches the roadmap's Not now on commercial use.
