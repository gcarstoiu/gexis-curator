# 0009 Roles and working agreement

- **Date:** 2026-12-13
- **Decided by:** George (paraphrased, not his exact words)
- **Status:** Accepted
- **Amended:** 2026-12-13: go-aheads given in a Claude Code session count too
- **Amended:** 2026-12-15: Claude merges and doesn't wait for George within a phase ([0029](0029-claude-merges-and-carries-on.md))

## Decision

George is product manager and functional QA. Claude is architect, designer, developer, analyst and researcher. The project reuses the Gexis Player working setup, adapted.

## Intent

George provides direction and the outcomes to pursue, based on Claude's research, and approves what affects the user experience. Claude's work must rest on checked and validated data, not memory or inference. George checks functionality, not code.

## Consequences

- George's go-ahead, given in claude.ai chat or in a Claude Code session, is needed for: anything visible in the UI; changes to users' files; new outside services or keys; defaults and scope.
- When George isn't available, Claude builds the safest option on a branch, flags it in the pull request and waits.
- Claude makes technical decisions, explains them in chat and logs one line each in the decision index.
- Facts that can't be checked are used only when marked [UNVERIFIED] in the pull request and the decision log.
- Pull requests need passing tests, steps for George to check behaviour, and updated documents. George merges every pull request and doesn't review code.
- Lessons are logged when George corrects Claude, when an approach fails, or when a fact turns out wrong.
- Claude gives a short summary after each session. UI is designed and approved before any UI code is written.
- Documents in the repo: HANDOFF.md, docs/decisions, LESSONS.md, ROADMAP.md, TODO.md, CLAUDE.md and docs/REVIEW.md (weekly).
- Opus for decisions and architecture, Sonnet for implementation.
