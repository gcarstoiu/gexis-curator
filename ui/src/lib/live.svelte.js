// SPDX-License-Identifier: GPL-3.0-or-later
// Whether the service's events reach the screens (events.svelte.js): while they do, the
// screens hear of changes at once and ask for them less often.

export const live = $state({ connected: false });

/** How long the screens wait between asks while nothing runs: longer while events arrive. */
export const idleWait = () => (live.connected ? 60000 : 20000);

/** The wait before the next ask, or a minute for a tab nobody looks at: it asks at once when
 *  it is looked at again (events.svelte.js). @param {number} wait */
export const paceOf = (wait) => (document.hidden ? Math.max(wait, 60000) : wait);

// The curator itself not answering: after 5 seconds of nothing, every page says so in one line
// at the top, with the time of its last answer; it asks for a sign of life every 3 seconds, and
// once there is one the line goes and what is open is read again (whenBack). A refusal is an
// answer: only a call that got none counts.
export const SILENCE = 5000;
export const down = $state({ on: false, since: '', back: 0 });
let lastAnswer = Date.now();
let firstSilence = 0;
/** @type {ReturnType<typeof setTimeout> | undefined} */
let silence;
/** @type {ReturnType<typeof setInterval> | undefined} */
let probe;
/** @type {Array<() => unknown>} */
const readAgain = [];

/** Statuses a proxy gives for a curator that is down. @param {number} status */
export const isProxys = (status) => [404, 502, 503, 504].includes(status);

/** Whether a body is the curator's own words for a refusal: JSON with an error. @param {Record<string, any>} data */
export const isCurators = (data) => typeof data?.error === 'string';

/** What a response says as JSON; null where it isn't. @param {Response} r */
async function bodyOf(r) {
  try {
    return JSON.parse(await r.text());
  } catch {
    return null;
  }
}

/** Read again, when the curator is back. @param {() => unknown} fn */
export const whenBack = (fn) => void readAgain.push(fn);

/** A time of day as 08:09. @param {number} at */
const timeOf = (at) => new Date(at).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' });

/** Every call tells here whether the curator answered it at all (api.js). @param {boolean} got */
export function answered(got) {
  if (got) {
    lastAnswer = Date.now();
    firstSilence = 0;
    clearTimeout(silence);
    silence = undefined;
    if (down.on) {
      down.on = false;
      down.back += 1;
      clearInterval(probe);
      probe = undefined;
      for (const fn of readAgain) fn();
    }
    return;
  }
  firstSilence ||= Date.now();
  if (silence || down.on) return;
  silence = setTimeout(
    () => {
      silence = undefined;
      down.since = timeOf(lastAnswer);
      down.on = true;
      probe = setInterval(() => void fetch('/api/session', { credentials: 'same-origin' }).then(async (r) => answered(!isProxys(r.status) || isCurators(await bodyOf(r))), () => answered(false)), 3000);
    },
    Math.max(0, SILENCE - (Date.now() - firstSilence)),
  );
}

// The service's own words when it can't keep or read its records (the disk is full: 507
// "room", or "records"), which a list that couldn't be read says instead of "didn't answer";
// gone again once the same call is answered.
// kind: "storage" for those, said by any list; "error" for any other 5xx answer, which has
// the reference of its entry in the log, said by the list it came for (ListWait's path).
export const refused = $state({ path: '', text: '', kind: '' });

// What each path was last answered with when the curator answered it, but not with the list:
// the service's words (with its log reference for an unexpected failure), by path, so that a
// list that couldn't be read says what it was told, and "didn't answer" is said only where
// nothing came. Gone again once the same path is answered, or not at all.
export const answers = $state(/** @type {Record<string, { status: number, text: string }>} */ ({}));
const KEPT = 40;

/** What was said when this path was last answered with a refusal or an error, whose path holds `path`. @param {string} path */
export const answerTo = (path) => (path ? Object.entries(answers).find(([k]) => k.includes(path))?.[1] : undefined);

/** What was said when exactly this path was last answered with a refusal or an error. @param {string} path */
export const answerAt = (path) => answers[path];

/** @param {string} path @param {number} status @param {Record<string, any>} data */
export function refusal(path, status, data) {
  if (status === 0 || (status >= 200 && status < 400)) delete answers[path];
  else if (status >= 400 && status !== 401 && !isProxys(status)) {
    delete answers[path];
    const keys = Object.keys(answers);
    if (keys.length >= KEPT) delete answers[keys[0]];
    answers[path] = { status, text: typeof data?.message === 'string' ? data.message : '' };
  }
  if (['room', 'records'].includes(data?.error) && typeof data.message === 'string') [refused.path, refused.text, refused.kind] = [path, data.message, 'storage'];
  else if (status >= 500 && typeof data?.message === 'string' && typeof data.ref === 'string') [refused.path, refused.text, refused.kind] = [path, data.message, 'error'];
  else if (status >= 200 && status < 300 && refused.path === path) [refused.path, refused.text, refused.kind] = ['', '', ''];
}
