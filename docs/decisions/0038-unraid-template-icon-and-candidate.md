# 0038 An Unraid template from simple.folders, the curator's icon, and a release candidate

- **Date:** 2026-12-16
- **Decided by:** George (paraphrased, not his exact words), in Claude Code
- **Status:** Accepted

## Decision

1. **The first release ships an Unraid template,** listed in Community Applications from George's `gcarstoiu/simple.folders` repository, as Simple Containers is. It follows the image's `latest` tag, so Unraid offers each new release as an update.
2. **The curator's icon is option A:** a record and its tag, in the curator's teal. It is drawn like Simple Folders' icon, with solid shapes on their own tile. It is the template's icon and the browser tab's.
3. **A release candidate, `v0.1.0-rc.1`, is published** on GitHub's container registry, so that George can install the template on his Unraid server and check it end to end before 0.1.0. It isn't tagged `latest`.

## Intent

- M1 asks for one install, "such as an Unraid template". The guide already covers Compose and `docker run`.
- Asked how to list the template, George picked his existing Community Applications repository over a listing of the curator's own.
- He picked icon A from three options drawn on the canvas (version 74).
- He agreed to a public candidate, so the template is tested on Unraid before the release rather than after it.

## Consequences

- **The template** is `templates/gexis-curator.xml` in simple.folders. Its fields follow linuxserver.io's public Lidarr template:
  - the port, a music path, `/config` in appdata;
  - `PUID` 99 and `PGID` 100, Unraid's nobody and users, as in that template;
  - category `MediaApp:Music`.

  It is merged once 0.1.0 is published, since before then its image doesn't exist.
- **Community Applications' own field reference** (ca.unraid.net, read on 16 December 2026) lists the top-level fields but not the `<Config>` attributes. Unraid's forum says the supported format is the one its Docker tab saves.
- **The icon** is `ui/public/icon.svg`, with `icon.png` at 256 pixels. Both are served at the site's root. Drawn first as `design/screens/K-Icon.dc.html`.
