// SPDX-License-Identifier: GPL-3.0-or-later
// The players that read a library (Phase 7): the profiles on offer, changing a library
// profile's players, the one it favours, its ID3 version, names and what it does with the
// files (decision 0070), and how the settings say what each player shows for a track with
// several artists.
import { api, isOk } from './api.js';
import { failed, sentence } from './toast.svelte.js';
import { loadLibraries } from './library.svelte.js';
import { loadProfiles } from './profiles.svelte.js';

/** @typedef {import('./library.svelte.js').Library} Library */
/** @typedef {import('./library.svelte.js').Outcome} Outcome */

export const players = $state({
  loaded: false,
  /** They couldn't be read, the last time they were asked for. */
  failed: false,
  /** @type {{ id: string, name: string }[]} */
  offered: [],
});

export async function loadPlayers() {
  const { status, data } = await api('/api/players');
  if (isOk(status)) {
    players.offered = data.players;
    players.loaded = true;
  }
  players.failed = !isOk(status);
}

/** @typedef {import('./profiles.svelte.js').Profile} Profile */

/** The profiles and libraries as they are after a profile changed. */
async function reread() {
  await Promise.all([loadProfiles(), loadLibraries()]);
}

/**
 * Saves a profile's players and the one it favours; null favours the first ticked.
 * @param {Profile} profile @param {string[]} ids @param {string | null} favour @param {string} [what] what didn’t happen, said when refused
 * @returns {Promise<number | null>} how many albums waiting to be written changed, or null if refused
 */
export async function setPlayers(profile, ids, favour, what = 'The players weren’t saved') {
  const result = await api(`/api/profiles/${profile.id}/players`, { players: ids, favour });
  if (!isOk(result.status)) {
    failed(result, what);
    return null;
  }
  await reread();
  return result.data.reshaped;
}

/** @param {Profile} profile @param {string} id3 @returns {Promise<number | null>} */
export async function setId3(profile, id3) {
  const result = await api(`/api/profiles/${profile.id}/id3`, { id3 });
  if (!isOk(result.status)) {
    failed(result, 'The ID3 version wasn’t saved');
    return null;
  }
  await reread();
  return result.data.reshaped;
}

/** @param {string[]} xs */
export const andList = (xs) => (xs.length > 1 ? xs.slice(0, -1).join(', ') + ' and ' + xs[xs.length - 1] : (xs[0] ?? ''));

const ORDER = ['apart', 'printed', 'joined', 'first'];
const PHRASE = /** @type {Record<string, string>} */ ({
  apart: 'each artist on its own',
  printed: 'the credit as printed, as one artist',
  joined: 'the names run together as one artist',
  first: 'only the first artist',
});

/** @param {Record<string, string[]>} shows */
function what(shows) {
  const kinds = Object.keys(shows).sort((a, b) => ORDER.indexOf(a) - ORDER.indexOf(b));
  return kinds.length === 1 ? PHRASE[kinds[0]] : kinds.map((k) => PHRASE[k] + ' in ' + andList(shows[k])).join(', but ');
}

/**
 * What each player shows for a track with several artists, the favoured first, and for an
 * album credited to several where that differs. @param {Outcome[]} outcomes
 */
export function outcomeText(outcomes) {
  if (outcomes.every((o) => Object.keys(o.shows).length === 1 && o.shows.printed && !o.album)) {
    return 'Written as the release prints it, such as “Tryad feat. Joana Smith”. ' + andList(outcomes.flatMap((o) => o.names)) + ' show it as one artist.';
  }
  return outcomes
    .map((o) => {
      const verb = o.names.length > 1 ? ' show ' : ' shows ';
      const album = o.album ? ` For an album credited to several artists, ${andList(o.names)}${verb}${what(o.album)}.` : '';
      return andList(o.names) + verb + what(o.shows) + '.' + album;
    })
    .join(' ');
}

/**
 * The "Tracks with several artists" row: a choice where the ticked players disagree on
 * the library's formats, otherwise what every one of them shows.
 * @param {Library} library
 */
export function severalRow(library) {
  const s = library.several;
  if (s.conflicts.length) {
    const lead = s.options.find((o) => o.id === s.favour) ?? s.options[0];
    return { conflict: true, value: 'Favour ' + andList(lead.names), note: outcomeText(lead.outcomes) };
  }
  const names = s.outcomes.flatMap((o) => o.names);
  const printed = [...new Set(s.outcomes.flatMap((o) => o.shows.printed ?? []))];
  const apart = s.outcomes.some((o) => o.shows.apart);
  if (!apart) {
    return { conflict: false, value: 'As printed', note: 'Written as the release prints it, such as “Tryad feat. Joana Smith”, which is how ' + andList(names) + (names.length > 1 ? ' show' : ' shows') + ' it best.' };
  }
  if (printed.length) {
    return {
      conflict: false,
      value: 'Kept apart, except ' + andList(printed),
      note: 'Written as separate artists; in ' + andList(printed) + ' files as the release prints it, since a ticked player reads only the first of several artists there.',
    };
  }
  return { conflict: false, value: 'Kept apart', note: 'Written as separate artists. ' + (names.length > 1 ? 'Every ticked player shows each one.' : andList(names) + ' shows each one.') };
}

/**
 * What happens to a library's files, and where its albums go (decisions 0090, 0092): of the
 * library, or of the folder its music comes from. Gives the library it is from then on.
 * @param {number} library @param {string} mode @param {string | null} copyTo
 * @returns {Promise<{ reshaped: number, library: number } | { said: string }>}
 */
export async function setMode(library, mode, copyTo) {
  const result = await api(`/api/libraries/${library}/mode`, { mode, copy_to: copyTo });
  if (!isOk(result.status)) return { said: sentence(result, 'The change couldn’t be saved. Try again.') };
  await reread();
  return { reshaped: result.data.reshaped, library: result.data.library.id };
}

/**
 * A profile's folder and file names; null for the default (ph-first-release).
 * @param {Profile} profile @param {string | null} template
 * @returns {Promise<{ reshaped: number } | { error: string, said: string }>}
 */
export async function setTemplate(profile, template) {
  const result = await api(`/api/profiles/${profile.id}/template`, { template });
  if (!isOk(result.status)) return { error: result.data?.error ?? 'unreachable', said: sentence(result, '') };
  await reread();
  return { reshaped: result.data.reshaped };
}
