// SPDX-License-Identifier: GPL-3.0-or-later
// The health report's Put together and Move aside write what their sheet showed at once
// (decision 0081): the moves the service set up for these folders, applied as one job,
// with Undo beside the message.
import { isOk } from '../../lib/api.js';
import { startedOf } from '../../lib/jobNames.js';
import { say, failed } from '../../lib/toast.svelte.js';
import { match, loadProposals } from '../../lib/matching.svelte.js';
import { loadAlbums } from '../../lib/albums.svelte.js';
import { applyAlbums, undoJob } from '../../lib/applying.svelte.js';
import { pokeJobs } from '../../lib/library.svelte.js';

/** @param {string[]} folders @param {string} doing */
export async function writeWaiting(folders, doing) {
  await loadProposals();
  const ids = match.proposals.filter((p) => p.state === 'edited' && folders.includes(p.folder)).map((p) => p.id);
  if (!ids.length) return;
  const result = await applyAlbums(ids);
  if (!isOk(result.status)) {
    failed(result, `${doing} didn’t start`);
    return;
  }
  const job = result.data.job?.id;
  const what = startedOf(result.data.job);
  await Promise.all([pokeJobs(), loadAlbums()]);
  say(`${what} · progress in Jobs`, job != null ? { label: 'Undo', go: () => undoJob(job).then((r) => (isOk(r.status) ? say(startedOf(r.data.job)) : failed(r, 'Nothing was undone'))) } : null);
}
