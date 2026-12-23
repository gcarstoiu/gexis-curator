// SPDX-License-Identifier: GPL-3.0-or-later
// Library profiles (decision 0070): how a library's files are written and what is looked up
// for them, shared by the libraries that use one. Settings → Profiles changes them; every
// other screen reads the profile of the library it shows.
import { api, isOk } from './api.js';
import { current, loadLibraries } from './library.svelte.js';

/**
 * @typedef {{ id: string, on: boolean }} Source
 * @typedef {{ id: number, name: string, players: string[], favour: string | null,
 *   template: string | null, id3: string | null, threshold: number, sure: 'preview' | 'apply', same?: string, lyrics: boolean,
 *   sound_sure: string, sources: Record<string, Source[]>,
 *   release_types: { types: string[], extras: string[], unofficial: boolean },
 *   libraries: { id: number, name: string, copy_to: string | null, set_by: number | null }[] }} Profile
 */

export const profiles = $state({
  loaded: false,
  /** @type {Profile[]} */
  list: [],
});

export async function loadProfiles() {
  const { status, data } = await api('/api/profiles');
  if (isOk(status)) profiles.list = data.profiles;
  profiles.loaded = true;
}

/** The profile of the library every page shows. */
export function currentProfile() {
  const id = current()?.profile?.id;
  return id == null ? null : (profiles.list.find((p) => p.id === id) ?? null);
}

/** A profile's id as a query, for the settings it holds: '' when there is none. @param {number | null | undefined} id */
export const profileQuery = (id) => (id == null ? '' : `?profile=${id}`);

/**
 * Change something a profile holds, then read the profiles again.
 * @param {string} path the route, with ?profile= where the setting is a shared route's
 * @param {object} body
 */
export async function changeProfile(path, body) {
  const result = await api(path, body);
  if (isOk(result.status)) await loadProfiles();
  return result;
}

/** The profile a library uses. @param {number} library @param {number} profile */
export async function chooseProfile(library, profile) {
  const result = await api(`/api/libraries/${library}/profile`, { profile });
  if (isOk(result.status)) await Promise.all([loadProfiles(), loadLibraries()]);
  return result;
}

/** A new profile, as a copy of another. @param {string} name @param {number} from */
export async function makeProfile(name, from) {
  return changeProfile('/api/profiles', { name, from });
}

/** @param {Profile} profile @param {string} name */
export async function renameProfile(profile, name) {
  const result = await changeProfile(`/api/profiles/${profile.id}/name`, { name });
  if (isOk(result.status)) await loadLibraries();
  return result;
}

/** A profile; the libraries that use it get another one with it. @param {Profile} profile @param {number | null} instead */
export async function removeProfile(profile, instead) {
  const result = await changeProfile(`/api/profiles/${profile.id}/remove`, instead === null ? {} : { instead });
  if (isOk(result.status) && instead !== null) await loadLibraries();
  return result;
}
