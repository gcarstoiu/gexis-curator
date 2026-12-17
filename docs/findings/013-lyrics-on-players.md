# Finding 013 — Lyrics on running players: where they are stored, and their timing

- **Date:** 2026-12-17
- **Phase:** `ph-lyrics` (Phase 17)
- **Question:** lyrics can be stored in a file's tags, in several ways, or in a file beside it. Which of these does each player show, and does it use the timing of synced lyrics? The forms are (a) to (n) of the lyrics research's section 4; (o), an instrumental marker, waits for that choice.

## Method and scope

Run on R2D2 on 17 December 2026, in Docker 29.9.3, with [tools/players](../../tools/players/README.md) as in [Finding 006](006-players-checked.md). Each container published its ports on `127.0.0.1` only and used `127.0.0.1` as its name server.
- Lyrion Music Server 9.1.1 (`lmscommunity/lyrionmusicserver:9.1.1`), default settings. First on its own; then with Music & Artist Information (MAI) 1.30.2.
  - MAI's zip came from the URL in Lyrion's official plugin list. That is `lms-community.github.io/lms-plugin-repository/extensions.xml`, which redirects to lyrion.org; the list was last modified 17 December 2026, 05:43 GMT.
  - The zip's SHA-1 matched the list's, `312b4a32…`.
  - It was unpacked into Lyrion's `InstalledPlugins/Plugins` and Lyrion was restarted. Lyrion then listed MAI as enabled.
- Jellyfin 12.4.0, a music library with no internet metadata and its other options at their defaults (`SaveLyricsWithMedia` off). Later, a second library with `SaveLyricsWithMedia` on.
- Plex Media Server 1.43.6.11212, not signed in. First a section with the Personal Media agent, then a second section on the same folder with the Plex Music agent.

**The files:** 30-second 440 Hz tones made with ffmpeg as in Finding 006, in nine formats: MP3 with ID3v2.4, MP3 with ID3v2.3, FLAC, Ogg Vorbis, Opus, M4A (AAC), WavPack, WMA and AIFF. Tones, not silence: LESSONS records Lyrion leaving out silent Ogg files.
- There was one album per format and one track per form, 50 tracks in all, by a made-up artist.
- The lyrics are made up. Each form has its own marker word (AMBER for a, BRASS for b, and so on), and each first line carries the track's title.
- Synced lyrics have lines at 1, 5.5, 10.25 and 20 seconds.
- Tags were written with mediafile 0.18.0: `lyrics`, and `synced_lyrics` for SYLT (language `XXX`, milliseconds, content type lyrics). mutagen 1.48.1 was used where mediafile can't write: UNSYNCEDLYRICS in (e) and the two USLT frames in (k).
- Sidecar files are UTF-8, LF, with no byte order mark.
- Each file was read back with mediafile and mutagen before any player saw it.

| Form | What was written | Formats |
| --- | --- | --- |
| (a) | plain text in the lyrics tag (USLT, LYRICS, ©lyr, APE LYRICS, WM/Lyrics) | all nine |
| (b) | LRC text in the lyrics tag | all nine |
| (c) | SYLT only | MP3 v2.4, MP3 v2.3, AIFF |
| (d) | USLT with LRC (marker DELTAUSLT) plus SYLT (DELTASYLT), beets' form | MP3 v2.4, MP3 v2.3, AIFF |
| (e) | UNSYNCEDLYRICS only | FLAC, Ogg Vorbis, Opus |
| (f) | `<name>.lrc`, synced | MP3 v2.4, FLAC |
| (g) | `<name>.txt` | MP3 v2.4, FLAC |
| (h) | `<name>.lrc` holding plain text | MP3 v2.4, FLAC |
| (i) | `<name>.<ext>.lrc`, synced | MP3 v2.4, FLAC |
| (j) | plain lyrics in the tag (JADEEMB) and a synced `<name>.lrc` (JADESIDE) | MP3 v2.4, FLAC |
| (k) | two USLT frames, both `eng`: description "" (KELPONE) first, "second" (KELPTWO) after it | MP3 v2.4, MP3 v2.3 |
| (l) | LRC with header tags (`[ar:]`, `[ti:]`, `[al:]`, `[by:]`, `[length:]`, `[offset:]`) and `<mm:ss.xx>` word timings, in the tag | MP3 v2.4, FLAC, M4A |
| (l) as a sidecar | the same as a `<name>.lrc`, nothing in the tag | MP3 v2.4 |
| (m) | 24,989 to 24,992 characters of plain text in the tag | MP3 v2.4, FLAC, M4A |
| (n) | Chinese, Japanese, Korean, Hebrew and Arabic lines in the tag | MP3 v2.4, MP3 v2.3, FLAC, M4A |

**Read**, after each player's scan, and for Plex once `/activities` was empty:
- **Lyrion:** `titles` and `songinfo` with tag `w`, field `lyrics`.
- **MAI:** `musicartistinfo lyrics track_id:N timestamps:1`, and the same with `timestamps:0`.
- **Jellyfin:** `GET /Audio/{id}/Lyrics` (each line's `Start` and `Cues`), each item's `HasLyrics`, and its `MediaStreams` of type `Lyric`.
- **Plex:** each track's `/library/metadata/{ratingKey}`, with and without `includeExternalMedia=1&includeLyrics=1&checkFiles=1`. From it, the streams of `streamType` 4 (format, codec, key), and each stream fetched by its key.

Text was compared with what was written, character for character.

## What the check returned

**Form × player**, default settings. "Timed" means the API returned each line's start time, and those were the times written. "Raw" means the LRC text came back as written, its time stamps as text. "–" means nothing was returned for that track.

| Form | Lyrion 9.1.1 | Lyrion + MAI 1.30.2 | Jellyfin 12.4.0 | Plex 1.43.6, Personal Media | Plex 1.43.6, Plex Music agent |
| --- | --- | --- | --- | --- | --- |
| (a) plain in the tag | shown, all nine formats | shown | shown, untimed | – | – |
| (b) LRC in the tag | raw, all nine | time stamps kept with `timestamps:1`, removed with `timestamps:0` | timed, all nine | – | – |
| (c) SYLT only | – | – (see below) | timed | – | – |
| (d) USLT LRC + SYLT | the USLT, raw | the USLT, time stamps kept | the SYLT (DELTASYLT), timed | – | – |
| (e) UNSYNCEDLYRICS | FLAC shown; Ogg and Opus – | the same | – in all three | – | – |
| (f) `<name>.lrc` | – | shown, time stamps kept | timed | timed | timed |
| (g) `<name>.txt` | – | shown | shown, untimed | untimed | untimed |
| (h) `.lrc` holding plain text | – | shown | shown, untimed | a stream with no lines | a stream with no lines |
| (i) `<name>.<ext>.lrc` | – | shown, time stamps kept | timed | timed | timed |
| (j) tag and sidecar | the tag's | the tag's | the sidecar's, timed | the sidecar's, timed | the sidecar's, timed |
| (k) two USLT frames | – | – | the first frame's | – | – |
| (l) header tags and word timings, in the tag | raw | line time stamps kept; header tags and word timings removed | timed, with word timings; header tags dropped; spaces between the words lost | – | – |
| (l) as a sidecar | – | as in the tag | timed, with word timings, spaces kept | timed, with word timings and header tags; the last word of each line lost | timed, with word timings and header tags; the last word of each line lost |
| (m) about 25,000 characters | complete | complete | complete, 473 lines | – | – |
| (n) CJK and right-to-left | exact | exact | exact | – | – |

The same answer held in every format a form was written in, except where the table names a format.

**Lyrion 9.1.1.** It returned the tag's text exactly in all 36 tracks where it returned any. That included 24,992 characters, the CJK and right-to-left lines, and LRC with its header tags and word timings, all as written. It returned nothing for:
- SYLT only;
- two USLT frames, in ID3v2.4 and ID3v2.3;
- UNSYNCEDLYRICS in Ogg Vorbis and Opus (it read it in FLAC);
- any sidecar file.

**MAI 1.30.2.**
- **Embedded lyrics:** for every track where Lyrion has lyrics, MAI returned Lyrion's text.
  - With `timestamps:1` it kept each line's `[mm:ss.xx]`; with `timestamps:0` it removed them.
  - In both, it removed the LRC header tags and the `<mm:ss.xx>` word timings.
  - It returned 24,992 characters and the CJK and right-to-left text exactly.
- **Sidecar files:** MAI read them only for tracks with no lyrics in Lyrion: `<name>.lrc`, `<name>.<ext>.lrc`, `<name>.txt`, and an `.lrc` holding plain text. In (j), it returned the tag's lyrics, not the sidecar's.
- **Nothing found:** for SYLT only, two USLT frames, and Ogg and Opus UNSYNCEDLYRICS, MAI answered "I'm sorry, didn't find any relevant information." That took 48.0 s each time: it first asked its online service, `api.lms-community.org`, and that call failed at the name lookup.

**Jellyfin 12.4.0.**
- **Timing:** `/Audio/{id}/Lyrics` gave each line of synced lyrics a `Start` in ticks: 10,000,000 for 1 s, then 5.5, 10.25 and 20 s. That held for all 25 timed tracks. For enhanced LRC it also gave `Cues`, one per word, with each word's start.
- **What took precedence:**
  - SYLT over a USLT holding LRC (d).
  - The sidecar over the tag (j).
  - The first of two USLT frames (k).
- **UNSYNCEDLYRICS** was not read in any of FLAC, Ogg Vorbis or Opus: `HasLyrics` false, and `/Lyrics` answered 404.
- **LRC header tags were not used:** `Metadata` came back as `{}` in every answer.
- **Untimed sidecars (g, h):** the file's final newline came back as an empty last line.
- **Lyric streams:** every track with lyrics had one, of type `Lyric`. Its `Codec` was empty and `IsExternal` was false, sidecar files included. Its `Path` was the sidecar, or Jellyfin's own copy (below).
- **Lost spaces in enhanced LRC from the tag.** Jellyfin keeps embedded lyrics as an `.lrc` file of its own (below). In that copy, the words of form (l) are written `<00:01.00>LUMEN<00:01.00><00:01.50>MP3v24 l<00:01.50>…` with no spaces. The API then returned the line as "LUMENMP3v24 llineone". The same lyrics in a sidecar kept their spaces.

**Where Jellyfin keeps embedded lyrics**
- **`SaveLyricsWithMedia` off** (the default): in its metadata folder, one `/config/metadata/library/<xx>/<id>/<name>.lrc` per track with embedded lyrics and no sidecar. There were 36, plain lyrics included, under an `.lrc` name. The music folder was mounted read-only, so this run doesn't show whether Jellyfin would have written there with the setting off. It did not write to its metadata folder for the tracks that had a sidecar.
- **`SaveLyricsWithMedia` on:** a second library, on a writable copy of the MP3 v2.4 and FLAC albums. Jellyfin wrote `<name>.lrc` beside each track with embedded lyrics and no sidecar: 13 new files in the music folder, none in its metadata folder.
  - Plain lyrics went into `.lrc` files as plain text.
  - SYLT went in as LRC.
- **Effect on other players:** files written this way are sidecars to the other players. Plex shows a plain-text `.lrc` as a stream with no lines (h), and MAI reads sidecars only for tracks without embedded lyrics.

**Lyrics changed after the first scan.** Six files in the first library were changed after the players had read them, each with a new marker word: three embedded lyrics (MP3 v2.4 and M4A (a), FLAC (b)), one SYLT (MP3 v2.4 (c)), and two sidecars (MP3 v2.4 `.lrc` (f), FLAC `.txt` (g)). Each file's modification time changed.

| Read after | Embedded lyrics and SYLT | Sidecars |
| --- | --- | --- |
| Jellyfin, normal library scan (`/Library/Refresh`, completed one second after the change) | the old lyrics, in all four; its copies in the metadata folder kept their first-scan time | the new lyrics |
| Jellyfin, then a refresh of those six tracks with `ReplaceAllMetadata` | the new lyrics, its copies rewritten | the new lyrics |
| Lyrion, a normal rescan (`rescan`; its log: "Rescanning changed audio files (4)") | the new lyrics in the three it reads; SYLT still not shown | not read |
| MAI, after that rescan | the new lyrics | the new lyrics, read from the files when asked |
| Plex, Personal Media, a normal scan of the section | not read | the new lyrics, under the same stream keys; whether Plex reads the file when the stream is fetched, without a scan, was not checked |

**Plex 1.43.6, Personal Media agent.**
- **Sidecars only:** lyric streams appeared for the sidecar files and nothing else, 11 of the 50 tracks. Each was `streamType` 4 with `codec` and `format` `lrc` or `txt`, `provider` `com.plexapp.agents.localmedia`, and `displayTitle` "LRC (External)" or "TXT (External)".
- **No embedded lyrics:** no track with lyrics only in its tags had a lyric stream, in any format. Adding `includeExternalMedia=1&includeLyrics=1&checkFiles=1` to the request changed nothing.
- **The stream entry has no `timed` attribute.** Fetching the stream's key returned the lyrics as JSON (`Lyrics` → `Line` → `Span`), with `timed` true or false. For synced lines it gave `startOffset` and `endOffset` in milliseconds, 1000, 5500, 10250 and 20000 as written.
- **(h):** the `.lrc` holding plain text returned `Lyrics: [{}]`, with no lines.
- **(l) as a sidecar:** `timed` true, the header tags as `title`, `artist`, `album` and `by`, and one span per word with its own offsets. The text after each line's last word time stamp was missing: "LUMENSIDE MP3v24 lside line", without "one".
- **(j):** the sidecar's lyrics.
- **Waiting:** Plex's "Updating Metadata" activity ran for more than seven minutes after the section was made. A read taken while it was still running gave the same 11 lyric streams as the read after it ended.

**Plex 1.43.6, Plex Music agent.** Plex lists it among its music agents while not signed in, and a section with it scanned all 50 tracks offline. The section's settings show nothing named for local assets. The nearest is "Prefer local metadata" (`respectTags`, off by default). It was read twice:
- **With its default settings:** lyric streams for the same 11 sidecar tracks as Personal Media, from the same provider, `com.plexapp.agents.localmedia`. The contents, the timing and the losses in (h) and (l) were the same.
- **With "Prefer local metadata" on and a forced refresh** (after the change above): still only the 11 sidecar tracks, with the changed sidecars' new lyrics. No embedded lyrics in any format.

**Material Skin** needs a browser and was not checked.

**Outside requests:** every request to an outside host in the three players' logs failed.
- Lyrion's, 48 of them, failed at the name lookup. MAI's 15 lyrics lookups at `api.lms-community.org` are among them.
- Plex's 52 to `servers.plex.tv` failed with "Could not resolve host", and its 8 downloads from `meta.plex.tv` with HTTP -6. Its crash uploader had nothing to send.
- Jellyfin's one, for its plugin list, failed with "Resource temporarily unavailable".

## Not checked

- Material Skin, which shows MAI's lyrics in Lyrion's web page; Plexamp; Gexis Player. Each needs a browser or a real player.
- Lyrion's own web page (Track Info), and Jellyfin's web client. The check read the APIs.
- (o), the instrumental marker.
- Jellyfin's LrcLib plugin and its lyrics download task; MAI's online lyrics; Plex signed in, with its own lyrics service. All three would need outside access.
- Sidecar files in formats other than MP3 and FLAC, sidecar names in other cases, and `.elrc`.
- Opus, WavPack, WMA and AIFF for forms other than (a), (b) and the ones the form list names.
- Lyrics in Monkey's Audio, Musepack, DSF, WAV or ALAC.
- Files with Windows line endings, or sidecars with a byte order mark or in an encoding other than UTF-8.
- What Jellyfin does with `SaveLyricsWithMedia` off when the music folder is writable.
- Jellyfin's built-in "Download missing lyrics" task. It was listed, idle, and never ran; no lyrics provider plugin was installed.
- Whether Plex reads a sidecar when its stream is fetched, without a scan.
- Plex showing the `.lrc` files Jellyfin writes with `SaveLyricsWithMedia` on.

## Conclusions

- **No one form reached every player.**
  - LRC in the tag (b) reached Lyrion (as raw text), MAI (with its time stamps) and Jellyfin (timed), but not Plex.
  - A synced `<name>.lrc` (f, i) reached MAI, Jellyfin and Plex, timed in Jellyfin and Plex, but not Lyrion's own lyrics field.
  - Together, the two reach all of them. Where both hold the same lyrics, which one a player picks (j) makes no difference: Lyrion and MAI take the tag's, Jellyfin and Plex the sidecar's.
- **Timing is used by Jellyfin and Plex.** Both return each line's start time as written. MAI returns LRC time stamps to its client, and Material Skin, not checked here, is what turns them into synced display. Lyrion on its own shows the time stamps as text.
- **SYLT reached Jellyfin only.** In beets' form (d), Jellyfin shows the SYLT and the others the USLT, so the two must hold the same lyrics. A SYLT left behind when the USLT changes would show stale lyrics in Jellyfin only.
- **Some forms lose lyrics:**
  - Two USLT frames (k) left Lyrion and MAI with nothing, so a writer must leave one.
  - UNSYNCEDLYRICS reached only Lyrion, and only in FLAC.
  - A plain-text `.lrc` (h) is an empty stream in Plex; plain lyrics beside a file belong in `.txt`.
  - Jellyfin with `SaveLyricsWithMedia` on writes plain lyrics into `.lrc` files. That those then show empty in Plex follows from (h), but such files were not shown to Plex in this check.
- **Enhanced LRC came out damaged everywhere except Lyrion's raw text:**
  - Jellyfin lost the spaces in its copy of embedded lyrics.
  - Plex lost each line's last word.
  - MAI drops the word timings by design.

  LRC with line time stamps only came through intact in every player that reads it.
- **Changed lyrics:**
  - Jellyfin keeps showing old embedded lyrics after a normal scan, until a refresh with `ReplaceAllMetadata`. A changed sidecar shows after a normal scan.
  - Lyrion's normal rescan picks up changed tags.
  - So for Jellyfin, a change to embedded lyrics needs a full metadata refresh, as Finding 006 found for artist tags.
- **Length and script:** about 25,000 characters and Chinese, Japanese, Korean, Hebrew and Arabic text came through exactly, wherever a player read the form.
- **MAI offline:** with its online service unreachable, as here, MAI took 48 s to answer for each track with no lyrics it could read.

## What the curator takes from it

From pull request #76 ([0049](../decisions/0049-lyrics-off-until-turned-on.md), George on 17 December 2026 for where lyrics go):
- **Synced lyrics** go in the track's lyrics tag and in a `<name>.lrc` file beside it. **Plain** ones go in the tag and a `<name>.txt` file, since Plex showed a plain `.lrc` as empty.
- **Line timings only.** Header tags and word timings are left out, since every player checked damaged word timings.
- **One lyrics frame in an MP3:** any other USLT frames are removed when the curator writes lyrics.
- **Lyrics files never replace one already there,** and they go with their track when apply renames it.

The scripts are in `tools/players` (`lyrics_*.py`).

