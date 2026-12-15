// SPDX-License-Identifier: GPL-3.0-or-later
// The one-line message at the bottom of the screen, as in the design's shell.

export const toast = $state({ text: '' });

/** @type {ReturnType<typeof setTimeout> | undefined} */
let timer;

/** Show a short message for 2.8 seconds, as the design does. @param {string} text */
export function say(text) {
  toast.text = text;
  clearTimeout(timer);
  timer = setTimeout(() => {
    toast.text = '';
  }, 2800);
}
