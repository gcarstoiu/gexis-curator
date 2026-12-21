// SPDX-License-Identifier: GPL-3.0-or-later
// The actions and recipes of the Actions page, as the whole-app prototype draws them
// (design/screens/Proto.dc.html; decision 0071, take 3): each action's icon and colour,
// and the recipes, each a combination of actions.

/** @type {Record<string, string>} */
export const PATHS = {
  check: '<circle cx="10.5" cy="10.5" r="6.5"/><path d="M15.5 15.5L20 20"/><path d="M7.8 10.6l2 2 3.6-3.8"/>',
  identify: '<path d="M6.5 17.5c1-1.6 1.5-3.4 1.5-5.5a4 4 0 0 1 8 0c0 2.6-.5 5-1.6 7"/><path d="M12 12c0 3-.8 5.7-2.3 8"/><path d="M4.5 14c.3-.7.5-1.4.5-2a7 7 0 0 1 12.6-4.2"/><path d="M19 11.2c.1.3.1.5.1.8 0 1.7-.2 3.3-.6 4.8"/>',
  rename: '<path d="M3.5 7.5a2 2 0 0 1 2-2h4l2 2h7a2 2 0 0 1 2 2V17a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2z"/><path d="M10.5 16l5-5 2 2-5 5h-2z"/>',
  covers: '<rect x="3.5" y="3.5" width="17" height="17" rx="3"/><circle cx="9" cy="9" r="1.8"/><path d="M20.5 15l-4.5-4.5L6 20.5"/>',
  artists: '<circle cx="12" cy="8.5" r="3.8"/><path d="M4.5 20c1.2-3.6 4.2-5.5 7.5-5.5s6.3 1.9 7.5 5.5"/>',
  lyrics: '<rect x="9" y="3.5" width="6" height="11" rx="3"/><path d="M5.5 11.5a6.5 6.5 0 0 0 13 0"/><path d="M12 18v2.5"/>',
  sound: '<path d="M4 10v4M8 7v10M12 4v16M16 8v8M20 10.5v3"/>',
  clean: '<path d="M12 3.5l1.7 4.8 4.8 1.7-4.8 1.7L12 16.5l-1.7-4.8-4.8-1.7 4.8-1.7z"/><path d="M18.5 15.5l.8 2.2 2.2.8-2.2.8-.8 2.2-.8-2.2-2.2-.8 2.2-.8z"/>',
  review: '<path d="M4.5 18.5V6.5a2 2 0 0 1 2-2h11a2 2 0 0 1 2 2V14a2 2 0 0 1-2 2h-9z"/><path d="M10 8.8a2 2 0 1 1 2.8 1.8c-.5.3-.8.7-.8 1.2"/><path d="M12 13.6v.1"/>',
  apply: '<circle cx="12" cy="12" r="8.5"/><path d="M8 12.3l2.6 2.6L16.2 9"/>',
};
/** @type {Record<string, string>} */
export const COLOR = { check: '#8fc4d8', identify: '#7ed6bc', rename: '#c8a2d8', covers: '#f2a48f', artists: '#e8a0b4', lyrics: '#9fb4e8', sound: '#8fd9a8', clean: '#e0a758', review: '#e0a758', apply: '#7ed6bc' };

/** id, name */
export const TOOLS = [
  ['check', 'Check'],
  ['identify', 'Identify'],
  ['rename', 'Rename'],
  ['covers', 'Covers'],
  ['clean', 'Clean up'],
  ['sound', 'Sound'],
  ['lyrics', 'Lyrics'],
  ['artists', 'Artist pictures'],
];

/** id, title, what it does, its actions */
export const RECIPES = /** @type {[string, string, string, string[]][]} */ ([
  ['new', 'Tidy new music', 'Identify, cover and name albums added since the last check.', ['identify', 'covers', 'rename']],
  ['rename', 'Just rename', 'File and folder names from the tags they have. Nothing else.', ['rename']],
  ['pretty', 'Make it look good', 'Covers for every album, pictures for every artist.', ['covers', 'artists']],
  ['extras', 'Sound and lyrics', 'Moods, tempo and key; lyrics to sing along.', ['sound', 'lyrics']],
  ['deep', 'Deep clean', 'Check everything again, then clear old tags.', ['check', 'clean']],
]);

/** What each step asks or does, as the recipe sheet says it. @type {Record<string, string>} */
export const STEP_NOTE = {
  identify: 'MusicBrainz and AcoustID',
  covers: 'For albums without one',
  rename: 'By this library’s names',
  artists: 'From your sources, in order',
  sound: 'Tempo, key, moods, styles',
  lyrics: 'From LRCLIB',
  check: 'Reads every file',
  clean: 'Rip logs, old IDs, tagging dates',
};
