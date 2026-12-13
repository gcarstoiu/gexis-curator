# Handoff

As of 13 December 2026.

## Where we are

- Planning finished in claude.ai chat on 13 December 2026. It covered the options reviewed, the [outcomes roadmap](ROADMAP.md), the scope decisions ([0001](docs/decisions/0001-public-open-source.md)–[0008](docs/decisions/0008-musicbrainz-mirror-later.md)) and the working agreement ([0009](docs/decisions/0009-roles-and-working-agreement.md)–[0013](docs/decisions/0013-roadmap-in-repo.md)).
- There is no code yet, and no GitHub repository yet. These files arrived as an export from the planning chat.
- George continues the discussion in Claude Code on R2D2. There, on 13 December 2026, he decided that go-aheads given in Claude Code count ([0009](docs/decisions/0009-roles-and-working-agreement.md)) and that the project is built and tested on R2D2, not C3PO ([0012](docs/decisions/0012-environment-r2d2.md)).

## First session: create the repository

George approved this in chat on 13 December 2026 ([0010](docs/decisions/0010-repository-name-visibility-licence.md)): a public repository named `gexis-curator` under GPL-3.0. The planning chat couldn't create it because GitHub wasn't connected there.

1. Check the licence keyword before using it:

   ```fish
   gh repo license list
   ```

2. Create the repository with GitHub's GPL-3.0 licence file (flags checked against the [gh manual](https://cli.github.com/manual/gh_repo_create) on 13 December 2026; `gpl-3.0` confirmed by step 1 on 13 December 2026):

   ```fish
   gh repo create gexis-curator --public --license gpl-3.0 --description "Self-hosted service that identifies, tags and organises a music library"
   ```

3. In this export folder: initialise Git, connect it to the new repository, and start a branch from its `main`, which holds the licence file.

   ```fish
   git init
   git remote add origin (gh repo view gexis-curator --json url --jq .url)
   git fetch origin
   git switch -c docs/project-setup origin/main
   ```

4. Commit everything, push the branch and open a pull request using the template. George merges it.

   ```fish
   git add -A
   git commit -m "Set up project documents from planning"
   git push -u origin docs/project-setup
   gh pr create --base main --head docs/project-setup --title "Set up project documents"
   ```

Walk George through any step that needs him one step at a time ([CLAUDE.md](CLAUDE.md)).

## Next, in order

1. **Test sample.** Find freely licensed albums that exist in MusicBrainz and have AcoustID fingerprints, and propose a sample of about 100. Record each album's licence and source.
2. **AcoustID deadline.** Check beets and pyacoustid upstream for user-key support on lookups. The change takes effect on 1 January 2027.
3. **Prototype.** Run beets 2.15.0 on the sample with request logging. Report requests per album and match accuracy against the hand-checked answers.
4. **Architecture proposal.** Service layer around beets, a job queue with per-service rate limits, and storage for undo. Explain the choices to George in chat and log one line per decision.
5. **CI.** Tests and linting on GitHub Actions.

## Waiting for George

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
