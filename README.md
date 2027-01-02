# gexis-curator

A self-hosted service that identifies, tags and organises a music library, so that any player shows complete, consistent information: Gexis Player, Lyrion, Jellyfin, Plex and others. One Docker install, one web interface.

- **Identifies albums** on MusicBrainz, by their tags, track counts and lengths, and by sound with AcoustID.
- **Undoes anything it wrote:** tags, covers, lyrics, folder and file names, copies and moves. History lists every action, each with its Undo, for all its albums or one.
- **Cleans in place, moves into another folder, or builds a clean copy** and leaves the originals untouched.
- **Writes tags the way each player reads them.**
- **Grows with plugins** from a signed catalogue, such as Discogs and notifications.

**Status:** the first release, 0.1.0, is being prepared. Until it is published, the image can be built from this repository.

## Install

```sh
docker run -d --name gexis-curator \
  -p 8484:8484 \
  -e PUID=1000 -e PGID=1000 \
  -v /path/to/curator-data:/config \
  -v /path/to/music:/music \
  ghcr.io/gcarstoiu/gexis-curator:0.1.0
```

Then open `http://<server address>:8484`. The [guide](https://gcarstoiu.github.io/gexis-curator/) covers installing, first start, everyday use, libraries, services and keys, plugins and access, and has an [FAQ](https://gcarstoiu.github.io/gexis-curator/faq/).

## For contributors

### Where things are

| File | What it holds |
| --- | --- |
| [Roadmap](https://github.com/gcarstoiu/gexis-curator/wiki/Roadmap) (wiki) | The phases, and the outcomes we pursue by priority (Must, Should, Could, Not now) |
| [docs/guide](docs/guide) | The user guide and its FAQ, published as [a site](https://gcarstoiu.github.io/gexis-curator/) with each release ([decision 0139](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0139-the-guide-is-a-site-of-its-own)) |
| [site](site) | What makes the site of it: `npm ci && npm run build` in there |
| [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) | The plugin approach and the test tiers |
| [Decisions](https://github.com/gcarstoiu/gexis-curator/wiki/Decisions) (wiki) | Every decision: George's as short records, Claude's technical ones as one line each |
| [HANDOFF.md](HANDOFF.md) | Where the project stands now and what comes next |
| [TODO.md](TODO.md) | Open tasks, split between George and Claude |
| [LESSONS.md](LESSONS.md) | Mistakes and dead ends, so they are not repeated |
| [CLAUDE.md](CLAUDE.md) | Working rules for Claude sessions |
| [docs/REVIEW.md](docs/REVIEW.md) | The weekly review checklist |
| [Architecture](https://github.com/gcarstoiu/gexis-curator/wiki/Architecture) (wiki) | How the curator is built, and why |
| [design](design/README.md) | The approved screens from Claude Design, for reference when building them |
| `src/gexis_curator` | The service |
| `ui` | The screens, built from the approved design |
| `Dockerfile` | The image; `tools/preview.sh` starts a branch's preview on R2D2 |
| [docs/PLUGIN-CONTRACT.md](https://github.com/gcarstoiu/gexis-curator/wiki/Plugin-contract) | What a plugin declares and may do (version 1, frozen) |
| [gexis-curator-plugins](https://github.com/gcarstoiu/gexis-curator-plugins) | The plugin catalogue: reviewed listings, their check, the signed index the curator reads, and the authors' guide ([0030](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0030-a-plugin-catalogue)) |
| [gexis-curator-discogs](https://github.com/gcarstoiu/gexis-curator-discogs), [gexis-curator-notify](https://github.com/gcarstoiu/gexis-curator-notify) | The Discogs source (S8) and notifications through Apprise (S13), plugins that prove the contract ([0031](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0031-discogs-and-notifications-prove-the-contract)) |
| [gexis-curator-sample-plugins](https://github.com/gcarstoiu/gexis-curator-sample-plugins) | Sample plugins for authors; the first listing the catalogue was tested with |
| [docs/findings](https://github.com/gcarstoiu/gexis-curator/wiki/Findings) | What measurements and code readings returned, numbered |
| [docs/research](https://github.com/gcarstoiu/gexis-curator/wiki/Research-2026-12-13-planning-research) | Evidence gathered during planning: tools, limits, estimates |
| [docs/SETTINGS.md](https://github.com/gcarstoiu/gexis-curator/wiki/Settings) | Every setting and its default, as George confirmed it |
| [THIRD-PARTY.md](https://github.com/gcarstoiu/gexis-curator/wiki/Third-party) | Every third-party component, its licence, and its compatibility with GPL-3.0 |
| [tests/sample](tests/sample/README.md) | The freely licensed test albums: list, licences, sources, checksums, and the release each should match; the audio is downloaded, not committed |

### How it is built

- Matching is built on [beets](https://beets.io/), with our own service layer around it ([decision 0005](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0005-build-on-beets)).
- George is the product manager and checks functionality. Claude designs, builds and researches ([decision 0009](https://github.com/gcarstoiu/gexis-curator/wiki/Decision-0009-roles-and-working-agreement)).

## Licence

GPL-3.0. See [LICENSE](LICENSE).
