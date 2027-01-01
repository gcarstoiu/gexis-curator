// SPDX-License-Identifier: GPL-3.0-or-later
// What a screen keeps in the browser between visits. A browser may refuse it (private windows,
// a full quota, storage turned off) or hold something that isn't what was written: that is no
// reason for a screen not to open.

/** The value kept under a key, parsed as JSON; the fallback where it isn't there or can't be read.
 *  @template T @param {string} key @param {T} fallback @returns {T} */
export function readStored(key, fallback) {
  try {
    const found = JSON.parse(localStorage.getItem(key) ?? 'null');
    return found ?? fallback;
  } catch {
    return fallback;
  }
}

/** Keep a value as JSON; nothing happens where the browser refuses. @param {string} key @param {unknown} value */
export function writeStored(key, value) {
  try {
    localStorage.setItem(key, JSON.stringify(value));
  } catch {
    // Kept for this visit only.
  }
}

/** A list kept under a key; empty where there is none or it isn't a list. @param {string} key @returns {any[]} */
export function readList(key) {
  const found = readStored(key, /** @type {any} */ (null));
  return Array.isArray(found) ? found : [];
}
