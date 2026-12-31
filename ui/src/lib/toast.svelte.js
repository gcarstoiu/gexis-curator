// SPDX-License-Identifier: GPL-3.0-or-later
// The one-line message at the bottom of the screen, as in the design's shell; and an error's,
// which stays until it is closed (decision 0061; ErrorToasts.dc.html, canvas version 158).

export const toast = $state({
  text: '',
  /** A button beside the message, such as Undo right after writing (decision 0081). @type {{ label: string, go: () => void } | null} */
  action: /** @type {{ label: string, go: () => void } | null} */ (null),
});

/** @typedef {{ head: string, text: string }} Line */

/** An error on screen: its lines, and the log's reference for an unexpected one. */
export const failure = $state({
  /** @type {Line[]} */
  lines: [],
  /** @type {string | null} */
  ref: null,
  /** What it is about, by which it can be taken back; '' for most. */
  key: '',
});

/** @type {ReturnType<typeof setTimeout> | undefined} */
let timer;

/**
 * Show a message for 2.8 seconds, as the design does, and a longer one for longer: a second
 * more for every 20 characters past 50, at most 8 seconds (rc.11 findings); with a button
 * beside it, longer.
 * @param {string} text @param {{ label: string, go: () => void } | null} [action]
 */
export function say(text, action = null) {
  toast.text = text;
  toast.action = action;
  clearTimeout(timer);
  timer = setTimeout(
    () => {
      toast.text = '';
      toast.action = null;
    },
    // A message with a button stays long enough to reach it.
    Math.min(action ? 10000 : 8000, (action ? 6000 : 2800) + Math.max(0, text.length - 50) * 50),
  );
}

/** Take a message back, if it is still the one on screen: what it said did not come to be. @param {string} text */
export function unsay(text) {
  if (toast.text !== text) return;
  clearTimeout(timer);
  toast.text = '';
  toast.action = null;
}

/** Show an error until it is closed, or, with a key, taken back by it. @param {Line[] | string} lines @param {string | null} [ref] @param {string} [key] */
export function fail(lines, ref = null, key = '') {
  failure.lines = typeof lines === 'string' ? [{ head: '', text: lines }] : lines;
  failure.ref = ref;
  failure.key = key;
}

export function dismiss() {
  failure.lines = [];
  failure.ref = null;
  failure.key = '';
}

/** Take back the error shown under this key, as what it was about is asked for again; any
 *  other stays until it is closed. @param {string} key */
export function takeBack(key) {
  if (key && failure.key === key) dismiss();
}

// What a refusal means, where the service doesn't say it in its own words.
const MEANS = /** @type {Record<string, string>} */ ({
  running: 'one is already under way. It carries on in Jobs; start again once it ends.',
  busy: 'the albums are busy with another job. Try again once it ends.',
  nothing: 'there was nothing to do for these albums.',
  off: 'it is turned off in Settings.',
  'not found': 'it isn’t there any more.',
});

/**
 * Why a call failed, in words: the service's own where it gives them (decision 0061), else
 * what its answer means; and the log's reference for an unexpected failure.
 * @param {{ status: number, data: Record<string, any> }} result
 * @returns {{ text: string, ref: string | null }}
 */
export function why(result) {
  const { status, data } = result;
  if (status === 0) return { text: 'the curator can’t be reached. Check that its container is running, then try again.', ref: null };
  if (typeof data?.message === 'string' && data.message) return { text: data.message, ref: data.ref ?? null };
  if (status >= 500) return { text: 'something went wrong in the curator.', ref: data?.ref ?? null };
  return { text: MEANS[data?.error] ?? 'it was refused. Try again; if it keeps happening, Settings → Diagnostics shows what the curator logged.', ref: null };
}

/**
 * A refusal as a sheet shows it inline, a sentence of its own: the service's words where it
 * gives them, else the sheet's own.
 * @param {{ status: number, data: Record<string, any> }} result @param {string} fallback
 */
export function sentence(result, fallback) {
  const message = result.status === 0 ? why(result).text : result.data?.message;
  if (typeof message !== 'string' || !message) return fallback;
  return message.charAt(0).toUpperCase() + message.slice(1);
}

/**
 * Show a failed call as an error, after what didn't happen, such as "Match didn’t start".
 * @param {{ status: number, data: Record<string, any> }} result @param {string} what @param {string} [key] by which it can be taken back
 */
export function failed(result, what, key = '') {
  const { text, ref } = why(result);
  fail([{ head: `${what}:`, text }], ref, key);
}
