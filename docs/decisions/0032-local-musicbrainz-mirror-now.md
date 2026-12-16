# 0032 A local MusicBrainz mirror before the first release

- **Date:** 2026-12-16
- **Decided by:** George (paraphrased, not his exact words)
- **Status:** Accepted
- **Reverses:** [0008](0008-musicbrainz-mirror-later.md), which left the local mirror (S10) for a later release

## Decision

The curator can use a local MusicBrainz mirror in its first release (S10). It gets a phase of its own now, before the first release.

## Intent

On 16 December 2026, the public MusicBrainz was refusing most requests. The test sample's run had been crawling for most of a day, and Phase 10's live Discogs check, which asks MusicBrainz first, was held up. George had set up MetaBrainz's own mirror (musicbrainz-docker) on his Unraid server the same day. Asked whether pointing the curator at it should wait for after the first release, as 0008 had it, he said to do it sooner, since otherwise the work is stuck.

## Consequences

- S10 moves from Should into the first release ([ROADMAP.md](../../ROADMAP.md)), keeping its ID.
- Phase 11 is the mirror ([DEVELOPMENT.md](../DEVELOPMENT.md)); the first release becomes Phase 12.
- The public MusicBrainz stays the default: the mirror is optional, for those who run one.
- Measured on 15 December 2026 ([Finding 007](../findings/007-library-scale.md)): about 60 hours for 100,000 tracks against the public MusicBrainz at the 2-second gap. That is more than 0008's 18.3-hour estimate, and is what a mirror shortens.
