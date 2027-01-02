// SPDX-License-Identifier: GPL-3.0-or-later
// Times and dates as every screen writes them: the 24-hour clock and the day's name in English,
// whatever the browser's own language. One place, so that no screen writes them another way.

const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
const DAYS = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];
const two = (/** @type {number} */ n) => String(n).padStart(2, '0');
/** @param {Date | string | number} at */
const dateOfAt = (at) => (at instanceof Date ? at : new Date(at));

/** A time of day as 11:42. @param {Date | string | number} at */
export const clockTime = (at) => {
  const d = dateOfAt(at);
  return `${two(d.getHours())}:${two(d.getMinutes())}`;
};

/** A time of day to the second, as 11:42:07. @param {Date | string | number} at */
export const clockSeconds = (at) => `${clockTime(at)}:${two(dateOfAt(at).getSeconds())}`;

/** A day as 2 January, and with the year, 2 January 2026, where asked and it isn't this year.
 *  @param {Date | string | number} at @param {boolean} [yearIfOld] */
export const dayText = (at, yearIfOld = false) => {
  const d = dateOfAt(at);
  const year = yearIfOld && d.getFullYear() !== new Date().getFullYear() ? ` ${d.getFullYear()}` : '';
  return `${d.getDate()} ${MONTHS[d.getMonth()]}${year}`;
};

/** A day and a time, as 2 January, 11:42. @param {Date | string | number} at */
export const dayAndTime = (at) => `${dayText(at)}, ${clockTime(at)}`;

/** A day's weekday, as Saturday. @param {Date | string | number} at */
export const weekdayText = (at) => DAYS[dateOfAt(at).getDay()];
