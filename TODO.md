# To do

Open tasks, split between George and Claude. Tick an item when it is done; remove ticked items in the next weekly review.

## George

- [x] Merge the setup pull request (#1).
- [x] Decide on the plugin outcomes: M17 and M18, both Must.
- [x] Review the phase plan (#2).
- [x] Give the go-ahead for Phase 0 (`ph-evidence`).
- [ ] Decide where previews run, before Phase 3 (`ph-foundations`).
- [ ] Decide whether to add a check on Unraid to the release checklist.
- [x] Decide whether to register a project AcoustID application key: yes ([0015](docs/decisions/0015-acoustid-application-key.md)).
- [ ] Register gexis-curator at acoustid.org and pass Claude the application key.
- [ ] Get personal test keys when Claude asks for them: AcoustID user key, Discogs token, Last.fm API key, fanart.tv personal key.
- [ ] Approve UI design options once Claude prepares them.

## Claude

- [x] Create the public `gexis-curator` repository and open the setup pull request (approved by George on 13 December 2026; pull request #1).
- [x] Propose the phase plan, with plugins planned in (#2).
- [ ] Find freely licensed albums in MusicBrainz with AcoustID fingerprints; propose a sample of about 100, with licences and sources (`ph-evidence`).
- [x] Check beets and pyacoustid upstream for AcoustID user-key support on lookups (deadline 1 January 2027; `ph-evidence`).
- [ ] Prototype beets 2.15.0 on the sample with request logging; report requests per album and match accuracy (`ph-evidence`).
- [ ] Propose the architecture: service layer, job queue with per-service rate limits, undo storage, plugin contract draft (`ph-architecture`).
- [ ] Set up CI on GitHub Actions: tests and linting (`ph-foundations`).
- [ ] List every dependency's licence and check it against GPL-3.0 (roadmap M16; `ph-architecture`, `ph-first-release`).
- [ ] Prepare UI design options for the first screens, starting with the review queue and the library health report (`ph-design`).
