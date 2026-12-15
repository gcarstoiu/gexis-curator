// SPDX-License-Identifier: GPL-3.0-or-later
// Mock data from design/screens/Health.dc.html, values unchanged.

/** @type {[string, string, string, string, string][]} */
export const TILES = [
  ['68', '72', 'of 76', 'albums with title, artist, album and track number on every file', '+4 after the last apply'],
  ['0', '16', 'of 76', 'albums carrying MusicBrainz IDs', '+16 after the last apply'],
  ['4', '4', 'of 76', 'albums without any tags', 'unchanged · 1 waits for review'],
  ['2', '2', 'albums', 'whose title tags name another track (9 files)', 'unchanged · both wait for review'],
  ['45', '33', 'of 76', 'albums without a front cover (mock)', '−12 after the last apply'],
  ['0', '0', 'albums', 'split across folders (mock)', 'none found']
];
