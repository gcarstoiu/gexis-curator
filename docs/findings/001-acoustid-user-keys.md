# Finding 001 — AcoustID user keys from 1 January 2027

- **Date:** 2026-12-13
- **Phase:** `ph-evidence`, criterion 1
- **Question:** will beets or pyacoustid send a user key with lookups before AcoustID requires one, and what does the curator do if they don't?

## Method and scope

Opened on 13 December 2026:

- [AcoustID web service](https://acoustid.org/webservice) and the AcoustID blog post [Applications will need a user API key for lookups from January 1, 2027](https://blog.acoustid.org/posts/2026-11-19-user-api-keys-required-for-lookups/) (19 November 2026)
- beets and pyacoustid on PyPI, for their latest releases
- Issues and pull requests in [beetbox/beets](https://github.com/beetbox/beets) and [beetbox/pyacoustid](https://github.com/beetbox/pyacoustid) that mention AcoustID, read with the GitHub CLI
- beets 2.15.0's code, from its wheel on PyPI

Not checked: maintainers' plans outside GitHub issues and pull requests; whether AcoustID's link flow works today ([acoustid-server#297](https://github.com/acoustid/acoustid-server/issues/297)); any exception AcoustID grants by email.

## What the checks returned

**AcoustID**

- From 1 January 2027, lookups need the user's key in `user` (or the `Acoustid-User-Key` header) as well as the application key in `client` (or `Acoustid-App-Key`). A lookup without a user key is then refused with error 21, `user_key_required` (web service page).
- This applies to applications registered through acoustid.org. Commercial applications registered through acoustid.biz are not affected. The blog post gives no grace period; maintainers who cannot make the change in time are asked to get in touch.
- A user copies their key from acoustid.org after signing in, or an application gets one through a link flow (`/v2/user/request_link`) that the user approves on acoustid.org. A linked key works only with the application that asked for it and stops working after a year without use (web service page). The blog post said the link flow was "being built now"; the web service page now documents it.
- A user key without a registered application is allowed "a small number of lookups", meant for personal scripts (blog post).
- The page asks for keys in headers rather than in the URL, because URLs end up in logs. The limit is 3 requests per second per user, and the service may slow applications down at busy times (web service page).

**pyacoustid**

- The latest release is 1.3.1, of 9 April 2026 (PyPI). Its `lookup()` takes no user key.
- [Pull request #101](https://github.com/beetbox/pyacoustid/pull/101), opened on 20 November 2026, adds a `userkey` argument to `lookup()` and `match()`. Its checks pass. A collaborator on the repository commented on 23 November that it looks good, but that he does not want to merge it himself. It has no review from a maintainer.
- The last commit on the default branch is from 9 April 2026, and 9 pull requests are open.

**beets**

- The latest release is 2.15.0, of 6 December 2026 (PyPI). Its chroma plugin sends beets' own application key and no user key with lookups (`beetsplug/chroma.py`, lines 43 and 120–121).
- [Issue #7196](https://github.com/beetbox/beets/issues/7196), opened on 19 November 2026, asks for the user key. [Pull request #7209](https://github.com/beetbox/beets/pull/7209), opened on 23 November, sends the key from the existing `acoustid.apikey` setting. Its checks pass and it waits for review. It can only be merged after pyacoustid releases #101.
- In beets 2.15.0, AcoustID evidence does not change a candidate's distance. The chroma plugin's `track_distance` (`beetsplug/chroma.py`, line 231) is not called anywhere, and `track_distance` in `beets/autotag/distance.py` has no plugin hook. The plugin still adds candidates. [Issue #7230](https://github.com/beetbox/beets/issues/7230) reports the same and names 2.3.1 as the last release where it worked. [Pull request #7182](https://github.com/beetbox/beets/pull/7182), which adds new hooks for this, waits for review.

## Conclusions

1. For beets to keep fingerprint lookups after 1 January, pyacoustid has to merge and release #101, and then beets has to merge #7209 and release. Neither had a maintainer's review on 13 December. Whether both happen before 1 January cannot be told from these checks, so the curator does not depend on them.
2. The curator's AcoustID source calls `/v2/lookup` itself, with the application key and the user's key as headers, as roadmap item M5 already says. It reuses only fingerprinting (Chromaprint), not pyacoustid's lookup.
3. The curator needs its own AcoustID application key. beets' key identifies beets, while M14 requires the service to identify itself correctly. George chose to register one ([0015](../decisions/0015-acoustid-application-key.md)).
4. Every user needs their own AcoustID user key. They can paste it, or the interface can use the link flow so they don't copy anything; that choice belongs to the interface design (Phase 2).
5. In the Phase 0 prototype, beets 2.15.0's AcoustID lookups work until 31 December 2026. The prototype measures beets as it is, so fingerprints add candidates but don't affect their scores. How the curator weighs fingerprint evidence is decided in Phase 1.
