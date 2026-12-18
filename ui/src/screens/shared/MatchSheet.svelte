<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Match new music, said before it starts (George, 16 December 2026): how many albums
     and why, which services, and roughly how long, from the service's plan. With folders,
     the albums chosen on the Library page, matched again (Phase 12). -->
<script>
  import { onMount } from 'svelte';
  import { api } from '../../lib/api.js';
  import { say, failed } from '../../lib/toast.svelte.js';
  import { matchNew } from '../../lib/matching.svelte.js';
  import { checkLibrary } from '../../lib/library.svelte.js';
  import ConfirmSheet from './ConfirmSheet.svelte';

  /** @type {{ library: number, close: () => void, folders?: string[] | null, started?: () => void }} */
  let { library, close, folders = null, started } = $props();

  /** @type {any} */
  let plan = $state(null);
  onMount(async () => {
    const { status, data } = await api(`/api/libraries/${library}/match/plan`, folders ? { folders } : undefined);
    if (status === 200) plan = data;
  });

  /** @param {number} n @param {string} one @param {string} [many] */
  const count = (n, one, many) => `${n} ${n === 1 ? one : (many ?? one + 's')}`;
  const WHY = /** @type {Record<string, string>} */ ({
    new: 'not matched before',
    changed: 'changed since they were matched',
    failed: 'a busy service couldn’t finish',
    skipped: 'skipped in review',
    again: 'chosen to match again',
  });

  /** @param {number} seconds */
  function duration(seconds) {
    if (seconds < 90) return 'a minute';
    const minutes = Math.round(seconds / 60);
    if (minutes < 60) return `${minutes} minutes`;
    const hours = Math.floor(minutes / 60);
    const rest = minutes % 60;
    return `${count(hours, 'hour')}${rest ? ` ${count(rest, 'minute')}` : ''}`;
  }

  const sheet = $derived.by(() => {
    if (!plan) return { title: 'Match new music?', lines: ['Working out which albums to match…'], note: '', ready: false };
    if (!plan.checked) {
      return {
        title: 'Check the library first',
        lines: ['Matching takes the albums a check finds, and this library hasn’t been checked yet.', 'A check only reads each file’s tags, covers and folder. It changes no file.'],
        note: '',
        ready: true,
        confirm: 'Check the library',
        go: checkFirst,
      };
    }
    if (plan.albums === 0) {
      return folders
        ? { title: 'Nothing to match', lines: ['The albums chosen are being looked up or written now. Try again once that has finished.'], note: '', ready: false }
        : { title: 'Nothing to match', lines: ['Every album the check found is matched already. New, changed or skipped albums are matched next time.'], note: '', ready: false };
    }
    const why = Object.entries(plan.reasons)
      .filter(([, n]) => /** @type {number} */ (n) > 0)
      .map(([reason, n]) => `${n} ${WHY[reason]}`)
      .join(', ');
    const sources = plan.sources.length > 1 ? `${plan.sources[0]}, then ${plan.sources.slice(1).join(' and ')} when it isn’t sure` : plan.sources[0];
    const where = plan.mirror ? `${sources} (your mirror)` : sources;
    const pace = plan.seconds === null
      ? 'Your mirror sets the pace.'
      : `About ${duration(plan.seconds)} ${plan.basis === 'last' ? 'at the pace of the last match' : 'at the public MusicBrainz’s pace, longer while it is busy'}.`;
    return {
      title: folders ? `Match ${count(plan.albums, 'album')} again?` : `Match ${count(plan.albums, 'album')}?`,
      lines: [
        `${why[0].toUpperCase()}${why.slice(1)}.`,
        plan.applies
          ? `Each is looked up on ${where}${plan.acoustid ? ', with fingerprints from AcoustID' : ''}. Sure matches are written as soon as matching ends, without a preview; the others wait in review.${folders ? ' What they wait with now is replaced.' : ''}`
          : `Each is looked up on ${where}${plan.acoustid ? ', with fingerprints from AcoustID' : ''}. Nothing is written: sure matches wait in the preview, the others in review.${folders ? ' What they wait with now is replaced.' : ''}`,
      ],
      note: `${pace} You can pause it on Jobs; it carries on after a restart.${plan.applies ? ' Each album written can be put back from Jobs.' : ''}`,
      ready: true,
      confirm: 'Start matching',
      go: start,
    };
  });

  async function checkFirst() {
    if (await checkLibrary()) say('Checking the library · it reads every file and changes nothing');
  }

  async function start() {
    const result = await matchNew(folders);
    if (result.status === 202) say(plan?.applies ? 'Matching started · sure matches are written when it ends' : 'Matching started · nothing is written until you apply');
    else failed(result, 'Matching didn’t start');
    if (result.status === 202) started?.();
  }
</script>

<ConfirmSheet title={sheet.title} lines={sheet.lines} note={sheet.note} confirm={sheet.confirm ?? 'Start matching'} ready={sheet.ready} go={sheet.go ?? start} {close} />
