# Lessons

An entry is added when George corrects Claude, when an approach fails, or when a fact turns out to be wrong. Newest first.

| Date | What happened | Do instead |
| --- | --- | --- |
| 2026-12-14 | Claude called Tom Fahy a "US musician" in a question to George and in chat. Nothing checked said so: MusicBrainz records no country for him, only that his label is Canadian. | Before a fact goes into a question or a choice for George, check it has a source from this session; a plausible detail is not a fact. |
| 2026-12-14 | The "How to check" steps of pull request #5 asked George to spot-check things Claude could check itself: archive and MusicBrainz pages, the finding's figures, HANDOFF. George pointed this out. | Run every mechanical check before asking George, on all items rather than samples, and report the results in the pull request. "How to check" keeps only what needs George's judgement: intent, product choices, and behaviour he sees. |
| 2026-12-13 | The sample collector crashed at its first qualifying album after a late rename left a variable shadowing a function. The background job still reported success, because a trailing `echo` replaced the script's exit status. | After any change to a script, re-run the short trial before a long run. Never end a background command with something that hides its exit status. |
| 2026-12-13 | Decision 0012 named C3PO as the build machine. C3PO was retired as the development machine on 17 September 2026 because builds ran out of memory (Gexis Player's records); the work runs on R2D2. | Check which machine the session runs on (`uname -n`) before recording it. |
| 2026-12-13 | Claude offered to create the GitHub repository before checking its access. The GitHub CLI token was invalid and no GitHub account was linked, so George had to do extra steps. | Check tool access before offering an action that depends on it. |
| 2026-12-13 | The roadmap doc linked Lidarr wiki pages that had only been seen as search snippets; the pages themselves never loaded. The links were removed. | Cite only pages actually opened. Treat a search snippet as a lead, not a source. |
| 2026-12-13 | The roadmap said no independent accuracy benchmark "exists". The evidence was only that none was found. | State the scope of a search. A negative result is a finding, not a conclusion. |
