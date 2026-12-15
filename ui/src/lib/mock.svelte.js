// SPDX-License-Identifier: GPL-3.0-or-later
// Stand-ins, from the approved design, for what the service doesn't provide
// yet. Every element that shows them is marked data-unwired with the phase
// that wires it; `grep -rn data-unwired ui/src` lists them.

/** @typedef {'running' | 'paused' | 'busy' | 'done'} JobState */

/** The shell's job line in each state (design/screens/App.dc.html). */
export const JOB = {
  running: { pct: '60%', line: 'Matching · 46 of 76 albums · about 7 min left', bar: '' },
  paused: { pct: '60%', line: 'Matching paused · 46 of 76 albums', bar: 'cq-bar--idle' },
  busy: { pct: '60%', line: 'Matching · MusicBrainz busy, slowed down', bar: 'cq-bar--warn' },
  done: { pct: '100%', line: 'Last job finished · 14 December, 22:41', bar: '' },
};

/** The job shown everywhere: Home, Jobs and the shell. @type {{ state: JobState }} */
export const job = $state({ state: 'running' });
