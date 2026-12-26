// SPDX-License-Identifier: GPL-3.0-or-later
// Whether a password is set and this browser is logged in (decisions 0019, 0027).

/** @typedef {'loading' | 'setup' | 'login' | 'in'} SessionState */

// home: let in at home without a login (decision 0033); askAtHome: the setting; otherName: only
// the name the page was opened under makes the curator ask.
/** @type {{ state: SessionState, wait: number, home: boolean, askAtHome: boolean, otherName: boolean }} */
export const session = $state({ state: 'loading', wait: 0, home: false, askAtHome: true, otherName: false });
