// SPDX-License-Identifier: GPL-3.0-or-later
// The one-line message at the bottom of the screen, as in the design's shell.

export const toast = $state({ text: '' });

/** @type {ReturnType<typeof setTimeout> | undefined} */
let timer;

/**
 * Show a message for 2.8 seconds, as the design does, and a longer one for longer: a second
 * more for every 20 characters past 50, at most 8 seconds (rc.11 findings).
 * @param {string} text
 */
export function say(text) {
  toast.text = text;
  clearTimeout(timer);
  timer = setTimeout(
    () => {
      toast.text = '';
    },
    Math.min(8000, 2800 + Math.max(0, text.length - 50) * 50),
  );
}
