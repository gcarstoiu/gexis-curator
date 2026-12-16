// SPDX-License-Identifier: GPL-3.0-or-later
// Mock data of design/screens/Settings.dc.html, values unchanged.

export const TABS = [
  ['libraries', 'Libraries'],
  ['matching', 'Matching'],
  ['keys', 'Services and keys'],
  ['undo', 'Undo'],
  ['account', 'Access'],
];

// What a match that is sure enough does (K-Sure.dc.html): id, title, what it means, and
// the Settings row's value and note while it is chosen.
export const SURE = [
  ['preview', 'Wait in the preview', 'Shown with every other change before anything is written. One action applies them all.', 'Chosen without asking, and written only when you apply the preview.'],
  ['apply', 'Apply when matching ends', 'Written without being shown first. A wrong release is written before anyone sees it; each album can still be put back from Jobs.', 'Written without a preview as soon as a match ends. Each album can be put back from Jobs.'],
];
