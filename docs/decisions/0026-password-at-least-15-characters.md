# 0026 The password is at least 15 characters

- **Date:** 2026-12-15
- **Decided by:** George (paraphrased, not his exact words)
- **Status:** Accepted

## Decision

The password set at first start ([0019](0019-password-at-first-start.md)) must be at least 15 characters long. Up to at least 64 characters are accepted, pasting from a password manager works, and there are no rules on the kinds of characters.

## Intent

George chose this in Claude Code on 15 December 2026, from three options Claude presented: 15 characters, which Claude recommended, 12, and 8. The question came with NIST's current guidance, read the same day from [SP 800-63B-4, section 3.1.1.2](https://pages.nist.gov/800-63-4/sp800-63b/authenticators/):

- a password used as the only login factor SHALL be at least 15 characters; 8 is allowed only as part of multi-factor login, which the curator doesn't have;
- verifiers SHOULD permit at least 64 characters;
- they SHALL NOT impose composition rules, such as mixing character types.

He gave no further reason.

## Consequences

- First start and changing the password refuse anything shorter, with a message drawn in the design first.
- The same section also says a new password SHALL be checked against known common or compromised passwords: George decided how in [0028](0028-new-passwords-checked-for-breaches.md).
