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
 * @param {() => number} [least] how long a short one stays as it is, at least
 * @returns {{ soon: () => void, stop: () => void }}
 */
export function paced(load, rows, least = () => 0) {
  let last = 0;
  /** @type {ReturnType<typeof setTimeout> | undefined} */
  let timer;
  const now = () => {
    last = Date.now();
    load();
  };
  return {
    soon() {
      const wait = last + (rows() > LONG ? EVERY : least()) - Date.now();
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
 * Something read again as a mark changes, such as what a run came to: at once when it has
 * ended (now), else no more often than every few seconds, and once for each mark. One that
 * couldn't be read is asked for again after as long.
 * @param {(mark: string) => Promise<boolean>} read gives whether it was read @param {number} [every]
 * @returns {{ to: (mark: string, now: boolean) => void, stop: () => void }}
 */
export function marked(read, every = 4000) {
  let had = '';
  let want = '';
  let ended = false;
  let busy = false;
  let missed = false;
  let last = 0;
  /** @type {ReturnType<typeof setTimeout> | undefined} */
  let timer;
  function next() {
    clearTimeout(timer);
    if (busy || !want || want === had) return;
    timer = setTimeout(run, ended && !missed ? 0 : Math.max(0, last + every - Date.now()));
  }
  async function run() {
    const mark = want;
    busy = true;
    last = Date.now();
    missed = !(await read(mark));
    busy = false;
    if (!missed) had = mark;
    next();
  }
  return {
    to(mark, now) {
      want = mark;
      ended = now;
      next();
    },
    stop() {
      want = '';
      clearTimeout(timer);
    },
  };
}
