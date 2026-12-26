// SPDX-License-Identifier: GPL-3.0-or-later
// Search in the pages' own lists, as the service searches titles and file names (albums.folded).

// Letters with a stroke or two in one, which aren't a letter and an accent: as they are typed
// where a keyboard has none.
const TYPED = /** @type {Record<string, string>} */ ({ ø: 'o', ł: 'l', đ: 'd', ð: 'd', ħ: 'h', ı: 'i', æ: 'ae', œ: 'oe', þ: 'th', ß: 'ss' });

/** A text to search in or for: whatever the case, and with or without its accents, which are
 *  stored in two ways that look the same. @param {string} text */
export const folded = (text) =>
  text
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .replace(/[øłđðħıæœþß]/g, (c) => TYPED[c]);
