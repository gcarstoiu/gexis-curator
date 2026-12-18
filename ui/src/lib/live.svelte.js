// SPDX-License-Identifier: GPL-3.0-or-later
// Whether the service's events reach the screens (events.svelte.js): while they do, the
// screens hear of changes at once and ask for them less often.

export const live = $state({ connected: false });

/** How long the screens wait between asks while nothing runs: longer while events arrive. */
export const idleWait = () => (live.connected ? 60000 : 20000);
