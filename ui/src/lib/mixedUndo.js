// SPDX-License-Identifier: GPL-3.0-or-later
// What an Undo in a mixed folder's "Copied" list asks the service to put back. A job can have
// written albums from many folders (Copy all in Identify), so the folder is always named: an
// Undo there never takes back another folder's albums.

/** The body of the Undo of a job, for one folder of it, or for one album of that folder.
 *  @param {string} folder the mixed folder
 *  @param {number} library where its albums were written
 *  @param {{ to: string | null } | null} [album] one of the folder's albums in that job; none: all of the folder's
 *  @returns {{ folder: string, album?: { library: number, folder: string } }} */
export function undoBody(folder, library, album = null) {
  return album?.to ? { folder, album: { library, folder: album.to } } : { folder };
}

/** What a job's Undo button says, by how many of this folder's albums it would take back.
 *  @param {number} n */
export const undoLabel = (n) => (n > 1 ? `Undo these ${n.toLocaleString('en-GB')}` : 'Undo');

/** What an Undo is of, to tell its buttons apart and to make one job of one: job/folder/album.
 *  @param {number} job @param {{ folder: string, album?: { library: number, folder: string } } | undefined} scope */
export const undoKey = (job, scope) => `${job}/${scope?.folder ?? ''}/${scope?.album?.folder ?? ''}`;
