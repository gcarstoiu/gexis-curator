# 0027 A login lasts until the user logs out

- **Date:** 2026-12-15
- **Decided by:** George (paraphrased, not his exact words)
- **Status:** Accepted

## Decision

Once logged in, a browser stays logged in until the user logs out from it. Closing the browser, and restarting or updating the curator, don't end the login.

## Intent

George chose this in Claude Code on 15 December 2026, from three options Claude presented: 30 days, which Claude recommended; until the browser closes; and until the user logs out. He gave no further reason.

## Consequences

- Logins are kept in the service's data folder, so a restart or an update doesn't end them.
- Chrome caps a cookie's life at 400 days from when it was set, and has done since Chrome 104 in August 2022 ([Chrome's developer blog](https://developer.chrome.com/blog/cookie-max-age-expires)). So the login cookie is renewed on each visit. A browser stays logged in as long as it opens the curator at least once every 400 days.
- A browser left logged in stays logged in. Logging out on it, or removing `/config/password` and setting a new password, ends it.
