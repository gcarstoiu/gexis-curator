# 0029 Claude merges and carries on; George hears at each phase's end

- **Date:** 2026-12-15
- **Decided by:** George (paraphrased, not his exact words)
- **Status:** Accepted
- **Amends:** [0009](0009-roles-and-working-agreement.md)

## Decision

Work no longer stops to wait for George. Claude merges its own pull requests, and tells George once, at the end of each phase.

## Intent

George said this in Claude Code on 15 December 2026, after merging pull request #12: he no longer wants pauses where the work waits for him, he asked Claude to merge on his behalf, and he wants to hear at the end of each phase.

## Consequences

Claude's reading of "no waiting", to be confirmed or corrected by George at the first phase report:

- Claude merges a pull request once CI passes and Claude's own checks are done, and records the checks in the pull request. The rules on force pushes and deleting branches still apply.
- The calls 0009 reserves for George (anything visible in the UI, changes to users' files, new outside services or keys, defaults and scope) no longer hold the work up. Claude takes the option it would have recommended, after the same research, and records it as Claude's call for George's review. UI is still drawn on the design canvas before it is built.
- At each phase's end, Claude reports what was done, every call made in George's place, what is open, and where the preview runs. George confirms or reverses each call there. Claude then carries on with the next phase.
- Claude doesn't drop or add roadmap outcomes on its own: such a change waits for the phase report.
