# Everyday use

The curator works in four steps: check, match, review, apply. The Albums page shows every album along the way. Each step that starts a job first shows a short sheet saying what will happen, and starts only when it is confirmed.

## Check the library

**Check the library**, on Home or Health, reads every file's tags, covers and folder, and writes the health report. It changes no file. Later checks read only what is new or changed.

The **Health** page lists what the check found, with a figure for each check, such as albums without any tags. Plugins can add checks of their own.

## Albums

The **Albums** page lists every album of the library shown, as the last check read it.

- **Views:** Albums, By artist, By genre, By year (by decade) and Folders, as they sit on disk. Each shows covers or a list; the list's Album, Artist and Year headings sort it too.
- **Sort:** artist then year, album title, newest or oldest first, or recently added.
- **Search:** one box searches album and artist names, genres, folders, track titles and file names, in the whole library. An album found by a track or a file says which, such as "Track 3: Neon".
- **Filters:** albums not matched yet (their files don't name a MusicBrainz release), and albums without a cover.
- **An album** opens beside the list, or in its place on a phone. It shows its cover, what matching made of it, its folder and its tracks. Its buttons depend on that: Open in Review, Open the preview, Match it, or Match again.
- **Select** picks several albums. **Match again** matches exactly those, after a sheet saying how many and roughly how long. Anything they wait with in review or the preview is replaced.

## Match new music

**Match new music** looks up albums on MusicBrainz. It takes:

- albums not matched before;
- albums whose files changed since they were matched or written;
- albums a busy service couldn't finish;
- albums skipped in review.

Before it starts, the sheet says how many albums, which services are asked, and roughly how long it takes: at the pace of the library's last match, or else at the public MusicBrainz's pace.

**How sure a match must be:**
- An album is **sure** when its best release is within MusicBrainz distance 0.04, and AcoustID agrees on every file whose fingerprint it knows. Sure albums wait in the **preview**.
- Every other album waits in **review**.

Nothing is written to a file during a match.

Matching can be paused and resumed on **Jobs**, and carries on after a restart. Each outside service keeps its own limit, shared by every library.

## Review

Each album in review shows its candidates, ranked, with why: the distance, the track count and lengths, and the fingerprints. For each album:

- **pick** a candidate, which sends it to the preview;
- **paste a link** to a MusicBrainz release, or to a Discogs release once the Discogs plugin is on;
- **skip** it, and it is asked again in the next match.

An album that failed because a service was busy or couldn't be reached can be tried again with **Retry now**.

## Preview

The preview shows every change, album by album, before anything is written:

- tags, from and to;
- the cover, and where it comes from;
- the new folder and file names.

Untick an album to leave it out, or send it back to review to pick another release.

**Apply** writes the ticked albums. Its sheet says how many albums and files are written. Each file is written as a copy first, then swapped in, and the undo record keeps what each file had. An album whose files changed since it was matched is not applied: match it again.

## Put back

On **Jobs**, each apply job has a report: the albums written, those not applied and why, and the covers saved.

- **Undo** puts back one album, or every album of the job.
- A file changed since it was written is left as it is, and the report says which.

The undo records are kept until they are cleared, in Settings → Undo, which shows the space they use.

## Covers

- **From the Cover Art Archive:** the release's front cover at 1200 pixels, else at 500. It is used only when its shorter side is at least 500 pixels and its sides differ by at most 5%.
- **Otherwise** the files keep the cover they have.
- **Where it goes:** the cover is embedded in each file and saved in the album's folder as `cover.jpg` (or `cover.png`). A folder's own cover file is kept, unless the cover comes from the Cover Art Archive.
