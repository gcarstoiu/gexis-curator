// SPDX-License-Identifier: GPL-3.0-or-later
// Mock data from design/screens/Start.dc.html.
export const STEPS = [['pw', 'Password'], ['lib', 'Library'], ['key', 'AcoustID'], ['check', 'First check']];
export const FOLDERS = [['/music', 'Mounted with write access · 9.5 GB'], ['/downloads', 'Mounted with write access · 2.1 GB'], ['/music-clean', 'Mounted with write access · empty']];
export const MODES = [['inplace', 'Clean in place', 'Changes the files themselves, after a preview. The undo record keeps what they had.'], ['copy', 'Build a clean copy', 'Leaves the originals untouched and writes a tidied copy into another folder. Needs room for both.']];
export const PLAYERS = ['Gexis Player', 'Lyrion', 'Jellyfin', 'Plex'];
export const KEYS = [['connect', 'Connect with AcoustID', 'Opens acoustid.org to approve. The key arrives by itself.', ''], ['paste', 'Paste a key', 'Copy it from acoustid.org after signing in.', ''], ['skip', 'Not now', 'Files with wrong or missing tags can’t be identified until a key is added.', 'cq-warn']];
