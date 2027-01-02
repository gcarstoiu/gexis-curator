---
title: Install
description: Run the curator as one Docker container with a data folder and your music folders, then open it in a browser.
---

The curator is one container with a web interface on port 8484. This page gets it running; [First start](first-start.md) is what the browser asks for next.

The first release, 0.1.0, is being prepared. Until it is published, [build the image yourself](#building-it-yourself).

## What you need

- Docker, on a 64-bit x86 machine. The image is built for `linux/amd64` only.
- A folder for the curator's own data. It is mounted at `/config`.
- One or more folders with your music, mounted anywhere except at the paths listed under [Folders](#folders).
- The number of the user and the group that own the music folders, given as `PUID` and `PGID`. On the server, `id -u` prints a user's number and `id -g` the group's, when run as the user that owns the music.

## Install with Docker Compose

1. Make a folder for the curator's data, such as `/path/to/curator-data`.
2. Save this as `compose.yaml`, with your own paths and numbers:

   ```yaml
   services:
     curator:
       image: ghcr.io/gcarstoiu/gexis-curator:0.1.0
       container_name: gexis-curator
       ports:
         - "8484:8484"
       environment:
         PUID: "1000"
         PGID: "1000"
       volumes:
         - /path/to/curator-data:/config
         - /path/to/music:/music
       restart: unless-stopped
   ```

3. In the folder that holds the file, run `docker compose up -d`.
4. Open `http://<server address>:8484` in a browser. On the server itself, that is `http://localhost:8484`.
5. The page asks for a password and then for the first library. [First start](first-start.md) goes through it.

## Install with docker run

```sh
docker run -d --name gexis-curator \
  -p 8484:8484 \
  -e PUID=1000 -e PGID=1000 \
  -v /path/to/curator-data:/config \
  -v /path/to/music:/music \
  --restart unless-stopped \
  ghcr.io/gcarstoiu/gexis-curator:0.1.0
```

Then open the page as in step 4 above.

## The image

Each release is published on GitHub's container registry as `ghcr.io/gcarstoiu/gexis-curator:<version>`, for example `ghcr.io/gcarstoiu/gexis-curator:0.1.0`. The tag `latest` always points at the newest release; a version's own tag never changes.

### Building it yourself

From a copy of [the repository](https://github.com/gcarstoiu/gexis-curator):

```sh
docker build -t gexis-curator .
```

Then use `gexis-curator` as the image name above.

An image built this way has no AcoustID application key. Register one at [acoustid.org](https://acoustid.org/new-application) and pass it as `CURATOR_ACOUSTID_APP_KEY`. Without it, the curator can't connect to AcoustID, and matching works from tags, track counts and lengths only.

## If the page doesn't open

- `docker ps` shows `healthy` beside the container once it is up. It checks itself every 30 seconds, so wait a minute before deciding it isn't.
- `docker logs gexis-curator` shows why it stopped. The start script refuses to run when `PUID` or `PGID` is missing or isn't a number, and when `PUID` is `0`, and says so.
- The data folder must be writable by the user `PUID` names. Where it isn't, for example because it is mounted read-only (`:ro`), the curator stops and the log says what is wrong and which command puts it right.

## Folders

- **`/config`:** the curator's data: its database, its password, its undo records, its log files, small pictures for its lists, the plugin catalogue it last read, its plugins, and the mood and style models once downloaded. **Back this folder up.** Nothing else needs backing up. Without a folder mounted here, Docker keeps the data in an anonymous volume that is easily lost when the container is removed.
- **Music folders:** every folder mounted into the container can be browsed at first start and in **New library**, except `/config` and mounts at or under `/proc`, `/sys`, `/dev`, `/etc`, `/run`, `/boot`, `/usr`, `/var`, `/tmp`, `/app`, `/lib`, `/bin`, `/sbin`, `/opt` and `/snap`. Mount music at a path such as `/music`, `/mnt/music` or `/data/music`.
  - A library is a mounted folder or any folder inside one. Only what is inside a mount can be chosen.
  - If no music folder is mounted, the first start says so. Add the mount and open the page again.

What each way of treating the files needs (see [Libraries](libraries.md#what-happens-to-the-files)):

- **Clean in place:** the folder needs write access.
- **Move into another folder:** both folders need write access. Inside one mount, an album moves in a moment; between two, each file is copied and checked before the old one goes.
- **Build a clean copy:** the originals may be mounted read-only (`:ro`), and the copies need another folder with write access. That folder may be another library's.

## Settings

| Variable | What it does | Default |
| --- | --- | --- |
| `PUID`, `PGID` | The user and group the curator runs as. Needed when the container starts as root, as it does by default. The curator never runs as root, so `PUID=0` is refused. At each start its own files in `/config` are given to this user, such as after a backup was copied back; nothing else is changed. | none |
| `CURATOR_PORT` | The port the web interface listens on inside the container. To reach it on another port of the server, change the left number of `-p` instead, such as `9000:8484`. | `8484` |
| `CURATOR_PLUGINS` | A folder for plugins added by hand, instead of `/config/plugins` | `/config/plugins` |
| `CURATOR_FOLDERS` | The folders a library can be chosen in, separated by `:`, instead of the folders the curator finds mounted. For a music folder that is mounted where the curator doesn't look. | the mounted folders |
| `CURATOR_ACOUSTID_APP_KEY` | An AcoustID application key, for an image built from source. The published image carries the project's own key. | the image's |

Started with `docker run --user`, the curator runs as that user, and `PUID` and `PGID` are not needed. Then `/config` must already belong to that user.

## Behind a reverse proxy

The curator can sit behind a reverse proxy.

- If [Ask for the password at home](access.md#at-home) is switched off, the proxy must send `X-Forwarded-For`, or its visitors are taken for devices at home.
- Set the password at first start by the curator's number address. Under an internet name the first start isn't offered.
- The pages are kept up to date through a stream at `/api/events`. The curator asks nginx not to buffer it (`X-Accel-Buffering: no`); another proxy must not buffer or cut it either.

## Updating

Pull the new version's image and recreate the container with the same folders. The database is upgraded when the new version starts. Changes waiting to be written and the undo records are kept.

Back up `/config` first. An older version may not be able to open a database a newer one has upgraded, so going back can need that backup.

## What it contacts

- MusicBrainz, for releases (or your own mirror: see [Services and keys](services.md)).
- AcoustID, for fingerprints, once a user key is added; when you connect it, also the address you open the curator by, so that acoustid.org can bring you back.
- The Cover Art Archive, for covers.
- fanart.tv and TheAudioDB, for covers, artist pictures and biographies, once you add their keys.
- Wikimedia Commons, Wikipedia and Wikidata, for artist pictures and biographies.
- LRCLIB, for lyrics, once you turn lyrics on.
- essentia.upf.edu, once, if you download the mood and style models.
- Your own SearXNG server, or Brave Search, if you set a web picture search.
- Have I Been Pwned's password range service, when a password is set: only the first 5 characters of the password's SHA-1 hash are sent.
- GitHub, for the plugin catalogue, and each plugin's download address as the catalogue lists it (all on GitHub so far).
- Whatever a switched-on plugin names on its sheet, such as Discogs.

Every request to an outside service carries the curator's name and version as its User-Agent.
