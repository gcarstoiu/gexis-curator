# Handoff

As of 13 December 2026.

## Where we are

- Planning finished in claude.ai chat on 13 December 2026. It covered the options reviewed, the [outcomes roadmap](ROADMAP.md), the scope decisions ([0001](docs/decisions/0001-public-open-source.md)–[0008](docs/decisions/0008-musicbrainz-mirror-later.md)) and the working agreement ([0009](docs/decisions/0009-roles-and-working-agreement.md)–[0013](docs/decisions/0013-roadmap-in-repo.md)).
- The public repository [gcarstoiu/gexis-curator](https://github.com/gcarstoiu/gexis-curator) was created on 13 December 2026 with GitHub's GPL-3.0 licence file ([0010](docs/decisions/0010-repository-name-visibility-licence.md)). These documents, exported from the planning chat, are in setup pull request [#1](https://github.com/gcarstoiu/gexis-curator/pull/1), waiting for George to merge it.
- There is no code yet.
- George continues the discussion in Claude Code on R2D2. There, on 13 December 2026, he decided that go-aheads given in Claude Code count ([0009](docs/decisions/0009-roles-and-working-agreement.md)) and that the project is built and tested on R2D2, not C3PO ([0012](docs/decisions/0012-environment-r2d2.md)).

## Working on R2D2

Git has no HTTPS credentials on R2D2. Push through gh's credential helper, for that command only:

```fish
git -c credential.helper= -c 'credential.helper=!gh auth git-credential' push -u origin <branch>
```

## Next, in order

1. **Test sample.** Find freely licensed albums that exist in MusicBrainz and have AcoustID fingerprints, and propose a sample of about 100. Record each album's licence and source.
2. **AcoustID deadline.** Check beets and pyacoustid upstream for user-key support on lookups. The change takes effect on 1 January 2027.
3. **Prototype.** Run beets 2.15.0 on the sample with request logging. Report requests per album and match accuracy against the hand-checked answers.
4. **Architecture proposal.** Service layer around beets, a job queue with per-service rate limits, and storage for undo. Explain the choices to George in chat and log one line per decision.
5. **CI.** Tests and linting on GitHub Actions.

## Waiting for George

- Merging the setup pull request [#1](https://github.com/gcarstoiu/gexis-curator/pull/1).
- Whether to add a check on Unraid to the release checklist. Proposed on 13 December 2026, because all testing happens on R2D2.
- Whether to register a project AcoustID application key. This is a new outside service.

## Facts checked on 13 December 2026

- beets 2.15.0 was released on 6 December 2026 under the MIT licence. It requires Python 3.11.5 or later and below 3.16.
- beets uses mediafile 0.18.0 (MIT) for tags. It lists 13 formats: MP3, AAC, ALAC, Ogg, Opus, FLAC, APE, WavPack, Musepack, Windows Media, AIFF, DSF and WAV.
- beets' default strong-match threshold is a distance of 0.04.
- beets' chroma plugin sends only beets' built-in AcoustID application key on lookups. pyacoustid 1.3.1 has no user-key parameter on lookups. AcoustID will require a user key for lookups from 1 January 2027.
- Six places in the beets 2.15.0 code are marked for removal or change in 3.0.0, including the compatibility layer for older plugins. No release date for 3.0 was found.
- First-scan estimate for 100,000 tracks: MusicBrainz up to 18.3 hours, AcoustID about 9.3 hours. These are upper bounds from request counts read in the code, not measurements.

## Where things are

See the table in [README.md](README.md).
