// SPDX-License-Identifier: GPL-3.0-or-later
// What lies over the page: every sheet, question and menu says so with use:onTop, and what
// Escape does there. Escape goes to the one on top alone, Tab stays inside it, and once it is
// closed the focus is back where it was. Each used to listen for Escape by itself, so one press
// closed Find a cover and the Edit beneath it, and Tab went on in the page behind.
import { tick } from 'svelte';

/** Where the focus was: on what, and what stood beside it at each step up, to find what is
 * nearest once it is gone. @typedef {{ el: HTMLElement, steps: { parent: Element, all: Element[], i: number }[] }} Place */

/** What is open, the one on top last. @type {{ node: HTMLElement, escape: () => void, back: Place | null }[]} */
const open = [];
/** Where the focus goes once the page has changed: null for nowhere, undefined with nothing closed. @type {Place | null | undefined} */
let owed;

const STOPS = 'a[href], button, input, select, textarea, summary, [tabindex]';
/** @param {Element} at @returns {HTMLElement[]} */
const stops = (at) => /** @type {HTMLElement[]} */ ([...(at.matches(STOPS) ? [at] : []), ...at.querySelectorAll(STOPS)]);
/** Whether Tab gets to it. @param {HTMLElement} el */
const reached = (el) => el.tabIndex >= 0 && !el.matches(':disabled') && el.getClientRects().length > 0 && getComputedStyle(el).visibility === 'visible';

/** @returns {Place | null} */
function placeNow() {
  // Opened in place of one that closes just now: where that one would have gone back to.
  if (owed !== undefined) return owed;
  const top = open.at(-1)?.node;
  const on = document.activeElement;
  // A tap beside a window leaves the focus outside it, where it is to come back into it.
  const el = top && !top.contains(on) ? top : on;
  if (!(el instanceof HTMLElement) || el === document.body) return null;
  const steps = [];
  for (let at = /** @type {Element} */ (el); at.parentElement; at = at.parentElement) {
    const all = [...at.parentElement.children];
    steps.push({ parent: at.parentElement, all, i: all.indexOf(at) });
  }
  return { el, steps };
}

/** What had the focus, then what is nearest to it: the next row, the one before, what holds them.
 * @param {Place} place @returns {Generator<HTMLElement>} */
function* near({ el, steps }) {
  yield el;
  for (const { parent, all, i } of steps) {
    for (const next of all.slice(i + 1)) yield* stops(next);
    for (const before of all.slice(0, i).reverse()) yield* stops(before).reverse();
    yield* stops(parent);
  }
}

/** @param {Place} place */
function land(place) {
  const top = open.at(-1)?.node;
  for (const el of near(place)) {
    if (!el.isConnected || (top && !top.contains(el)) || (el !== place.el && !reached(el))) continue;
    // A phone would open its keyboard for it.
    if (el.matches('input, textarea') && matchMedia('(pointer: coarse)').matches) return;
    el.focus({ preventScroll: true });
    if (document.activeElement === el) return stay(el);
  }
  top?.focus({ preventScroll: true });
}

/** A row may go, or its button be switched off, only a moment after the window closed: watched
 * until the user goes on. @param {HTMLElement} el */
function stay(el) {
  const place = placeNow();
  const seen = new MutationObserver(() => {
    if (document.activeElement === el) return;
    done();
    // Gone with the window it was in, the focus goes where that one gives it back.
    if (place && owed === undefined && document.activeElement === document.body) land(place);
  });
  const done = () => {
    seen.disconnect();
    for (const by of ['keydown', 'pointerdown']) removeEventListener(by, done, true);
  };
  seen.observe(document.body, { childList: true, subtree: true });
  for (const by of ['keydown', 'pointerdown']) addEventListener(by, done, true);
}

/** @param {Element} node what has closed @param {Place | null} back */
function closed(node, back) {
  // One opened from it goes back to where it would have.
  for (const it of open) if (it.back && node.contains(it.back.el)) it.back = back;
  if (owed === undefined || (owed && node.contains(owed.el))) owed = back;
  tick().then(() => {
    const place = owed;
    owed = undefined;
    if (place && document.activeElement === document.body) land(place);
  });
}

/**
 * Something in a page or a window that has the focus for a while, such as the question about
 * unsaved changes: gone with it, it gives it back.
 * @type {import('svelte/action').Action<HTMLElement>}
 */
export function givesBack(node) {
  const back = placeNow();
  return { destroy: () => closed(node, back) };
}

/**
 * A window over the page. It takes the focus; one that has a field to start in focuses that itself.
 * @type {import('svelte/action').Action<HTMLElement, () => void>}
 */
export function onTop(node, escape) {
  const it = { node, escape, back: placeNow() };
  open.push(it);
  node.focus({ preventScroll: true });
  return {
    update: (next) => void (it.escape = next),
    destroy() {
      open.splice(open.indexOf(it), 1);
      closed(node, it.back);
    },
  };
}

addEventListener('keydown', (event) => {
  const top = open.at(-1);
  if (!top || event.defaultPrevented || event.isComposing) return;
  if (event.key === 'Escape') {
    // Held down, it would go on to the one beneath.
    if (!event.repeat) top.escape();
    return;
  }
  if (event.key !== 'Tab' || event.ctrlKey || event.altKey || event.metaKey) return;
  const all = stops(top.node).filter(reached);
  if (event.shiftKey) all.reverse();
  const again = () => (all[0] ?? top.node).focus();
  const on = document.activeElement;
  if (!top.node.contains(on) || !all.length || on === all.at(-1)) {
    event.preventDefault();
    again();
  } else {
    // Backwards from the window itself, for one, the browser leaves it.
    setTimeout(() => open.at(-1) === top && !top.node.contains(document.activeElement) && again());
  }
});
