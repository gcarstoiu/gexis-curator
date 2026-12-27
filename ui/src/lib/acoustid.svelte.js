// SPDX-License-Identifier: GPL-3.0-or-later
// The AcoustID user key, for first start and the Settings sheet (canvas page "First setup",
// decision 0123): acoustid.org opens in the curator's place, and sends the user back to the
// page they left, which then asks whether the key was approved.
import { api, isOk } from './api.js';
import { sentence } from './toast.svelte.js';

/** Set as the browser leaves Settings for acoustid.org, so that Settings opens where it was. */
const LEFT = 'curator.acoustid';
/** The browser leaves Settings for acoustid.org. */
export const leaving = () => sessionStorage.setItem(LEFT, '1');
// Shown again as it was, by the browser's Back: nothing has to be opened.
addEventListener('pageshow', (event) => event.persisted && sessionStorage.removeItem(LEFT));
/** Whether this tab comes back from acoustid.org to Settings, said once. */
export function cameBack() {
  const left = sessionStorage.getItem(LEFT) !== null;
  sessionStorage.removeItem(LEFT);
  return left;
}

export const DECLINED = 'You declined on acoustid.org, so no key was added.';
export const EXPIRED = 'The link ran out before it was approved. Connect again for a new one.';
export const UNKNOWN = 'AcoustID doesn’t know this key. Copy it again from acoustid.org.';

/** @typedef {{ set: boolean, end: string | null }} Shown */

/** @param {string} iso @returns {string} the time of day it ends, as 12:15 */
function until(iso) {
  const time = new Date(iso);
  return Number.isNaN(time.getTime()) ? '' : time.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
}

/**
 * Connecting through acoustid.org: asks for a link, then asks every 3 seconds
 * whether the user has approved it there.
 * @param {(shown: Shown) => void} [approved] called with the new key's end
 */
export function linker(approved) {
  const link = $state({
    /** @type {'' | 'waiting' | 'approved' | 'declined' | 'expired' | 'unreachable'} */
    state: '',
    url: '',
    until: '',
    /** Why it couldn't be asked for, in the service's words. */
    said: '',
  });
  /** @type {ReturnType<typeof setTimeout> | undefined} */
  let timer;
  // False once cancelled or over, so an answer that arrives after asks no more.
  let asking = false;
  let over = false;

  /** @param {number} wait */
  function later(wait) {
    clearTimeout(timer);
    if (asking) timer = setTimeout(ask, wait);
  }

  async function ask() {
    const { status, data } = await api('/api/keys/acoustid/link');
    // Stopped meanwhile, or logged out (api() has gone to log in).
    if (!asking || link.state !== 'waiting' || status === 401) return;
    if (!isOk(status) || data.state === 'pending' || data.state === 'unreachable') {
      // A busy moment at AcoustID or on the way to the service: the link still holds.
      later(3000);
    } else if (data.state === 'approved') {
      link.state = 'approved';
      approved?.(data.acoustid);
    } else {
      link.state = data.state === 'declined' ? 'declined' : 'expired';
    }
  }

  /** @param {{ url: string, expires: string }} waiting @param {number} wait */
  function waits(waiting, wait) {
    if (over) return;
    asking = true;
    link.state = 'waiting';
    link.url = waiting.url;
    link.until = until(waiting.expires);
    later(wait);
  }

  return {
    link,
    /** Ask for a link and open it here; acoustid.org sends the user back to this page. Asking
     * goes on meanwhile: a curator kept on a home screen may open it beside itself.
     * @param {'/start' | '/settings'} page */
    async leave(page) {
      clearTimeout(timer);
      asking = true;
      link.state = 'waiting';
      link.url = link.said = '';
      const result = await api('/api/keys/acoustid/link', { back: location.origin + page });
      if (!isOk(result.status)) {
        link.said = sentence(result, '');
        link.state = 'unreachable';
        return;
      }
      // Cancelled, or gone from the page, meanwhile.
      if (!asking) return;
      waits(/** @type {{ url: string, expires: string }} */ (result.data), 3000);
      if (page === '/settings') leaving();
      location.assign(result.data.url);
    },
    /** Back from acoustid.org, or on another page: carry on with a link that waits. @param {{ url: string, expires: string }} waiting */
    take: (waiting) => waits(waiting, 0),
    /** Whoever shows it goes. */
    end() {
      over = true;
      asking = false;
      clearTimeout(timer);
    },
    cancel() {
      asking = false;
      clearTimeout(timer);
      link.state = '';
    },
  };
}

/**
 * Save a pasted key once AcoustID knows it.
 * @param {string} key
 * @returns {Promise<{ fault: '' | 'unknown' | 'unreachable', shown?: Shown }>}
 */
export async function saveKey(key) {
  const { status, data } = await api('/api/keys/acoustid', { key });
  if (isOk(status)) return { fault: '', shown: data.acoustid };
  return { fault: status === 422 ? 'unknown' : 'unreachable' };
}
