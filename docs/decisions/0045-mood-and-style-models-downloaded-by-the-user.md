# 0045 Mood and style models: downloaded by each user, never bundled

- **Date:** 2026-12-16
- **Decided by:** George (paraphrased, not his exact words), in Claude Code
- **Status:** Accepted

## Decision

C1's moods and styles come from the Music Technology Group's (MTG) models:
- Discogs-EffNet, for about 400 Discogs styles;
- the mood heads: happy, sad, relaxed, aggressive, party, danceability, acoustic, electronic, voice or instrumental.

They are run by the curator itself, from MTG's ONNX files, with onnxruntime (MIT). Essentia's own code is AGPL and stays out of the image ([0042](0042-home-every-tag-and-sound.md)).

The models are **not bundled**. Each user downloads them once, about 23 MB, from essentia.upf.edu. Before the download, the curator shows MTG's licence: CC BY-NC-SA 4.0, non-commercial.

## Intent

George asked why a non-commercial licence matters for a project that isn't commercial. Claude explained that the curator is GPL-3.0 and its image public, so anyone may use it, commercially too. Bundled models would reach those users with nothing telling them of MTG's terms. Bundling would also break M16 and the first release's criterion 1, which require every bundled part to be GPL-compatible; the Free Software Foundation doesn't count non-commercial licences as free.

Claude also pointed out an inconsistency: the licence file in MTG's models folder is headed BY-NC-ND, while its pages say BY-NC-SA. Under ND, even a converted copy couldn't be shared, so the models are used exactly as MTG publishes them.

George chose the download (option A) over bundling the models and changing the release rule (option B).

## Consequences

- essentia.upf.edu becomes an outside source, asked only when the user starts the download.
- The image stays entirely free; each user accepts MTG's terms for their own use.
- Without the models, C1's moods and styles aren't offered, and C10's tempo and key don't need them.
