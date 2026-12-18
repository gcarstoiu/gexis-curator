<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Check the library, said before it starts (George, 16 December 2026): it only reads, and
     how much it reads again after an update. -->
<script>
  import { lib, current, latestCheck } from '../../lib/library.svelte.js';
  import ConfirmSheet from './ConfirmSheet.svelte';

  /** @type {{ go: () => Promise<void> | void, close: () => void }} */
  let { go, close } = $props();

  const library = $derived(current());
  const before = $derived(!!latestCheck()?.finished);
  // Files read before an update that keeps more about each file are read once more
  // (rc.10 findings).
  const stale = $derived(before ? (library?.counts?.stale ?? 0) : 0);
  const where = $derived(library?.folder ?? 'the library');
  // Finding 007: 100,000 files read in 59 seconds on R2D2's own disk.
  const lines = $derived(
    stale
      ? [`Reads ${stale === 1 ? 'one file' : `${stale.toLocaleString()} files`} in ${where} once more, as this version keeps more about each file, and what is new or changed since the last check; then writes the health report again. It changes no file.`]
      : before
        ? [`Reads what is new or changed in ${where} since the last check, then writes the health report again. It changes no file.`]
        : [`Reads the tags, covers and folder of every file in ${where} for the health report. It changes no file.`],
  );
  const note = $derived(before && !stale ? 'Usually a few seconds.' : 'About a minute for 100,000 files on a local disk; longer over the network.');
</script>

<ConfirmSheet title="Check the library?" {lines} {note} confirm="Check the library" {go} {close} />
