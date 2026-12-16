# Plugins

The **Plugins** page lists the plugins in the curator and those in the catalogue.

## From the catalogue

The catalogue is a signed list, read from GitHub. The curator checks its signature, and refuses a copy whose signature doesn't check out or that is older than the one it read before. In either case the page says why, and the curator keeps the last good copy.

- **Install:** asks first, saying what the plugin contacts. A plugin arrives switched off. Fill in its settings, then switch it on.
- **Update:** goes straight on.
- **Remove:** asks first. Its settings are kept for a reinstall.
- **Withdrawn** from the catalogue: kept and marked, and it keeps working until removed.
- **Blocked:** switched off, and its switch greyed.

## Discogs

Adds Discogs as a second source of releases. It is asked only for albums MusicBrainz has no sure match for, and its candidates join the review list, marked as from Discogs. A Discogs link can also be pasted in review.

**Setting:**
- **Personal access token:** from discogs.com, Settings → Developers → Generate new token.

Fingerprints name MusicBrainz recordings, so they can't confirm a Discogs release. A Discogs candidate is therefore sure only when it is within the distance set in Settings → Matching (0.04 unless changed) and no file's fingerprint is known.

## Notifications

Sends a message when a job finishes, through [Apprise](https://github.com/caronc/apprise), to Gotify, ntfy and many others. It works inside the curator's container, with no other container.

**Settings:**
- **Where to send:** one or more Apprise addresses, separated by spaces, such as `gotifys://gotify.example.org/token` or `ntfys://ntfy.sh/your-topic`.
- **After a check:** on by default.
- **After matching:** on by default. Says how many albums are ready and how many wait for review.
- **After applying or putting back:** off by default.

**Send a test message** on its sheet checks the address. The sheet also shows the last result.

## Added by hand

A plugin folder copied into `/config/plugins`, or into the folder `CURATOR_PLUGINS` names, is listed as added by hand.
- It starts switched off.
- It has no Remove: delete its folder instead.
- A folder whose `plugin.json` can't be used is listed with the reason, without a switch.

How to write a plugin is in [docs/PLUGIN-CONTRACT.md](../PLUGIN-CONTRACT.md).
