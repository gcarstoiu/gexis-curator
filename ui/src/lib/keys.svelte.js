// SPDX-License-Identifier: GPL-3.0-or-later
// Which outside services have their key, for first start and the actions that ask them
// (decision 0123), and what a source without its key costs. Settings reads its own.
import { api, isOk } from './api.js';
import { andList } from './players.svelte.js';
import { SOURCE_NAMES } from '../screens/settings/mock.js';

/** @typedef {import('./acoustid.svelte.js').Shown} Shown */

const NONE = { set: false, end: null };
export const keys = $state({
  read: false,
  /** They couldn't be read, the last time they were asked for. */
  failed: false,
  /** @type {Shown} */
  acoustid: NONE,
  /** @type {Shown} */
  fanart: NONE,
  /** @type {Shown} */
  theaudiodb: NONE,
  /** A key asked for on acoustid.org that waits for approval. @type {{ url: string, expires: string } | null} */
  linking: null,
});

export async function loadKeys() {
  const { status, data } = await api('/api/keys');
  if (isOk(status)) Object.assign(keys, { read: true, acoustid: data.acoustid, fanart: data.fanart, theaudiodb: data.theaudiodb, linking: data.linking });
  keys.failed = !isOk(status);
}

/** @typedef {'fanart' | 'theaudiodb'} Keyed */
/** The sources that need the user's own key, and what it costs. @type {[Keyed, string][]} */
export const KEYED = [
  ['fanart', 'free'],
  ['theaudiodb', 'paid'],
];

/** Whether a source can be asked: it needs no key, or has it; one whose key isn't known yet counts. @param {string} id */
export const ready = (id) => !keys.read || (id !== 'fanart' && id !== 'theaudiodb') || keys[id].set;

/** @type {Record<string, string>} */
const MANY = { cover: 'covers', picture: 'pictures', background: 'backgrounds', biography: 'biographies' };

/**
 * The sources switched on for these topics that are skipped for want of a key, and what that
 * costs: what comes from the sources that need none only, and what isn't found at all.
 * @param {import('./profiles.svelte.js').Profile} profile @param {string[]} topics
 * @returns {{ without: Keyed[], costs: string }}
 */
export function skipped(profile, topics) {
  const on = topics.map((topic) => ({ topic, ids: (profile.sources[topic] ?? []).filter((s) => s.on).map((s) => s.id) }));
  const without = KEYED.map(([id]) => id).filter((id) => !ready(id) && on.some((t) => t.ids.includes(id)));
  const from = [];
  const none = [];
  for (const { topic, ids } of on) {
    const keyed = ids.filter((id) => KEYED.some(([k]) => k === id));
    if (!keyed.length || keyed.some(ready)) continue;
    const left = ids.filter(ready).map((id) => SOURCE_NAMES[id]);
    if (left.length) from.push(`${MANY[topic]} ${from.length ? '' : 'come '}from ${andList(left)} only`);
    else none.push(MANY[topic]);
  }
  const lines = [...from, ...(none.length ? [`no ${andList(none)} are found`] : [])];
  return { without, costs: lines.length ? `Without ${without.length === 1 ? 'it' : 'them'}, ${lines.length > 2 ? `${lines.slice(0, -1).join(', ')}, and ${lines[lines.length - 1]}` : lines.join(', and ')}.` : '' };
}
