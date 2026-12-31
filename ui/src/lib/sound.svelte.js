// SPDX-License-Identifier: GPL-3.0-or-later
// The sound analysis (Phase 16; decisions 0045 to 0047; SoundAnalysis.dc.html, canvas
// version 121): its settings and MTG's models. Each library's albums to analyse are Library's
// (decision 0079).
import { api, isOk } from './api.js';
import { pokeJobs } from './library.svelte.js';

export const sound = $state({
  loaded: false,
  /** @type {{ when: string, from: string, until: string, at: number, priority: string, sure: string }} */
  settings: { when: 'any', from: '01:00', until: '07:00', at: 1, priority: 'lowest', sure: 'sure' },
  /** real: the processor's own cores, where each runs two threads; held: the memory the albums at work hold now, and how many they are. */
  server: { cores: 1, real: 1, memory: /** @type {number | null} */ (null), held: /** @type {{ bytes: number, albums: number } | null} */ (null) },
  models: 'missing',
  /** How far the models' download has got, while it runs. */
  download: /** @type {{ files: number, of: number, bytes: number, total: number } | null} */ (null),
});

/** Gives whether it could be read. */
export async function loadSound() {
  const { status, data } = await api('/api/sound');
  if (!isOk(status)) return false;
  sound.settings = data.settings;
  sound.server = data.server;
  sound.models = data.models;
  sound.download = data.download ?? null;
  sound.loaded = true;
  return true;
}

/** @param {Record<string, unknown>} changes */
export async function saveSound(changes) {
  const result = await api('/api/sound', changes);
  if (isOk(result.status)) sound.settings = result.data.settings;
  return result;
}

export async function getModels() {
  const result = await api('/api/sound/models', {});
  await loadSound();
  await pokeJobs();
  return result;
}

export async function removeModels() {
  const result = await api('/api/sound/models/remove', {});
  await loadSound();
  return result;
}

/** One album's analysis, for its Sound tab; error is the service's words where it couldn't be read. @param {number} library @param {string} folder
 *  @returns {Promise<{ sound: any, error: string }>} */
export async function albumSound(library, folder) {
  const { status, data } = await api(`/api/libraries/${library}/sound/album?${new URLSearchParams({ folder })}`);
  return { sound: isOk(status) ? data.sound : null, error: isOk(status) && typeof data.error === 'string' ? data.error : '' };
}

// The memory an album at work holds, most of it the models': measured in the image with 1 to 10
// at once, on tracks of the usual length; and with a track of 40 minutes, the longest analysed.
const HOLDS = 0.93;
const HOLDS_LONG = 2.4;
/** The memory albums analysed at the same time hold, in GB. @param {number} at */
export const holds = (at) => ({ all: HOLDS * at, each: HOLDS, long: HOLDS_LONG });
/** Its lanes as they count: past the processor's own cores two share one, and little is gained
 *  (4 to 7 at once on 6 cores: 18% faster). @param {number} at */
const lanes = (at) => (at <= sound.server.real ? at : sound.server.real + (at - sound.server.real) * 0.15);

// CPU seconds per track (Finding 011, a 4.4-minute track on one core): tempo and key, and
// with the models. Each album uses one core; outside its hours it waits.
const PER_TRACK = { plain: 4.0, models: 9.1 };

/**
 * About how long tracks take at these settings, as words; null while paused.
 * @param {number} tracks @param {typeof sound.settings} s @param {boolean} models
 */
export function duration(tracks, s, models) {
  if (s.when === 'paused') return null;
  const [fh, fm] = s.from.split(':').map(Number);
  const [uh, um] = s.until.split(':').map(Number);
  const open = s.when === 'between' ? ((uh * 60 + um - (fh * 60 + fm) + 1440) % 1440) / 1440 : 1;
  const hours = (tracks * PER_TRACK[models ? 'models' : 'plain']) / 3600 / Math.max(1, lanes(s.at)) / open;
  if (hours < 1) return 'less than an hour';
  if (hours < 36) return `about ${Math.round(hours)} ${Math.round(hours) === 1 ? 'hour' : 'hours'}`;
  return `about ${Math.round(hours / 24)} days`;
}
