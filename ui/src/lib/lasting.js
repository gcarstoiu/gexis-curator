// SPDX-License-Identifier: GPL-3.0-or-later
// How long something takes, in words, rounded one way on every screen: under a minute, then
// minutes up to an hour and a half, then hours, then days.

/** @param {number} n @param {string} one */
const counted = (n, one) => `${n} ${n === 1 ? one : `${one}s`}`;

/** @param {number} seconds */
export function lasting(seconds) {
  if (seconds < 60) return 'less than a minute';
  const minutes = Math.round(seconds / 60);
  if (minutes < 90) return `about ${counted(minutes, 'minute')}`;
  const hours = Math.round(minutes / 60);
  return hours < 36 ? `about ${counted(hours, 'hour')}` : `about ${counted(Math.round(hours / 24), 'day')}`;
}
