---
title: Install
---

The curator is one container with a web interface on port 8484. It needs:

- a folder for its own data, mounted at `/config`;
- one or more music folders, mounted at any path;
- the user and group that own the music folders, as `PUID` and `PGID`.

## The image

Each release is published on GitHub's container registry as `ghcr.io/gcarstoiu/gexis-curator:<version>`, for example `ghcr.io/gcarstoiu/gexis-curator:0.1.0`. The tag `latest` always points at the newest release; a version's own tag never changes. The image is built for 64-bit x86 (`linux/amd64`).

### Building it yourself

From a copy of this repository:

```sh
docker build -t gexis-curator .
```

Then use `gexis-curator` as the image name below.

An image built this way has no AcoustID application key. Register one at [acoustid.org](https://acoustid.org/new-application) and pass it as `CURATOR_ACOUSTID_APP_KEY`. Without it, matching works from tags, track counts and lengths only.

## Docker Compose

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

Then open `http://<server address>:8484` in a browser.

## docker run

```sh
docker run -d --name gexis-curator \
  -p 8484:8484 \
  -e PUID=1000 -e PGID=1000 \
  -v /path/to/curator-data:/config \
  -v /path/to/music:/music \
  --restart unless-stopped \
  ghcr.io/gcarstoiu/gexis-curator:0.1.0
```

## Folders

- **`/config`:** the curator's database, its password, its undo records, small covers for its lists, the plugin catalogue it last read, and its plugins. Back this folder up. Nothing else needs backing up.
- **Music folders:** every folder mounted into the container, apart from `/config`, can be browsed at first start and in New library. A library is a mounted folder or any folder inside one; only what is inside a mount can be chosen.
  - **Clean in place:** the folder needs write access.
  - **Move into another folder:** both folders need write access. Inside one mount, an album moves in a moment; between two, each file is copied and checked before the old one goes.
  - **Clean copy:** the originals may be mounted read-only (`:ro`), and the copies need another folder with write access. That folder may be another library's.

## Settings

| Variable | What it does | Default |
| --- | --- | --- |
| `PUID`, `PGID` | The user and group the curator runs as. Needed when the container starts as root, as it does by default. The curator never runs as root, so `PUID=0` is refused. At each start its own files in `/config` are given to this user, such as after a backup was copied back; nothing else is changed. | none |
| `CURATOR_PORT` | The port the web interface listens on inside the container | `8484` |
| `CURATOR_PLUGINS` | A folder for plugins added by hand, instead of `/config/plugins` | `/config/plugins` |
| `CURATOR_ACOUSTID_APP_KEY` | An AcoustID application key, for an image built from source. The published image carries the project's own key. | the image's |

Started with `docker run --user`, the curator runs as that user, and `PUID` and `PGID` are not needed.

## Behind a reverse proxy

The curator can sit behind a reverse proxy. If [Ask for the password at home](access.md) is switched off, the proxy must send X-Forwarded-For, or its visitors are taken for devices at home. Set the password at first start by the curator's number address: under an internet name, the first start isn't offered.

## Updating

Pull the new version's image and recreate the container with the same folders. The database is upgraded when the new version starts. Changes waiting to be written and the undo records are kept.

## What it contacts

- MusicBrainz, for releases (or your own mirror: see [Services and keys](services.md)).
- AcoustID, for fingerprints, once a user key is added; when you connect it, also the address you open the curator by, so that acoustid.org can bring you back.
- The Cover Art Archive, for covers.
- Have I Been Pwned's password range service, once, when a password is set: only the first 5 characters of the password's SHA-1 hash are sent.
- GitHub, for the plugin catalogue, and each plugin's download address as the catalogue lists it (all on GitHub so far).
- Whatever a switched-on plugin names on its sheet, such as Discogs.

Every request carries the curator's name and version as its User-Agent.
