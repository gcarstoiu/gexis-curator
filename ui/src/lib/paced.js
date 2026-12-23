// SPDX-License-Identifier: GPL-3.0-or-later
// Asking again for a long list: at once while it is short, and no more often than every 10
// seconds once it is long, the last ask always answered (rc.23 findings: while a large
// library loaded or was identified, its lists were asked for every 2 seconds).

export const LONG = 1000;
export const EVERY = 10000;

/**
 * A list read once at a time: asked for while it is being read, it is read once more after,
 * and not once for each that asked (opening a page asked for each of its long lists two or
 * three times over). @template T @param {() => Promise<T>} load @returns {() => Promise<T>}
 */
export function single(load) {
  /** @type {Promise<T> | null} */
  let now = null;
  /** @type {Promise<T> | null} */
  let next = null;
  /** @returns {Promise<T>} */
  return function run() {
    if (!now) {
      now = load().finally(() => {
        now = null;
      });
      return now;
    }
    /** @returns {Promise<T>} */
    const after = () => {
      next = null;
      return run();
    };
    next ??= now.then(after, after);
    return next;
  };
}

/**
 * Whether a page's list is to be read: 'now' for another library, or once a job it follows
 * has ended; 'soon' once the library's proposals changed; '' when nothing did, or when the
 * jobs or the proposals are only just known (null before), as the list was asked for with them.
 * @returns {(library: number | null, jobs: string | null, mark: string | null) => '' | 'now' | 'soon'}
 */
export function follower() {
  /** @type {number | null | undefined} */
  let library;
  /** @type {string | null} */
  let ended = null;
  /** @type {string | null} */
  let changed = null;
  return (id, jobs, mark) => {
    const other = id !== library;
    const now = other || (ended !== null && jobs !== null && jobs !== ended);
    const soon = changed !== null && mark !== null && mark !== changed;
    library = id;
    ended = jobs;
    changed = mark;
    return id === null ? '' : now ? 'now' : soon ? 'soon' : '';
  };
}

/**
 * @param {() => unknown} load @param {() => number} rows how many the list holds now
 * @returns {{ soon: () => void, stop: () => void }}
 */
export function paced(load, rows) {
  let last = 0;
  /** @type {ReturnType<typeof setTimeout> | undefined} */
  let timer;
  const now = () => {
    last = Date.now();
    load();
  };
  return {
    soon() {
      const wait = rows() > LONG ? last + EVERY - Date.now() : 0;
      clearTimeout(timer);
      if (wait <= 0) now();
      else timer = setTimeout(now, wait);
    },
    stop() {
      clearTimeout(timer);
    },
  };
}

/**
 * Read a list again and again while its library fills it: 5 seconds after the last time, or
 * ten times as long as it took where that is more, so that a slow server has room for the
 * rest; and not while `may` says no, as when the reader is further down it.
 * @param {() => Promise<unknown>} load @param {() => boolean} may @returns {() => void} stops it
 */
export function filling(load, may) {
  let stopped = false;
  /** @type {ReturnType<typeof setTimeout> | undefined} */
  let timer;
  const next = (/** @type {number} */ wait) => {
    timer = setTimeout(async () => {
      let rest = 1000;
      if (may()) {
        const began = Date.now();
        await load();
        rest = Math.max(5000, 10 * (Date.now() - began));
      }
      if (!stopped) next(rest);
    }, wait);
  };
  next(1500);
  return () => {
    stopped = true;
    clearTimeout(timer);
  };
}
