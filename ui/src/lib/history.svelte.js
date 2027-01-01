// SPDX-License-Identifier: GPL-3.0-or-later
// History: every action taken, a page at a time, and the albums of each that was opened.
// Read again as jobs end, without losing what was opened or how far down the list was read.
import { api, isOk } from './api.js';
import { lib, pokeJobs } from './library.svelte.js';
import { fail, failed, say } from './toast.svelte.js';
import { albumName, whatWasLeft } from './applying.svelte.js';

/**
 * @typedef {{ id: number, at: string, icon: string, title: string, act: string, line: string, opens: boolean, can: number, undone: number,
 *   undone_at: string | null, why: string | null, undoing: number[] }} Action
 * @typedef {{ key: string, title: string, artist: string, cover: string | null, can: boolean, undone_at: string | null, undoing: boolean, why: string | null, note: string | null }} Item
 * @typedef {'reading' | 'read' | 'failed'} Phase
 */

const PAGE = 40;
const ITEMS = 100;

export const history = $state({
  /** The library the list is of. @type {number | null} */
  library: null,
  /** @type {Action[]} */
  actions: [],
  /** The cursor of the page after the last one read, or null where there is none. @type {string | null} */
  next: null,
  /** @type {Phase} */
  phase: 'reading',
  /** An older page is being read, or couldn't be. */
  older: /** @type {'' | 'reading' | 'failed'} */ (''),
  /** The albums or artists of each row opened, by its job. @type {Record<number, { items: Item[], total: number, phase: Phase, more: boolean }>} */
  items: {},
  /** Undos pressed and not yet seen in the list: a row's number, or its number and the item's key. @type {string[]} */
  pressed: [],
});

// Each read has a number; an answer of an older one, or for another library, is dropped.
let turn = 0;

/** @param {number} id @param {string} [key] */
export const pressKey = (id, key) => (key === undefined ? `${id}` : `${id}:${key}`);

/** @param {number} library @param {string | null} before @param {number} [limit] */
async function page(library, before, limit = PAGE) {
  const query = new URLSearchParams({ library: String(library), limit: String(limit), ...(before ? { before } : {}) });
  return api(`/api/history?${query}`);
}

/**
 * Read the list, or read it again: the pages already shown are read anew together and replace
 * them at once, so that nothing jumps. @param {number} library
 */
export async function readHistory(library) {
  const mine = ++turn;
  const fresh = history.library !== library;
  if (fresh) Object.assign(history, { library, actions: [], next: null, phase: 'reading', older: '', items: {}, pressed: [] });
  else if (!history.actions.length) history.phase = 'reading';
  const want = Math.max(history.actions.length, PAGE);
  /** @type {Action[]} */
  const found = [];
  let before = null;
  for (;;) {
    const { status, data } = await page(library, before);
    if (mine !== turn || history.library !== library) return;
    if (!isOk(status)) {
      // What was read before still holds.
      if (!history.actions.length) history.phase = 'failed';
      // An older page asked for meanwhile was dropped for this one.
      if (history.older === 'reading') history.older = '';
      return;
    }
    found.push(...data.actions);
    before = data.next;
    if (!before || found.length >= want) break;
  }
  const open = Object.keys(history.items).map(Number);
  const items = await Promise.all(open.map((id) => readItems(library, id)));
  if (mine !== turn || history.library !== library) return;
  history.actions = found;
  history.next = before;
  history.phase = 'read';
  history.older = '';
  for (const [i, id] of open.entries()) if (items[i]) history.items[id] = items[i];
  history.pressed = [];
}

/** Read the next page. */
export async function readOlder() {
  const library = history.library;
  if (library === null || !history.next || history.older === 'reading') return;
  const mine = turn;
  history.older = 'reading';
  const { status, data } = await page(library, history.next);
  if (mine !== turn || history.library !== library) return;
  if (!isOk(status)) {
    history.older = 'failed';
    return;
  }
  const had = new Set(history.actions.map((a) => a.id));
  history.actions = [...history.actions, ...data.actions.filter((/** @type {Action} */ a) => !had.has(a.id))];
  history.next = data.next;
  history.older = '';
}

/** A row's albums, as many as were shown before and at least a hundred, or null where they couldn't be read.
 * @param {number} library @param {number} job @param {number} [least]
 * @returns {Promise<{ items: Item[], total: number, phase: Phase, more: boolean } | null>} */
async function readItems(library, job, least = history.items[job]?.items.length ?? 0) {
  const items = /** @type {Item[]} */ ([]);
  let total = 0;
  do {
    const { status, data } = await api(`/api/history/${job}?${new URLSearchParams({ from: String(items.length), limit: String(ITEMS) })}`);
    if (!isOk(status) || history.library !== library) return null;
    total = data.total;
    items.push(...data.items);
    if (!data.items.length) break;
  } while (items.length < Math.max(least, ITEMS) && items.length < total);
  return { items, total, phase: 'read', more: false };
}

/** Open a row: its albums or artists. @param {number} job */
export async function openRow(job) {
  const library = history.library;
  if (library === null) return;
  history.items[job] = { items: [], total: 0, phase: 'reading', more: false };
  const found = await readItems(library, job, 0);
  if (history.library !== library || !history.items[job]) return;
  history.items[job] = found ?? { items: [], total: 0, phase: 'failed', more: false };
}

/** Close a row. @param {number} job */
export function closeRow(job) {
  delete history.items[job];
}

/** The next hundred of a row's albums. @param {number} job */
export async function moreItems(job) {
  const library = history.library;
  const was = history.items[job];
  if (library === null || !was || was.more) return;
  was.more = true;
  const { status, data } = await api(`/api/history/${job}?${new URLSearchParams({ from: String(was.items.length), limit: String(ITEMS) })}`);
  const now = history.items[job];
  if (!now || history.library !== library) return;
  now.more = false;
  if (!isOk(status)) return failed({ status, data }, 'More couldn’t be read');
  now.items = [...now.items, ...data.items];
  now.total = data.total;
}

/**
 * Put back a row, or one of its albums or artists. Gives the service's words where it refused.
 * @param {number} job @param {string | undefined} key @param {number} along @param {string} what what it is called once it is undone
 * @returns {Promise<string | void>}
 */
export async function undoAction(job, key, along, what) {
  const result = await api(`/api/history/${job}/undo`, { ...(key === undefined ? {} : { key }), along });
  if (!isOk(result.status)) return refusal(result);
  history.pressed = [...history.pressed, pressKey(job, key)];
  const started = typeof result.data?.job === 'number' ? result.data.job : result.data?.job?.id;
  say('Undo started');
  // The list is read again at once, so that the row says it is being undone.
  await pokeJobs();
  if (history.library !== null) void readHistory(history.library);
  const stays = /** @type {{ title?: string, folder?: string, why: string }[]} */ (result.data?.stays ?? []);
  if (stays.length) fail(stays.map((s) => ({ head: `${s.title ?? albumName(s.folder ?? '')} stays as it is:`, text: s.why })));
  void toldAtItsEnd(result.data, started, stays.length, what);
}

/** Told at its end, also on another page: by what it left, else that it is done.
 * @param {Record<string, any>} answer @param {number | undefined} started @param {number} stays @param {string} what */
async function toldAtItsEnd(answer, started, stays, what) {
  const all = /** @type {number[]} */ (answer?.jobs ?? (typeof started === 'number' ? [started] : []));
  const left = await Promise.all(all.map((id) => whatWasLeft(id)));
  if (left.every((n) => n === 0) && !stays) say(`Undone: ${what}`);
}

/** @param {{ status: number, data: Record<string, any> }} result */
function refusal(result) {
  const said = result.status === 0 ? 'The curator can’t be reached. Check that its container is running.' : result.data?.message;
  return typeof said === 'string' && said ? said.charAt(0).toUpperCase() + said.slice(1) : 'The curator refused it. Nothing was changed.';
}

/** How far the undo jobs under way for a row are, together. albums: whether what they count is
 *  albums, and not folders that several came out of. @param {number[]} ids */
export function progressOf(ids) {
  const jobs = lib.jobs.filter((j) => ids.includes(j.id));
  return {
    done: jobs.reduce((n, j) => n + j.units.done + j.units.failed, 0),
    total: jobs.reduce((n, j) => n + j.units.total, 0),
    albums: jobs.every((j) => (j.params?.groups ?? j.units.total) === j.units.total),
  };
}

// What is shown of a time, by the browser's own clock.
const TIME = /** @type {Intl.DateTimeFormatOptions} */ ({ hour: '2-digit', minute: '2-digit' });
/** @param {string} iso */
export const clockOf = (iso) => new Date(iso).toLocaleTimeString('en-GB', TIME);

/** @param {Date} d @param {Date} [now] */
function dayDiff(d, now = new Date()) {
  const a = new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  const b = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  return Math.round((b - a) / 86400000);
}

/** 30 December, with the year where it isn't this one. @param {Date} d */
const dateOf = (d) => `${d.getDate()} ${d.toLocaleDateString('en-GB', { month: 'long' })}${d.getFullYear() === new Date().getFullYear() ? '' : ` ${d.getFullYear()}`}`;

/** A day's heading: Today, Yesterday, else Wednesday 30 December, with the year where it isn't this one. @param {string} iso */
export function dayName(iso) {
  const d = new Date(iso);
  const gap = dayDiff(d);
  if (gap === 0) return 'Today';
  if (gap === 1) return 'Yesterday';
  return `${d.toLocaleDateString('en-GB', { weekday: 'long' })} ${dateOf(d)}`;
}

/** A time inside a sentence: today at 13:05, yesterday at 21:15, 30 December at 19:12. @param {string} iso */
export function whenSaid(iso) {
  const d = new Date(iso);
  const gap = dayDiff(d);
  if (gap === 0) return `today at ${clockOf(iso)}`;
  if (gap === 1) return `yesterday at ${clockOf(iso)}`;
  return `${dateOf(d)} at ${clockOf(iso)}`;
}
