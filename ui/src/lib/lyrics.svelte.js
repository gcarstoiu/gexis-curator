// SPDX-License-Identifier: GPL-3.0-or-later
// Lyrics from LRCLIB (Phase 17; decisions 0048, 0049; Lyrics.dc.html, canvas version 124):
// off until the user turns them on, by the library's profile.
import { api, isOk } from './api.js';
import { current } from './library.svelte.js';

export const lyrics = $state({
  on: false,
  loaded: false,
});

export async function loadLyrics() {
  const library = current();
  // On or off is the library's profile's (decision 0070), which its plan says.
  const plan = library ? await api(`/api/libraries/${library.id}/lyrics`) : null;
  if (plan && isOk(plan.status)) {
    lyrics.on = plan.data.on;
  }
  lyrics.loaded = true;
}

/** One album's look-up, for its Lyrics tab. @param {number} library @param {string} folder */
export async function albumLyrics(library, folder) {
  const { status, data } = await api(`/api/libraries/${library}/lyrics/album?${new URLSearchParams({ folder })}`);
  return isOk(status) ? data.lyrics : null;
}

// What each track's look-up came to, as the Lyrics tab says it.
export const LOOKED = /** @type {Record<string, string>} */ ({
  synced: 'Synced lyrics added',
  plain: 'Plain lyrics added; none synced yet',
  instrumental: 'Instrumental: nothing to add',
  none: 'Not found',
  kept: 'Already synced: kept',
  'plain kept': 'Plain lyrics kept; none synced found',
  long: 'Too long to keep',
  unnamed: 'No title or artist to look up',
  unreadable: 'Couldn’t be read',
});

/** LRC lines shown with readable times: "[01:05.50] words" → "1:05.50  words". @param {string} text */
export const shownLyrics = (text) => text.replace(/^\[(\d+):(\d{1,2}(?:\.\d+)?)\]\s?/gm, (_, m, s) => `${Number(m)}:${s.padStart(2, '0')}  `);
