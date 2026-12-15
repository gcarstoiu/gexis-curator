// SPDX-License-Identifier: GPL-3.0-or-later
// Whether a password is set and this browser is logged in (decisions 0019, 0027).

/** @typedef {'loading' | 'setup' | 'login' | 'in'} SessionState */

/** @type {{ state: SessionState, wait: number }} */
export const session = $state({ state: 'loading', wait: 0 });
