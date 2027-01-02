---
title: Access
---

## The password

Every browser is asked for the password set at first start. **Change the password** in Settings → Access asks for the current one first, then follows the same rules as first start. Changing it logs out every other browser.

## At home

**Ask for the password at home**, in Settings → Access, is on by default. Switched off, the curator stops asking devices on the home network; switching it off needs the current password.

**What counts as at home:** a device connecting straight from a private address, such as 192.168.x.x, that opens the curator by its number address or a home name (one without a dot, or ending in .local, .lan, .home, .home.arpa, .internal or .fritz.box, for example). Under any other name the curator asks for the password.

**Behind a reverse proxy**, the proxy must send X-Forwarded-For. Without it, visitors from outside look like devices at home. The sheet shows the address the curator sees for your device; if that is your proxy's, it isn't sending it.

A device let in without the password has no Log out.

## A forgotten password

Remove the file `password` in the curator's data folder (`/config/password` inside the container). Then open the page again and set a new password. The libraries, the changes waiting to be written and the undo records are kept.
