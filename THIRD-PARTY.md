# Third-party components

Every component the curator uses, its licence, and whether that licence is compatible with the curator's own (GPL-3.0-or-later, [0010](docs/decisions/0010-repository-name-visibility-licence.md)). Roadmap item M16. This is the list as chosen in Phase 1, with the screens' packages pinned in Phase 3. It is completed for release in Phase 11.

Since Phase 3 every image build also writes the list of what it actually holds, and stops on a licence that isn't on the list of compatible ones: `/app/licences/python.json` from `tools/licences.py`, and `/app/licences/screens.json` from `ui/scripts/licences.mjs`. The image workflow keeps both with each run.

**Checked on 14 December 2026.**

- **Python packages:** installed into a clean environment with `pip install beets==2.15.0 aiohttp==3.14.5`, and each licence read from the package's own metadata.
- **Debian packages:** read from Debian's copyright files for Debian 13 ("trixie").
- **npm packages:** read from the npm registry.
- **Compatibility:** as the Free Software Foundation's [licence list](https://www.gnu.org/licenses/license-list.html) states it.

## Result

- **No licence is incompatible with GPL-3.0-or-later, and none is AGPL.** AGPL components on the roadmap, such as Essentia and AudioMuse-AI (C1, C2), stay outside the image as `container` plugins ([PLUGIN-CONTRACT.md](docs/PLUGIN-CONTRACT.md)).
- **Compatibility, by licence:**
  - **Permissive licences** are compatible with GPL-3.0, according to the FSF's list: MIT (Expat), BSD-2-Clause, BSD-3-Clause, zlib, the Python licence (PSF-2.0) and Apache-2.0. The FSF notes that Apache-2.0 is compatible with version 3 of the GPL but not version 2.
  - **MPL-2.0** (`certifi`) is compatible through its section 3.3, unless a file carries an "Incompatible With Secondary Licenses" notice. `certifi` 2026.11.20 carries none.
  - **GPL-2.0-or-later** (`mutagen`, `Unidecode`, and Debian's build of FFmpeg) may be used under GPL-3.0 through its "or later" clause. The FSF states that GPL-2.0 by itself is not compatible with GPL-3.0, and none of these is GPL-2.0-only.
  - **LGPL-2.1-or-later** (parts of Chromaprint and FFmpeg) is compatible with GPL-3.0, according to the FSF's list.
  - **Public domain** (SQLite) is compatible, according to the FSF's list.
  - **0BSD and CC0-1.0** cover parts of `numpy`. Neither was in the part of the FSF's list that was read [UNVERIFIED]. Both waive conditions rather than add them.
- **Obligations when the image is published (Phase 11):**
  - Ship each component's licence text and notices.
  - For the GPL and LGPL binaries in the image (the Debian packages), offer the corresponding source.
  - The Python packages are installed as source or as wheels from PyPI; how their notices ship is settled in Phase 11.

## Python packages, in the image

| Package | Version | Licence | Pulled in by |
| --- | --- | --- | --- |
| aiohappyeyeballs | 2.7.1 | PSF-2.0 | aiohttp |
| aiohttp | 3.14.5 | Apache-2.0 AND MIT | chosen |
| aiosignal | 1.4.0 | Apache-2.0 | aiohttp |
| attrs | 26.1.0 | MIT | aiohttp |
| beets | 2.15.0 | MIT | chosen |
| certifi | 2026.11.20 | MPL-2.0 | beets |
| charset-normalizer | 3.5.3 | MIT | beets |
| confuse | 2.3.1 | MIT | beets |
| filetype | 1.2.0 | MIT | beets |
| frozenlist | 1.8.0 | Apache-2.0 | aiohttp |
| idna | 3.22 | BSD-3-Clause | aiohttp, beets |
| jellyfish | 1.3.0 | MIT | beets |
| lap | 0.5.14 | BSD-2-Clause | beets |
| mediafile | 0.18.0 | MIT | chosen (Phase 4, to read tags); also beets |
| multidict | 7.2.1 | Apache-2.0 | aiohttp |
| mutagen | 1.48.1 | GPL-2.0-or-later | beets |
| numpy | 2.5.5 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | beets |
| packaging | 26.4 | Apache-2.0 OR BSD-2-Clause | beets |
| platformdirs | 4.15.0 | MIT | beets |
| propcache | 0.5.4 | Apache-2.0 | aiohttp |
| pyrate-limiter | 4.6.0 | MIT | beets |
| PyYAML | 6.0.4 | MIT | beets |
| requests | 2.34.2 | Apache-2.0 | beets |
| requests-ratelimiter | 0.10.0 | MIT | beets |
| typing_extensions | 4.16.0 | PSF-2.0 | aiohttp, beets |
| Unidecode | 1.4.0 | GPL-2.0-or-later | beets |
| urllib3 | 2.8.0 | MIT | beets |
| yarl | 1.25.1 | Apache-2.0 | aiohttp |

## Other parts of the image

| Component | Version | Licence | Role |
| --- | --- | --- | --- |
| Python, in the official `python:3.14-slim` image | 3.14 | PSF-2.0 | Runs the service and the workers |
| Debian 13 base system | as in `python:3.14-slim` | various; listed per package for release (Phase 11) | The image's operating system |
| Chromaprint, Debian's `libchromaprint-tools` | 1.5.1-7 | Expat; some files BSD-3-Clause and LGPL-2.1-or-later | `fpcalc`, which computes fingerprints (M5) |
| FFmpeg libraries, Debian's `libavcodec61`, `libavformat61` and `libavutil59` | 7.1.6-0+deb13u1 | Built by Debian as GPL-2.0-or-later, because some GPL files are used; source files LGPL-2.1-or-later, Expat, BSD and others | Decode audio for `fpcalc` |
| GnuPG's `gpgv`, Debian's `gpgv`, with `libgcrypt20` and `libgpg-error0` | 2.4.7-21+deb13u1+b5; 1.11.0-7+deb13u1; 1.51-4 | `gpgv` GPL-3.0-or-later; the libraries LGPL-2.1-or-later (read from Debian's copyright files, 16 December 2026) | Checks the plugin catalogue's signature (decision 0030) |
| SQLite, Debian's `libsqlite3-0`, through Python's `sqlite3` | 3.46.1-7+deb13u2 | Public domain | The service's database |

## Screens

Pinned in `ui/package.json` on 15 December 2026; versions and licences from the npm registry.

| Package | Version | Licence | Role |
| --- | --- | --- | --- |
| svelte | 5.61.1 | MIT | Bundled into the screens, with the small packages it depends on (all MIT or Apache-2.0, listed in `screens.json`) |
| @fontsource-variable/nunito-sans | 5.3.1 | OFL-1.1 | The text font, shipped with the screens |
| @fontsource/ibm-plex-mono | 5.3.2 | OFL-1.1 | The mono font, shipped with the screens |
| @fontsource-variable/bricolage-grotesque | 5.3.2 | OFL-1.1 | The wordmark's font, shipped with the screens |
| vite | 8.4.3 | MIT | Builds the screens. Its small module-preload helper is bundled into them |
| @sveltejs/vite-plugin-svelte | 7.3.3 | MIT | Used only to build |
| svelte-check | 4.8.0 | MIT | Used only to check |
| typescript | 6.0.3 | Apache-2.0 | Used only by svelte-check |

The SIL Open Font License 1.1 allows the fonts to be bundled and redistributed with other software; the FSF's list counts it as a free licence for fonts. The packages used only to build or check don't reach the image.
