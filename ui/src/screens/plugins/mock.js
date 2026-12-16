// SPDX-License-Identifier: GPL-3.0-or-later
// The built-ins' notes from design/screens/Plugins.dc.html, values unchanged; the
// catalogue's mock listings went with Phase 9, which reads the real one.

/** @type {[string, string, string, string][]} */
export const BUILT = [
  ['musicbrainz', 'MusicBrainz', 'metadata source', 'Matches albums on tags, track count and lengths.'],
  ['acoustid', 'AcoustID', 'identifier', 'Identifies files by their sound, with your user key.'],
  ['caa', 'Cover Art Archive', 'artwork source', 'Front covers for matched releases.'],
  ['profiles', 'Player profiles', 'player profile', 'Gexis Player, Lyrion, Jellyfin and Plex, as checked on running players. Always on: each library picks the players that read it, in Settings.']
];
