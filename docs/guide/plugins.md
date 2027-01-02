---
title: Plugins
description: Install, update and remove plugins from the signed catalogue, switch them on, set them up, and add plugins by hand.
---

Plugins add sources and messages to the curator, such as Discogs as a second source of releases. The **Plugins** page has two tabs: **Installed**, the plugins in the curator, and **Catalogue**, those that can be installed. Plugins propose changes and never write files themselves.

## Installed

- The built-in plugins **MusicBrainz**, **AcoustID** and **Cover Art Archive** have a switch each. Switched off, folders can't be identified without MusicBrainz, fingerprints aren't looked up without AcoustID, and albums keep the covers their files have without the Cover Art Archive.
- **Player profiles** (Gexis Player, Lyrion, Jellyfin and Plex) are always on. Each library picks the players that read it: see [Libraries](libraries.md#the-players-that-read-it).
- Other plugins show what they contact, their version, licence and where they came from. **Settings** opens the plugin's sheet: its switch, what it contacts, and its settings. A plugin that is switched off says to check its settings first, then switch it on. A switch takes effect from the next job.

## From the catalogue

The catalogue is a signed list, read from GitHub when the Plugins page opens (at most once an hour) and once a day in the background, so that a plugin the catalogue blocks is switched off even when nobody opens the page. **Check again** reads it at once. The curator checks its signature, and refuses a copy whose signature doesn't check out or that is older than the one it read before. In either case the page says why, and the curator keeps the last good copy.

Each listing shows what the plugin is for, where it is used, what it contacts, its licence, its author and a link to its source. A listing means the catalogue's maintainers read the plugin before publishing it; it isn't made or vouched for by the curator. A plugin runs inside the curator, with its access to your music folders.

1. **Install:** the first time, asks first, saying what the plugin contacts. The package is downloaded, and its size and checksum are compared with the listing before anything is kept. A plugin arrives switched off.
2. Fill in its settings, then switch it on.

Afterwards:
- **Update to …:** goes straight on. The switch and settings are kept.
- **Remove:** asks first. It stops being used from the next job. Its settings are kept for a reinstall.
- **Withdrawn** from the catalogue: kept and marked, and it keeps working until removed.
- **Blocked:** switched off, and its switch greyed.
- When an install or update fails, the listing says why, and nothing was changed; **Try again** asks again.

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

**Send a test message** on its sheet checks the address. The sheet also shows the last result, and the plugin's row says when the last message failed.

## Added by hand

A plugin folder copied into `/config/plugins`, or into the folder `CURATOR_PLUGINS` names, is listed as added by hand when the **Installed** tab opens.
- It starts switched off.
- It has no **Remove**: delete its folder instead.
- A folder whose `plugin.json` can't be used is listed as not loaded, with the reason, without a switch.

How to write a plugin is in [Plugin contract](https://github.com/gcarstoiu/gexis-curator/wiki/Plugin-contract).
