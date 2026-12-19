# Player checks

What Lyrion, Jellyfin and Plex show for tags written in different forms ([Finding 006](https://github.com/gcarstoiu/gexis-curator/wiki/Finding-006-players-checked)). Mock albums with made-up names, on players in Docker that reach only `127.0.0.1` and resolve no names, so they contact no outside service.

Run from a working folder outside the repository; the readers write `results/` and Jellyfin's check password there.

1. Tones, 30 seconds each, in `tones/`: `tone.mp3`, `tone.flac`, `tone.m4a` (AAC), `tone.ogg`, `tone.opus`, `tone.wv`, `tone.wma`, `tone.aiff`, `tone.wav` and `tone-alac.m4a`, each from

   ```sh
   ffmpeg -f lavfi -i "sine=frequency=440:duration=30" -c:a <codec> tones/tone.<ext>
   ```

   For round 3, copy `silence.ape`, `silence.mpc` and `silence.dsf` from `tests/fixtures/free/silence` as `tone.ape`, `tone.mpc` and `tone.dsf`.
2. The albums: `make_forms.py tones music 1`, then `2` and `3` into the same `music` folder.
3. The players, each reading `music` read-only:

   ```sh
   docker run -d --name curator-check-lyrion --dns 127.0.0.1 -e PUID=1000 -e PGID=1000 \
     -p 127.0.0.1:9000:9000 -p 127.0.0.1:9090:9090 \
     -v $PWD/lyrion/config:/config -v $PWD/lyrion/playlist:/playlist -v $PWD/music:/music:ro \
     lmscommunity/lyrionmusicserver:latest
   docker run -d --name curator-check-jellyfin --dns 127.0.0.1 --user 1000:1000 \
     -p 127.0.0.1:18096:8096 \
     -v $PWD/jellyfin/config:/config -v $PWD/jellyfin/cache:/cache -v $PWD/music:/music:ro \
     jellyfin/jellyfin:latest
   docker run -d --name curator-check-plex --dns 127.0.0.1 -e PLEX_UID=1000 -e PLEX_GID=1000 \
     -e ALLOWED_NETWORKS=172.16.0.0/12,127.0.0.1/32 -h curator-check \
     -p 127.0.0.1:32400:32400 \
     -v $PWD/plex/config:/config -v $PWD/plex/transcode:/transcode -v $PWD/music:/data:ro \
     plexinc/pms-docker:latest
   ```

   Plex is not signed in: `ALLOWED_NETWORKS` lets requests from the Docker network in without a token.
4. Libraries: Lyrion scans `/music` by itself (`wipecache` over its JSON-RPC). `jellyfin_api.py setup` finishes Jellyfin's first start and adds a library with no internet metadata. For Plex:

   ```sh
   curl -X POST "http://127.0.0.1:32400/library/sections?name=Mock&type=artist&agent=tv.plex.agents.none&scanner=Plex%20Music&language=xn&location=%2Fdata"
   ```

5. Once each has scanned: `lyrion_read.py`, `jellyfin_api.py read`, `plex_read.py`, then `table.py lyrion jellyfin plex`.
6. The curator's own files: `curator_written.py tones <work folder> music` writes one album per set of players and format with the curator's apply jobs (run with this repository's `src` on the path), into `music`. After the players have read them again (Jellyfin with a full metadata refresh), `curator_table.py` shows them side by side and `predicted.py` compares each with what the profiles predict.
7. Artist pictures and biographies ([Finding 009](https://github.com/gcarstoiu/gexis-curator/wiki/Finding-009-artist-files-on-players)): an artist folder with `folder.jpg`, `artist.jpg`, `fanart.jpg` and `artist.nfo` beside its album folders, then `artists_read.py` after the players have scanned.
8. Old tags ([Finding 014](https://github.com/gcarstoiu/gexis-curator/wiki/Finding-014-old-tags-players-read)): `oldtags_make_files.py tones music` (this repository's `src` on the path) writes one album per tag the curator offers to clear, each tag alone, plus blank and control albums and `manifest.json`; with a third argument `tagged`, albums as the curator writes them, each with one old tag. On fresh players, so that Plex reads every album in its first scan: `oldtags_read.py lyrion`, `jellyfin` and `plex`, then `oldtags_table.py`.
9. MusicBrainz credits ([Finding 015](https://github.com/gcarstoiu/gexis-curator/wiki/Finding-015-musicbrainz-credits-on-players)): `credits_make_files.py tones music` (this repository's `src` on the path) writes albums in FLAC, ID3v2.4 and ID3v2.3 with the fields decision 0067 adds, mediafile's with mediafile and the rest as Picard writes them, plus `manifest.json`. On fresh players, once each has finished its background work: `credits_read.py lyrion`, `jellyfin` and `plex`, then `credits_table.py`.
