# 0023 Clean copies follow the library they land in

- **Date:** 2026-12-15
- **Decided by:** George (paraphrased, not his exact words)
- **Status:** Accepted

## Decision

A library that builds a clean copy ([0004](0004-library-mode-per-library.md)) can put its copies into another library's folder, or into a folder of its own. When they go into another library's folder, they take that library's players, naming and ID3 version, and the settings show these as set by that library. Copies into a folder of their own keep their own settings.

## Intent

On the design canvas, George pointed out that copies landing in a library read by Lyrion must be written the same way as that library, or the folder ends up with a mix. He then chose this in Claude Code on 15 December 2026, from two options Claude presented: this one, which Claude recommended, and copies only into a folder of their own.

## Consequences

- One folder never holds files written in two styles.
- Where the copies go is set for each clean-copy library. The design mock-up had left it out.
- A library's settings change for the copies of every library that copies into it.
