# 0028 New passwords are checked against Have I Been Pwned

- **Date:** 2026-12-15
- **Decided by:** George (paraphrased, not his exact words)
- **Status:** Accepted

## Decision

A password being set is checked with the free Pwned Passwords service of Have I Been Pwned. A password found there, because it has turned up in a data breach, is refused. If the service can't be reached, only the length is checked ([0026](0026-password-at-least-15-characters.md)).

## Intent

George chose this in Claude Code on 15 December 2026, from three options Claude presented: this one, which Claude recommended; a list of common passwords shipped with the curator; and no check. The question followed NIST's rule that a new password SHALL be checked against known common, expected or compromised passwords ([SP 800-63B-4, section 3.1.1.2](https://pages.nist.gov/800-63-4/sp800-63b/authenticators/), read on 15 December 2026). He gave no further reason.

Facts given with the question, checked the same day:

- The shipped list would have been the UK NCSC's 100,000 most common passwords, as kept in SecLists (MIT). Only 331 of its 99,840 entries are 15 characters or longer, so it would have blocked very little.
- Have I Been Pwned's API page says no authorisation is required for the free Pwned Passwords API.
- A test lookup from R2D2 sent the first 5 characters of a SHA-1 hash, `5BAA6`, and got back 1,991 lines, each a hash ending with a count. The full hash of the word "password" was among them, with a count of 52,373,976.

## Consequences

- Pwned Passwords is a new outside service. The password never leaves the curator: only the first 5 characters of its SHA-1 hash are sent, and the answer is compared locally. The request asks for padded answers, so their size reveals less.
- The request goes through the service's limiter with the curator's User-Agent, like every other.
- First start and changing the password show the refusal drawn on the design canvas, once George approves its wording.
