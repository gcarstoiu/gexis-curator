// SPDX-License-Identifier: GPL-3.0-or-later
// Mock data from design/screens/Start.dc.html.
export const STEPS = [['pw', 'Password'], ['lib', 'Library'], ['key', 'AcoustID'], ['load', 'Load']];
export const FOLDERS = [['/music', 'Mounted with write access · 9.5 GB'], ['/downloads', 'Mounted with write access · 2.1 GB'], ['/music-clean', 'Mounted with write access · empty']];
export const MODES = [['inplace', 'Clean in place', 'Changes the files where they are, when you use a release or start an action. What each file had is kept for Undo.'], ['move', 'Move into another folder', 'Each identified album moves into another folder, named by the library’s pattern. What isn’t identified stays where it is.'], ['copy', 'Build a clean copy', 'Leaves the originals untouched, and works on a copy of each identified album in another folder. Needs room for both.']];
export const KEYS = [['connect', 'Connect with AcoustID', 'Opens acoustid.org to approve. The key arrives by itself.', ''], ['paste', 'Paste a key', 'Copy it from acoustid.org after signing in.', ''], ['skip', 'Not now', 'Files with wrong or missing tags can’t be identified until a key is added.', 'cq-warn']];
