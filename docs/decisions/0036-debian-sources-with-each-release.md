# 0036 The Debian sources are published with each release

- **Date:** 2026-12-16
- **Decided by:** Claude, in George's place under [0029](0029-claude-merges-and-carries-on.md), for his review at the end of `ph-first-release`
- **Status:** Claude's call for George's review

## Decision

Every release carries, as an asset of its GitHub release, the exact Debian source package behind each Debian package in the image: `gexis-curator-<version>-debian-sources.tar`. The image says where to find it, in `/app/licences/SOURCES.txt`, beside the lists of what it holds (`debian.json`, `python.json`, `screens.json`).

The release job builds the archive itself (`tools/debian_sources.py`):
- It asks snapshot.debian.org which files each source package has at its exact version.
- It fetches them from deb.debian.org while the archive still has them, or from snapshot.debian.org otherwise.
- It checks each file against the sizes and SHA-256 sums in its `.dsc`.

## Why

The image is object code for about 150 Debian source packages, many under the GPL or LGPL.

**What the licences ask:**
- GPL-3.0 section 6(d) allows the source on another server, "operated by you or a third party", with clear directions next to the object code. It adds: "Regardless of what server hosts the Corresponding Source, you remain obligated to ensure that it is available for as long as needed to satisfy these requirements" (the repository's `LICENSE`).
- The FSF's GPL FAQ, read on 16 December 2026, says the same:
  - [SourceAndBinaryOnDifferentSites](https://www.gnu.org/licenses/gpl-faq.html#SourceAndBinaryOnDifferentSites): you "must take care to make sure that the source remains available for as long as you distribute the object code".
  - [AnonFTPAndSendSources](https://www.gnu.org/licenses/gpl-faq.html#AnonFTPAndSendSources): the source "should be just as easy to access as the object code", for exactly the version shipped.
  - [DistributingSourceIsInconvenient](https://www.gnu.org/licenses/gpl-faq.html#DistributingSourceIsInconvenient): a user who wants the source a year later "may be unable to get the proper version from another site".
  - For GPL-2.0 works, [DistributeWithSourceOnInternet](https://www.gnu.org/licenses/gpl-faq.html#DistributeWithSourceOnInternet): "If you distribute binaries via FTP, you should distribute source via FTP."

**The options**, and what each means for users:

| Option | For users | For the licences |
| --- | --- | --- |
| Point to snapshot.debian.org for each exact version | Nothing extra to download | snapshot.debian.org had all 154 source packages on 16 December 2026. Its availability is Debian's to keep, not the curator's, but the GPL leaves that duty with whoever ships the image. |
| **Publish the sources with each release (chosen)** | The image stays as it is: 796 MB on R2D2 for the current image. The sources are an optional download of about 630 MB. | The curator keeps them available as long as the release exists, on the same site as the release |
| Put the sources in the image | Every install grows by about 630 MB | Meets the licences, at every user's cost |

**Measured on 16 December 2026**, for the image built from this change: 211 Debian packages from 154 source packages.
- `tools/debian_sources.py` fetched every one on R2D2 and checked it against its `.dsc`: 631.2 MB, in 2 minutes 49 seconds.
- The largest, by snapshot.debian.org's file sizes, were gcc-14 (96.9 MB), openssl (53.4 MB) and cairo (32.6 MB). GitHub allows up to 1,000 assets per release, each under 2 GiB, with no limit on a release's total size ([About releases](https://docs.github.com/en/repositories/releasing-projects-on-github/about-releases), read the same day). One archive fits.

## Consequences

- The release job (`.github/workflows/image.yml`, `publish`) attaches the archive to the tag's GitHub release, and makes a draft release if there isn't one yet. It now needs `contents: write`, and is given up to 45 minutes: snapshot.debian.org is asked once a second.
- **Python packages:** each ships its licence in its `.dist-info` folder in the image. The GPL and MPL ones (mutagen, Unidecode, certifi) are pure Python wheels, so the installed files are their source.
- **Screens:** their source is the curator's own repository, `ui/`.
- **Debian notices:** each package's notices ship as `/usr/share/doc/<package>/copyright`, kept by the base image.
- **Where the packages come from:**
  - The pinned base image has 87 Debian packages.
  - Of the other 124, Chromaprint's `fpcalc` (`libchromaprint-tools`, with Debian's FFmpeg libraries) brings 121 and `gpgv` brings 3. Counted with `apt-get install -s` in the base image on 16 December 2026.
  - A smaller `fpcalc` would shrink both the image and the source archive. That is a separate question, not decided here.
