# Third-party components

Every component in the curator's image, its licence, and how the curator meets that licence when it ships the image. The curator's own licence is GPL-3.0-or-later ([0010](docs/decisions/0010-repository-name-visibility-licence.md)). Roadmap item M16, completed for the first release in `ph-first-release`.

**Each image build writes the list of what it actually holds** into `/app/licences/`:

| File | Holds | Written by | The build stops on |
| --- | --- | --- | --- |
| `python.json` | The Python packages | `tools/licences.py` | A licence that isn't on its list of ones compatible with GPL-3.0 |
| `debian.json` | The Debian packages, with their source packages and licences | `tools/debian_licences.py` | A package outside Debian's main area, a missing copyright file, or the AGPL |
| `screens.json` | The screens' packages | `ui/scripts/licences.mjs` | A licence that isn't on its list of ones compatible with GPL-3.0 |

`SOURCES.txt` beside them says where the source of every part is ([0036](docs/decisions/0036-debian-sources-with-each-release.md)). The image workflow keeps these files with each run.

**Checked on 16 December 2026**, from the image built from this change (commit 3e02a64, Actions run 49790357776). Its Python and Debian packages matched the image previewed that day, apart from the four Python versions noted below.
- **Python packages:** each licence as the package's own metadata gives it.
- **Debian packages:** each from its copyright file in the image.
- **npm packages:** from `package-lock.json`, with each package's own licence files.
- **Compatibility:** as the Free Software Foundation's [licence list](https://www.gnu.org/licenses/license-list.html) states it, as read in Phase 1.

## Result

- **One component is under the AGPL: Essentia**, in the `essentia-tensorflow` package (AGPL-3.0-only), bundled with its source offered ([0046](docs/decisions/0046-sound-analysis-with-essentia.md)). `tools/licences.py` allows the AGPL for that package by name only, so any other AGPL package still stops the build.
  - **GPL-3.0 and the AGPL:** GPL-3.0's section 13 permits combining a GPL-3.0 work with one under AGPL-3.0, each part keeping its own licence. Anyone who runs a modified curator as a network service must offer its source, as the AGPL requires.
  - **Built into the package**, from Essentia's build files at the commit it names, checked against version strings in its binary where they appear: TensorFlow 2.5.0 (Apache-2.0), Gaia (AGPL-3.0), FFmpeg 7.1.1, FFTW 3.3.2 (GPL-2.0-or-later), libsamplerate 0.1.8 (GPL-2.0-or-later), TagLib 1.11.1, LAME 3.100, Chromaprint 1.5.1, libyaml 0.1.5, zlib 1.2.12 and Eigen 3.3.7. TagLib, LAME, Chromaprint and libyaml show no version in the binary; those are taken from the build files [UNVERIFIED].
  - **Source:** all of them, at those versions, attached to each release as `gexis-curator-<version>-essentia-sources.tar` by `tools/essentia_sources.py`, each file checked against its SHA-256.
  - **MTG's models aren't bundled:** each user downloads them ([0045](docs/decisions/0045-mood-and-style-models-downloaded-by-the-user.md)).
- AudioMuse-AI (C2), also AGPL, stays outside the image.
- **Parts that run in the curator's own process** are its Python packages and the screens' packages. All of them are under licences compatible with GPL-3.0-or-later:
  - **Permissive licences** are compatible with GPL-3.0, according to the FSF's list: MIT (Expat), BSD-2-Clause, BSD-3-Clause, zlib, the Python licence (PSF-2.0) and Apache-2.0. The FSF notes that Apache-2.0 is compatible with version 3 of the GPL but not version 2.
  - **MPL-2.0** (`certifi`) is compatible through its section 3.3, unless a file carries an "Incompatible With Secondary Licenses" notice. `certifi` 2026.11.20 carries none.
  - **GPL-2.0-or-later** (`mutagen`, `Unidecode`) may be used under GPL-3.0 through its "or later" clause.
  - **0BSD and CC0-1.0** cover parts of `numpy`. Neither was in the part of the FSF's list that was read [UNVERIFIED]. Both waive conditions rather than add them.
  - **OFL-1.1** covers the fonts. It allows them to be bundled and redistributed with other software, and the FSF's list counts it as a free licence for fonts.
- **The Debian packages are separate programs and libraries beside the curator**, such as `fpcalc`, `gpgv` and the libraries they use, so they are not checked against GPL-3.0 one by one:
  - GPL-3.0's section 5 calls such a compilation an "aggregate", and including the curator in one "does not cause this License to apply to the other parts of the aggregate".
  - The FSF's GPL FAQ, [MereAggregation](https://www.gnu.org/licenses/gpl-faq.html#MereAggregation), read on 16 December 2026, says the GPL permits distributing an aggregate "even when the licenses of the other software are nonfree or GPL-incompatible". It also says that programs talking over pipes and command-line arguments are normally separate programs, which is how the curator runs `fpcalc` and `gpgv`.
  - All 211 Debian packages come from Debian's main area. Their licences are listed below.
- **How the image meets the licences' conditions:**
  - **Notices and licence texts ship in the image:**
    - each Debian package's in `/usr/share/doc/<package>/copyright`, which the build checks is there for all 211;
    - each Python package's in its `.dist-info` folder, which all 29 have;
    - each screens package's in `/app/licences/screens/<package>/`. Two packages, `is-reference` and `locate-character` (both MIT by their `package.json`), ship no licence file, and neither source repository has one (checked on 16 December 2026). Their notice is the MIT licence's text with the author their `package.json` names, kept in `ui/licences/` and shipped in their place.
  - **Source:**
    - The Debian packages' exact source packages are attached to each release ([0036](docs/decisions/0036-debian-sources-with-each-release.md)).
    - The GPL and MPL Python packages are pure Python wheels (`py3-none-any`), so the files installed in the image are their source.
    - The screens' source is the curator's repository.

## Python packages, in the image

From `python.json` of the image built on 16 December 2026. pip resolves the packages that aren't pinned at each build, so these versions can move between builds; `python.json` in each image is the list for that image. Since 14 December 2026, `multidict`, `platformdirs`, `PyYAML` and `urllib3` each moved up a version.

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
| multidict | 7.3.0 | Apache-2.0 | aiohttp |
| mutagen | 1.48.1 | GPL-2.0-or-later | beets |
| numpy | 2.5.5 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | beets |
| packaging | 26.4 | Apache-2.0 OR BSD-2-Clause | beets |
| pip | 26.3 | MIT | the base image, `python:3.14-slim` |
| platformdirs | 4.15.1 | MIT | beets |
| propcache | 0.5.4 | Apache-2.0 | aiohttp |
| pyrate-limiter | 4.6.0 | MIT | beets |
| PyYAML | 6.0.5 | MIT | beets |
| requests | 2.34.2 | Apache-2.0 | beets |
| requests-ratelimiter | 0.10.0 | MIT | beets |
| typing_extensions | 4.16.0 | PSF-2.0 | aiohttp, beets |
| Unidecode | 1.4.0 | GPL-2.0-or-later | beets |
| urllib3 | 2.8.1 | MIT | beets |
| yarl | 1.25.1 | Apache-2.0 | aiohttp |

## Other parts of the image

| Component | Version | Licence | Role |
| --- | --- | --- | --- |
| Python, in the official `python:3.14-slim` image | 3.14 | PSF-2.0 | Runs the service and the workers |
| Debian 13 ("trixie") packages | listed below | listed below | The base system (87 packages in the pinned `python:3.14-slim`), Chromaprint's `fpcalc` with Debian's FFmpeg libraries (121 more), and `gpgv` (3 more), counted with `apt-get install -s` in the base image on 16 December 2026 |

## Debian packages, in the image

From `debian.json` of the image built on 16 December 2026: 211 packages from 154 source packages, every one from Debian's main area. The licences are the names each machine-readable copyright file (Debian's copyright-format 1.0) gives for its files, as Debian writes them; "and" and "or" are the file's own.

For "not machine-readable", the copyright file is in another form, and its licences weren't parsed: 36 packages from 20 source packages. On 16 December 2026 every copyright file in the image was searched for "AGPL" and "Affero". There were three hits, none of them a package under the AGPL:
- `base-files` ships the AGPL's text among the GNU licence texts in `/usr/share/common-licenses`.
- `ca-certificates` and `libsrt1.5-gnutls` quote MPL-2.0's definition of a "Secondary License".

The build now refuses a copyright file in another form that mentions the AGPL, until it has been read.

| Source package | Version | Binary packages in the image | Licences named in the copyright files |
| --- | --- | --- | --- |
| acl | 2.3.2-2 | libacl1 | GPL-2+; LGPL-2+ |
| adduser | 3.152 | adduser | GPL-2+ |
| aom | 3.12.1-1+deb13u1 | libaom3 | BSD-2-Clause; BSD-2-clause; BSD-3-clause; Expat; ISC; public-domain-md5 |
| apt | 3.0.4 | apt, libapt-pkg7.0 | BSD-3-clause; Expat; GPL-2+; GPL-2+ and curl |
| attr | 1:2.5.2-3 | libattr1 | GPL-2+; LGPL-2+ |
| audit | 1:4.0.2-2+deb13u1 | libaudit-common, libaudit1 | GPL-2; LGPL-2.1 |
| base-files | 13.8+deb13u8 | base-files | GPL-2+; verbatim |
| base-passwd | 3.6.7 | base-passwd | GPL-2; public-domain |
| bash | 5.2.37-2 | bash | BSD-4-clause-UC and MIT-like; GFDL-NIV-1.3; GPL-2+; GPL-3+; GPL-3+ with Bison exception; Latex2e; permissive |
| brotli | 1.1.0-2+deb13u1 | libbrotli1 | MIT |
| bzip2 | 1.0.8-6 | libbz2-1.0 | BSD-variant; GPL-2 |
| ca-certificates | 20250419+deb13u1 | ca-certificates | GPL-2+; MPL-2.0 |
| cairo | 1.18.4-1 | libcairo-gobject2, libcairo2 | not machine-readable |
| cdebconf | 0.280 | libdebconfclient0 | BSD-2-Clause; GPL-2+ |
| chromaprint | 1.5.1-7 | libchromaprint-tools, libchromaprint1 | BSD-3-clause; Expat; LGPL-2.1+ |
| cjson | 1.7.18-3.1+deb13u1 | libcjson1 | Apache-2.0; MIT |
| codec2 | 1.2.0-3 | libcodec2-1.2 | JMVBSD; KISSFFTBSD; LGPL-2.1 |
| coreutils | 9.7-3 | coreutils | FSFULLR; GFDL-NIV-1.3; GPL-3+; GPL-3+ and BSD-4-clause-UC; GPL-3+ and ISC |
| dash | 0.5.12-12 | dash | BSD-3-clause; BSD-3-Clause; GPL-2+; public-domain |
| dav1d | 1.5.1-1 | libdav1d7 | BSD-2-clause; ISC; ISC and BSD-2-clause; public-domain |
| db5.3 | 5.3.28+dfsg2-9 | libdb5.3t64 | Artistic or BSD-3-clause; BSD-3-clause; BSD-3-clause-fjord; GPL; GPL or Artistic; GPL-3; MIT-old; Ms-PL; Sleepycat and BSD-3-clause; TCL-like; X11; zlib |
| debconf | 1.5.91 | debconf | BSD-2-clause |
| debian-archive-keyring | 2025.1 | debian-archive-keyring | not machine-readable |
| debianutils | 5.23.2 | debianutils | GPL-2+; public-domain; SMAIL-GPL |
| diffutils | 1:3.10-4 | diffutils | FSFAP; FSFULLR; GFDL-NIV-1.3; GPL-2+; GPL-3+; GPL-3+ and FSFULLR; GPL-3+ with autoconf exception; GPL-3+ with texinfo exception; LGPL-2.0+; LGPL-2.1+; LGPL-3.0+; LGPL-3.0+ or GPL-2+; public-domain; X11 |
| dpkg | 1.22.22 | dpkg | GPL-2+; public-domain-s-s-d |
| e2fsprogs | 1.47.2-3 | libcom-err2 | 0BSD; Apache-2; BSD-3-Clause; BSD-3-Clause-Variant; BSD-4-Clause-CMU; Expat; GPL or MIT-US-export; GPL-2; GPL-2+; GPL-2+ with Texinfo exception; ISC; Kazlib; Latex2e; LGPL-2 |
| expat | 2.9.0-1~deb13u1 | libexpat1 | MIT |
| ffmpeg | 7:7.1.6-0+deb13u1 | libavcodec61, libavformat61, libavutil59, libswresample5 | BSD-1-clause; BSD-2-clause; BSD-3-clause; Expat; GPL-2+; GPL-3+; IJG; ISC; LGPL-2+; LGPL-2.1+; LGPL-2.1+ and BSD-2-clause; LGPL-2.1+ and BSD-3-clause; LGPL-2.1+ and BSL; LGPL-2.1+ and Expat; LGPL-2.1+ and Sundry; man-page; public-domain; Zlib |
| findutils | 4.10.0-3 | findutils | BSD-3-clause or GPL-3+; BSD-3-clause or LGPL-2.1+; BSD-3-clause or LGPL-3+; FSFAP; FSFULLR; FSFULLR or GPL or LGPL; GFDL-NIV-1.3+; GFDL-NIV-1.3+ or GFDL-NIV-1.3+; GPL with automake exception; GPL-2+; GPL-2+ with Autoconf-data exception; GPL-3+; GPL-3+ with Autoconf-data exception; GPL-3+ with Bison-2.2 exception; ISC or LGPL-2.1+; LGPL-2+; LGPL-2.1+; LGPL-3; LGPL-3+; public-domain; X11 |
| fontconfig | 2.15.0-2.3 | fontconfig, fontconfig-config, libfontconfig1 | not machine-readable |
| fonts-dejavu | 2.37-8 | fonts-dejavu-core, fonts-dejavu-mono | bitstream-vera; GPL-2+ |
| freetype | 2.13.3+dfsg-1+deb13u2 | libfreetype6 | BSD-3-Clause; BSL-1.0; Expat; FSFAP; FTL; FTL and Expat; GPL-2+; GPL-3+; MIT-Modern-Variant; MIT-SMC; OpenGroup-MIT; Public-Domain; Zlib |
| fribidi | 1.0.16-1 | libfribidi0 | LGPL-2.1+ |
| game-music-emu | 0.6.3-7 | libgme0 | LGPL-2.1+; MIT |
| gcc-14 | 14.2.0-19 | gcc-14-base, libatomic1, libgcc-s1, libgomp1, libstdc++6 | not machine-readable |
| gdbm | 1.24-2 | libgdbm6t64 | GFDL-NIV-1.3+; GPL-2+; GPL-3+ |
| gdk-pixbuf | 2.42.12+dfsg-4+deb13u1 | libgdk-pixbuf-2.0-0, libgdk-pixbuf2.0-common | GPL-2+; LGPL-2+ and LGPL-2.1+ and CC0-1.0 |
| glib2.0 | 2.84.4-3~deb13u5 | libglib2.0-0t64 | AFL-2.0 or LGPL-2.1+; Apache-2.0 with LLVM exception; bzip2-1.0.6; CC-BY-SA-3.0; CC0-1.0; CC0-1.0 or Mingw-PD; cmph; Expat; FSFULLR; GPL-2+; Iconv-PD; Janik-permissive; Janik-permissive and old-glib-tests; LGPL-2+; LGPL-2.1+; LGPL-2.1+ and Kuchling-PD and Plumb-PD; LGPL-3+; old-glib-tests; Unicode-DFS-2016 |
| glibc | 2.41-12+deb13u6 | libc-bin, libc6 | BSD-2-clause or GPL-2; BSD-3-clause-Berkeley; BSD-3-clause-Berkeley and BSD-3-clause-WIDE; BSD-3-clause-Berkeley and DEC; BSD-3-clause-Berkeley and DEC and IBM and ISC; BSD-3-clause-Berkeley and DEC and ISC; BSD-3-clause-Berkeley and DEC and ISC and LGPL-2.1+; BSD-3-clause-Berkeley and DEC and LGPL-2.1+; BSD-3-clause-Berkeley and ISC; BSD-3-clause-Berkeley and LGPL-2.1+; BSD-3-clause-Berkeley and LGPL-2.1+ and Univ-Coimbra; BSD-3-clause-Carnegie; BSD-3-clause-Oracle; BSD-like-Spencer; BSL-1.0; Carnegie; Carnegie and LGPL-2.1+; CORE-MATH; FSFAP; GPL-2+; GPL-2+-with-link-exception; GPL-3+; IBM and ISC; Inner-Net and LGPL-2.1+; ISC; ISC and LGPL-2.1+; LGPL-2+; LGPL-2.1+; LGPL-2.1+ and GPL-2; LGPL-2.1+ and SunPro; LGPL-2.1+-with-link-exception; LGPL-3+; MIT-like-Lord; PCRE; public-domain; SunPro; Unicode-DFS-2016 |
| gmp | 2:6.3.0+dfsg-3 | libgmp10 | GPL-2+ or LGPL-3+; GPL-3+; GPL-3+ with Bison exception |
| gnupg2 | 2.4.7-21+deb13u1 | gpgv | CC0-1.0; Expat; GPL-3+; GPL-3+ or BSD-3-clause; LGPL-2.1+; LGPL-3+; LGPL-3+ or GPL-2+; permissive; RFC-Reference; TinySCHEME |
| gnutls28 | 3.8.9-3+deb13u4 | libgnutls30t64 | not machine-readable |
| graphite2 | 1.3.14-2+deb13u1 | libgraphite2-3 | Artistic or GPL-1+; custom-sil-open-font-license; LGPL-2.1+; LGPL-2.1+ or GPL-2+ or MPL-1.1; LGPL-2.1+ or MPL-1.1 or GPL-2+; public-domain |
| grep | 3.11-4 | grep | GPL-3+ |
| gzip | 1.13-1+deb13u1 | gzip | FSF-manpages; GFDL-1.3+-no-invariant; GPL-3+ |
| harfbuzz | 10.2.0-1+deb13u1 | libharfbuzz0b | Apache-2.0; CC0-1.0; Expat; FSFAP; FSFUL; FSFULLR; GPL-2+ with AutoConf exception; GPL-2+ with Font exception; GPL-2+ with LibTool exception; GPL-3+; GPL-3+ with AutoConf exception; ISC; LGPL-2.1+; MIT; Monotype; OFL-1.1; UFL-1.0; Unicode |
| highway | 1.2.0-2 | libhwy1t64 | Apache-2.0 |
| hostname | 3.25 | hostname | GPL-2 |
| init-system-helpers | 1.69~deb13u1 | init-system-helpers | BSD-3-clause; GPL-2+ |
| jbigkit | 2.1-6.1 | libjbig0 | GPL-2+ |
| jpeg-xl | 0.11.2-0.1~deb13u3 | libjxl0.11 | BSD-3-clause-Google; ISC-License |
| keyutils | 1.6.3-6 | libkeyutils1 | GPL-2+; LGPL-2+ |
| krb5 | 1.21.3-5+deb13u2 | libgssapi-krb5-2, libk5crypto3, libkrb5-3, libkrb5support0 | not machine-readable |
| lame | 3.100-6 | libmp3lame0 | BSD-3-clause; GPL-1+; LGPL-2+; LGPL-2.1+; zlib/libpng |
| lcms2 | 2.16-2+deb13u2 | liblcms2-2 | GPL-2+; GPL-3; IJG; MIT |
| lerc | 4.0.0+ds-5 | liblerc4 | Apache-2.0 |
| libbluray | 1:1.3.4-1 | libbluray2 | BSD-3-clause; custom; GPL-2+; LGPL-2.1+; MPL-1.0 or GPL-2+ or LGPL-2.1+ |
| libbsd | 0.12.2-2 | libbsd0 | Beerware; BSD-2-clause; BSD-2-clause-author; BSD-2-clause-NetBSD; BSD-2-clause-verbatim; BSD-3-clause; BSD-3-clause-author; BSD-3-clause-John-Birrell; BSD-3-clause-Regents; BSD-3-clause-Regents and BSD-2-clause-NetBSD; BSD-5-clause-Peter-Wemm; Expat; ISC; ISC-Original; public-domain |
| libcap-ng | 0.8.5-4 | libcap-ng0 | GPL-2+; GPL-3; LGPL-2.1+ |
| libcap2 | 1:2.75-10+deb13u1 | libcap2 | BSD-3-clause or GPL-2; BSD-3-clause or GPL-2+ |
| libdatrie | 0.2.13-3 | libdatrie1 | GPL-2+; LGPL-2.1+ |
| libdeflate | 1.23-2 | libdeflate0 | Expat |
| libdrm | 2.4.124-2 | libdrm-common, libdrm2 | not machine-readable |
| libdvdnav | 6.1.1-3 | libdvdnav4 | GPL-2+; LGPL-2+ |
| libdvdread | 6.1.3-2 | libdvdread8t64 | GPL-2 or GPL-3; GPL-2+; LGPL-2.1+ |
| libffi | 3.4.8-2 | libffi8 | Expat; GPL; GPL-2+; GPL-3+; MPL-1.1 or GPL-2+ or LGPL-2.1+; public-domain; X11 |
| libgcrypt20 | 1.11.0-7+deb13u1 | libgcrypt20 | not machine-readable |
| libgpg-error | 1.51-4 | libgpg-error0 | g10-permissive; GPL-3+; LGPL-2.1+; LGPL-2.1+ or BSD-3-clause |
| libgsm | 1.0.22-1 | libgsm1 | TU-Berlin-2.0 |
| libidn2 | 2.3.8-2 | libidn2-0 | Expat; GPL-3+; LGPL-3+ or GPL-2+; Unicode |
| libjpeg-turbo | 1:2.1.5-4 | libjpeg62-turbo | BSD-3-clause; BSD-BY-LC-NE; Expat; NTP; Zlib; zlib |
| libmd | 1.1.0-2 | libmd0 | Beerware; BSD-2-clause; BSD-2-clause-NetBSD; BSD-3-clause; BSD-3-clause-Aaron-D-Gifford; ISC; public-domain-md4; public-domain-md5; public-domain-sha1 |
| libogg | 1.3.5-3 | libogg0 | BSD-3-clause; rfc3533-license; rfc5334-license |
| libopenmpt | 0.7.13-1 | libopenmpt0t64 | BSD-3-clause; BSD-3-clause or BSL-1.0; GNU-All-Permissive-License; GNU-All-Permissive-License-FSF; GPL-2+ with Autoconf exception; GPL-2+ with LibTool exception; GPL-3+ with AutoConf exception; GPL-3+ with Autoconf Macros exception; X11 |
| libpgm | 5.3.128~dfsg-2.1 | libpgm-5.3-0t64 | BSD-3-clause and ISC; LGPL-2+; LGPL-2.1 |
| libpng1.6 | 1.6.48-1+deb13u6 | libpng16-16t64 | Apache-2.0; expat; GPL-2+; GPL-2+ or BSD-like-with-advertising-clause; libpng; libpng OR Apache-2.0 OR BSD-3-clause |
| librabbitmq | 0.15.0-1+deb13u2 | librabbitmq4 | Expat |
| librist | 0.2.11+dfsg-1 | librist4 | BSD-1-clause; BSD-2-clause; ISC and BSD-2-clause; public-domain |
| librsvg | 2.60.0+dfsg-1+deb13u1 | librsvg2-2 | Apache-2.0, and BSD-2-clause, and BSD-3-clause, and Expat, and Apache-2.0 or Expat or 0BSD, and Apache-2.0 or Boost-1.0, and Apache-2.0 or Expat, and Expat or Unlicense, and MPL-2.0, and Sun-permissive, and zlib; BSD-3-clause; CC-zero-waive-1.0-us; Expat; FSFAP; LGPL-2+; OFL-1.1 |
| libseccomp | 2.6.0-2 | libseccomp2 | LGPL-2.1 |
| libselinux | 3.8.1-1 | libselinux1 | GPL-2; public-domain |
| libsemanage | 3.8.1-1 | libsemanage-common, libsemanage2 | GPL-2; LGPL-2.1+ |
| libsepol | 3.8.1-1 | libsepol2 | GPL-2; GPL-2+; LGPL-2.1+; Zlib |
| libsodium | 1.0.18-1+deb13u1 | libsodium23 | BSD-2-clause; CC0; GPL-2+; ISC; MIT; public-domain |
| libsoxr | 0.1.3-4 | libsoxr0 | LGPL-2.1+; permissive1; permissive2; Spherepack |
| libssh | 0.11.5-0+deb13u1 | libssh-4 | BSD-2-clause; BSD-3-clause; ISC; LGPL-2.1; LGPL-2.1+~OpenSSL; LGPL-2.1+~OpenSSL or BSD-2-clause or BSD-3-clause; public-domain |
| libtasn1-6 | 4.20.0-2+deb13u1 | libtasn1-6 | not machine-readable |
| libthai | 0.1.29-2 | libthai-data, libthai0 | GPL-2+; LGPL-2.1+ |
| libtheora | 1.2.0~alpha1+dfsg-6 | libtheoradec1, libtheoraenc1 | BSD-3-Clause; BSD-4-Clause; GPL-2+; LGPL-2+ |
| libudfread | 1.1.2-1 | libudfread0 | GPL-2+ with autoconf-macro exception; LGPL-2.1+ |
| libunistring | 1.3-2 | libunistring5 | BSD-3-clause or LGPL-2.1+; BSD-3-clause or LGPL-3+; FreeSoftware; GFDL-1.2+ or GPL-3+ or LGPL-3; GFDL-1.3+; GPL-2+; GPL-2+ with distribution exception; GPL-2+ with distribution exception, Expat and GPL-2+; GPL-3+; ISC or LGPL-2.1+; LGPL-2+; LGPL-2+ or LGPL-3+; LGPL-2.1+; LGPL-3; LGPL-3+; public-domain; Unicode-DFS-2016; X11 |
| libva | 2.22.0-3 | libva-drm2, libva-x11-2, libva2 | Expat; Expat-advertising; GPL-2+; other |
| libvdpau | 1.5-3 | libvdpau1 | Expat; other |
| libvorbis | 1.3.7-3 | libvorbis0a, libvorbisenc2, libvorbisfile3 | BSD-3-Clause; RFC-special |
| libvpl | 1:2.14.0-1 | libvpl2 | Apache-2.0; BSD-3-clause; MIT |
| libvpx | 1.15.0-2.1+deb13u1 | libvpx9 | BSD-3-Clause; ISC; public-domain |
| libwebp | 1.5.0-0.1 | libsharpyuv0, libwebp7, libwebpmux3 | Apache-2.0; BSD-3-Clause |
| libx11 | 2:1.8.12-1 | libx11-6, libx11-data, libx11-xcb1 | not machine-readable |
| libxau | 1:1.0.11-1 | libxau6 | not machine-readable |
| libxcb | 1.17.0-2 | libxcb-dri3-0, libxcb-render0, libxcb-shm0, libxcb1 | not machine-readable |
| libxcrypt | 1:4.4.38-1 | libcrypt1 | not machine-readable |
| libxdmcp | 1:1.1.5-1 | libxdmcp6 | not machine-readable |
| libxext | 2:1.3.4-1 | libxext6 | not machine-readable |
| libxfixes | 1:6.0.0-2 | libxfixes3 | not machine-readable |
| libxml2 | 2.12.7+dfsg+really2.9.14-2.1+deb13u3 | libxml2 | ISC; MIT-1 |
| libxrender | 1:0.9.12-1 | libxrender1 | not machine-readable |
| libzstd | 1.5.7+dfsg-1+deb13u1 | libzstd1 | BSD-3-clause or GPL-2; Expat; zlib |
| lz4 | 1.10.0-4 | liblz4-1 | BSD-2-clause; BSD-2-clause or GPL-2+; GPL-2+ |
| mawk | 1.3.4.20250131-1 | mawk | CC-BY-3.0; GPL-2.0-only; X11 |
| mbedtls | 3.6.6-0.1~deb13u1 | libmbedcrypto16 | Apache-2.0; Apache-2.0 or GPL-2+ |
| mpg123 | 1.32.10-1+deb13u1 | libmpg123-0t64 | LGPL-2.1 |
| ncurses | 6.5+20250216-2 | libncursesw6, libtinfo6, ncurses-base, ncurses-bin | BSD-3-clause; MIT/X11; X11 |
| netbase | 6.5 | netbase | GPL-2 |
| nettle | 3.10.1-1 | libhogweed6t64, libnettle8t64 | Expat; GAP; GPL-2; GPL-2+; GPL-3+ with Autoconf exception; LGPL-2+; LGPL-3+ or GPL-2+; public-domain |
| norm | 1.5.9+dfsg-3.1 | libnorm1t64 | BSD-2-clause; BSD-3-clause; BSD-4-clause-UC; NRL-2-clause; NRL-3-clause |
| numactl | 2.0.19-1 | libnuma1 | not machine-readable |
| ocl-icd | 2.3.3-1 | ocl-icd-libopencl1 | Apache-2.0; BSD-2-Clause |
| openjpeg2 | 2.5.3-2.1~deb13u2 | libopenjp2-7 | BSD-2; BSD-3; LIBPNG; LIBTIFF; LIBTIFF-GLARSON; LIBTIFF-PIXAR; MIT; ZLIB |
| openssl | 3.5.10-1~deb13u1 | libssl3t64, openssl, openssl-provider-legacy | Apache-2.0; Artistic or GPL-1+ |
| opus | 1.5.2-2 | libopus0 | BSD-2-clause; BSD-3-clause |
| p11-kit | 0.25.5-3 | libp11-kit0 | Apache-2.0; BSD-3-clause; customFSFUL; customFSFULLRWD; FSFAP; FSFULLR; GPL-2+ with Autoconf-data exception; GPL-3+ with Autoconf-data exception; ISC; LGPL-2.1+; X11 |
| pam | 1.7.0-5 | libpam-modules, libpam-modules-bin, libpam-runtime, libpam0g | Beerware; BSD-3-clause or GPL; BSD-tcp_wrappers; GPL-2; GPL-2+; GPL-3; GPL-3+ with Bison exception; LGPL-2+; public-domain |
| pango1.0 | 1.56.3-1 | libpango-1.0-0, libpangocairo-1.0-0, libpangoft2-1.0-0 | Apache-2 and Bitstream-Vera and OFL-1.1; Chromium-BSD-style; Example; LGPL-2+; LGPL-2+ and ICU; LGPL-2+ and LGPL-2.1+; LGPL-2+ and TCL; Unicode |
| pcre2 | 10.46-1~deb13u3 | libpcre2-8-0 | BSD-2-clause; BSD-3-clause; BSD-3-clause-Cambridge with BINARY LIBRARY-LIKE PACKAGES exception; public-domain; X11 |
| perl | 5.40.1-6+deb13u1 | perl-base | Artistic; Artistic or GPL-1+; Artistic or GPL-1+ or Artistic-dist; Artistic-dist; BSD-3-clause; BSD-3-clause-with-weird-numbering; BZIP; CC0-1.0; DONT-CHANGE-THE-GPL; Expat; Expat or GPL-1+ or Artistic; FSFAP; GPL-1+ or Artistic; GPL-1+ or Artistic or Artistic-dist; GPL-1+ or Artistic, and BSD-3-clause-GENERIC; GPL-1+ or Artistic, and BSD-4-clause-POWERDOG; GPL-1+ or Artistic, and Expat; GPL-1+ or Artistic, and Unicode; GPL-2+ or Artistic; GPL-3+-WITH-BISON-EXCEPTION; REGCOMP, and GPL-1+ or Artistic; SDBM-PUBLIC-DOMAIN; TEXT-TABS; Unicode; ZLIB |
| pixman | 0.44.0-3 | libpixman-1-0 | not machine-readable |
| readline | 8.2-6 | libreadline8t64, readline-common | GFDL-NIV-1.3+; GPL-2+; GPL-3; GPL-3+; ISC-no-attribution |
| rust-rav1e | 0.7.1-9 | librav1e0.7 | BSD-2-Clause; BSD-2-clause; ISC |
| rust-sequoia-sqv | 1.3.0-3 | sqv | LGPL-2.0-or-later |
| sed | 4.9-2+deb13u1 | sed | BSD-4-clause-UC; BSL-1; GFDL-NIV-1.3+; GPL-3+; GPL-3+ and ISC; pcre; X11 |
| shadow | 1:4.17.4-2 | login.defs, passwd | BSD-3-clause; GPL-1; GPL-2+ |
| shared-mime-info | 2.4-5 | shared-mime-info | not machine-readable |
| shine | 3.1.1-2 | libshine3 | GPL-2+; LGPL-2 |
| snappy | 1.2.2-1 | libsnappy1v5 | BSD-3-Clause; CC-BY-3.0; CC-BY-4.0; MIT; public-domain |
| speex | 1.2.1-3 | libspeex1 | BSD-3-Clause; BSD-3-Clause and custom-1; GFDL-1.1-or-later; LGPL-2.0-or-later |
| sqlite3 | 3.46.1-7+deb13u2 | libsqlite3-0 | GPL-2+; public-domain |
| srt | 1.5.4-1+deb13u1 | libsrt1.5-gnutls | BSD-3-clause; BSD-3-clause and MPL-2.0; LGPL-2.1+; MPL-2.0; unlicense; Zlib |
| svt-av1 | 2.3.0+dfsg-1 | libsvtav1enc2 | BSD-2-clause; BSD-3-clause; BSD-3-Clause-Clear; Expat; ISC; LGPL-2.1+ |
| systemd | 257.13-1~deb13u1 | libsystemd0, libudev1 | CC0-1.0; Expat; GPL-2 with Linux-syscall-note exception; GPL-2+; LGPL-2.1+; public-domain |
| sysvinit | 3.14-4 | sysvinit-utils | GPL-2.0; GPL-2.0+; GPL-3.0; LGPL-2.1+ |
| tar | 1.35+dfsg-3.1 | tar | GPL-2+; GPL-3+; GPL-3+ with Bison exception; LGPL-2.1+; LGPL-3+ |
| tiff | 4.7.0-3+deb13u3 | libtiff6 | Hylafax |
| twolame | 0.4.0-2 | libtwolame0 | LGPL-2+ |
| tzdata | 2026f-0+deb13u1 | tzdata | public-domain |
| util-linux | 2.41.5-0+deb13u1 | bsdutils, libblkid1, liblastlog2-2, libmount1, libsmartcols1, libuuid1, login, mount, util-linux | BSD-2-clause; BSD-3-clause; BSD-4-clause; BSLA; Expat; GPL-2; GPL-2+; GPL-3+; ISC; LGPL; LGPL-2+; LGPL-2.1+; LGPL-3+; public-domain |
| x264 | 2:0.164.3108+git31e19f9-2 | libx264-164 | BSD-3-clause; Expat; GPL-2+; GPL-2+ with other exception; ISC; LGPL-2.1+; public-domain |
| x265 | 4.1-2 | libx265-215 | Expat; GPL-2+; ISC; LGPL-2.1+ |
| xvidcore | 2:1.3.7-1 | libxvidcore4 | GPL-2+; LGPL-2+ |
| xxhash | 0.8.3-2 | libxxhash0 | BSD-2-clause; BSD-2-clause or GPL-2+; GPL-2+ |
| xz-utils | 5.8.1-1+deb13u2 | liblzma5 | 0BSD; FSFUL; FSFULLR; GPL-2+; GPL-3.0-or-later-WITH-Autoconf-exception-macro; LGPL-2.1+; noderivs; none; PD; PD-debian; permissive-nowarranty |
| zeromq3 | 4.3.5-1 | libzmq5 | LGPL-2.0+; MIT; MPL-2.0 |
| zlib | 1:1.3.dfsg+really1.3.1-1+deb13u1 | zlib1g | Zlib |
| zvbi | 0.2.44-1 | libzvbi-common, libzvbi0t64 | BSD-2-Clause; BSD-3-Clause; GPL-2; GPL-2+; GPL-2+ or BSD-3-Clause; LGPL-2+; LGPL-2.1+; MIT |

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

The packages used only to build or check don't reach the image. Each shipped package's own licence files are copied into `/app/licences/screens/<package>/`, and `screens.json` lists them; `is-reference` and `locate-character` ship none, so the notices in `ui/licences/` go in their place (see Result).
