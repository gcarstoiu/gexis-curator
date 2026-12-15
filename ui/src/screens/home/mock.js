// SPDX-License-Identifier: GPL-3.0-or-later
// Mock data from design/screens/Home.dc.html (its SVC and TOP constants).

/** Per job state: name, bar width, bar class, what is left. @type {Record<string, [string, string, string, string][]>} */
export const SVC = {
  running: [['MusicBrainz', '61%', '', '210 requests · about 7 min'], ['AcoustID', '100%', '', 'done · 772 files'], ['Cover Art Archive', '61%', '', '30 left · about 30 s']],
  paused: [['MusicBrainz', '61%', 'cq-bar--idle', 'paused · 210 left'], ['AcoustID', '100%', '', 'done · 772 files'], ['Cover Art Archive', '61%', 'cq-bar--idle', 'paused · 30 left']],
  busy: [['MusicBrainz', '61%', 'cq-bar--warn', 'busy · retrying every 30 s'], ['AcoustID', '100%', '', 'done · 772 files'], ['Cover Art Archive', '61%', '', '30 left · about 30 s']],
  done: [['MusicBrainz', '100%', '', 'done · 532 requests'], ['AcoustID', '100%', '', 'done · 772 files'], ['Cover Art Archive', '100%', '', 'done · 76 covers']],
};

/** Per job state: chip text, chip class, line under the title, bar width, bar class. @type {Record<string, [string, string, string, string, string]>} */
export const TOP = {
  running: ['running', 'cq-chip--ok', '46 of 76 albums · started 22:30 · about 7 min left', '60%', ''],
  paused: ['paused', '', 'Paused at 46 of 76 albums. It carries on from the next album.', '60%', 'cq-bar--idle'],
  busy: ['slowed down', 'cq-chip--warn', 'MusicBrainz is refusing requests as busy. The job waits it out instead of failing.', '60%', 'cq-bar--warn'],
  done: ['finished', 'cq-chip--ok', '76 albums in 11 min · finished 22:41', '100%', ''],
};
