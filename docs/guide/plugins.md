---
title: Plugins
---

The **Plugins** page lists the plugins in the curator and those in the catalogue.

## From the catalogue

The catalogue is a signed list, read from GitHub. The curator checks its signature, and refuses a copy whose signature doesn't check out or that is older than the one it read before. In either case the page says why, and the curator keeps the last good copy.

- **Install:** asks first, saying what the plugin contacts. A plugin arrives switched off. Fill in its settings, then switch it on.
- **Update:** goes straight on.
- **Remove:** asks first. Its settings are kept for a reinstall.
- **Withdrawn** from the catalogue: kept and marked, and it keeps working until removed.
- **Blocked:** switched off, and its switch greyed.

## Discogs

Adds Discogs as a second source of releases.

**Where it is used:** in **Identify**, and nowhere else.
- When a folder is identified and MusicBrainz has no sure match for it, Discogs is asked too. Its releases stand among those to choose from under **Pick a release**, each marked Discogs.
- **Paste a release link**, on a folder's opened row, takes a Discogs link too.
- Folders identified before the plugin was on are asked about when they are identified again.

It gives no covers, artist pictures or biographies.

**Setting:**
- **Personal access token:** from discogs.com, Settings → Developers → Generate new token.

Fingerprints name MusicBrainz recordings, so they can't confirm a Discogs release. A Discogs candidate is therefore sure only when it scores at least the score set in the library's profile (96% unless changed) and no file's fingerprint is known.

## Notifications

Sends a message when a job finishes, through [Apprise](https://github.com/caronc/apprise), to Gotify, ntfy and many others. It works inside the curator's container, with no other container.

Each message says what was done and in which library, names up to three albums and says what waits for you. From version 0.2.0 of the plugin it also shows a strip of up to six of their covers, where the service takes pictures: ntfy, Telegram, Discord, Pushover, email and Matrix do; Gotify and Home Assistant get the words alone.

**The services you set see your library's and albums' names, and their covers.** To keep them at home, use a service you run yourself, such as Gotify or your own ntfy server.

**Settings:**
- **Where to send:** one or more Apprise addresses, separated by spaces, such as `gotifys://gotify.example.org/token` or `ntfys://ntfy.sh/your-topic`.
- **After a check:** on by default.
- **After matching:** on by default, after folders are identified. Says how many are sure and waiting for Use, and which wait for a release to be picked.
- **After applying or putting back:** off by default.

**Send a test message** on its sheet checks the address. The sheet also shows the last result.

## Added by hand

A plugin folder copied into `/config/plugins`, or into the folder `CURATOR_PLUGINS` names, is listed as added by hand.
- It starts switched off.
- It has no Remove: delete its folder instead.
- A folder whose `plugin.json` can't be used is listed with the reason, without a switch.

How to write a plugin is in [Plugin contract](https://github.com/gcarstoiu/gexis-curator/wiki/Plugin-contract).
