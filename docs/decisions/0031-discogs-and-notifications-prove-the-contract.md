# 0031 Discogs and notifications prove the plugin contract, in the first release

- **Date:** 2026-12-16
- **Decided by:** George (paraphrased, not his exact words)
- **Status:** Accepted

## Decision

The plugin contract is proven in Phase 10 by two useful plugins rather than samples, and both join the first release:

- **Discogs** (S8): a metadata source, for albums MusicBrainz lacks.
- **Notifications** (S13): a notifier built on Apprise or Gotify that runs inside the curator's own container. It is not a container of its own.

## Intent

In the Phase 9 report on 16 December 2026, Claude asked George to choose between useful plugins and sample plugins. Claude recommended Discogs and a notifier in its own container. George chose Discogs and a notifier, but said the notifier uses Apprise or Gotify inside the container, not in a separate one.

## Consequences

- S8 and S13 move from Should into the first release ([ROADMAP.md](../../ROADMAP.md)).
- **Apprise, as Claude's call for George's review:** Apprise 2.4.0 (BSD-2-Clause, pure Python, checked on PyPI on 16 December 2026) can send to Gotify as well as to ntfy, email, Telegram and many other services. One plugin then covers Gotify users and the others. Gotify alone would cover only people who run a Gotify server.
- The notifier is of the `python` form, so Phase 10 proves no plugin in its own container. Criterion 3 becomes a plugin of a different kind, the notifier, working the same way as Discogs.
- **The container form, as Claude's call for George's review:** it stays out of contract version 1, because nothing proves it, and comes as version 2 when a plugin needs it, such as an AGPL-licensed analyser (M16).
- Discogs needs a personal access token from a Discogs account, a new outside service and key. A live check needs one of George's, which [TODO.md](../../TODO.md) already lists as asked for when needed.
