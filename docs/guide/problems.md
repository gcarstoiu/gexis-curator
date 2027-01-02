---
title: When something goes wrong
description: Read the curator's messages, its status and log in Settings → Diagnostics, and download diagnostics to ask for help.
---

When something doesn't work, start with the message the curator shows, then **Settings → Diagnostics**.

## Messages

When something doesn't happen, its message says what and why, and what to do, in a message with an amber mark that stays until **Close**. An unexpected failure carries a reference, such as E-7F3A, and **Show in log** opens its entry. When the page itself stops working, it says so the same way, with its reference: reload the page to carry on.

When the curator itself doesn't answer, a line at the top says so, and since when what you see is from; once it is back, the page is read again by itself.

## Diagnostics

**Settings → Diagnostics** shows **How the curator is doing**, refreshed every 15 seconds, with what needs a look first: an outside service busy or refusing, a folder it can't write to or low on space, a worker that stopped. It is grouped as The curator, Outside services, Space and access, and Background (watched folders, the models, the log).

Below it:
- **Debugging** adds Debug entries to the log (each album's step, each request to an outside service, slow requests) and switches itself off after 24 hours.
- **Log** shows **Errors**, **+ Warnings**, **+ Info** and **+ Debug** (only while debugging is on). It updates live and can be searched. An entry opens its details: an error's reference and trace, **Open the album**, **Open Jobs**. **Show older** loads earlier entries. The log names albums and artists by their number in the curator, never by name, folder or tag, and holds no keys, passwords or addresses. It keeps 14 days, at most 50 MB. The container's own output (`docker logs`) carries the same entries.
- **Download diagnostics** gives a zip of the log, the versions, the settings (keys only as set or not set), each library's mode and counts, the last 200 jobs without their albums, the plugins and the status, with a README saying what is in it. It holds no names of artists, albums, tracks, files or folders, and no keys, tokens, passwords or addresses. Nothing leaves the server unless you send it.
