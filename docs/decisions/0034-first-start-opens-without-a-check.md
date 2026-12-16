# 0034 First start opens the curator without starting anything

- **Date:** 2026-12-16
- **Decided by:** George (paraphrased, not his exact words); the wording is Claude's call for his review under [0029](0029-claude-merges-and-carries-on.md)
- **Status:** Accepted

## Decision

First start ends on a step called Ready. Its main action opens the curator and starts nothing: the library is added, and no file is read. Checking the library is offered beside it, as the second action, and stays on Home and the Health page for later.

## Intent

George asked for it in Claude Code on 16 December 2026: people may want to look around the curator before committing anything to their library. He also asked that, if the first check only reads the files, the screen make that clear. It does only read them, so the Ready step says so: checking reads each file's tags, covers and folder for the health report, and changes nothing; nothing is written until a preview is seen and applied.

## Consequences

- The last step was "First check", whose only action started the check; it is now "Ready to look around", with Open the curator first and Check the library now second.
- Home already shows a library that hasn't been checked ("Not checked yet", with Check the library).
- Drawn on the canvas first (version 67), with Home's just-set-up state; `design/screens/Start.dc.html`, `App.dc.html` and `Home.dc.html`.
