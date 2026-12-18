// SPDX-License-Identifier: GPL-3.0-or-later
// The AcoustID user key, for first start and the Settings sheet, as drawn in
// design/screens/Start.dc.html and Settings.dc.html (approved 15 December 2026).
import { api, isOk } from './api.js';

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
  });
  /** @type {ReturnType<typeof setTimeout> | undefined} */
  let timer;
  // False while paused, so an answer that arrives after a pause asks no more.
  let asking = false;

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

  return {
    link,
    async start() {
      clearTimeout(timer);
      asking = true;
      link.state = 'waiting';
      link.url = '';
      const { status, data } = await api('/api/keys/acoustid/link', {});
      if (!isOk(status)) {
        link.state = 'unreachable';
        return;
      }
      link.url = data.url;
      link.until = until(data.expires);
      later(3000);
    },
    /** Stop asking; resume() carries on with the same link. */
    pause() {
      asking = false;
      clearTimeout(timer);
    },
    resume() {
      asking = true;
      if (link.state === 'waiting' && link.url) later(0);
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
