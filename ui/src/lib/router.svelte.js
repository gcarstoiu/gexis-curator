// SPDX-License-Identifier: GPL-3.0-or-later
// Which screen is shown, kept in the address so reloading and the browser's
// back button work. The service answers every such path with the screens
// (src/gexis_curator/app.py).

/** @typedef {'home' | 'identify' | 'library' | 'jobs' | 'health' | 'settings' | 'plugins' | 'start' | 'login'} Page */

/** @type {[Page, string, string][]} id, name in the menu, path */
export const PAGES = [
  ['home', 'Home', '/'],
  // Every folder of the library's folder, and the release it is (decision 0079).
  ['identify', 'Identify', '/identify'],
  // The albums identified (Phase 12, decision 0040; 0079).
  ['library', 'Library', '/library'],
  ['jobs', 'Jobs', '/jobs'],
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

export const route = $state({ page: pageAt(location.pathname) });
// An address that moved shows the page's own.
{
  const moved = MOVED[location.pathname.replace(/\/+$/, '')];
  const path = moved && [...PAGES, ...OUTSIDE].find(([id]) => id === moved)?.[2];
  if (path) history.replaceState(null, '', path);
}

/** Show a screen. @param {Page} page */
export function go(page) {
  const found = [...PAGES, ...OUTSIDE].find(([id]) => id === page);
  if (!found) return;
  if (location.pathname !== found[2]) history.pushState(null, '', found[2]);
  route.page = page;
  window.scrollTo(0, 0);
}

window.addEventListener('popstate', () => {
  route.page = pageAt(location.pathname);
});
