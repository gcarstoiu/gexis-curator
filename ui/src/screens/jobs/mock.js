// SPDX-License-Identifier: GPL-3.0-or-later
// Mock data from design/screens/Jobs.dc.html (its S and JOBS constants).

/** @param {string} name @param {string} done @param {string} left @param {string} pace @param {string} time @param {string} [paceCls] */
const S = (name, done, left, pace, time, paceCls) => ({ name, done, left, pace, time, paceCls: paceCls || '' });

export const JOBS = {
  running: { state: 'running', chip: 'cq-chip--ok', bar: '', pct: '60%', sub: 'Music · 46 of 76 albums · started 22:30 · about 7 min left',
    svc: [S('MusicBrainz', '322', '210', '1 every 2 s', '7 min'), S('AcoustID', '772', '0', '3 a second', 'done'), S('Cover Art Archive', '46', '30', '1 a second', '30 s')] },
  paused: { state: 'paused', chip: '', bar: 'cq-bar--idle', pct: '60%', sub: 'Music · paused at 46 of 76 albums · carries on from album 47',
    svc: [S('MusicBrainz', '322', '210', 'paused', '–'), S('AcoustID', '772', '0', '3 a second', 'done'), S('Cover Art Archive', '46', '30', 'paused', '–')] },
  busy: { state: 'slowed down', chip: 'cq-chip--warn', bar: 'cq-bar--warn', pct: '60%', sub: 'Music · 46 of 76 albums · waiting for MusicBrainz',
    svc: [S('MusicBrainz', '322', '210', 'busy · retry every 30 s', 'unknown', 'cq-warn'), S('AcoustID', '772', '0', '3 a second', 'done'), S('Cover Art Archive', '46', '30', '1 a second', '30 s')] },
  done: { state: 'finished', chip: 'cq-chip--ok', bar: '', pct: '100%', sub: 'Music · 76 albums in 11 min · finished 22:41',
    svc: [S('MusicBrainz', '532', '0', '1 every 2 s', 'done'), S('AcoustID', '772', '0', '3 a second', 'done'), S('Cover Art Archive', '76', '0', '1 a second', 'done')] },
};
