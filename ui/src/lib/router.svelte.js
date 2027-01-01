// SPDX-License-Identifier: GPL-3.0-or-later
// Which screen is shown, kept in the address so reloading and the browser's
// back button work. The service answers every such path with the screens
// (src/gexis_curator/app.py). What is open on a page, such as an artist or a release on
// Library (rc.23 findings), is kept with the entry in the browser's history, not in the
// address, which would carry its name into logs: Back closes it, at the same place in the list.
import { tick } from 'svelte';

/** @typedef {'home' | 'identify' | 'library' | 'jobs' | 'history' | 'health' | 'settings' | 'plugins' | 'start' | 'login'} Page */

/** @type {[Page, string, string][]} id, name in the menu, path */
export const PAGES = [
  ['home', 'Home', '/'],
  // Every folder of the library's folder, and the release it is (decision 0079).
  ['identify', 'Identify', '/identify'],
  // The albums identified (Phase 12, decision 0040; 0079).
  ['library', 'Library', '/library'],
  ['jobs', 'Jobs', '/jobs'],
  // Every action taken, with its Undo.
  ['history', 'History', '/history'],
  ['settings', 'Settings', '/settings'],
  ['plugins', 'Plugins', '/plugins'],
];

/** First start and log in, and the health report's old address, which opens Home at the
report (Phase 13): not in the menu. @type {[Page, string, string][]} */
const OUTSIDE = [
  ['health', 'Home', '/health'],
  ['start', 'First start', '/start'],
  ['login', 'Log in', '/login'],
];

// Addresses of pages that went (decision 0079): Review's albums are in Identify now, and
// the Actions page's actions in Identify and Library.
// Pages that went: Review, Actions (decision 0079) and the preview (0081).
const MOVED = /** @type {Record<string, Page>} */ ({ '/review': 'identify', '/actions': 'home', '/preview': 'library' });

/** @param {string} path @returns {Page} */
function pageAt(path) {
  const clean = path.length > 1 ? path.replace(/\/+$/, '') : path;
  if (MOVED[clean]) return MOVED[clean];
  const found = [...PAGES, ...OUTSIDE].find(([, , p]) => p === clean);
  return found ? found[0] : 'home';
}

/** What is open on Library, and where it was opened from, in the words its way back shows.
 * id: the MusicBrainz artist, where one is known. And on Identify, a mixed folder by its
 * proposal, and the group of its files that is; deep, where that was a step of its own.
 * @typedef {{ album?: string, artist?: string, id?: string, mixed?: number, group?: string, deep?: boolean, from: string }} Opened */

export const route = $state({
  page: pageAt(location.pathname),
  opened: /** @type {Opened | null} */ (history.state?.opened ?? null),
});
// An address that moved shows the page's own.
{
  const moved = MOVED[location.pathname.replace(/\/+$/, '')];
  const path = moved && [...PAGES, ...OUTSIDE].find(([id]) => id === moved)?.[2];
  if (path) history.replaceState(null, '', path);
}

/** The tab Plugins opens at, where another page sends there. */
export const pluginsAt = $state({ tab: '' });

/** Show a screen. @param {Page} page @param {boolean} [instead] of the one there, which Back then doesn't return to */
export function go(page, instead = false) {
  const found = [...PAGES, ...OUTSIDE].find(([id]) => id === page);
  if (!found) return;
  if (instead) history.replaceState(null, '', found[2]);
  else if (location.pathname !== found[2] || route.opened) history.pushState(null, '', found[2]);
  route.page = page;
  route.opened = null;
  window.scrollTo(0, 0);
}

/** Open something on this page, or its own list again (null), as a step Back undoes. @param {Opened | null} opened */
export function openHere(opened) {
  // Where the list is now, for the way back to it.
  history.replaceState({ ...history.state, y: window.scrollY }, '');
  history.pushState({ opened, within: true }, '');
  route.opened = opened;
  window.scrollTo(0, 0);
}

/** The way back from what is open: the step before, or the page's own list when there is none.
 *  @param {number} [steps] how many steps before */
export function goBack(steps = 1) {
  if (history.state?.within) history.go(-steps);
  else stayHere(null);
}

/** What is open is now something else, such as an album whose folder was renamed: no step of its own. @param {Opened | null} opened */
export function stayHere(opened) {
  history.replaceState(opened ? { ...history.state, opened } : null, '');
  route.opened = opened;
}

window.addEventListener('popstate', () => {
  route.page = pageAt(location.pathname);
  route.opened = history.state?.opened ?? null;
  const y = history.state?.y ?? 0;
  tick().then(() => window.scrollTo(0, y));
});
