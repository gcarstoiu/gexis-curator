# 0039 AcoustID is one entry in Settings

- **Date:** 2026-12-16
- **Decided by:** George (paraphrased, not his exact words), in Claude Code
- **Status:** Accepted

## Decision

Settings → Services and keys has one AcoustID row. Its sheet then asks how to give the key, as first start's AcoustID step does: Connect with AcoustID, or Paste a key. Nothing starts until a way is chosen and its button pressed.

## Intent

George found two AcoustID rows: one opening the key sheet, and one, "Connect with AcoustID instead of pasting a key", that started connecting at once. He asked for one entry, with the user choosing in it how to give the key. The second row also started something without saying first ([0035](0035-say-what-happens-first.md)).

## Consequences

- The key sheet approved on 15 December 2026 keeps its contents, now behind a choice between its two ways.
- Drawn first on the canvas (version 75), as `design/screens/K-AcoustID.dc.html`.
