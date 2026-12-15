# 0025 Previews run on R2D2, started by Claude

- **Date:** 2026-12-15
- **Decided by:** George (paraphrased, not his exact words)
- **Status:** Accepted
- **Amended:** 2026-12-15: previews open from the home network, not only on R2D2

## Decision

A branch's preview runs in Docker on R2D2. Claude starts it from the image GitHub built for that branch, with a fresh copy of the test sample. George opens it from any device on the home network, at R2D2's address and the preview's port (8484).

## Intent

George chose this in Claude Code on 15 December 2026, when giving the go-ahead for Phase 3. Claude offered three options: this one, which Claude recommended; his Unraid server, with George updating a preview container himself; and both, R2D2 for each change and Unraid for release candidates. He gave no further reason.

Previews first opened only on R2D2 itself, at `http://localhost:8484`. Later the same day, George asked for them to be reachable over the network, because he isn't always at R2D2.

## Consequences

- George has nothing to set up for a preview. Claude resets the test copy and reads the logs.
- Anyone on the home network can open a preview. Until a password is set, whoever opens it first sets one, and every restart of a preview starts it afresh. The password crosses the home network unencrypted (plain HTTP), so a preview's password should be one not used anywhere else.
- R2D2's firewall lets in only SSH (Claude's notes, 28 October 2026), but Docker's published ports bypass it: Docker routes their packets before the host's input rules apply ([Docker docs](https://docs.docker.com/engine/network/packet-filtering-firewalls/), read 15 December 2026). So a preview is published on R2D2's one address on the network it is connected to, never on every address. The address is never written into the repository.
- From outside the home, a preview can't be reached. That would need a VPN or similar, which would be a separate decision.
- The preview never sees a real library: only a copy of the 76-album test sample ([0011](0011-test-data-freely-licensed-only.md)), kept under `~/projects/scratch`.
- Unraid-specific behaviour, such as permissions and the template, is not seen in previews. Whether to check releases on Unraid is still George's open question ([0012](0012-environment-r2d2.md)).
