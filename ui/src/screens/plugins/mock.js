// SPDX-License-Identifier: GPL-3.0-or-later
// The built-ins' notes from design/screens/Plugins.dc.html, values unchanged; the
// catalogue's mock listings went with Phase 9, which reads the real one.

/** Where a plugin of each kind is used, said on its listing and its sheet (rc.30 findings): in
 *  a few words, then what it does there. @type {Record<string, (name: string) => [string, string]>} */
export const USED = {
  metadata_source: (name) => ['Used in Identify.', `When MusicBrainz has no sure release for a folder, ${name} is asked too: its releases are among those you pick from, and a link to one can be pasted. Covers and artists’ pictures don’t come from it.`],
  notifier: () => ['Used when a job ends.', 'It sends you a message; its settings say about what.'],
  report_check: () => ['Used in the health report, on Home.', 'It adds a check of its own.'],
  player_profile: (name) => ['Used in Settings → Profiles.', `A library can be written for ${name}.`],
};
/** @param {{ name: string, kinds: string[] }} p */
export const usedOf = (p) => p.kinds.flatMap((k) => (USED[k] ? [USED[k](p.name)] : []));

/** @type {[string, string, string, string][]} */
export const BUILT = [
  ['musicbrainz', 'MusicBrainz', 'metadata source', 'Matches albums on tags, track count and lengths.'],
  ['acoustid', 'AcoustID', 'identifier', 'Identifies files by their sound, with your user key.'],
  ['caa', 'Cover Art Archive', 'artwork source', 'Front covers for matched releases.'],
  ['profiles', 'Player profiles', 'player profile', 'Gexis Player, Lyrion, Jellyfin and Plex, as checked on running players. Always on: each library picks the players that read it, in Settings.']
];
