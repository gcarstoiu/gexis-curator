// SPDX-License-Identifier: GPL-3.0-or-later
// The sound analysis (Phase 16; decisions 0045 to 0047; SoundAnalysis.dc.html, canvas
// version 121): its settings, MTG's models, and each library's albums to analyse.
import { api } from './api.js';
import { current, pokeJobs } from './library.svelte.js';

export const sound = $state({
  loaded: false,
  /** @type {{ when: string, from: string, until: string, at: number, priority: string, sure: string }} */
  settings: { when: 'any', from: '01:00', until: '07:00', at: 1, priority: 'lowest', sure: 'sure' },
  server: { cores: 1, memory: /** @type {number | null} */ (null) },
  models: 'missing',
  /** How far the models' download has got, while it runs. */
  download: /** @type {{ files: number, of: number, bytes: number, total: number } | null} */ (null),
  /** For the library shown: albums an analysis would take, and the run in progress. */
  albums: /** @type {number | null} */ (null),
  job: /** @type {any} */ (null),
});

export async function loadSound() {
  const { status, data } = await api('/api/sound');
  if (status !== 200) return;
  sound.settings = data.settings;
  sound.server = data.server;
  sound.models = data.models;
  sound.download = data.download ?? null;
  sound.loaded = true;
}

/** @param {Record<string, unknown>} changes */
export async function saveSound(changes) {
  const { status, data } = await api('/api/sound', changes);
  if (status === 200) sound.settings = data.settings;
  return status;
}

export async function loadLibrarySound() {
  const library = current();
  if (!library) return;
  const { status, data } = await api(`/api/libraries/${library.id}/sound`);
  if (status !== 200) return;
  sound.albums = data.albums;
  sound.job = data.job;
  sound.models = data.models;
}

export async function analyse() {
  const library = current();
  const { status, data } = await api(`/api/libraries/${library?.id}/sound`, {});
  await loadLibrarySound();
  await pokeJobs();
  return { status, data };
}

export async function getModels() {
  const { status } = await api('/api/sound/models', {});
  await loadSound();
  await pokeJobs();
  return status;
}

export async function removeModels() {
  const { status } = await api('/api/sound/models/remove', {});
  await loadSound();
  return status;
}

/** One album's analysis, for its Sound tab. @param {number} library @param {string} folder */
export async function albumSound(library, folder) {
  const { status, data } = await api(`/api/libraries/${library}/sound/album?${new URLSearchParams({ folder })}`);
  return status === 200 ? data.sound : null;
}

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
  const hours = (tracks * PER_TRACK[models ? 'models' : 'plain']) / 3600 / Math.max(1, s.at) / open;
  if (hours < 1) return 'less than an hour';
  if (hours < 36) return `about ${Math.round(hours)} ${Math.round(hours) === 1 ? 'hour' : 'hours'}`;
  return `about ${Math.round(hours / 24)} days`;
}
