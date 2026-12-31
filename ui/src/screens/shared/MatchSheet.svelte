<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Identify, said before it starts (George, 16 December 2026): how many folders and why,
     which services, and roughly how long, from the service's plan. With folders, the ones
     chosen in Identify or Library (decision 0079). -->
<script>
  import { lasting } from '../../lib/lasting.js';
  import { onMount } from 'svelte';
  import { api, isOk } from '../../lib/api.js';
  import { startedOf } from '../../lib/jobNames.js';
  import { say, failed } from '../../lib/toast.svelte.js';
  import { matchNew, matchReasons } from '../../lib/matching.svelte.js';
  import { checkLibrary, checkSaid } from '../../lib/library.svelte.js';
  import ConfirmSheet from './ConfirmSheet.svelte';

  /** first: something that has to be done once Identify is confirmed, and not before; false: stop.
   *  also: what is said of how these folders are looked at, beside what Identify does anyway. */
  /** @type {{ library: number, close: () => void, folders?: string[] | null, started?: () => void, first?: (() => Promise<boolean>) | null, also?: string }} */
  let { library, close, folders = null, started, first = null, also = '' } = $props();

  /** @type {any} */
  let plan = $state(null);
  let lost = $state(false);
  async function read() {
    const { status, data } = await api(`/api/libraries/${library}/match/plan`, folders ? { folders } : undefined);
    if (isOk(status)) plan = data;
    lost = !isOk(status);
    return false;
  }
  onMount(() => void read());

  /** @param {number} n @param {string} one @param {string} [many] */
  const count = (n, one, many) => `${n} ${n === 1 ? one : (many ?? one + 's')}`;


  const sheet = $derived.by(() => {
    if (lost) return { title: 'Identify?', lines: ['Which folders to identify couldn’t be read.'], note: '', ready: true, confirm: 'Try again', go: read };
    if (!plan) return { title: 'Identify?', lines: ['Working out which folders to identify…'], note: '', ready: false };
    if (!plan.checked) {
      return {
        title: 'Check the library first',
        lines: ['Identify takes the folders a check finds, and this library hasn’t been checked yet.', 'A check only reads each file’s tags, covers and folder. It changes no file.'],
        note: '',
        ready: true,
        confirm: 'Check the library',
        go: checkFirst,
      };
    }
    if (plan.albums === 0) {
      return folders
        ? { title: 'Nothing to identify', lines: ['The folders chosen are being looked up or written now. Try again once that has finished.'], note: '', ready: false }
        : { title: 'Nothing to identify', lines: ['Every folder the check found is identified already. New or changed folders are taken next time.'], note: '', ready: false };
    }
    const why = matchReasons(plan.reasons);
    const sources = plan.sources.length > 1 ? `${plan.sources[0]}, then ${plan.sources.slice(1).join(' and ')} when it isn’t sure` : plan.sources[0];
    const where = plan.mirror ? `${sources} (your mirror)` : sources;
    const replaced = !folders || !plan.reasons.again ? '' : plan.reasons.again === plan.albums ? ' What was found for them before is replaced.' : ' What was found before for those identified again is replaced.';
    const pace = plan.seconds === null
      ? 'Your mirror sets the pace.'
      : `${lasting(plan.seconds).replace(/^./, (c) => c.toUpperCase())} ${plan.basis === 'last' ? 'at the pace of the last time' : 'at the public MusicBrainz’s pace, longer while it is busy'}.`;
    return {
      title: `Identify ${count(plan.albums, 'folder')}?`,
      lines: [
        `${why[0].toUpperCase()}${why.slice(1)}.`,
        plan.applies
          ? `Each is looked up on ${where}${plan.acoustid ? ', with fingerprints from AcoustID' : ''}. A release sure enough has its tags written as soon as identifying ends; the others wait in Identify for a release to be picked.${replaced}`
          : `Each is looked up on ${where}${plan.acoustid ? ', with fingerprints from AcoustID' : ''}. Nothing is written: what is found waits in Identify, for you to use a release.${replaced}`,
        ...(also ? [also] : []),
      ],
      note: `${pace} You can pause it on Jobs; it carries on after a restart.${plan.applies ? ' Each album written can be put back from its Changes, in Library.' : ''}`,
      ready: true,
      confirm: 'Identify',
      go: start,
    };
  });

  async function checkFirst() {
    const check = await checkLibrary();
    if (check) say(checkSaid(check));
  }

  async function start() {
    if (first && !(await first())) return;
    const result = await matchNew(folders);
    if (isOk(result.status)) say(`${startedOf(result.data.job)} · ${plan?.applies ? 'the matches found are written when it ends' : 'nothing is written until you use a release'} · progress in Jobs`);
    else failed(result, 'Identifying didn’t start');
    if (isOk(result.status)) started?.();
  }
</script>

<ConfirmSheet title={sheet.title} lines={sheet.lines} note={sheet.note} confirm={sheet.confirm ?? 'Identify'} ready={sheet.ready} go={sheet.go ?? start} {close} />
