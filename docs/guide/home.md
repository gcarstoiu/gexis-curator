---
title: Home
---

Home shows how the library stands now, from the last check. **Open Identify**, at the top, goes to where new music starts.

- **The library:** how many albums and tracks, how many hours of music, its size on disk, and how much is lossless and hi-res (more than 16 bits or above 48 kHz). Below, its facts: formats, sample rates, bit depths and the bit rates of lossy tracks, tempo, keys, moods, lyrics, covers and artist pictures, and the decades of its albums. **Key** shows every key from C up to B, major above the line and minor below; keys written in other notations (8A, 1m, A minor) count under their key. **Moods** is a profile: each point is the share of analysed tracks with that mood, opposite moods facing each other. **Lyrics** counts synced, plain only, instrumental (the lyrics look-up or the sound analysis found no voice), not found, and not looked up yet, and gives the share of the tracks with words that have lyrics. A bar, a column, a point or a mood opens the Library with the albums it counts. Tempo, keys, moods, bit rates and old tags count once the check has read a file since updating to 0.1.0-rc.10.
- **Now:** every job running, with how far it has got, and the watched folder, if the library has one.
- **To do:** first how many albums wait in **Identify**, and why: sure of their release, a release to pick, no match, edited by hand, not identified yet; it opens Identify. Then, **of the albums identified**, each of Library's actions (Rename, Covers, Clean up, Sound, Lyrics, Artist pictures) with what its tile on Library says, for the same albums; one opens Library with that action's sheet, which says what it does before anything starts, and one with nothing to do says All done. Below: new albums in the watched folder, what only a person can fix (albums without any tags, albums split across folders, files that can't be read), and what isn't about albums: the AcoustID key, plugin updates from the catalogue, and the space undo records use.
- **Health:** how many albums pass every check, and each check, named after the albums it lists, with how many it found, or "none". A check that found something has an amber dot and opens its section of the report below.
- **The health report:** one line per check that found something, folded. Each opens on its albums and their buttons. Plugins can add checks of their own.

On a phone, Now, To do and Health come first.

**Waiting for you**, on every page, shows how many folders wait in Identify: at the top on a computer, at the bottom of the screen on a phone.

## Check the library

**Check the library**, at the top of Home (**Check again** once it has been checked), reads every file's tags, covers and folder, and writes the health report. It changes no file. A check also runs by itself after albums are written or put back, so Home stays current; Jobs shows it with what it follows. Later checks read only what is new or changed, unless an update keeps more about each file: the next check then reads those files once more, and **Check again** says how many. As it reads a file, the check plays its first seconds, without a sound, and looks for its end, so that one that can’t be opened or stops early is known before anything is done with it.
