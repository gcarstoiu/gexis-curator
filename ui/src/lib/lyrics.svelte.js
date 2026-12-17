// SPDX-License-Identifier: GPL-3.0-or-later
// Lyrics from LRCLIB (Phase 17; decisions 0048, 0049; Lyrics.dc.html, canvas version 124):
// off until the user turns them on; each library's albums to look up.
import { api } from './api.js';
import { current, pokeJobs } from './library.svelte.js';

export const lyrics = $state({
  on: false,
  loaded: false,
  albums: 0,
  tracks: 0,
  job: /** @type {any} */ (null),
});

export async function loadLyrics() {
  const library = current();
  const [setting, plan] = await Promise.all([api('/api/lyrics'), library ? api(`/api/libraries/${library.id}/lyrics`) : Promise.resolve(null)]);
  if (setting.status === 200) lyrics.on = setting.data.on;
  if (plan && plan.status === 200) {
    lyrics.albums = plan.data.albums;
    lyrics.tracks = plan.data.tracks;
    lyrics.job = plan.data.job;
  }
  lyrics.loaded = true;
}

/** @param {boolean} on */
export async function turnLyrics(on) {
  const { status } = await api('/api/lyrics', { on });
  await loadLyrics();
  return status;
}

export async function findLyrics() {
  const { status, data } = await api(`/api/libraries/${current()?.id}/lyrics`, {});
  await loadLyrics();
  await pokeJobs();
  return { status, data };
}

/** One album's look-up, for its Lyrics tab. @param {number} library @param {string} folder */
export async function albumLyrics(library, folder) {
  const { status, data } = await api(`/api/libraries/${library}/lyrics/album?${new URLSearchParams({ folder })}`);
  return status === 200 ? data.lyrics : null;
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
