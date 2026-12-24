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
