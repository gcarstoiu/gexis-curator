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
