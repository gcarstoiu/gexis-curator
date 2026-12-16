# 0041 The threshold and what sure matches do are settings; the app's texts speak to its users

- **Date:** 2026-12-16
- **Decided by:** George (paraphrased, not his exact words), in Claude Code. The calls listed below are Claude's, under [0029](0029-claude-merges-and-carries-on.md), for George's review.
- **Status:** Accepted
- **Amends:** [0007](0007-auto-apply-threshold.md) (the threshold, now changeable) and [0021](0021-sure-matches-wait-in-preview.md) (its last consequence: this is the new decision it asked for)

## Decision

In Settings → Matching:

- **Sure enough below distance** becomes a setting the user changes. Its default stays 0.04.
- **Matches that are sure enough** becomes a setting with two options:
  - **Wait in the preview**, the default, as before.
  - **Apply when matching ends:** sure matches are written as soon as the match ends, without the preview.

Texts in the app describe what a setting does and what it risks for the person using it. They never cite how it was decided in development: decision numbers, findings or phases. The texts that did so are changed.

## Intent

George asked for both on 16 December 2026, while checking release candidate 4. He wanted the threshold's description to say what a higher value risks, not why the default was chosen. He also wanted every text in the app that names a development record removed.

## Claude's calls, for George's review

1. **Both settings are global**, in Settings → Matching, where they were shown. 0021 had offered a per-library choice; one setting is simpler, and a library's own copy mode already decides where files are written.
2. **The threshold runs from 0 to 0.25, in hundredths**, with − and + beside the field and a way back to 0.04. 0.25 is where beets' own medium recommendation ends (beets 2.15.0, `config_default.yaml`: `strong_rec_thresh: 0.04`, `medium_rec_thresh: 0.25`). Above 0.04 the risk line turns amber.
3. **Each match keeps the settings it started with.** The match sheet says what will happen, and the job holds to it.
4. **The settings apply from the next match.** Albums matched already keep their place; a review album within a raised threshold says that matched again, it would be chosen without asking.
5. **Apply when matching ends** applies only the albums that match chose without asking, as one apply job queued after the match ("Applying sure matches" on Jobs). Albums picked in review or edited by hand always wait in the preview. A match that is stopped before its end applies nothing. Each album written keeps its undo record and can be put back from Jobs.
6. **What changed in the texts:**
   - The two Settings rows.
   - The built-in player profiles no longer name a finding.
   - The preview's line on distance follows the setting; it had said every album there was below 0.04, which picked and edited albums need not be.
   - The match sheet, its message and the notification say when sure matches will be written.
   - Add a library no longer promises a preview before every write.

## Consequences

- M2 ("nothing changes without a preview") holds by default. A user who chooses **Apply when matching ends** gives it up for sure matches, and the setting's own text says so.
- The guide's Settings, Review and Preview passages describe both settings.
