# 0035 Actions say what happens before they start; only what acts looks like it acts

- **Date:** 2026-12-16
- **Decided by:** George (paraphrased, not his exact words); the sheets' wording and the details below are Claude's calls for his review under [0029](0029-claude-merges-and-carries-on.md)
- **Status:** Accepted

## Decision

1. Nothing starts without first saying what will happen. Every action that starts a job, writes, puts back or removes opens a short sheet first. It says how many albums, which services are asked, roughly how long it takes, and what is or isn't written. Its main button starts the action, and Cancel leaves everything as it was.
2. Only what acts looks like it acts. A setting row shows a chevron, and reacts to a press, only when it opens something. In a group of tiles, either every tile opens something, all with the same chevron, or none does.

## Intent

George raised both in Claude Code on 16 December 2026, looking at the preview:
- **Match new music** started a job at once, with no word on what it would do, so a user might be surprised.
- Tiles behaved differently: on Home, some opened something and others only showed information, and Settings mixed the two the same way.

## Consequences

- **The sheets:**
  - *Match new music*, and *Retry now* in Review: how many albums, and why each is taken (not matched before, changed since, a busy service, skipped). Which sources are asked, that nothing is written, and the time.
    - The time comes from the library's last match. Without one, it uses Finding 007's pace against the public MusicBrainz: 14.5 s an album, or 17.2 s with AcoustID.
    - Before a first check there is nothing to match, so the sheet offers the check instead.
  - *Check the library*: it reads, and changes no file.
  - *Apply*: albums and files written, and the undo record.
  - *Put back*: what goes back, and that files changed since are left alone.
  - *Remove plugin*: it stops being used, and its settings are kept.
- **The service:** a match's plan is `GET /api/libraries/{id}/match/plan`.
- **Rows and tiles:**
  - Read-only rows lose their chevron. So do the rows whose change isn't built yet ("Copies go to", "Folder and file names"), and the mode choice, which says it is set when the library is added.
  - Each library tile on Home opens Settings. "Add a library" is gone until adding one is built.
  - The figures in a job report are information, with Open the preview and Open the review below them.
- **Drawn first:** on the canvas (version 68), `design/screens/K-Overviews.dc.html`.
