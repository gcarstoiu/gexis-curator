// SPDX-License-Identifier: GPL-3.0-or-later
// Loose tracks: a folder of single tracks from many albums (decision 0097): what the three
// ways are called, and a library's own choice of one.
import { api, isOk } from './api.js';
import { loadLibraries } from './library.svelte.js';

/** @typedef {'together' | 'albums' | 'artist'} Way */
/** Each way: its name, what it does, and what a library's row in Settings says. @type {[Way, string, string, string][]} */
export const WAYS = [
  ['together', 'One collection', 'One collection by Various Artists, in the folder they are in. Players show one entry. Each track gets its title, artist and year; its album is the collection.', 'One collection'],
  ['albums', 'Each in its own album', 'Every track goes to its album’s folder, with that album’s tags. Players show each album, most with a single track. A song that MusicBrainz has on no album can’t be filed this way: it stays where it is until you choose another way for it.', 'Each in its own album'],
  ['artist', 'One folder for each artist', 'Each artist gets a folder called Loose tracks. Players show one more album for each artist.', 'One folder for each artist'],
];

/** @param {string} way */
export const wayName = (way) => WAYS.find(([id]) => id === way)?.[3] ?? '';

/** What becomes of a library's loose tracks. @param {number} library @param {{ way: Way }} change */
export async function setLoose(library, change) {
  const result = await api(`/api/libraries/${library}/loose`, change);
  if (isOk(result.status)) await loadLibraries();
  return result;
}
