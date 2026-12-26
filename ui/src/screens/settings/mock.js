// SPDX-License-Identifier: GPL-3.0-or-later
// Mock data of design/screens/Settings.dc.html, values unchanged.

export const TABS = [
  ['libraries', 'Libraries'],
  ['profiles', 'Profiles'],
  ['sound', 'Sound'],
  ['keys', 'Services and keys'],
  ['undo', 'Undo'],
  ['account', 'Access'],
  ['diagnostics', 'Diagnostics'],
];

// What a match that is sure enough does (K-Sure.dc.html): id, title, what it means, and
// the Settings row's value and note while it is chosen.
export const SURE = [
  ['preview', 'Wait for Use', 'Shown in Identify, the folder beside the release, before anything is written. Use writes its tags.', 'Chosen without asking, and written only when you use them in Identify.'],
  ['apply', 'Write when identifying ends', 'Their tags are written without being shown first. A wrong release is written before anyone sees it; each album can still be put back from its Changes, in Library.', 'Their tags are written as soon as identifying ends. Each album can be put back from its Changes, in Library.'],
];

// Same new folder (decision 0075), as the whole-app prototype words it: id, title, what it does.
export const SAME = [
  ['leave', 'Leave one where it is', 'The better copy is used: lossless first, then the higher bit rate. The other keeps its folder, names and tags.'],
  ['apart', 'Keep them apart', 'The second copy gets a folder of its own, named after its format, such as 2012 - Paper Lanterns (MP3).'],
  ['wait', 'Wait for you', 'Neither is used until you choose what happens to the two; both wait in Identify.'],
  ['together', 'Put them together', 'Both go into one folder, and players show every track twice.'],
];

// The topics whose sources come in an order the user sets (K-SourceOrder.dc.html, canvas
// version 103; decision 0044): id, title, where it goes.
export const TOPICS = [
  ['picture', 'Artist picture', 'Saved as folder.jpg and artist.jpg in the artist’s folder.'],
  ['background', 'Artist background', 'Saved as fanart.jpg, for Jellyfin and Plex.'],
  ['biography', 'Biography', 'Written into artist.nfo, for Jellyfin and Lyrion’s artist information.'],
  ['cover', 'Album cover', 'Embedded, and saved as cover.jpg in the album’s folder, by Covers in Library.'],
];
/** @type {Record<string, string>} */
export const SOURCE_NAMES = { fanart: 'fanart.tv', theaudiodb: 'TheAudioDB', commons: 'Wikimedia Commons', wikipedia: 'Wikipedia', caa: 'Cover Art Archive' };

// The sound analysis's choices (SoundAnalysis.dc.html, canvas version 121; decision 0047):
// id, title, what it means.
export const WHEN = [
  ['any', 'Any time', 'As soon as you start an analysis, until it is done.'],
  ['between', 'Between', 'Every day; it stops at the end and carries on the next time.'],
  ['paused', 'Paused', 'Nothing is analysed until you choose again.'],
];
export const PRIORITY = [
  ['lowest', 'Lowest', 'Every other program on the server comes first, so playing and transcoding aren’t slowed.'],
  ['normal', 'Normal', 'As important as everything else: faster, and the server is busier while it runs.'],
];
export const LEVELS = [
  ['sure', 'Sure', 'Only values the analysis is confident about are written; the others are shown in grey and not written.'],
  ['fairly', 'Fairly sure', 'More values are written, and more of them may be wrong.'],
  ['any', 'Every value', 'Everything found is written, including values that are likely to be wrong.'],
];

