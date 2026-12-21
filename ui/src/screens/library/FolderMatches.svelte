<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Library → Folders and matches, as the whole-app prototype draws it (design/screens/
     Proto.dc.html, canvas version 201; layout b, decision 0073): one row per album, read
     left to right: its folder on disk, how close the match is, the release, and where its
     files go. A row that isn't plainly sure says why, with its choices. Opened, it lists
     the releases the match found, best first, to pick another, then each track beside its
     file, and the files that fit no track, which stay where they are (decision 0072). -->
<script>
  import { untrack } from 'svelte';
  import { say, failed } from '../../lib/toast.svelte.js';
  import { isOk } from '../../lib/api.js';
  import { folders, loadFolders, undoPick, discsApart, leaveTracks, asOne, choosePair } from '../../lib/folders.svelte.js';
  import { go } from '../../lib/router.svelte.js';
  import { settingsView } from '../../lib/library.svelte.js';
  import { match, loadDetail, pickRelease, region, differs, score, needed } from '../../lib/matching.svelte.js';
  import { TEMPLATE, pathFor } from '../../lib/names.js';

  /** @typedef {import('../../lib/folders.svelte.js').FolderRow} FolderRow */

  /** @type {{ library: { id: number, name: string, template?: string | null, mode?: string }, only: Set<string> | null,
   *   focus: string | null, openReview: (pid: number) => void, openPreview: (pid: number) => void, matchNew: () => void,
   *   matchFolders: (folders: string[]) => void }} */
  let { library, only, focus, openReview, openPreview, matchNew, matchFolders } = $props();

  const MB = 'MusicBrainz';
  // Within this of the best, a candidate is as close as it (0069).
  const TIE = 0.002;
  // Each state's colour, words and icon: the prototype's.
  const ST = /** @type {Record<string, [string, string, string]>} */ ({
    sure: ['#7ed6bc', 'Sure', 'sure'],
    picked: ['#7ed6bc', 'Picked by you', 'sure'],
    joined: ['#9fb4e8', 'Discs joined', 'joined'],
    split: ['#c8a2d8', 'In two folders', 'split'],
    mixed: ['#e79ac6', 'Two albums in one folder', 'mixed'],
    clash: ['#f2a48f', 'Same new folder', 'clash'],
    left: ['#93a3ad', 'Left as it is', 'tidy'],
    edited: ['#7ed6bc', 'Edited by you', 'sure'],
    unsure: ['#e0a758', 'To review', 'unsure'],
    none: ['#b0bcc4', 'No match', 'none'],
    failed: ['#f2a48f', 'Look-up failed', 'unsure'],
    skipped: ['#b0bcc4', 'Skipped', 'none'],
    working: ['#8fc4d8', 'Looking up', 'new'],
    busy: ['#8fc4d8', 'Being written', 'new'],
    new: ['#8fc4d8', 'Not identified', 'new'],
    tidy: ['#93a3ad', 'Tidy', 'tidy'],
  });
  const ICONS = /** @type {Record<string, string>} */ ({
    sure: '<circle cx="12" cy="12" r="8.5"/><path d="M8 12.3l2.6 2.6L16.2 9"/>',
    joined: '<path d="M4 6.5h4.5l4 5.5h7.5"/><path d="M4 17.5h4.5l4-5.5"/><path d="M17 9l3 3-3 3"/>',
    split: '<path d="M3 8a2 2 0 0 1 2-2h3l1.5 1.5H10V18H5a2 2 0 0 1-2-2z"/><path d="M14 7.5h1.5L17 6h2a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2h-5z"/>',
    mixed: '<path d="M3.5 7.5a2 2 0 0 1 2-2h4l2 2h7a2 2 0 0 1 2 2V17a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2z"/><circle cx="9.3" cy="13.4" r="2.3"/><circle cx="15.2" cy="13.4" r="2.3"/>',
    clash: '<path d="M3.5 7.5a2 2 0 0 1 2-2h4l2 2h7a2 2 0 0 1 2 2V17a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2z"/><path d="M12 10.3v3.2"/><path d="M12 16.2v.1"/>',
    unsure: '<path d="M4.5 18.5V6.5a2 2 0 0 1 2-2h11a2 2 0 0 1 2 2V14a2 2 0 0 1-2 2h-9z"/><path d="M10 8.8a2 2 0 1 1 2.8 1.8c-.5.3-.8.7-.8 1.2"/><path d="M12 13.6v.1"/>',
    none: '<circle cx="12" cy="12" r="8.5"/><path d="M6.2 6.2l11.6 11.6"/>',
    new: '<circle cx="12" cy="12" r="8.5" stroke-dasharray="2.6 3"/>',
    tidy: '<path d="M3.5 7.5a2 2 0 0 1 2-2h4l2 2h7a2 2 0 0 1 2 2V17a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2z"/><path d="M9 13.2l2 2 4-4"/>',
    folder: '<path d="M3.5 7.5a2 2 0 0 1 2-2h4l2 2h7a2 2 0 0 1 2 2V17a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2z"/>',
    disc: '<circle cx="12" cy="12" r="8.5"/><circle cx="12" cy="12" r="2.5"/>',
    arrow: '<path d="M4 12h15"/><path d="M14 7l5 5-5 5"/>',
  });
  const LEVELS = ['', 'Very poor match', 'Poor match', 'Fair match', 'Close match', 'Exact match'];

  /** @param {number} n @param {string} one @param {string} [many] */
  const count = (n, one, many) => `${n} ${n === 1 ? one : (many ?? one + 's')}`;
  /** @param {string[]} names */
  const listed = (names) => (names.length <= 2 ? names.join(' and ') : `${names.slice(0, -1).join(', ')} and ${names[names.length - 1]}`);
  /** @param {string} path */
  const leaf = (path) => path.split('/').pop() || library.name;
  /** @param {string} path */
  const parent = (path) => (path.includes('/') ? path.slice(0, path.lastIndexOf('/')) : library.name);

  /** What a row shows, from its proposal's state. @param {FolderRow} r */
  function stateOf(r) {
    if (r.state === 'new') return 'new';
    if (r.state === 'review') return r.release ? 'unsure' : 'none';
    if (r.state === 'empty') return 'none';
    if (r.state === 'left') return 'left';
    if (r.state === 'up to date' || r.state === 'applied') return 'tidy';
    if (r.state === 'editing' || r.state === 'applying') return 'busy';
    return ST[r.state] ? r.state : 'none';
  }

  /** Why an album waits in Review, from what its best fit says. @param {FolderRow} r */
  function why(r) {
    const c = r.release;
    if (!c) return '';
    const parts = [`The best fit scores ${score(c.distance)}%; sure enough is ${needed(folders.threshold)}% or more.`];
    const elsewhere = (c.source ?? MB) !== MB;
    if (!elsewhere && c.acoustid?.files && c.acoustid.agree < c.acoustid.files) parts.push(`Fingerprints disagree on ${count(c.acoustid.files - c.acoustid.agree, 'file')}.`);
    if (c.missing_tracks) parts.push(`${c.missing_tracks} of its tracks ${c.missing_tracks === 1 ? 'has' : 'have'} no file.`);
    if (r.extra.length) parts.push(`${listed(r.extra)} ${r.extra.length === 1 ? 'fits' : 'fit'} no track of it.`);
    return parts.join(' ');
  }

  // Rows as the list shows them.
  const rows = $derived(
    folders.rows
      .filter((r) => !only || only.has(r.folder) || r.pieces.some((p) => only.has(p)))
      .map((r) => {
        const joined = r.pieces.length > 1;
        // Its tracks in other albums' folders, and other albums' tracks in its own (0078).
        const away = [...new Set(r.pulls.map((p) => p.folder))];
        const given = r.gives.length ? r.gives.map((g) => g.file) : [];
        const stays = r.extra.filter((name) => !given.includes(name));
        const two = r.parts.length > 0;
        // Copies of one release bound for one folder (decision 0075).
        const pair = r.pair && !['tidy', 'busy', 'working'].includes(stateOf(r)) ? r.pair : null;
        const st =
          pair ? 'clash'
          : two && stateOf(r) === 'sure' ? 'mixed'
          : away.length && ['sure', 'picked'].includes(stateOf(r)) ? (stateOf(r) === 'picked' ? 'picked' : 'split')
          : joined && stateOf(r) === 'sure' && !stays.length ? 'joined'
          : stateOf(r);
        const c = r.release;
        const mine = st === 'picked';
        const shownScore = c && !['none', 'new'].includes(st) ? score(c.distance) : null;
        const tracks = c?.tracks ? `${r.mapped} of ${mine ? 'its ' : ''}${c.tracks} tracks` : '';
        // An album tidy, or edited by hand, may have no release to show: its own tags then.
        const own = !c && ['tidy', 'edited', 'busy'].includes(st);
        const line =
          st === 'none' ? 'by its tags or by its sound'
          : st === 'new' ? 'Not looked up yet'
          : own ? [r.artist, r.year ?? '', st === 'edited' ? 'edited by you' : count(r.files, 'track')].filter(Boolean).join(' · ')
          : !c ? ''
          : [mine ? 'Your pick' : '', c.artist, c.year ?? '', mine ? region(c.country) : '', joined ? `${r.pieces.length} discs` : '', tracks, joined ? `from ${r.pieces.length} folders` : ''].filter(Boolean).join(' · ');
        const pairStays = !!pair && (r.state === 'left' || pair.how === 'wait');
        const goes = (['sure', 'joined', 'split', 'mixed', 'picked', 'edited', 'busy', 'working'].includes(st) || (st === 'clash' && !pairStays)) && r.to.length;
        const to =
          st === 'tidy' ? 'Already there'
          : goes && st !== 'working' ? r.to[0]
          : st === 'clash' && pair?.how === 'wait' ? 'Stays where it is until you choose'
          : st === 'unsure' ? 'Stays where it is until you review it'
          : st === 'new' ? 'Stays where it is until it is identified'
          : st === 'failed' ? 'Stays where it is until it is looked up'
          : st === 'working' ? 'Stays where it is until the release is found'
          : 'Stays where it is';
        /** @type {{ label: string, cls: string, go: () => void }[]} */
        let acts = [];
        let note = '';
        let label = ST[st][1];
        if (st === 'clash' && pair) {
          const other = listed(pair.with.map(leaf));
          const lossless = (/** @type {string[]} */ f) => f.length > 0 && f.every((x) => ['FLAC', 'ALAC', 'WAV', 'AIFF', 'APE', 'WV', 'DSF'].includes(x.toUpperCase()));
          const theirs = folders.rows.find((x) => x.folder === pair.with[0])?.formats ?? [];
          const why = lossless(r.formats) && !lossless(theirs) ? ', as it is lossless' : '';
          const says = /** @type {Record<string, string>} */ ({
            wait: `${other} matched the same release, so both would be renamed into one folder. Same new folder is set to Wait for you: choose what happens to the two.`,
            leave: pair.best
              ? `${other} matched the same release too. Only this copy moves${why}; the other stays where it is.`
              : `${other}${lossless(theirs) && !lossless(r.formats) ? ', a lossless copy,' : ''} matched the same release. That copy moves; this one stays where it is, with its names and tags.`,
            apart: pair.best ? `${other} matched the same release too, so it gets a folder of its own.` : `${other} matched the same release too, so this copy gets a folder of its own, named after its format.`,
            together: `${other} matched the same release too. Both go into this folder, with every track twice.`,
          });
          note = says[pair.how] ?? says.leave;
          if (pair.how === 'wait') {
            acts = [
              { label: 'Leave one where it is', cls: 'cq-btn--primary', go: () => pairChoice(/** @type {number} */ (r.proposal), 'leave') },
              { label: 'Keep them apart', cls: 'cq-btn--quiet', go: () => pairChoice(/** @type {number} */ (r.proposal), 'apart') },
              { label: 'Put them together', cls: 'cq-btn--quiet', go: () => pairChoice(/** @type {number} */ (r.proposal), 'together') },
            ];
          } else if (pair.mode === 'wait' && r.chose) {
            note += ' You chose this for the two.';
            acts = [{ label: 'Undo', cls: 'cq-btn--quiet', go: () => pairChoice(/** @type {number} */ (r.proposal), 'wait') }];
          } else {
            note += ' That’s how Same new folder is set, in Settings → Profiles.';
            acts = [{ label: 'Change in Settings', cls: 'cq-btn--quiet', go: () => ((settingsView.tab = 'profiles'), go('settings')) }];
          }
        } else if (st === 'mixed') {
          const first = `${r.mapped} files are ${c?.title ?? 'one album'}`;
          const others = r.parts.map((p) => `${p.mapped} ${p.mapped === 1 ? 'is' : 'are'} ${p.release.title}`);
          note = `This folder holds ${r.parts.length + 1} albums: ${listed([first, ...others])}, ${r.whole ? 'though, as you chose, it is one album once it is matched again' : 'so each goes to its own folder'}.${stays.length ? ` ${listed(stays)} ${stays.length === 1 ? 'fits' : 'fit'} neither and ${stays.length === 1 ? 'stays' : 'stay'} here.` : ''}`;
          if (!r.whole) acts = [{ label: 'Match as one album', cls: 'cq-btn--quiet', go: () => one(r.folder, true) }];
        } else if (st === 'split' && r.leave) {
          note = `${tracksOf(r.pulls)} ${r.pulls.length === 1 ? 'is' : 'are'} in ${listed(away)}, among another album’s files. As you chose, ${r.pulls.length === 1 ? 'it stays' : 'they stay'} there once the album is matched again.`;
        } else if (st === 'split') {
          note = `${tracksOf(r.pulls)} ${r.pulls.length === 1 ? 'is' : 'are'} in ${listed(away)}, among another album’s files. ${r.pulls.length === 1 ? 'It comes' : 'They come'} here too, so the whole album ends up in one folder.`;
          acts = [{ label: 'Leave them there', cls: 'cq-btn--quiet', go: () => leave(r.folder, true) }];
        } else if (st === 'joined') {
          note = `${listed(r.pieces.map(leaf))} hold the discs of one release, so they are matched as one album and end up in one folder.`;
        } else if (['sure', 'picked'].includes(st) && r.gives.length) {
          const to = r.gives[0];
          label = `${count(r.gives.length, 'file')} of ${to.title}`;
          const leftHere = folders.rows.find((x) => x.folder === to.to)?.leave;
          const then = leftHere
            ? `As you chose, ${r.gives.length === 1 ? 'it stays' : 'they stay'} here once ${to.title} is matched again.`
            : `${r.gives.length === 1 ? 'It goes' : 'They go'} to ${to.title}’s folder when ${to.title} is applied.`;
          note = `Its folder also holds ${tracksOf(r.gives).toLowerCase()} of ${to.title}. ${then}${stays.length ? ` ${listed(stays)} ${stays.length === 1 ? 'fits' : 'fit'} no track and ${stays.length === 1 ? 'stays' : 'stay'} where ${stays.length === 1 ? 'it is' : 'they are'}.` : ''}`;
          acts = leftHere ? [] : [{ label: 'Leave them here', cls: 'cq-btn--quiet', go: () => leave(to.to, true) }];
        } else if (st === 'sure' && r.extra.length) {
          label = `${count(r.extra.length, 'file')} ${r.extra.length === 1 ? 'stays' : 'stay'} here`;
          note = `${listed(r.extra)} ${r.extra.length === 1 ? 'fits' : 'fit'} no track of the release; ${r.extra.length === 1 ? 'it stays' : 'they stay'} where ${r.extra.length === 1 ? 'it is' : 'they are'} when the album moves.`;
        } else if (st === 'picked' && c) {
          note = `You picked ${c.title}${c.country ? `, ${region(c.country)}` : ''}${c.year ? ` ${c.year}` : ''}. When you apply, its tags follow this release and its files go to ${r.to[0] ?? r.folder}.${r.extra.length ? ` ${listed(r.extra)} still ${r.extra.length === 1 ? 'stays where it is' : 'stay where they are'}.` : ''}`;
          if (r.undo && r.proposal !== null) acts = [{ label: 'Undo', cls: 'cq-btn--quiet', go: () => undo(/** @type {number} */ (r.proposal)) }];
        } else if (st === 'edited') {
          note = 'Your edits wait in the preview.';
          acts = [{ label: 'Open the preview', cls: 'cq-btn--primary', go: () => openPreview(/** @type {number} */ (r.proposal)) }];
        } else if (st === 'unsure') {
          note = `${why(r)} It waits for you in Review.`;
          acts = [{ label: 'Open in Review', cls: 'cq-btn--primary', go: () => openReview(/** @type {number} */ (r.proposal)) }];
        } else if (st === 'none') {
          note = r.state === 'empty' ? 'None of its files can be matched: they can’t be read, or are left as they are.' : 'Nothing on MusicBrainz looks like it, by its tags or by its sound. It waits for you in Review.';
          if (r.state === 'review') acts = [{ label: 'Open in Review', cls: 'cq-btn--primary', go: () => openReview(/** @type {number} */ (r.proposal)) }];
        } else if (st === 'new') {
          note = 'Not matched yet. Match new music looks it up, with the other albums added since the last match.';
          acts = [{ label: 'Match new music', cls: 'cq-btn--primary', go: matchNew }];
        } else if (st === 'failed') {
          note = `The last look-up failed${r.error ? `: ${r.error.replace(/\.$/, '')}` : ''}. It is tried again in the next match.`;
        } else if (st === 'skipped') {
          note = 'Skipped in Review. The next match asks about it again.';
        } else if (st === 'working') {
          note = 'The release you picked is being looked up.';
        } else if (st === 'busy') {
          note = r.state === 'applying' ? 'It is being written now.' : 'Its edit is being worked out.';
        }
        // Disc folders (decision 0076): matched each on its own, or joined again.
        const free = !['working', 'busy', 'tidy'].includes(st);
        if (joined && free) {
          acts = [...acts, { label: 'Match each folder on its own', cls: 'cq-btn--quiet', go: () => apart(r.folder, true) }];
          if (!note) note = `${listed(r.pieces.map(leaf))} hold the discs of one release, so they are matched as one album.`;
        }
        if (r.whole && free) {
          acts = [...acts, { label: 'Split into two albums', cls: 'cq-btn--quiet', go: () => one(r.folder, false) }];
          if (st !== 'mixed') note = `${note ? note + ' ' : ''}As you chose, it is matched as one album.`;
        }
        if (r.leave && free) {
          acts = [...acts, { label: 'Move them here', cls: 'cq-btn--quiet', go: () => leave(r.folder, false) }];
          if (st !== 'split') note = `${note ? note + ' ' : ''}As you chose, its tracks in other albums’ folders stay where they are.`;
        }
        if (r.apart && free && !joined) {
          acts = [...acts, { label: 'Join the discs again', cls: 'cq-btn--quiet', go: () => apart(/** @type {string} */ (r.apart), false) }];
          note = `${note ? note + ' ' : ''}As you chose, it is an album of its own, though it holds one disc of the album in ${leaf(r.apart)}.`;
        }
        return {
          r,
          st,
          color: ST[st][0],
          icon: ST[st][2],
          label,
          note,
          acts,
          needs: !!note,
          lines: [
            {
              scoreText: shownScore === null ? '—' : `${shownScore}%`,
              pct: shownScore ?? 0,
              title: st === 'none' ? 'No release found' : st === 'new' ? 'Not identified yet' : (c?.title ?? (own ? r.title || leaf(r.folder) : 'No release found')),
              line: two && c ? [c.artist, c.year ?? '', `${r.mapped} of ${c.tracks} tracks`].filter(Boolean).join(' · ') : line,
              to,
              destCls: goes && st !== 'working' ? '' : 'fm-stay',
            },
            // The other albums of a folder holding two (decision 0077).
            ...r.parts.map((p) => ({
              scoreText: `${score(p.release.distance)}%`,
              pct: score(p.release.distance),
              title: p.release.title,
              line: [p.release.artist, p.release.year ?? '', `${p.mapped} of ${p.release.tracks} tracks`].filter(Boolean).join(' · '),
              to: p.to[0] ?? 'Stays where it is',
              destCls: p.to.length ? '' : 'fm-stay',
            })),
          ],
          folders: [
            ...(joined
              ? r.pieces.map((p, i) => ({ name: `${leaf(r.folder)}/${leaf(p)}`, parent: parent(r.folder), says: count(r.piece_files[i] ?? 0, 'file') }))
              : [{ name: leaf(r.folder), parent: parent(r.folder), says: count(r.files, 'file') + (r.gives.length ? ` · ${r.gives.length} of ${r.gives[0].title}` : '') }]),
            ...away.map((f) => {
              const n = r.pulls.filter((p) => p.folder === f).length;
              const there = folders.rows.find((x) => x.folder === f);
              return { name: leaf(f), parent: parent(f), says: there ? `${n} of its ${count(there.files, 'file')}` : count(n, 'file') };
            }),
          ],
          open: openFolder === r.folder,
        };
      }),
  );

  // The states the chips filter by: those some row has, in the prototype's order.
  let filter = $state('');
  const counts = $derived.by(() => {
    /** @type {Record<string, number>} */
    const out = {};
    for (const x of rows) out[x.st] = (out[x.st] ?? 0) + 1;
    return out;
  });
  const on = $derived(filter && counts[filter] ? filter : '');
  const legend = $derived(Object.keys(ST).filter((st) => counts[st]));
  const listedRows = $derived(rows.filter((x) => !on || x.st === on));
  const folderCount = $derived(new Set(rows.map((x) => x.r.folder)).size);

  // The row open, its detail and the candidate in view.
  let openFolder = $state(/** @type {string | null} */ (null));
  /** @type {Record<string, number>} */
  let viewing = $state({});
  $effect(() => {
    // Opened from the album's panel (Its folder and match).
    if (focus) untrack(() => toggle(focus, true));
  });

  /** @param {string} folder @param {boolean} [stay] */
  function toggle(folder, stay = false) {
    if (openFolder === folder && !stay) {
      openFolder = null;
      return;
    }
    openFolder = folder;
    const r = folders.rows.find((x) => x.folder === folder);
    if (r?.proposal != null) loadDetail(r.proposal);
    if (stay) requestAnimationFrame(() => document.getElementById(rowId(folder))?.scrollIntoView({ block: 'start', behavior: 'smooth' }));
  }
  /** @param {string} folder */
  const rowId = (folder) => `fm-${[...folder].reduce((h, ch) => (h * 31 + ch.charCodeAt(0)) >>> 0, 7).toString(36)}`;

  /** The tracks named in a note: Track 4, or Tracks 4 and 9. @param {{ track: number | null }[]} list */
  const tracksOf = (list) => {
    const numbers = list.map((x) => x.track).filter((n) => n != null).map(String);
    return numbers.length ? `${numbers.length === 1 ? 'Track' : 'Tracks'} ${listed(numbers)}` : count(list.length, 'track');
  };

  /** What happens to two copies bound for one folder (0075). @param {number} pid @param {string} how */
  async function pairChoice(pid, how) {
    const result = await choosePair(pid, how);
    if (!isOk(result.status)) {
      failed(result, 'That wasn’t kept');
      return;
    }
    say(how === 'wait' ? 'Undone · both wait in Review for you to choose' : 'Chosen for the two · Library → Folders says where each goes');
  }

  /** A folder holding two albums matched as one, or split again (0077); the match sheet
   *  then says what matching it takes. @param {string} folder @param {boolean} on */
  async function one(folder, on) {
    const result = await asOne(folder, on);
    if (!isOk(result.status)) {
      failed(result, 'That wasn’t kept');
      return;
    }
    say(on ? 'It is one album from its next match · match it again to see what it is' : 'Its albums are split from its next match · match it again to see them');
    matchFolders(result.data.folders);
  }

  /** An album's tracks in other folders left where they are, or gathered again (0078); the
   *  match sheet then says what matching it takes. @param {string} folder @param {boolean} on */
  async function leave(folder, on) {
    const result = await leaveTracks(folder, on);
    if (!isOk(result.status)) {
      failed(result, 'That wasn’t kept');
      return;
    }
    say(on ? 'They stay where they are · match the album again to leave them out' : 'They go with their album · match it again to gather them');
    matchFolders(result.data.folders);
  }

  /** Disc folders matched each on its own, or joined again; the match sheet then says
   *  what matching them takes. @param {string} folder @param {boolean} on */
  async function apart(folder, on) {
    const result = await discsApart(folder, on);
    if (!isOk(result.status)) {
      failed(result, on ? 'The discs weren’t set apart' : 'The discs weren’t joined');
      return;
    }
    openFolder = null;
    say(on ? 'Each disc folder is now an album of its own · match them to see what they are' : 'The discs are one album again · match it to see what it is');
    matchFolders(result.data.folders);
  }

  /** @param {number} pid */
  async function undo(pid) {
    const result = await undoPick(pid);
    if (!isOk(result.status)) {
      failed(result, 'The pick wasn’t undone');
      return;
    }
    viewing = {};
    say('Undone · the album uses the release it was matched to');
  }

  /** A candidate's folder, as the library's names would make it. @param {any} c */
  function folderFor(c) {
    const path = pathFor(library.template || TEMPLATE, { albumartist: c.artist, artist: c.artist, album: c.title, year: c.year ?? '', original_year: c.year ?? '', country: c.country ?? '', track: '01', title: 'x', disc: '01' }, '.flac');
    return path.includes('/') ? path.slice(0, path.lastIndexOf('/')) : library.name;
  }

  /** The opened row's candidates, and the tracks of the one in view: for a folder holding
   *  two albums, of each (decision 0077). @param {FolderRow} r */
  function opened(r) {
    const d = r.proposal != null ? match.details[r.proposal] : null;
    const p = d?.proposal;
    if (!p) return { loading: r.proposal != null, blocks: [], groups: [] };
    const parts = /** @type {any[]} */ (p.chosen?.parts ?? []);
    const busy = ['working', 'editing', 'applying', 'edited', 'up to date', 'applied'].includes(p.state);
    /** @type {{ label: string, rows: any[] }[]} */
    const groups = [];
    const blocks = (parts.length ? parts : [null]).map((part, n) => {
      const cands = /** @type {any[]} */ (part ? part.candidates ?? [] : p.candidates ?? []);
      const usedRelease = part ? part.release : p.chosen?.release;
      const used = usedRelease ? cands.findIndex((c) => c.release === usedRelease) : -1;
      const key = n ? `${r.folder}#${n}` : r.folder;
      const v = Math.min(viewing[key] ?? Math.max(used, 0), Math.max(cands.length - 1, 0));
      const c = cands[v];
      const best = cands[0];
      const elsewhere = (/** @type {any} */ x) => (x.source ?? MB) !== MB;
      const list = cands.map((x, i) => {
        const moved = (x.files ?? []).filter((/** @type {any} */ f) => f.file_track && f.file_track !== f.track).length;
        return {
          title: x.title ?? '',
          meta: [x.artist, x.year ?? 'no year', region(x.country) || '–', `${x.tracks} tracks`].filter(Boolean).join(' · '),
          scoreText: `${score(x.distance)}%`,
          pct: score(x.distance),
          best: i === 0,
          tie: i > 0 && Number(x.distance) - Number(best.distance) < TIE,
          inUse: i === used,
          inUseSays: i === used && p.state === 'picked' ? 'Your pick' : 'Matched',
          fp: elsewhere(x) ? 'can’t be compared: they name MusicBrainz recordings' : x.acoustid?.files ? `${x.acoustid.agree} of the ${x.acoustid.files} files AcoustID knows match` : (x.files ?? []).length && (x.files ?? []).every((/** @type {any} */ f) => f.fingerprint === 'off') ? 'AcoustID not set up' : 'AcoustID knows none of these files',
          order: moved === 0 ? 'same as the files' : `${count(moved, 'file')} renumbered`,
          orderCls: moved ? 'cq-warn' : '',
          diffs: differs(x.penalties ?? {}),
          sel: i === v,
          pick: () => (viewing = { ...viewing, [key]: i }),
        };
      });
      if (c) {
        const tracks = [
          ...(c.files ?? []).map((/** @type {any} */ f) => ({ disc: f.disc ?? 1, n: f.track, title: f.title ?? '', file: f.file, level: level(f), missing: false, away: r.pulls.some((x) => `${x.folder}/${x.file}` === f.file) })),
          ...(c.missing ?? []).map((/** @type {any} */ t) => ({ disc: t.disc ?? 1, n: t.track, title: t.title ?? '', file: 'Only on this release', level: 0, missing: true })),
        ].sort((x, y) => x.disc - y.disc || x.n - y.n);
        const discs = new Set(tracks.map((t) => t.disc)).size > 1;
        const head = parts.length ? `${c.title} · ${c.files?.length ?? 0} of its ${c.tracks} tracks` : `Your files on this release · ${c.files?.length ?? 0} of its ${c.tracks} tracks`;
        if (discs) {
          for (const disc of [...new Set(tracks.map((t) => t.disc))]) groups.push({ label: `CD ${disc}`, rows: tracks.filter((t) => t.disc === disc) });
        } else {
          groups.push({ label: head, rows: tracks });
        }
        // Matched before the folders view, a candidate counts its missing tracks only.
        if (!(c.missing ?? []).length && c.missing_tracks) groups[groups.length - 1].rows.push({ disc: 0, n: '', title: `${count(c.missing_tracks, 'track')} of this release`, file: 'No file', level: 0, missing: true });
      }
      return {
        label: parts.length ? `Candidates for the ${count(part.files.length, 'file')} of ${(cands.find((x) => x.release === usedRelease) ?? best)?.title ?? ''}` : 'Candidates',
        cands: list,
        canUse: !!c && v !== used && !busy,
        useSays: !c ? '' : used < 0 ? `It waits in Review until a release is picked. With this one, its files go to ${folderFor(c)}.` : `With this release, its files go to ${folderFor(c)}.`,
        use: async () => {
          const result = await pickRelease(/** @type {number} */ (r.proposal), c.release, n);
          if (!isOk(result.status)) {
            failed(result, 'The release wasn’t picked');
            return;
          }
          await loadFolders();
          say(`${c.title} · being looked up; its row follows once it is found`);
        },
        extra: /** @type {string[]} */ (c?.extra_files ?? []),
      };
    });
    // The folder's files on no track: those another album takes, and those that stay.
    const extra = [...new Set(parts.length ? r.extra : blocks[0].extra)];
    const gone = r.gives.filter((g) => extra.includes(g.file));
    const left = extra.filter((name) => !gone.some((g) => g.file === name));
    if (gone.length) groups.push({ label: `Tracks of ${gone[0].title} · they go to its folder`, rows: gone.map((g) => ({ disc: 0, n: '', title: g.file, file: `${g.track ? `Track ${g.track} of ${g.title}` : g.title} · to ${g.into}`, level: 0, goes: true })) });
    if (left.length) groups.push({ label: `On no track · ${left.length === 1 ? 'it stays' : 'they stay'} in ${r.folder}`, rows: left.map((name) => ({ disc: 0, n: '', title: name, file: parts.length ? 'Fits neither album' : 'Fits no track of this release', level: 0, stays: true })) });
    return { loading: false, blocks, groups };
  }

  /** How well a file fits its track, in five steps: its fingerprint first, then its title and length. @param {any} f */
  function level(f) {
    if (f.fingerprint === 'matches') return 5;
    if (f.fingerprint === 'differs') return 1;
    const plain = (/** @type {string | null} */ s) => (s ?? '').toLocaleLowerCase().replace(/[^\p{L}\p{N}]+/gu, '');
    const same = !!f.file_title && plain(f.file_title) === plain(f.title);
    const off = f.file_length && f.length ? Math.abs(f.file_length - f.length) : 99;
    if (same && off <= 2) return 5;
    if (same && off <= 5) return 4;
    if (same || off <= 2) return 3;
    if (off <= 10) return 2;
    return 1;
  }

  /** @param {string} name */
  const icon = (name) => ICONS[name] ?? ICONS.folder;
</script>

<div class="fm-view">
  <div class="cq-stack" style="gap: 4px;">
    <h2 class="cq-h2" style="margin: 0;">Folders and matches</h2>
    <p class="cq-sub" style="margin: 0;">
      How the curator grouped {library.name}’s {count(folderCount, 'folder')} into albums, which release each one matched, and where its files will go. Open an album to see the other
      releases it could be, and pick another. Audio files that fit no track stay where they are. Nothing moves until you apply.
    </p>
  </div>

  {#if rows.length}
    <div class="fm-legend" role="group" aria-label="Show only">
      <button type="button" class="fm-lchip {on ? '' : 'is-on'}" style="--st: #7ed6bc;" onclick={() => (filter = '')}>
        <span class="fm-sico is-xs"><svg viewBox="0 0 24 24" aria-hidden="true">{@html icon('folder')}</svg></span>All<b>{rows.length}</b>
      </button>
      {#each legend as st (st)}
        <button type="button" class="fm-lchip {on === st ? 'is-on' : ''}" style="--st: {ST[st][0]};" aria-pressed={on === st ? 'true' : 'false'} onclick={() => (filter = on === st ? '' : st)}>
          <span class="fm-sico is-xs"><svg viewBox="0 0 24 24" aria-hidden="true">{@html icon(ST[st][2])}</svg></span>{ST[st][1]}<b>{counts[st]}</b>
        </button>
      {/each}
    </div>
    <div class="fm-bhead" aria-hidden="true"><span>On disk</span><span>Match</span><span>Release on MusicBrainz</span><span></span><span>Where it goes</span></div>
    <div class="fm-blist">
      {#each listedRows as x (x.r.folder)}
        {@const o = x.open ? opened(x.r) : null}
        <div class="fm-brow {x.open ? 'is-open' : ''}" style="--st: {x.color};" id={rowId(x.r.folder)}>
          <button type="button" class="fm-bmain" style="--n: {x.lines.length};" aria-expanded={x.open ? 'true' : 'false'} onclick={() => toggle(x.r.folder)}>
            <span class="fm-bdisk {x.folders.length > 1 ? 'is-many' : ''}">
              {#each x.folders as f, fi (fi)}
                <span class="fm-bfolder">
                  <svg class="fm-fico" viewBox="0 0 24 24" aria-hidden="true">{@html icon('folder')}</svg>
                  <span><strong>{f.name}</strong><small>{f.parent} · {f.says}</small></span>
                </span>
              {/each}
            </span>
            {#each x.lines as m, mi (mi)}
              <span class="fm-bmatch">
                <span class="fm-bto1"><span class="fm-ring" style="background: conic-gradient(var(--st) 0 {m.pct}%, var(--track) {m.pct}% 100%);"><span>{m.scoreText}</span></span></span>
                <span class="fm-brel">
                  <span class="fm-sico is-sm"><svg viewBox="0 0 24 24" aria-hidden="true" style="stroke: var(--st);">{@html icon(['none', 'new'].includes(x.st) ? x.icon : 'disc')}</svg></span>
                  <span><strong>{m.title}</strong><small>{m.line}</small></span>
                </span>
                <span class="fm-bto2"><svg class="fm-arrow" viewBox="0 0 24 24" aria-hidden="true">{@html icon('arrow')}</svg></span>
                <span class="fm-bdest {m.destCls}"><small class="fm-onlyphone">Where it goes</small>{m.to}</span>
              </span>
            {/each}
          </button>
          {#if x.needs}
            <div class="fm-bnote">
              <span class="fm-stlabel"><span class="fm-sico is-xs"><svg viewBox="0 0 24 24" aria-hidden="true" style="stroke: var(--st);">{@html icon(x.icon)}</svg></span>{x.label}</span>
              <span>{x.note}</span>
              {#if x.acts.length}
                <span class="fm-bacts">
                  {#each x.acts as a, i (i)}<button type="button" class="cq-btn {a.cls}" onclick={a.go}>{a.label}</button>{/each}
                </span>
              {/if}
            </div>
          {/if}
          {#if o}
            {#if o.loading}
              <p class="cq-hint fm-pad">Reading what the match found…</p>
            {:else}
              {#if o.blocks.some((bl) => bl.cands.length)}
                <div class="fm-bcands">
                  {#each o.blocks as bl, bi (bi)}
                    {#if bl.cands.length}
                      <div class="fm-cblock">
                        <div class="fm-cbhead"><span>{bl.label}</span><b>{bl.cands.length}</b></div>
                        <div class="fm-clist" role="radiogroup" aria-label={bl.label}>
                          {#each bl.cands as c, i (i)}
                            <button type="button" class="fm-cand {c.sel ? 'is-sel' : ''}" role="radio" aria-checked={c.sel ? 'true' : 'false'} onclick={c.pick}>
                              <span class="fm-cdot" aria-hidden="true"></span>
                              <span class="fm-ring is-sm" style="background: conic-gradient(var(--st) 0 {c.pct}%, var(--track) {c.pct}% 100%);"><span>{c.scoreText}</span></span>
                              <span class="fm-ctext">
                                <span class="fm-ctop"
                                  ><strong>{c.title}</strong>{#if c.best}<span class="cq-badge">Best fit</span>{/if}{#if c.inUse}<span class="fm-inuse">{c.inUseSays}</span>{/if}</span
                                >
                                <small>{c.meta}</small>
                                {#if c.tie}<small class="fm-tie">As close as the best</small>{/if}
                              </span>
                              <span class="cq-facts">
                                <span class="cq-quiet">Fingerprints</span><span>{c.fp}</span>
                                <span class="cq-quiet">Track order</span><span class={c.orderCls}>{c.order}</span>
                                <span class="cq-quiet">Differs in</span><span>{c.diffs}</span>
                              </span>
                            </button>
                          {/each}
                        </div>
                        {#if bl.canUse}
                          <div class="fm-cuse"><span>{bl.useSays}</span><button type="button" class="cq-btn cq-btn--primary" onclick={bl.use}>Use this release</button></div>
                        {/if}
                      </div>
                    {/if}
                  {/each}
                </div>
              {/if}
              {#if o.groups.length}
                <div class="fm-btracks">
                  <div class="fm-tracks">
                    {#each o.groups as g, gi (gi)}
                      <span class="fm-dischead">{g.label}</span>
                      {#each g.rows as t, ti (ti)}
                        <div class="fm-track {t.missing ? 'is-missing' : ''} {t.stays || t.goes ? 'is-stay' : ''} {t.away ? 'is-away' : ''}">
                          <span class="fm-tn">{t.n}</span>
                          <span class="fm-tt"><span>{t.title}</span><small>{t.file}</small></span>
                          {#if t.level}
                            <span class="fm-meter lv{t.level}" role="img" aria-label={LEVELS[t.level]} title={LEVELS[t.level]}><i></i><i></i><i></i><i></i><i></i></span>
                          {:else if t.missing}<span class="fm-flag">No file</span>
                          {:else if t.stays}<span class="fm-flag is-stay">Stays</span>
                          {:else if t.goes}<span class="fm-flag is-goes">Moves</span>{/if}
                        </div>
                      {/each}
                    {/each}
                  </div>
                </div>
              {/if}
            {/if}
          {/if}
        </div>
      {/each}
    </div>
  {:else if folders.loaded}
    <p class="cq-hint">No album to show here.</p>
  {/if}
</div>

<style>
  .fm-view { --st: #93a3ad; display: flex; flex-direction: column; gap: 16px; min-width: 0; }
  .fm-pad { padding: 12px 16px; margin: 0; }
  .fm-sico { flex: none; display: grid; place-items: center; width: 34px; height: 34px; border-radius: 10px; background: color-mix(in srgb, var(--st) 16%, transparent); }
  .fm-sico svg { width: 19px; height: 19px; display: block; fill: none; stroke: var(--st); stroke-width: 1.8; stroke-linecap: round; stroke-linejoin: round; }
  .fm-sico.is-sm { width: 30px; height: 30px; }
  .fm-sico.is-sm svg { width: 17px; height: 17px; }
  .fm-sico.is-xs { width: 26px; height: 26px; }
  .fm-sico.is-xs svg { width: 15px; height: 15px; }
  .fm-fico, .fm-arrow { flex: none; width: 18px; height: 18px; margin-top: 2px; fill: none; stroke: var(--ink-quiet); stroke-width: 1.8; stroke-linecap: round; stroke-linejoin: round; }
  .fm-arrow { width: 20px; height: 20px; margin: 0; }
  .fm-legend { display: flex; flex-wrap: wrap; gap: 8px; }
  .fm-lchip { --st: #93a3ad; display: inline-flex; align-items: center; gap: 8px; min-height: 36px; padding: 4px 12px 4px 5px; border-radius: var(--r-pill); border: 1px solid var(--line-strong); background: var(--fill-card); color: var(--ink-body); font: inherit; font-size: 14px; cursor: pointer; }
  .fm-lchip b { font: 700 13px var(--font-mono); color: var(--ink-muted); }
  .fm-lchip.is-on { border-color: var(--st); box-shadow: inset 0 0 0 1px var(--st); }
  :global(.fm-stay) { color: var(--ink-muted); }
  .fm-tracks { display: flex; flex-direction: column; }
  .fm-dischead { margin-top: 8px; padding: 4px; font-size: 12px; font-weight: 700; letter-spacing: 0.04em; text-transform: uppercase; color: var(--ink-quiet); }
  .fm-track { display: grid; grid-template-columns: 24px minmax(0, 1fr) auto; gap: 10px; align-items: center; padding: 8px 4px; border-bottom: 1px solid var(--line-faint); }
  .fm-tn { font: 13px var(--font-mono); color: var(--ink-quiet); text-align: right; }
  .fm-tt { display: flex; flex-direction: column; min-width: 0; }
  .fm-tt span { font-size: 14px; overflow-wrap: anywhere; }
  .fm-tt small { font: 12px var(--font-mono); color: var(--ink-quiet); overflow-wrap: anywhere; }
  .fm-track.is-missing .fm-tt span { color: var(--ink-muted); }
  .fm-track.is-missing .fm-tt small { color: #e0a758; font-family: inherit; font-size: 13px; }
  .fm-flag { font: 700 12px var(--font-mono); padding: 2px 8px; border-radius: var(--r-pill); border: 1px solid rgba(224, 167, 88, 0.5); color: #e0a758; white-space: nowrap; }
  .fm-flag.is-stay { border-color: var(--line-strong); color: var(--ink-muted); }
  .fm-flag.is-goes { border-color: rgba(200, 162, 216, 0.5); color: #c8a2d8; }
  .fm-track.is-away .fm-tt small { color: #c8a2d8; }
  .fm-track.is-stay .fm-tt span { font: 13px var(--font-mono); }
  .fm-track.is-stay .fm-tt small { font-family: var(--font-ui); font-size: 13px; color: var(--ink-quiet); }
  .fm-meter { display: inline-flex; align-items: flex-end; gap: 2px; height: 16px; }
  .fm-meter i { width: 4px; border-radius: 1px; background: var(--track); }
  .fm-meter i:nth-child(1) { height: 6px; }
  .fm-meter i:nth-child(2) { height: 8px; }
  .fm-meter i:nth-child(3) { height: 11px; }
  .fm-meter i:nth-child(4) { height: 13px; }
  .fm-meter i:nth-child(5) { height: 16px; }
  .fm-meter.lv5 i { background: #7ed6bc; }
  .fm-meter.lv4 i:nth-child(-n + 4) { background: #b9d98c; }
  .fm-meter.lv3 i:nth-child(-n + 3) { background: #e0a758; }
  .fm-meter.lv2 i:nth-child(-n + 2) { background: #f2a48f; }
  .fm-meter.lv1 i:nth-child(1) { background: #f08a7a; }
  .fm-bhead, .fm-bmain { display: grid; grid-template-columns: minmax(0, 1.05fr) 60px minmax(0, 1.25fr) 28px minmax(0, 1fr); column-gap: 14px; }
  .fm-bhead { padding: 0 18px 0 32px; font-size: 12px; font-weight: 700; letter-spacing: 0.04em; text-transform: uppercase; color: var(--ink-quiet); }
  .fm-blist { display: flex; flex-direction: column; gap: 10px; }
  .fm-brow { border-radius: var(--r-lg); border: 1px solid var(--line-strong); border-left: 4px solid var(--st); background: var(--fill-card); overflow: hidden; }
  .fm-brow.is-open { border-color: color-mix(in srgb, var(--st) 55%, transparent); border-left-color: var(--st); }
  .fm-bmain { width: 100%; row-gap: 12px; padding: 12px 16px; border: 0; background: transparent; color: inherit; font: inherit; text-align: left; cursor: pointer; align-items: center; }
  .fm-bdisk { grid-column: 1; grid-row: 1 / span var(--n); align-self: center; display: flex; flex-direction: column; gap: 8px; min-width: 0; padding-left: 10px; border-left: 2px solid transparent; }
  .fm-bdisk.is-many { border-left-color: var(--st); }
  .fm-bmatch + .fm-bmatch { padding-top: 12px; border-top: 1px dashed var(--line-strong); }
  .fm-bmatch { grid-column: 2 / -1; display: grid; grid-template-columns: subgrid; align-items: center; min-width: 0; }
  .fm-bfolder { display: flex; gap: 8px; align-items: flex-start; min-width: 0; }
  .fm-bfolder strong { display: block; font-size: 15px; overflow-wrap: anywhere; }
  .fm-bfolder small, .fm-brel small { display: block; font-size: 13px; color: var(--ink-quiet); overflow-wrap: anywhere; }
  .fm-bto1, .fm-bto2 { display: grid; place-items: center; }
  .fm-ring { position: relative; width: 48px; height: 48px; border-radius: 50%; display: grid; place-items: center; }
  .fm-ring::before { content: ''; position: absolute; inset: 5px; border-radius: 50%; background: var(--bg-page, #121a20); }
  .fm-ring span { position: relative; font: 700 12px var(--font-mono); }
  .fm-brel { display: flex; gap: 10px; align-items: center; min-width: 0; }
  .fm-brel strong { display: block; font-size: 15px; overflow-wrap: anywhere; }
  .fm-bdest { display: flex; flex-direction: column; gap: 2px; min-width: 0; font: 13px var(--font-mono); overflow-wrap: anywhere; }
  .fm-bdest.fm-stay { font-family: var(--font-ui); font-size: 14px; }
  .fm-onlyphone { display: none; }
  .fm-bnote { display: grid; grid-template-columns: auto minmax(0, 1fr) auto; gap: 12px; align-items: center; padding: 10px 16px; border-top: 1px solid var(--line-faint); background: rgba(8, 12, 16, 0.18); font-size: 14px; }
  .fm-stlabel { display: inline-flex; align-items: center; gap: 8px; font-weight: 700; color: var(--st); white-space: nowrap; }
  .fm-bacts { display: flex; gap: 8px; flex-wrap: wrap; justify-content: flex-end; }
  .fm-btracks { padding: 4px 16px 14px; border-top: 1px solid var(--line-faint); }
  .fm-btracks .fm-tracks { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); column-gap: 28px; }
  .fm-btracks .fm-dischead { grid-column: 1 / -1; }
  .fm-bcands { display: flex; flex-direction: column; gap: 16px; padding: 14px 16px 6px; border-top: 1px solid var(--line-faint); }
  .fm-cblock { display: flex; flex-direction: column; gap: 8px; min-width: 0; }
  .fm-cbhead { display: flex; align-items: baseline; gap: 8px; font-size: 12px; font-weight: 700; letter-spacing: 0.04em; text-transform: uppercase; color: var(--ink-quiet); }
  .fm-cbhead b { font: 700 12px var(--font-mono); color: var(--ink-muted); }
  .fm-clist { display: flex; flex-direction: column; gap: 6px; container-type: inline-size; }
  .fm-cand { display: grid; grid-template-columns: 18px 40px minmax(0, 1fr) minmax(0, 1.1fr); gap: 12px; align-items: center; width: 100%; padding: 10px 12px; border-radius: var(--r-md); border: 1px solid var(--line-strong); background: var(--fill-card); color: inherit; font: inherit; text-align: left; cursor: pointer; }
  .fm-cand:hover { background: var(--fill-raised); }
  .fm-cand.is-sel { border-color: var(--st); background: color-mix(in srgb, var(--st) 8%, transparent); }
  .fm-cdot { width: 18px; height: 18px; border-radius: 50%; border: 2px solid var(--ink-quiet); display: grid; place-items: center; }
  .fm-cand.is-sel .fm-cdot { border-color: var(--st); }
  .fm-cand.is-sel .fm-cdot::after { content: ''; width: 8px; height: 8px; border-radius: 50%; background: var(--st); }
  .fm-ring.is-sm { width: 40px; height: 40px; }
  .fm-ring.is-sm::before { inset: 4px; }
  .fm-ring.is-sm span { font-size: 11px; }
  .fm-ctext { display: flex; flex-direction: column; gap: 3px; min-width: 0; }
  .fm-ctop { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 8px; }
  .fm-ctop strong { font-size: 15px; overflow-wrap: anywhere; }
  .fm-ctext small { font-size: 13px; color: var(--ink-quiet); overflow-wrap: anywhere; }
  .fm-ctext small.fm-tie { color: var(--accent-warn); }
  .fm-cand .cq-badge { align-self: center; font-size: 11px; padding: 2px 8px; }
  .fm-inuse { font: 700 11px var(--font-mono); letter-spacing: var(--track-pill); text-transform: uppercase; color: var(--st); border: 1px solid color-mix(in srgb, var(--st) 50%, transparent); border-radius: var(--r-pill); padding: 1px 8px; }
  .fm-cand .cq-facts { font-size: 13px; }
  .fm-cuse { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 10px; padding: 10px 12px; border-radius: var(--r-md); background: rgba(8, 12, 16, 0.3); font-size: 14px; }
  .fm-cuse span { flex: 1 1 260px; min-width: 0; overflow-wrap: anywhere; }
  @container (max-width: 720px) {
    .fm-cand { grid-template-columns: 18px 40px minmax(0, 1fr); }
    .fm-cand .cq-facts { grid-column: 1 / -1; padding-top: 8px; border-top: 1px dashed var(--line-faint); }
  }
  @media (max-width: 640px) {
    .fm-legend { gap: 6px; }
    .fm-lchip { min-height: 32px; font-size: 13px; }
    .fm-bhead { display: none; }
    .fm-bmain { display: flex; flex-direction: column; align-items: stretch; gap: 12px; padding: 12px; }
    .fm-bdisk { align-self: stretch; }
    .fm-bmatch { display: grid; grid-template-columns: minmax(0, 1fr) auto; grid-template-areas: 'rel ring' 'dest dest'; gap: 10px; }
    .fm-bto1 { grid-area: ring; }
    .fm-brel { grid-area: rel; }
    .fm-bto2 { display: none; }
    .fm-bdest { grid-area: dest; padding-top: 10px; border-top: 1px dashed var(--line-strong); }
    .fm-onlyphone { display: block; font: 12px var(--font-ui); color: var(--ink-quiet); }
    .fm-bnote { grid-template-columns: minmax(0, 1fr); padding: 12px; }
    .fm-stlabel { white-space: normal; }
    .fm-bacts { justify-content: stretch; }
    .fm-bacts .cq-btn { flex: 1 1 100%; }
    .fm-bcands { padding: 12px 12px 6px; }
    .fm-cand { padding: 10px; }
    .fm-cuse .cq-btn { flex: 1 1 100%; }
    .fm-btracks { padding: 4px 12px 12px; }
    .fm-btracks .fm-tracks { grid-template-columns: minmax(0, 1fr); }
  }
</style>
