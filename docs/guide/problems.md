---
title: When something goes wrong
---

**Settings → Diagnostics** shows how the curator is doing, what needs a look first: an outside service busy or refusing, a folder it can't write to or low on space, a worker that stopped. Below:
- **Debugging** adds Debug entries to the log (each album's step, each request to an outside service, slow requests) and switches itself off after 24 hours.
- **The log** shows Errors, Warnings and Info, and Debug while debugging is on; it can be searched, and an entry opens its details: an error's reference and trace, **Open the album**, **Open Jobs**. It names albums and artists by their number in the curator, never by name, folder or tag, and holds no keys, passwords or addresses. It keeps 14 days, at most 50 MB. The container's own log in Unraid is the same log.
- **Download diagnostics** gives a zip of the log, the versions, the settings (keys only as set or not set), each library's counts, the recent jobs without their albums, the plugins and the status, with a README saying what is in it. Nothing leaves the server unless it is sent.

When the curator itself doesn't answer, a line at the top says so, and since when what you see is from; once it is back, the page is read again by itself.

When something doesn't happen, its message says what and why, and what to do, in a message with an amber mark that stays until **Close**. An unexpected failure carries a reference, such as E-7F3A, and **Show in log** opens its entry. When the page itself stops working, it says so the same way, with its reference: reload the page to carry on.
