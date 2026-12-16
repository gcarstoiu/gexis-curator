# 0030 A plugin catalogue of the curator's own

- **Date:** 2026-12-16
- **Decided by:** Claude, in George's place under [0029](0029-claude-merges-and-carries-on.md), for his review at the end of Phase 9. George asked on 16 December 2026 for Phase 9's three decisions to be taken this way rather than asked one at a time.
- **Status:** Claude's call for George's review

## Decision

The three questions [DEVELOPMENT.md](../DEVELOPMENT.md) leaves to George for Phase 9:

1. **The catalogue is separate from Gexis Player's.** The curator's catalogue is its own public repository, `gcarstoiu/gexis-curator-plugins`, signed with its own key. It has the same shape and process as Gexis Player's `gcarstoiu/gexis-plugins` ([its ADR-0168](https://github.com/gcarstoiu/gexis-player/blob/main/docs/decisions/0168-a-plugin-catalogue.md)).
2. **George merges each listing,** on a review note Claude writes on its pull request, as in Gexis Player. Every version is read, each in its own pull request and pinned by its checksum, and the curator installs only listed versions. The sample listed to test this phase is Claude's to merge under 0029.
3. **Plugins from outside the catalogue can still be added by hand,** by placing their folder in the plugins folder, as since Phase 3. They are listed as added by hand, start switched off, and are never updated or removed from the screens. The screens install only the catalogue's plugins: there is no upload.

## Why

1. **Separate catalogue.** A shared repository would mix two products that share nothing at the plugin level. The contracts, kinds and checks differ: Gexis Player's check runs the player's upload check on aarch64 packages, and the curator's would run the curator's own package check. Each pull request would touch only one product's folder, but both would share one ruleset, one Actions policy and one authors' guide. A key of its own keeps the two apart: a leak of one key can't sign the other product's catalogue, which is also why Gexis Player's catalogue key is not its release key. What it costs: two repositories to look after, and an author writing for both lists a plugin twice. No such author exists today.
2. **George merges.** A listed plugin runs inside the curator, in its worker processes, with the curator's own access to the user's music folders. Unlike Gexis Player's plugins, it runs without a sandbox ([PLUGIN-CONTRACT.md](../PLUGIN-CONTRACT.md), "Deliberately not here yet"). The person who merges vouches that it was read, so it is the maintainer's call. Under 0029 the work doesn't wait for him, but listings are other people's code arriving after the release, not phase work.
3. **By hand, no upload.** An author has to run a plugin before it can be listed, and copying a folder into `/config/plugins` already takes the access to the server that controls the curator: it opens no new way in. An upload button would let anyone who knows the web password run code on the server that nobody has read. With the catalogue only, the web interface installs only reviewed code.

## The shape, as built (Claude's technical decisions)

- **Listings:** `plugins/<id>.json` per plugin: id, name, summary, author, source repository and licence. Each version gives its package's address on a release of the source repository, its SHA-256 and size, its contract, the lowest curator release it needs, and its kinds and hosts. A listed version never changes and is never removed, and new versions go last. Withdrawn (no longer offered, kept on servers that have it) and blocked (also switched off) are per plugin or per version, each with a reason.
- **The pull request's check** runs the repository's own tools from `main` and the curator's own package check, installed from a pinned curator commit; nothing from the pull request runs. It downloads each new version, compares its size and SHA-256, and requires its `plugin.json` to say what the listing says.
- **A package** is a `.tar.gz` with `plugin.json` at its top. It holds only plain files and folders: no links, no hidden files, and no compiled code, which a reviewer can't read. It is at most 20 MB packed, 100 MB unpacked and 5,000 files, and is of the `python` form (`packages.py`).
- **The index** is `catalogue.json`, with a serial that only increases, and its signature `catalogue-<serial>.json.sig`, both on the repository's release `index`. They are signed with the curator's catalogue key: Ed25519, with only the signing subkey on R2D2.
- **The curator** carries the public key and checks the signature with GnuPG's `gpgv`, which the image now installs. It refuses a copy that doesn't check out or whose serial is lower than the accepted one, says why on the Plugins page, and keeps the last good copy. It reads the catalogue when the Plugins page opens, at most hourly unless asked, and once a day by itself, so a block reaches a server whose page nobody opens. GitHub sees the server's address; nothing else is sent.
- **Installing** downloads the newest version this curator can run, checks its size and SHA-256, runs the same package check, compares its manifest with the listing, and only then puts the folder in place under the plugin's id. It arrives switched off; an update keeps its switch and settings. Removing deletes the folder and keeps the settings for a reinstall.
- **Plugins in their own container** are not offered yet. When they come (Phase 10), the user starts the container; the curator never gets access to Docker, which would give it control of the whole server.

## On screen (drawn on the canvas, version 59)

- The catalogue tab says when the catalogue was read and how many plugins it lists, with "Check again". A refused or unreachable copy gets a line saying why, and the last good copy stays listed.
- Each tile shows: name, summary, kinds and version, the hosts it contacts, licence, author and a link to its source.
- A first install asks first: "[name] is not part of the curator. It was checked and read before it was listed, and is installed and run at your own risk and responsibility. It runs inside the curator, with the curator's access to your music folders. It arrives switched off." An update and Try again go straight on, as George chose for Gexis Player on 29 October 2026.
- Installed rows say "from the catalogue" or "added by hand". Remove and "Update to …" appear only on rows from the catalogue. A withdrawn plugin is marked and keeps working; a blocked one is switched off, with its switch greyed and the reason.

## Consequences

- The curator's catalogue key's master and revocation certificate wait in `~/projects/gexis-curator-catalogue-key-for-george` for George to keep off R2D2, as Gexis Player's do.
- No new setting ([SETTINGS.md](../SETTINGS.md)): plugins from the catalogue start switched off, as George confirmed on 14 December 2026.
- George's review at the end of Phase 9 confirms or reverses each call above.
