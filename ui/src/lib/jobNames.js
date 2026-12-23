// SPDX-License-Identifier: GPL-3.0-or-later
// What a job is called (rc.21 findings; Find21.dc.html): the service names each job once, by
// the act, then on what and how many ("Write lyrics to", "3 albums"), and every screen, toast
// and log line says that name. Nothing here words a job of its own.

/** @typedef {{ name?: { act: string, what: string } } | null | undefined} Named */

/** @param {string} text */
const lower = (text) => text.charAt(0).toLowerCase() + text.slice(1);

/** A job's name. @param {Named} j */
export const nameOf = (j) => (j?.name ? `${j.name.act} ${j.name.what}` : 'A job');

/** Its name inside a sentence; on: the one album or artist it is for, when that is known. @param {Named} j @param {string} [on] */
export const saidOf = (j, on) => (j?.name ? lower(`${j.name.act} ${on ?? j.name.what}`) : 'the job');

/** The toast for a job just started. @param {Named} j @param {string} [on] */
export const startedOf = (j, on) => `Started: ${saidOf(j, on)}`;

// Which of Library's actions found what waits, as its tile calls it.
const ACTION = /** @type {Record<string, string>} */ ({ sound: 'Sound', lyrics: 'Lyrics', rename: 'Rename', covers: 'Covers', clean: 'Clean up' });

/** @param {string[]} words */
const listed = (words) => (words.length < 2 ? (words[0] ?? '') : `${words.slice(0, -1).join(', ')} and ${words[words.length - 1]}`);

/**
 * What albums wait for before another action takes them: "what Sound found", "your edit".
 * @param {Record<string, number>} waits how many albums wait, by the action
 */
export function waitsFor(waits) {
  const found = Object.keys(waits).filter((w) => ACTION[w]).map((w) => ACTION[w]);
  const parts = found.length ? [`what ${listed(found)} found`] : [];
  if (Object.keys(waits).some((w) => !ACTION[w])) parts.push('your edit');
  return listed(parts);
}

/** The actions alone, for a tile's few words: "Sound and Rename". @param {Record<string, number>} waits */
export const waitsOn = (waits) => listed(Object.keys(waits).map((w) => ACTION[w] ?? 'your edit'));

/** @param {Record<string, number>} waits */
export const waitingN = (waits) => Object.values(waits).reduce((n, k) => n + k, 0);

/**
 * What becomes of the albums an action left for later. @param {string} action @param {Record<string, number>} waits @param {string} [more]
 */
export function laterLine(action, waits, more = '') {
  const n = waitingN(waits);
  const both = Object.keys(waits).length > 1;
  const then = action === 'lyrics' ? (n === 1 ? 'its lyrics are looked up' : 'their lyrics are looked up') : n === 1 ? 'it is analysed' : 'they are analysed';
  return `${n} ${more}${n === 1 ? 'album waits' : 'albums wait'}: ${waitsFor(waits)} for ${n === 1 ? 'it' : 'them'} ${both ? 'aren’t' : 'isn’t'} written yet. Once written or discarded, ${then} without another click.`;
}
