<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Match new music, said before it starts (George, 16 December 2026): how many albums
     and why, which services, and roughly how long, from the service's plan. -->
<script>
  import { onMount } from 'svelte';
  import { api } from '../../lib/api.js';
  import { say } from '../../lib/toast.svelte.js';
  import { matchNew } from '../../lib/matching.svelte.js';
  import ConfirmSheet from './ConfirmSheet.svelte';

  /** @type {{ library: number, close: () => void }} */
  let { library, close } = $props();

  /** @type {any} */
  let plan = $state(null);
  onMount(async () => {
    const { status, data } = await api(`/api/libraries/${library}/match/plan`);
    if (status === 200) plan = data;
  });

  /** @param {number} n @param {string} one @param {string} [many] */
  const count = (n, one, many) => `${n} ${n === 1 ? one : (many ?? one + 's')}`;
  const WHY = /** @type {Record<string, string>} */ ({
    new: 'new',
    changed: 'changed since they were matched',
    failed: 'a busy service couldn’t finish',
    skipped: 'skipped in review',
  });

  /** @param {number} seconds */
  function duration(seconds) {
    if (seconds < 90) return 'a minute or so';
    const minutes = Math.round(seconds / 60);
    if (minutes < 60) return `${minutes} minutes`;
    const hours = Math.floor(minutes / 60);
    const rest = minutes % 60;
    return `${count(hours, 'hour')}${rest ? ` ${count(rest, 'minute')}` : ''}`;
  }

  const sheet = $derived.by(() => {
    if (!plan) return { title: 'Match new music?', lines: ['Working out which albums to match…'], note: '', ready: false };
    if (plan.albums === 0) {
      return { title: 'Nothing to match', lines: ['Every album is matched already. New, changed or skipped albums are matched next time.'], note: '', ready: false };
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
      title: `Match ${count(plan.albums, 'album')}?`,
      lines: [
        `${why[0].toUpperCase()}${why.slice(1)}.`,
        `Each is looked up on ${where}${plan.acoustid ? ', with fingerprints from AcoustID' : ''}. Nothing is written: sure matches wait in the preview, the others in review.`,
      ],
      note: `${pace} You can pause it on Jobs; it carries on after a restart.`,
      ready: true,
    };
  });

  async function start() {
    const status = await matchNew();
    say(status === 202 ? 'Matching started · nothing is written until you apply' : 'A match is already running');
  }
</script>

<ConfirmSheet title={sheet.title} lines={sheet.lines} note={sheet.note} confirm="Start matching" ready={sheet.ready} go={start} {close} />
