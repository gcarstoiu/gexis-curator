---
title: Access
description: The curator's password, asking for it at home, logging out, and what to do when it is forgotten.
---

Anyone who can open the curator's page can change your music files, put them back and change settings, so the page asks for a password. This page covers changing it, letting devices at home in without it, and what to do when it is lost. Everything is in **Settings → Access**, which also shows the version that is running.

## The password

The password is set at [first start](first-start.md#1-password). Every browser is asked for it once and then stays logged in, also after the curator restarts or is updated, until you **Log out**.

**Change the password** asks for the current one first, then follows the same rules as first start: at least 15 characters, and not one known from data breaches. Changing it logs out every other browser; this one stays logged in.

After 5 wrong passwords in a row, each further try waits 30 seconds, and the page counts the seconds down. The wait is shared by every browser.

## At home

**Ask for the password at home** is on by default. Switched off, the curator stops asking devices on the home network. Switching it off needs the current password, and the sheet shows the address the curator sees for your device. Switching it on again takes effect at once.

**What counts as at home:** a device connecting straight from a private address (`10.x.x.x`, `172.16.x.x` to `172.31.x.x`, `192.168.x.x`, or the server itself), that opens the curator by its number address or a home name. A home name is one without a dot, or ending in `.local`, `.lan`, `.home`, `.home.arpa`, `.internal`, `.intranet`, `.private`, `.corp`, `.localdomain`, `.fritz.box` or `.speedport.ip`. Under any other name the curator asks for the password, also for a device at home. Addresses of VPNs that use `100.64.x.x` to `100.127.x.x`, such as Tailscale, don't count as home.

**Behind a reverse proxy**, a request the proxy passed on is never at home. The proxy must send `X-Forwarded-For`, or its visitors from outside look like devices at home. The sheet shows the address the curator sees for your device; if that is your proxy's, it isn't sending it.

A device let in without the password has no **Log out**; the row says **At home: let in without the password**. If the curator's port is open to the internet directly, keep asking.

## A forgotten password

Remove the file `password` in the curator's data folder (`/config/password` inside the container). Then open the page again and set a new password. Every login ends. The libraries, the changes waiting to be written and the undo records are kept.

## Programs of your own

A program of yours can ask the curator what the page asks it, and start what the page starts. It logs in as a browser does, or is let in at home without the password where that is switched on. Which calls there are, and which of them keep working after an update, is on the [API page](https://gcarstoiu.github.io/gexis-curator/api/).
