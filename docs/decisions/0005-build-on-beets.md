# 0005 Build on beets as the matching engine

- **Date:** 2026-12-13
- **Decided by:** George (paraphrased, not his exact words)
- **Status:** Accepted

## Decision

Matching and tag writing are built on beets (option B), behind our own service layer. We do not write a new matcher.

## Intent

Don't reinvent the wheel, and lower the risk. For context, Claude had found that beets already covers matching and 13 formats under the MIT licence.

## Consequences

- Our service layer keeps beets replaceable later.
- The beets version is pinned and upgraded on purpose.
- Code uses beets' current interfaces, avoiding those marked for removal in 3.0.0.
- beets' AcoustID lookups lack a user key, so that part is patched or replaced (M5).
