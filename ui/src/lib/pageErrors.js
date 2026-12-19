// SPDX-License-Identifier: GPL-3.0-or-later
// An error in the page itself, such as a screen that failed to draw: rc.14's Review stopped
// opening albums and nothing of it reached the log. The service logs it with a reference,
// and the page says so as it says any unexpected failure (decision 0061).
import { api, isOk } from './api.js';
import { route } from './router.svelte.js';
import { fail } from './toast.svelte.js';

// Each said once, five at most; a browser's own notices aren't the page's errors.
const told = new Set();
const NOT_OURS = /ResizeObserver loop|^Script error\.?$/;

/** @param {unknown} error @param {string} [fallback] */
async function report(error, fallback = '') {
  const e = /** @type {any} */ (error);
  const message = String(e?.message || fallback || e || '').slice(0, 300);
  if (!message || NOT_OURS.test(message) || told.has(message) || told.size >= 5) return;
  told.add(message);
  const stack = String(e?.stack ?? '').slice(0, 8000);
  const { status, data } = await api('/api/diagnostics/page-error', { message, stack, page: route.page });
  fail([{ head: 'The page stopped working:', text: isOk(status) ? data.message : 'reload the page to carry on.' }], isOk(status) ? data.ref : null);
}

addEventListener('error', (event) => report(event.error, event.message));
addEventListener('unhandledrejection', (event) => report(event.reason));
