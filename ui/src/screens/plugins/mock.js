// SPDX-License-Identifier: GPL-3.0-or-later
// Mock data from design/screens/Plugins.dc.html, values unchanged.

/** @type {[string, string, string, string][]} */
export const BUILT = [
  ['musicbrainz', 'MusicBrainz', 'metadata source', 'Matches albums on tags, track count and lengths.'],
  ['acoustid', 'AcoustID', 'identifier', 'Identifies files by their sound, with your user key.'],
  ['caa', 'Cover Art Archive', 'artwork source', 'Front covers for matched releases.'],
  ['profiles', 'Player profiles', 'player profile', 'Gexis Player, Lyrion, Jellyfin and Plex, as checked on running players. Always on: each library picks the players that read it, in Settings.']
];

/** @type {[string, string, string, string, string, string, boolean, string][]} */
export const CATALOGUE = [
  ['discogs', 'Discogs', 'Albums MusicBrainz lacks, and their covers.', 'metadata source, artwork source', 'api.discogs.com', 'MIT (mock)', false, 'Needs a personal Discogs token.'],
  ['lrclib', 'Lyrics from LRCLIB', 'Plain and synced lyrics for players that show them.', 'tag enricher', 'lrclib.net', 'MIT (mock)', false, ''],
  ['classical', 'Classical works', 'Composer, work and movement, for browsing by work.', 'tag enricher', 'musicbrainz.org', 'GPL-3.0 (mock)', false, ''],
  ['lastfm', 'Genres from Last.fm', 'Genres limited to an allowed list.', 'tag enricher', 'ws.audioscrobbler.com', 'MIT (mock)', false, 'Needs a Last.fm API key.'],
  ['ntfy', 'Notifications', 'A message when a job finishes or albums wait.', 'notifier', 'the server you name', 'MIT (mock)', false, ''],
  ['essentia', 'Moods and styles', 'Moods from audio analysis, on this server.', 'tag enricher', 'nothing outside', 'AGPL-3.0', true, '']
];
