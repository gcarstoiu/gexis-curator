// SPDX-License-Identifier: GPL-3.0-or-later
// What changed, from the service the moment it does (rc.13 findings: the menu learnt of
// jobs and of what waits to be written only when it next asked, up to 20 seconds later).
// One stream while logged in; each event names a kind and at most a library's number, and
// the screens read again what it says changed. The browser reopens a dropped stream itself.
import { profiles, loadProfiles } from './profiles.svelte.js';
import { live, whenBack, answered } from './live.svelte.js';
import { current, shownLibrary, sourcesOf, pokeJobs, loadLibraries, reportChanged } from './library.svelte.js';
import { refreshMoving } from './moving.svelte.js';
import { follow, refresh } from './matching.svelte.js';
import { artists, loadArtists } from './artists.svelte.js';
import { albums } from './albums.svelte.js';
import { paced } from './paced.js';

/** @type {EventSource | null} */
let source = null;
let wanted = false;
/** @type {ReturnType<typeof setTimeout> | undefined} */
let reopen;
/** @type {Record<string, ReturnType<typeof setTimeout>>} */
const soon = {};

/** Do it once, shortly after the last of a burst of events. @param {string} key @param {() => unknown} then */
function shortly(key, then) {
  clearTimeout(soon[key]);
  soon[key] = setTimeout(then, 150);
}

/** @type {Record<string, number>} */
const lately = {};

/** Do it now, or once a second has passed since it was last done: units that end several
 *  times a second asked for the jobs as often (rc.23 findings). @param {string} key @param {() => unknown} then */
function eachSecond(key, then) {
  if (soon[key]) return;
  soon[key] = setTimeout(
    () => {
      delete soon[key];
      lately[key] = Date.now();
      then();
    },
    Math.max(150, (lately[key] ?? 0) + 1000 - Date.now()),
  );
}

// A look-up tells of an artist every second for hours: a large library's list of them, which
// takes half a second to make, is read as its albums' is.
const artistsAgain = paced(loadArtists, () => Math.max(artists.list.length, albums.list.length));

/** The library an event is about, by its number, or null. @param {MessageEvent} event */
function libraryOf(event) {
  try {
    const found = JSON.parse(event.data)?.library;
    return typeof found === 'number' ? found : null;
  } catch {
    return null;
  }
}

/** For the library shown: an event about another one changes nothing here. @param {MessageEvent} event */
const ours = (event) => libraryOf(event) === current()?.id;

/** Read what may have changed while nothing was heard of it; a list that is the same isn't sent. */
function catchUp() {
  void Promise.all([loadLibraries(), pokeJobs(), refresh(), reportChanged(), profiles.loaded ? loadProfiles() : null]);
  if (artists.library !== null) artistsAgain.soon();
  follow();
}

// The curator was away: what changed until it is back wasn't heard.
whenBack(catchUp);

// The connection was lost: what changed until it is back wasn't heard.
let missed = false;

function open() {
  if (source || !wanted || typeof EventSource === 'undefined') return;
  source = new EventSource('/api/events');
  source.onopen = () => {
    live.connected = true;
    answered(true);
    if (missed) catchUp();
    missed = false;
  };
  source.onerror = () => {
    live.connected = false;
    answered(false);
    missed = true;
    // Closed for good (refused, logged out): opened again a little later while still wanted.
    if (source?.readyState === EventSource.CLOSED) {
      source = null;
      clearTimeout(reopen);
      if (wanted) reopen = setTimeout(open, 15000);
    }
  };
  source.addEventListener('jobs', () => eachSecond('jobs', pokeJobs));
  source.addEventListener('proposals', (event) => {
    if (ours(event)) shortly('proposals', refresh);
    // Albums in the folder the library's music comes from (decision 0092), and in the library.
    const from = sourcesOf(shownLibrary());
    if (from.length && [shownLibrary(), ...from].some((l) => l?.id === libraryOf(event))) eachSecond('moving', refreshMoving);
  });
  source.addEventListener('artists', (event) => {
    if (ours(event)) shortly('artists', artistsAgain.soon);
  });
  source.addEventListener('report', (event) => {
    if (ours(event)) shortly('report', reportChanged);
  });
  source.addEventListener('libraries', () => {
    shortly('libraries', loadLibraries);
    // A profile's change is told as its libraries' (decision 0070).
    if (profiles.loaded) shortly('profiles', loadProfiles);
  });
}

function shut() {
  source?.close();
  source = null;
  live.connected = false;
}

// A tab nobody looks at hears nothing: a browser keeps at most six connections to one address,
// so six tabs that each listened left none for anything else, and a seventh never opened
// (rc.25 check). Looked at again, it listens and reads what may have changed meanwhile.
/** @type {ReturnType<typeof setTimeout> | undefined} */
let away;
document.addEventListener('visibilitychange', () => {
  clearTimeout(away);
  if (!wanted) return;
  if (document.hidden) {
    away = setTimeout(shut, 5000);
    return;
  }
  if (source) return;
  missed = false;
  open();
  catchUp();
});

/** Hear the service's events while logged in. */
export function listen() {
  wanted = true;
  if (!document.hidden) open();
}

export function unlisten() {
  wanted = false;
  clearTimeout(away);
  clearTimeout(reopen);
  for (const key of Object.keys(soon)) {
    clearTimeout(soon[key]);
    delete soon[key];
  }
  shut();
}
