// SPDX-License-Identifier: GPL-3.0-or-later
// Which screen is shown, kept in the address so reloading and the browser's
// back button work. The service answers every such path with the screens
// (src/gexis_curator/app.py).

/** @typedef {'home' | 'actions' | 'library' | 'review' | 'preview' | 'jobs' | 'health' | 'settings' | 'plugins' | 'start' | 'login'} Page */

/** @type {[Page, string, string][]} id, name in the menu, path */
export const PAGES = [
  ['home', 'Home', '/'],
  // What would you like to do? Recipes, then one action at a time (decision 0071).
  ['actions', 'Actions', '/actions'],
  // Every album of the library shown (Phase 12, decision 0040).
  ['library', 'Library', '/library'],
  ['review', 'Review', '/review'],
  ['preview', 'Preview', '/preview'],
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

/** @param {string} path @returns {Page} */
function pageAt(path) {
  const clean = path.length > 1 ? path.replace(/\/+$/, '') : path;
  const found = [...PAGES, ...OUTSIDE].find(([, , p]) => p === clean);
  return found ? found[0] : 'home';
}

export const route = $state({ page: pageAt(location.pathname) });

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
