<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Identify, as the design canvas draws it (design/screens/IdentLibAC.dc.html, canvas version
     212; decision 0079): every folder of the library's folder, one row each, the folder on the
     left and what it is identified as on the right, filtered by state. A row opens on the
     releases it could be and the chosen one's tracks beside the folder's files. Use writes a
     release's tags at once, as a job; the album then moves to Library.
     A folder with no match is edited by hand and added to Library when the user says. How
     folders make albums (disc folders, two albums in one folder, tracks in another album's
     folder, copies of one release: 0075 to 0078) is said in each row, as Library's Folders
     view said it (0073). Group by puts the rows under their artist or the folder they sit in,
     to identify one at a time (0084; design/screens/IdentGroup.dc.html, option a). A file that
     can't be read is left out and named (0099; design/screens/Damaged.dc.html). Duplicates
     compares the folders that are a release Library, or another folder here, has too, and can
     delete a copy (0087; design/screens/Dupes3.dc.html, take A). A folder's release can be found by
     hand, by the names the user types (0102; identify/FindSheet.svelte). Every album that can go
     into the library is here, with one button for all of them; one on its way asks nothing more,
     and one that couldn't go says why (0105; design/screens/Copying.dc.html). While a row is open
     its Use stands with the tracks of the release in view, and writes that one. A mixed folder is
     one row, and opens on a screen of its own (0130; identify/MixedScreen.svelte). One whose files
     changed since it was identified says so, and is left out of using many at once. -->
<script>
  import { onMount, tick as settled, untrack } from 'svelte';
  import { api, isOk } from '../lib/api.js';
  import { say, failed, sentence } from '../lib/toast.svelte.js';
  import { leftOutCouldnt } from '../lib/applying.svelte.js';
  import { go, openHere, route, stayHere } from '../lib/router.svelte.js';
  import { lib, current, shownLibrary, sourcesOf, identifyIn, latestCheck, when, settingsView, working } from '../lib/library.svelte.js';
  import { loadMoving, moving, sources } from '../lib/moving.svelte.js';
  import MoveSheet from './shared/MoveSheet.svelte';
  import FindSheet from './identify/FindSheet.svelte';
  import UnreadList from './identify/UnreadList.svelte';
  import DamagedList from './identify/DamagedList.svelte';
  import HealthSheet from './identify/HealthSheet.svelte';
  import { damage, loadDamage, checking, damageOf, heldBack } from '../lib/damage.svelte.js';
  import EmptyNotice from './shared/EmptyNotice.svelte';
  import { down } from '../lib/live.svelte.js';
  import MixedRow from './identify/MixedRow.svelte';
  import MixedScreen from './identify/MixedScreen.svelte';
  import OtherSource from './identify/OtherSource.svelte';
  import { listLeft, writeAll } from '../lib/mixed.svelte.js';
  import Asking from './shared/Asking.svelte';
  import { wayName } from '../lib/loose.svelte.js';
  import { albums } from '../lib/albums.svelte.js';
  import { folders, loadFolders, undoPick, keepId, discsApart, leaveTracks, asOne, asSeveral, choosePair, stateOf, CHIP_OF, chipOf, identifyCounts, grouped } from '../lib/folders.svelte.js';
  import { match, loadDetail, loadProposals, region, differs, score, needed } from '../lib/matching.svelte.js';
  import { paced, follower } from '../lib/paced.js';
  import CheckSheet from './shared/CheckSheet.svelte';
  import ListWait from './shared/ListWait.svelte';
  import MatchSheet from './shared/MatchSheet.svelte';
  import EditSheet from './shared/EditSheet.svelte';
  import Held from './shared/Held.svelte';
  import ConfirmSheet from './shared/ConfirmSheet.svelte';
  import AlbumChanges from './shared/AlbumChanges.svelte';
  import IdentifyCopies from './shared/IdentifyCopies.svelte';
  import { copies, foldersInIdentify, keepBoth, loadDuplicates } from '../lib/duplicates.svelte.js';
  import { checkLibrary, checkSaid, checkFailed, pokeJobs } from '../lib/library.svelte.js';
  import { startedOf } from '../lib/jobNames.js';
  import { onTop } from '../lib/onTop.js';

  /** @typedef {import('../lib/folders.svelte.js').FolderRow} FolderRow */

  const library = $derived(current());
  // Where the library's music comes from another folder (decision 0092), the folders are that
  // one's; the library's own are here too, when some of them aren't identified.
  const source = $derived(library?.source_for ? library : null);
  const sides = $derived.by(() => {
    const home = shownLibrary();
    if (!home) return [];
    const from = sources();
    const all = [...from.map((s) => ({ id: s.library, folder: s.folder, n: s.identify })), { id: home.id, folder: home.folder, n: moving.own.identify }];
    return from.length && (from.length > 1 || moving.own.identify || library?.id === home.id) ? all : [];
  });
  // The page opens on a folder with something to identify.
  onMount(() => {
    if (identifyIn.id !== null) return;
    const home = shownLibrary();
    const first = sources().find((s) => s.identify);
    identifyIn.id = first ? first.library : moving.own.identify && sources().length ? (home?.id ?? null) : (sourcesOf(home)[0]?.id ?? null);
  });
  /** The albums about to go into the library, and all of them as []. */
  let toMove = $state(/** @type {string[] | null} */ (null));
  /** The albums sure of their release that go with them, their tags written. @type {FolderRow[]} */
  let withSure = $state.raw([]);
  // The folder whose release is looked for by hand (decision 0102).
  let finding = $state.raw(/** @type {FolderRow | null} */ (null));
  const check = $derived(latestCheck());
  // How many rows show before "Show more", as Library does with albums: a library of
  // thousands of folders opens at once (rc.23 findings).
  const STEP = 200;
  let cap = $state(STEP);
  const reread = paced(
    () => {
      loadFolders();
      loadDuplicates(filter === 'dupes');
    },
    () => folders.rows.length,
    // While jobs identify or write several folders a second, it stands still long enough to be used.
    () => (working() ? 2000 : 0),
  );
  onMount(() => reread.stop);
  // Read again when another library is shown, a check ends, or a proposal changes.
  const asked = follower();
  $effect(() => {
    const due = asked(library?.id ?? null, lib.jobsLoaded ? `${check?.finished}` : null, match.mark);
    untrack(() => {
      if (due === 'now') {
        loadFolders();
        loadDuplicates(filter === 'dupes');
      } else if (due) reread.soon();
    });
  });
  // The list of the library shown is here; until then nothing is said about it.
  const here = $derived(folders.loaded && folders.library === library?.id);

  const MB = 'MusicBrainz';
  const TIE = 0.002;
  // Each state: its colour, its words and the icon of its row; its chip is CHIP_OF's.
  const ST = /** @type {Record<string, { color: string, says: string, icon: string }>} */ ({
    new: { color: '#8fc4d8', says: 'Not identified yet', icon: 'new' },
    looking: { color: '#9fb4e8', says: 'Identifying…', icon: 'busy' },
    sure: { color: '#7ed6bc', says: 'Match found', icon: 'sure' },
    picked: { color: '#7ed6bc', says: 'Picked by you', icon: 'sure' },
    pick: { color: '#e0a758', says: 'Pick a release', icon: 'pick' },
    clash: { color: '#f2a48f', says: 'Same release twice', icon: 'pick' },
    left: { color: '#93a3ad', says: 'A copy, left as it is', icon: 'pick' },
    none: { color: '#b0bcc4', says: 'No match', icon: 'none' },
    loose: { color: '#a9d4e8', says: 'Mixed folder', icon: 'loose' },
    failed: { color: '#f2a48f', says: 'Couldn’t be looked up', icon: 'none' },
    working: { color: '#9fb4e8', says: 'Looking up the release…', icon: 'busy' },
    writing: { color: '#9fb4e8', says: 'Writing tags…', icon: 'busy' },
    editing: { color: '#9fb4e8', says: 'Working out the edit…', icon: 'busy' },
    waiting: { color: '#9fb4e8', says: 'Being written', icon: 'busy' },
    edited: { color: '#c8a2d8', says: 'Edited · not on MusicBrainz', icon: 'edited' },
    kept: { color: '#93a3ad', says: 'A copy you keep', icon: 'pick' },
    ready: { color: '#8fc4d8', says: 'Has MusicBrainz ID', icon: 'done' },
    copyhand: { color: '#c8a2d8', says: 'Copied, edited by hand', icon: 'edited' },
    going: { color: '#9fb4e8', says: 'On its way to Library…', icon: 'busy' },
    stuck: { color: '#f2a48f', says: 'Not written', icon: 'pick' },
    stays: { color: '#93a3ad', says: 'Left where it is', icon: 'pick' },
    done: { color: '#93a3ad', says: 'In Library', icon: 'done' },
  });
  const ICONS = /** @type {Record<string, string>} */ ({
    sure: '<circle cx="12" cy="12" r="8.5"/><path d="M8 12.3l2.6 2.6L16.2 9"/>',
    pick: '<path d="M4.5 18.5V6.5a2 2 0 0 1 2-2h11a2 2 0 0 1 2 2V14a2 2 0 0 1-2 2h-9z"/><path d="M10 8.8a2 2 0 1 1 2.8 1.8c-.5.3-.8.7-.8 1.2"/><path d="M12 13.6v.1"/>',
    none: '<circle cx="12" cy="12" r="8.5"/><path d="M6.2 6.2l11.6 11.6"/>',
    new: '<circle cx="12" cy="12" r="8.5" stroke-dasharray="2.6 3"/>',
    loose: '<circle cx="7" cy="8" r="3.2"/><circle cx="17" cy="7" r="3.2"/><circle cx="8.5" cy="17" r="3.2"/><circle cx="17.5" cy="16.5" r="3.2"/>',
    busy: '<circle cx="12" cy="12" r="8.5" stroke-dasharray="2.6 3"/><path d="M12 7.5V12l3 2"/>',
    edited: '<path d="M5 19l1.2-4.2L15.6 5.4a1.9 1.9 0 0 1 2.7 0l.3.3a1.9 1.9 0 0 1 0 2.7L9.2 17.8z"/><path d="M13.8 7.2l3 3"/>',
    done: '<path d="M3.5 7.5a2 2 0 0 1 2-2h4l2 2h7a2 2 0 0 1 2 2V17a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2z"/><path d="M9 13.2l2 2 4-4"/>',
  });
  // The chips, in the design's order: those that count releases, and those that count tracks,
  // each under its name (George, 27 December 2026). Damaged music is in both.
  const CHIPS = /** @type {[string, string, string][]} */ ([
    ['todo', 'To do', '#93a3ad'],
    ['new', 'Not identified', '#8fc4d8'],
    ['sure', 'Match found', '#7ed6bc'],
    ['ready', 'Has MusicBrainz ID', '#8fc4d8'],
    ['gone', 'Copy no longer in the library', '#8fc4d8'],
    ['pick', 'Pick a release', '#e0a758'],
    ['loose', 'Mixed folders', '#a9d4e8'],
    ['none', 'No match', '#b0bcc4'],
    ['failed', 'Couldn’t be looked up', '#f2a48f'],
    ['edited', 'Edited', '#c8a2d8'],
    ['stuck', 'Not written', '#f2a48f'],
    ['damaged', 'Damaged', '#f2a48f'],
    ['dupes', 'Duplicates', '#a9d4e8'],
    ['kept', 'Kept copies', '#93a3ad'],
    ['way', 'On their way', '#9fb4e8'],
    ['done', 'In Library', '#93a3ad'],
  ]);
  const TRACKS = /** @type {[string, string, string][]} */ ([
    ['damaged-tracks', 'Damaged', '#f2a48f'],
    ['unread', 'Don’t play', '#e0a758'],
  ]);
  // The chip of releases and the chip of tracks both show the damaged music, each on its own.
  const OF_DAMAGED = ['damaged', 'damaged-tracks'];
  // What is damaged, of the folder shown; read again as its health check goes on, a check of the
  // files has ended, or its rows were read anew.
  const playing = $derived(checking(library?.id));
  const hurtMark = $derived(`${library?.id}|${playing ? playing.units.done : 'none'}|${check?.finished}`);
  const hurtSoon = paced(loadDamage, () => 0, () => (playing ? 5000 : 0));
  onMount(() => hurtSoon.stop);
  $effect(() => {
    void hurtMark;
    if (library) untrack(hurtSoon.soon);
  });
  const hurt = $derived(damage.library === library?.id ? damage.data : null);
  let checkingUp = $state(false);
  const copies_ = $derived(source?.mode === 'copy');
  /** A chip's words, which say what happens to this folder's albums. @param {string} id @param {string} label */
  const chipSays = (id, label) => (id === 'stuck' && source ? (copies_ ? 'Not copied' : 'Not moved') : label);
  const LEVELS = ['', 'Very poor match', 'Poor match', 'Fair match', 'Close match', 'Exact match'];

  /** @param {number} n @param {string} one @param {string} [many] */
  const count = (n, one, many) => `${n} ${n === 1 ? one : (many ?? one + 's')}`;
  /** @param {string[]} names */
  const listed = (names) => (names.length <= 2 ? names.join(' and ') : `${names.slice(0, -1).join(', ')} and ${names[names.length - 1]}`);
  /** @param {string} path */
  const leaf = (path) => path.split('/').pop() || library?.name || '';
  /** @param {string} path */
  const parent = (path) => (path.includes('/') ? path.slice(0, path.lastIndexOf('/')) : '');

  /** Why nothing looks like a folder: by its sound only where AcoustID was asked and knew none of it. @param {FolderRow} r */
  const noneSays = (r) => {
    const heard = r.sound;
    if (!heard?.asked) return 'Nothing on MusicBrainz looks like it, by its tags';
    return heard.known ? `Nothing on MusicBrainz looks like it, by its tags, though AcoustID knows ${count(heard.known, 'file')} of it` : 'Nothing on MusicBrainz looks like it, by its tags or by its sound';
  };
  /** What is said of the files that are other songs than their tracks. @param {number} n */
  const strangers = (n) => (n === 1 ? '1 file doesn’t look like its track and stays where it is.' : `${n} files don’t look like their tracks and stay where they are.`);
  /** The files that are a second copy of a track another file is on. @param {FolderRow} r */
  const twin = (r) => r.extra.filter((name) => name in (r.copies ?? {}));
  /** What is said of them: where they are, and that they stay. @param {FolderRow} r */
  const twinSay = (r) => {
    const them = twin(r);
    const at = them.map((name) => `track ${r.copies[name]}`);
    return `${listed(them)} ${them.length === 1 ? 'is' : 'are'} a second copy of ${listed(at)}, and ${them.length === 1 ? 'stays' : 'stay'} where ${them.length === 1 ? 'it is' : 'they are'}.`;
  };
  /** Why an album needs a release picked, from what its best fit says. @param {FolderRow} r */
  function why(r) {
    const c = r.release;
    if (!c) return '';
    const parts = [];
    const apart = r.strangers ?? [];
    const odd = (r.odd ?? []).filter((name) => !apart.includes(name));
    if (apart.length) parts.push(strangers(apart.length));
    if (odd.length) parts.push(`${listed(odd)} ${odd.length === 1 ? 'doesn’t look like the track it is on' : 'don’t look like the tracks they are on'}.`);
    if (score(c.distance) < needed(folders.threshold)) parts.push(`The best fit scores ${score(c.distance)}%; sure enough is ${needed(folders.threshold)}% or more.`);
    if ((c.source ?? MB) === MB && c.acoustid?.files && c.acoustid.agree < c.acoustid.files) parts.push(`Fingerprints disagree on ${count(c.acoustid.files - c.acoustid.agree, 'file')}.`);
    if (c.missing_tracks) parts.push(`${c.missing_tracks} of its tracks ${c.missing_tracks === 1 ? 'has' : 'have'} no file.`);
    const fits = r.extra.filter((name) => !(name in (r.copies ?? {})) && !(r.after ?? []).includes(name));
    if (r.after?.length) parts.push(`${count(r.after.length, 'file')} came into the folder after it was copied, and ${r.after.length === 1 ? 'stays' : 'stay'} there.`);
    if (fits.length) parts.push(`${listed(fits)} ${fits.length === 1 ? 'fits' : 'fit'} no track of it.`);
    if (twin(r).length) parts.push(twinSay(r));
    return parts.join(' ');
  }

  /** A release in one line: title, artist, year, format. @param {any} c */
  const releaseLine = (c) => [c.title, c.artist, c.year ?? '', c.media ?? ''].filter(Boolean).join(' · ');
  /** Whether nothing in a folder can be read: there is nothing to identify or edit. @param {FolderRow} r */
  const broken = (r) => r.files > 0 && r.unread.length === r.files;
  /** The album's own tags, in one line; without them, the folder's name. @param {FolderRow} r */
  const ownLine = (r) => [r.artist, r.titled ? r.title : '', r.year ?? ''].filter(Boolean).join(' · ') || leaf(r.folder);
  /** What the tags say of a folder not identified yet. @param {FolderRow} r */
  const tagsSay = (r) => (r.titled ? `Its tags say ${ownLine(r)}` : r.artist ? `Its tags name ${r.artist}, but no album` : 'Its files carry no album tags');

  /** Why an album wasn't written, without what the page says anyway. @param {FolderRow} r */
  const whyNot = (r) =>
    // What the disk refused, as an earlier look-up kept it: its own words, without the path.
    /^(\w+Error: )?\[Errno \d+\] /.test(r.stuck?.why ?? '') ? `The disk refused it (${(r.stuck?.why ?? '').replace(/^(\w+Error: )?\[Errno \d+\] /, '').replace(/: '.*$/, '')})` :
    // As versions before 0105 kept it, an error's own words with the file's path.
    /^(AudioChanged|\w+Error): /.test(r.stuck?.why ?? '') ? 'An earlier version of the curator couldn’t write one of its files' :
    (r.stuck?.why ?? '')
      .replace(/ (Nothing was \w+|What was written was put back)\.$/, '')
      .replace(/ was identified\. Identify it again\.$/, ' was identified')
      .replace(/, so the album stays where it is\.$/, '')
      .replace(/\.$/, '');
  /** What else its folder holds: other albums, or this one again. @param {FolderRow} r */
  const again = (r) => (isTwice(r) ? (r.parts.length > 1 ? `${r.parts.length} more copies of it` : 'a second copy of it') : count(r.parts.length, 'other album'));
  /** Whether a folder holds one album twice: the same release again (twice.py). @param {FolderRow} r */
  const isTwice = (r) => r.parts.length > 0 && r.parts.every((p) => p.release.release === r.release?.release);
  /** Whether a folder's release can be looked for by hand: it was identified, and isn't two
   *  albums (0077) or a mixed folder (0097). @param {FolderRow} r */
  const findable = (r) => r.proposal != null && !r.parts.length && !broken(r);
  // What the folders left to match by hand still are, by their chip.
  const LEFT = /** @type {Record<string, string>} */ ({ pick: 'are still to pick', none: 'have no match yet' });
  /** The folders one after another, as the page lists them: those that need a release too.
   *  @param {FolderRow} r */
  function lineOf(r) {
    const cat = chipOf(r);
    if (!LEFT[cat]) return { rows: [r], left: '' };
    const all = by === 'none' ? shown : groups.flatMap((g) => g.rows);
    return { rows: all.filter((x) => x.cat === cat && x.st !== 'clash' && x.st !== 'left' && findable(x.r)).map((x) => x.r), left: LEFT[cat] };
  }
  // What was found for a folder is of its files as they were: more came since, or others.
  const FOUND = ['sure', 'picked', 'pick', 'loose', 'none'];
  /** What went of a mixed folder, in numbers. @param {import('../lib/mixed.svelte.js').Came[]} went */
  function wentSays(went) {
    const albums = new Set(went.filter((x) => x.key !== 'loose').map((x) => x.key)).size;
    const songs = went.reduce((n, x) => n + (x.key === 'loose' ? x.went : 0), 0);
    return [albums && count(albums, 'album'), songs && count(songs, 'single song')].filter(Boolean).join(', ');
  }
  const rows = $derived(
    folders.rows.map((r) => {
      const st = stateOf(r);
      const c = r.release;
      const joined = r.pieces.length > 1;
      const away = [...new Set(r.pulls.map((p) => p.folder))];
      const two = r.parts.length > 0;
      const newer = r.changed ?? 0;
      const changed = newer > 0 && FOUND.includes(st) && !broken(r);
      const stSays =
        changed ? 'Files changed'
        : st === 'sure' && c ? `Match found · ${score(c.distance)}%`
        : st === 'picked' && c ? `Picked by you · ${score(c.distance)}%`
        : st === 'pick' && r.after?.length ? `${count(r.after.length, 'file')} came after it was copied`
        : st === 'pick' && c ? `Pick a release · best ${score(c.distance)}%`
        : st === 'stuck' && source ? (copies_ ? 'Not copied' : 'Not moved')
        : st === 'ready' && r.copy_gone ? 'Its copy is no longer in the library'
        : st === 'done' && r.after?.length ? `${count(r.after.length, 'file')} came after it was copied`
        : st === 'writing' && source ? ST.going.says
        : ST[st].says;
      const went = st === 'done' ? (r.loose?.came ?? []).filter((x) => x.went) : [];
      const base =
        st === 'new' ? tagsSay(r)
        : went.length ? `Mixed folder · ${wentSays(went)}`
        : st === 'loose' ? 'Looked at by an earlier version. Identified again, its albums are listed one by one'
        : st === 'none' ? (broken(r) ? 'None of its files can be read' : r.state === 'empty' ? 'None of its files can be read or matched' : noneSays(r))
        : st === 'failed' ? (r.error ? r.error.replace(/\.$/, '') : 'A service didn’t answer')
        : st === 'stuck' ? whyNot(r)
        : st === 'ready' && r.copy_gone ? `Copied before, and not in the library now: ${ownLine(r)}`
        : st === 'ready' ? `Its tags name its release: ${ownLine(r)}`
        : st === 'copyhand' ? `Its copy in ${source?.copy_to ?? 'the library'} carries the edit: ${ownLine(r)}`
        : st === 'edited' || st === 'done' || st === 'going' || st === 'stays' || st === 'waiting' || st === 'kept' ? (c ? releaseLine(c) : ownLine(r))
        : st === 'pick' ? (c ? releaseLine(c) + (two ? ` · and ${again(r)}` : '') : ownLine(r))
        : c ? releaseLine(c) + (two ? ` · and ${again(r)}` : '')
        : ownLine(r);
      // The library has its release already, in a folder of another name (decision 0108).
      const is = r.in_library && ['sure', 'picked', 'ready'].includes(st) ? `In your library already, in ${r.in_library}: ${base}` : base;
      const relSays =
        r.pick_failed ? `The release you picked wasn’t looked up: ${r.pick_failed}. Try again.`
        : changed && r.changed_all ? 'Its files changed since it was identified.'
        : changed ? `${count(newer, 'file')} changed or ${newer === 1 ? 'was' : 'were'} added since it was identified.`
        : st === 'clash' && r.pair ? `Another copy is in ${listed(r.pair.with)}.`
        : is;
      // Its Use still writes the one found before, which that line would leave unsaid.
      const uses = r.pick_failed && !changed && (st === 'sure' || st === 'picked') && c ? `Use writes ${editionOf(c)}.` : '';
      // What the row says of how its folders make an album.
      const notes = [];
      const bad = damageOf(r.folder);
      if (bad?.aside.length) notes.push(`${bad.aside.length === 1 ? 'One of its tracks is set aside as damaged and stays' : `${bad.aside.length} of its tracks are set aside as damaged and stay`} where ${bad.aside.length === 1 ? 'it is' : 'they are'}: see Damaged, above.`);
      else if (bad) notes.push(`${bad.damaged === 1 ? 'One of its tracks is damaged' : `${bad.damaged} of its tracks are damaged`}, and ${bad.damaged === 1 ? 'goes' : 'go'} all the same: see Damaged, above.`);
      if (r.look_failed) notes.push(`The last look-up failed: ${r.look_failed}. What was found before is kept.`);
      if (joined) notes.push(`${listed(r.pieces.map(leaf))} hold the discs of one release, so they are one album. ${copies_ ? 'Copied, they go into one folder of the library, and these stay as they are.' : 'They stay as they are until Rename in Library puts them in one folder.'}`);
      if (away.length && !r.leave) notes.push(`${count(r.pulls.length, 'track')} ${r.pulls.length === 1 ? 'is' : 'are'} in ${listed(away)}, among another album’s files. ${copies_ ? `Copied, ${r.pulls.length === 1 ? 'it goes' : 'they go'} into the album’s folder in the library, and the originals stay there.` : `${r.pulls.length === 1 ? 'It stays' : 'They stay'} there until Rename in Library puts the album in one folder.`}`);
      if (two) {
        const first = `${r.mapped} files are ${c?.title ?? 'one album'}`;
        const others = r.parts.map((p) => `${p.mapped} ${p.mapped === 1 ? 'is' : 'are'} ${p.release.title}`);
        const each = listed([`${count(r.mapped, 'file')} of the better copy`, ...r.parts.map((p) => `${p.mapped} of the other`)]);
        const goes = source ? 'the better copy gets the album’s folder and the other one beside it' : 'Rename in Library gives the better copy the album’s folder and the other one beside it, where Duplicates offers it';
        if (isTwice(r)) notes.push(`This folder holds the same album ${r.parts.length > 1 ? `${r.parts.length + 1} times` : 'twice'}: ${each}. Use writes the tags of both; ${goes}.`);
        else notes.push(`This folder holds ${r.parts.length + 1} albums: ${listed([first, ...others])}. Use writes each one’s tags; ${source ? 'each goes into a folder of its own' : 'Rename in Library puts each in its own folder'}.`);
      }
      if (r.gives.length) notes.push(`Its folder also holds ${count(r.gives.length, 'track')} of ${r.gives[0].title}, which ${r.gives.length === 1 ? 'goes' : 'go'} to that album when it is renamed.`);
      const stays = r.extra.filter((name) => !r.gives.some((g) => g.file === name) && !(name in (r.copies ?? {})));
      if (twin(r).length && ['sure', 'picked', 'pick'].includes(st)) notes.push(twinSay(r));
      if (stays.length && ['sure', 'picked', 'pick'].includes(st)) notes.push(`${listed(stays)} ${stays.length === 1 ? 'fits' : 'fit'} no track of the release and ${stays.length === 1 ? 'stays' : 'stay'} where ${stays.length === 1 ? 'it is' : 'they are'}.`);
      if (r.strangers?.length && ['sure', 'picked'].includes(st)) notes.push(strangers(r.strangers.length));
      // Each on its own row of the track list too, in opened().
      if (r.unread.length) notes.unshift(`${listed(r.unread)} can’t be read, so identifying leaves ${r.unread.length === 1 ? 'it' : 'them'} out, and ${r.unread.length === 1 ? 'it stays where it is. The curator can’t repair it; a new copy from the original source can.' : 'they stay where they are. The curator can’t repair them; new copies from the original source can.'}`);
      const silent = r.broken ?? [];
      if (silent.length) notes.push(`${listed(silent)} ${silent.length === 1 ? 'doesn’t' : 'don’t'} play as ${silent.length === 1 ? 'it' : 'they'} should. Don’t play, above, says what is wrong with ${silent.length === 1 ? 'it' : 'each'}; ${silent.length === 1 ? 'it is' : 'they are'} identified with the rest all the same.`);
      // What comes of its damage, once it is in the library's reach again (0127).
      const dmg = !bad || !source || bad.how === 'waits' || bad.how === 'release' ? null : bad.aside.length ? { cls: 'is-no', says: `${count(bad.aside.length, 'track')} set aside` } : { cls: 'is-go', says: `Damaged, ${copies_ ? 'copied' : 'moved'} anyway` };
      const pathSays = [
        joined ? `${r.folder} · ${r.pieces.map(leaf).join(' + ')}` : r.folder,
        ...away,
        count(r.files, 'file'),
        r.unread.length ? `${r.unread.length} can’t be read` : '',
        silent.length ? `${silent.length} ${silent.length === 1 ? 'doesn’t' : 'don’t'} play` : '',
        joined ? 'disc folders of one release' : away.length ? `its tracks are in ${count(away.length + 1, 'folder')}` : '',
      ].filter(Boolean).join(' · ');
      // Its songs are sorted out on a screen of its own (0130).
      // One all of which went is listed too, in Library, while its copies can be put back.
      const mixed = !!r.loose?.piles && ((r.place === 'identify' && ['loose', 'stays', 'going'].includes(st)) || (st === 'done' && !!r.loose.came?.length));
      return { r, st, changed, mixed, cat: r.copy_gone && st === 'ready' ? 'gone' : CHIP_OF[st], color: changed ? ST.pick.color : ST[st].color, icon: changed ? 'new' : ST[st].icon, stSays, relSays, is, uses, notes, pathSays, dmg, name: joined ? leaf(r.folder) : leaf(r.folder) || library?.name || '' };
    }),
  );

  let filter = $state('todo');
  // The folders whose release Library, or another folder here, has too (decision 0087).
  const doubled = $derived(copies.library === library?.id && copies.offered ? foldersInIdentify(copies.releases) : 0);
  const counts = $derived.by(() => {
    const c = identifyCounts(folders.rows, heldBack);
    return /** @type {Record<string, number>} */ ({ ...c, todo: c.all, dupes: doubled, damaged: (hurt?.rows ?? []).length });
  });
  // A damaged album that is set aside or waits for a choice is under Damaged alone (0127).
  const free = $derived(rows.filter((x) => ['done', 'kept', 'way'].includes(x.cat) || !heldBack(x.r)));
  /** Whether a chip shows a row; a mixed folder some of which is on its way is under that too. @param {typeof rows[number]} x @param {string} chip */
  function under(x, chip) {
    if (x.mixed && x.st === 'loose') return ['todo', 'loose'].includes(chip) || (chip === 'way' && !!x.r.loose?.on);
    return chip === 'todo' ? !['done', 'kept', 'way'].includes(x.cat) : x.cat === chip;
  }
  const shown = $derived(free.filter((x) => under(x, filter)));
  // The mixed folder on a screen of its own, while it is open (0130); one that is gone from the
  // list, as another library is shown, is closed.
  const mixed = $derived(route.opened?.mixed == null ? null : (rows.find((x) => x.r.proposal === route.opened?.mixed) ?? null));
  $effect(() => {
    if (route.opened?.mixed != null && here && !mixed) untrack(() => stayHere(null));
  });
  // Another page opened this one on some of its folders.
  $effect(() => {
    if (!identifyIn.show) return;
    filter = identifyIn.show;
    identifyIn.show = '';
  });
  /** How many tracks the chips about tracks count. */
  const tracks = $derived(
    /** @type {Record<string, number>} */ ({
      // Those that don't play have a chip of their own.
      'damaged-tracks': hurt ? hurt.grades[1] + hurt.grades[2] + hurt.grades[3] : 0,
      unread: counts.unread,
    }),
  );
  const unchecked = $derived(!check && here && folders.rows.length === 0);
  // Each time another list is asked for, it starts from its top.
  $effect(() => {
    void filter;
    void by;
    void library?.id;
    cap = STEP;
  });

  // The row open, and the release in view in each of its blocks, where the user chose one.
  let openFolder = $state(/** @type {string | null} */ (null));
  /** @type {Record<string, string>} */
  let viewing = $state({});
  /** @param {string} folder */
  function toggle(folder) {
    openFolder = openFolder === folder ? null : folder;
  }
  // What was found for the open row: read as it opens, and again whenever the list is, as
  // identifying it or a link pasted for it finds something new.
  $effect(() => {
    const open = openFolder === null ? null : folders.rows.find((x) => x.folder === openFolder);
    const id = open?.proposal;
    void down.back; // read again once the curator is back
    if (id != null) untrack(() => loadDetail(id));
  });
  // Another library can have folders of the same names: nothing of the last one's stays ticked or open.
  let shownOf = untrack(() => library?.id);
  $effect(() => {
    if (library?.id === shownOf) return;
    shownOf = library?.id;
    openFolder = null;
    viewing = {};
    ticked = [];
  });
  /** @param {string} folder */
  const rowId = (folder) => `id-${[...folder].reduce((h, ch) => (h * 31 + ch.charCodeAt(0)) >>> 0, 7).toString(36)}`;

  // The rows a button was pressed on, until the list is read again: pressed twice, the second
  // was refused in red though the first had worked.
  let pressed = $state.raw(/** @type {string[]} */ ([]));
  /** Which of the mixed folders' two Copy all was pressed, until the service answers. */
  let writing = $state('');
  /** @param {'albums' | 'songs'} which @param {string} what */
  async function all(which, what) {
    writing = which;
    try {
      await writeAll(library?.id ?? 0, which, what);
    } finally {
      writing = '';
    }
  }
  /** @param {string} folder @param {() => unknown} go */
  async function press(folder, go) {
    if (pressed.includes(folder)) return;
    pressed = [...pressed, folder];
    try {
      await go();
    } finally {
      pressed = pressed.filter((f) => f !== folder);
    }
  }
  // Rows that moved up as the one just pressed left take no press for a moment, and are grey:
  // it was meant for the one that was there.
  const SETTLE = 800;
  let settling = $state.raw(/** @type {Set<string>} */ (new Set()));
  /** @type {ReturnType<typeof setTimeout> | undefined} */
  let settleTimer;
  let drawn = { of: '', rows: /** @type {string[]} */ ([]) };
  $effect(() => {
    const now = { of: `${library?.id} ${filter} ${by}`, rows: (by === 'none' ? list : parts.flatMap((g) => g.show)).map((x) => x.r.folder) };
    const was = drawn;
    drawn = now;
    if (was.of !== now.of) return;
    const all = new Set(shown.map((x) => x.r.folder));
    const first = was.rows.findIndex((f) => !all.has(f) && pressed.includes(f));
    if (first < 0) return;
    settling = new Set(now.rows.slice(first));
    clearTimeout(settleTimer);
    settleTimer = setTimeout(() => (settling = new Set()), SETTLE);
  });
  onMount(() => () => clearTimeout(settleTimer));
  /** @param {FolderRow} r */
  const held = (r) => pressed.includes(r.folder) || settling.has(r.folder);

  // Ticked rows, and what can be done to them together.
  let ticked = $state(/** @type {string[]} */ ([]));
  /** Whether a row's release can be used with many others: not one of whose files more is known by now. @param {typeof rows[number]} x */
  const usable = (x) => (x.st === 'sure' || x.st === 'picked') && x.r.proposal != null && !x.changed;
  const tickable = $derived(shown.filter((x) => x.changed || ['new', 'sure', 'picked', 'edited', 'failed', 'none', 'ready', 'stuck'].includes(x.st)));
  const canTickAll = $derived(new Set(tickable));
  const isTicked = $derived(new Set(ticked));
  const allOn = $derived(tickable.length > 0 && tickable.every((x) => isTicked.has(x.r.folder)));
  const tickedRows = $derived(free.filter((x) => isTicked.has(x.r.folder) && x.cat !== 'done' && x.cat !== 'way'));
  const bulk = $derived.by(() => {
    const sure = tickedRows.filter(usable);
    const fresh = tickedRows.filter((x) => x.changed || ['new', 'failed', 'none'].includes(x.st));
    const edited = tickedRows.filter((x) => x.st === 'edited');
    const picks = tickedRows.filter((x) => !x.changed && (x.st === 'pick' || x.st === 'clash'));
    const ready = tickedRows.filter((x) => x.st === 'ready');
    const stuck = tickedRows.filter((x) => x.st === 'stuck');
    const left = tickedRows.filter((x) => x.changed && (x.st === 'sure' || x.st === 'picked')).length;
    return { sure, fresh, edited, picks, ready, stuck, left };
  });
  /** @param {string} folder */
  function tick(folder) {
    ticked = ticked.includes(folder) ? ticked.filter((f) => f !== folder) : [...ticked, folder];
  }

  // The rows under their artist or folder, as the user last chose in this browser (decision 0084).
  const GROUP = 'curator.identify.group';
  const BYS = /** @type {[string, string][]} */ ([['none', 'Nothing'], ['artist', 'Artist'], ['folder', 'Folder']]);
  const kept = localStorage.getItem(GROUP) ?? '';
  let by = $state(BYS.some(([id]) => id === kept) ? kept : 'none');
  let folded = $state(/** @type {string[]} */ ([]));
  /** @param {string} value */
  function groupBy(value) {
    by = value;
    folded = [];
    localStorage.setItem(GROUP, value);
  }
  const SAYS = /** @type {[string, string][]} */ ([['new', 'not identified'], ['way', 'on their way'], ['sure', 'with a match'], ['ready', 'with a MusicBrainz ID'], ['gone', 'whose copy is no longer in the library'], ['stuck', 'not written'], ['pick', 'to pick'], ['loose', 'mixed'], ['none', 'no match'], ['failed', 'couldn’t be looked up'], ['edited', 'edited'], ['kept', 'kept'], ['done', 'in Library']]);
  const groups = $derived(
    by === 'none'
      ? []
      : grouped(shown, (x) => x.r, by === 'artist' ? 'artist' : 'folder', library?.name ?? 'The library').map((g) => {
          const can = g.rows.filter((x) => canTickAll.has(x)).map((x) => x.r.folder);
          const on = can.filter((f) => isTicked.has(f)).length;
          // Not identified yet, or a service didn't answer: what a row's own Identify is for.
          const fresh = g.rows.filter((x) => x.changed || x.st === 'new' || x.st === 'failed').map((x) => x.r.folder);
          const states = SAYS.map(([cat, words]) => ({ n: g.rows.filter((x) => x.cat === cat).length, words })).filter((c) => c.n);
          const how = states.length === 1 ? states[0].words : states.map((c) => `${c.n} ${c.words}`).join(', ');
          return { ...g, can, on, fresh, says: `${count(g.rows.length, 'folder')} · ${how}`, open: !folded.includes(g.key) };
        }),
  );
  /** @param {string[]} can @param {boolean} all */
  function tickGroup(can, all) {
    ticked = all ? ticked.filter((f) => !can.includes(f)) : [...new Set([...ticked, ...can])];
  }

  let asking = $state(false);
  /** @type {string[] | null} */
  let identifying = $state(null);
  /** @type {string | null} */
  let editing = $state(null);
  /** The folders whose release is about to be used at once: those ticked, or every sure one. @type {typeof rows | null} */
  let usingMany = $state.raw(null);
  /** What is said of the sure ones that aren't among them. */
  let leaving = $state('');
  // Every folder that is sure of its release, or had one picked, among those shown (0101).
  const everySure = $derived(filter === 'sure' ? shown.filter(usable) : []);
  // Those among them the library has already: they stay, are counted apart, and once for the
  // whole list. They are asked for with the others, which settles them.
  const thereAlready = $derived(filter === 'sure' ? shown.filter((x) => usable(x) && x.r.in_library).length : 0);
  /** @param {number} n */
  const thereSays = (n) => (n ? `${n.toLocaleString('en-GB')} ${n === 1 ? 'is' : 'are'} in your library already, in ${n === 1 ? 'a folder' : 'folders'} of ${n === 1 ? 'another name' : 'other names'}, and ${n === 1 ? 'stays' : 'stay'} where ${n === 1 ? 'it is' : 'they are'}` : '');
  // Sure ones left out of them all: used one by one, or identified again first.
  const leftOut = $derived(rows.filter((x) => x.changed && (x.st === 'sure' || x.st === 'picked')).length);
  /** @param {number} n */
  const leftSays = (n) => (n ? `${n.toLocaleString('en-GB')} left out: ${n === 1 ? 'its' : 'their'} files changed since` : '');
  // Every album that can go into the library now: those sure of their release, whose tags are
  // written as they go, and those whose tags name it already (0105).
  const canGo = $derived.by(() => {
    if (!source) return null;
    const all = free.filter((x) => usable(x) || x.st === 'ready');
    // Those the library has already, in a folder of another name, stay where they are: asked for
    // with the others, which settles them, and counted apart.
    const goes = all.filter((x) => !x.r.in_library);
    const tagged = goes.filter(usable).length;
    return {
      sure: all.filter(usable).map((x) => x.r), ready: all.filter((x) => !usable(x)).map((x) => x.r.folder),
      there: all.length - goes.length, n: goes.length, tagged, kept: goes.length - tagged,
    };
  });
  // The albums of which every track is in a mixed folder, and the single songs recognised.
  const inMixed = $derived.by(() => {
    const each = free.filter((x) => x.mixed && x.st === 'loose').map((x) => x.r.loose);
    return {
      albums: each.reduce((sum, l) => sum + (l?.piles ?? []).filter((p) => p.whole).length, 0),
      songs: each.reduce((sum, l) => sum + (l?.loose?.ready ?? 0), 0),
    };
  });
  const verb = $derived(!source ? 'Use' : copies_ ? 'Copy' : 'Move');
  /** The damaged albums that stay, in a sentence. */
  const heldSays = $derived.by(() => {
    const of = hurt?.goes ? hurt.rows : [];
    const aside = of.filter((r) => r.how === 'release').length;
    const waits = of.filter((r) => r.how === 'waits').length;
    const n = (/** @type {number} */ x) => x.toLocaleString('en-GB');
    return [
      aside ? `${n(aside)} damaged ${aside === 1 ? 'one is' : 'ones are'} set aside, and ${aside === 1 ? 'stays' : 'stay'}.` : '',
      waits ? `${n(waits)} damaged ${waits === 1 ? 'one waits' : 'ones wait'} for your choice, under Damaged.` : '',
    ].filter(Boolean).join(' ');
  });
  const onTheirWay = $derived(counts.way ?? 0);
  // Those that couldn't be written or go, asked for again together.
  let retrying = $state.raw(/** @type {typeof rows | null} */ (null));
  /** beside: into a folder beside the same release, which is there already (decision 0108). @param {FolderRow[]} [these] */
  async function tryAgain(these) {
    const of = these ?? (retrying ?? []).map((x) => x.r);
    const beside = these ? { beside: true } : {};
    retrying = null;
    const go = of.filter((r) => r.place === 'library').map((r) => r.folder);
    const write = of.filter((r) => r.place !== 'library' && r.proposal != null).map((r) => /** @type {number} */ (r.proposal));
    const results = [];
    if (write.length) results.push(await api(`/api/libraries/${library?.id ?? 0}/use`, { proposals: write, ...beside }));
    if (go.length && source) results.push(await api(`/api/libraries/${source.id}/move`, { folders: go, ...beside }));
    const bad = results.find((x) => !isOk(x.status));
    if (bad) failed(bad, 'They weren’t started again');
    else say(`${results.map((x) => startedOf(x.data.job)).join(' · ')} · progress in Jobs`);
    leftOutCouldnt(results.reduce((n, x) => n + (x.data?.couldnt ?? 0), 0));
    ticked = [];
    await Promise.all([loadFolders(), loadProposals(), pokeJobs()]);
  }
  /** Leave an album that couldn't go where it is, or list it again. @param {FolderRow} r @param {boolean} on */
  async function stay(r, on) {
    const result = await api(`/api/libraries/${library?.id ?? 0}/hints`, { folder: r.folder, hint: 'stay', on });
    if (!isOk(result.status)) return failed(result, 'That wasn’t kept');
    openFolder = null;
    await loadFolders();
    say(on ? `${leaf(r.folder)} stays where it is, under Kept copies` : `${leaf(r.folder)} is listed again`, { label: 'Undo', go: () => stay(r, !on) });
  }
  // Those not written as an album of theirs is there already: one of them can be opened and
  // looked at; all can be left where they are, for good.
  const already = $derived(filter === 'stuck' ? shown.filter((x) => x.st === 'stuck' && x.r.stuck?.at).map((x) => x.r.folder) : []);
  /** @param {string[]} folders @param {boolean} on */
  async function stayAll(folders, on) {
    const result = await api(`/api/libraries/${library?.id ?? 0}/hints`, { folder: folders[0], folders, hint: 'stay', on });
    if (!isOk(result.status)) return failed(result, 'That wasn’t kept');
    openFolder = null;
    await loadFolders();
    say(on ? `${count(folders.length, 'album')} left where they are, under Kept copies` : `${count(folders.length, 'album')} listed again`, { label: 'Undo', go: () => stayAll(folders, !on) });
  }
  // Those left without a sure release, to be looked for again together (0102).
  const afresh = $derived(LEFT[filter] ? shown.filter((x) => ['pick', 'none', 'failed'].includes(x.st) && !broken(x.r)).map((x) => x.r.folder) : []);
  /** Have these go: with a folder music comes from, its sheet says first what each gets (0105).
   *  @param {typeof rows} of @param {number} left how many sure ones aren't among them */
  function goWith(of, left) {
    leaving = leftSays(left);
    if (source && source.mode !== 'inplace') [withSure, toMove] = [of.map((x) => x.r), []];
    else usingMany = of;
  }
  /** @type {FolderRow | null} */
  let linking = $state(null);
  let link = $state('');
  /** Why the pasted link can't be used. */
  let linkBad = $state('');

  /** A release with what tells it from its other editions. @param {any} c */
  function editionOf(c) {
    const which = [region(c.country), c.year ?? ''].filter(Boolean).join(', ');
    return `${c.title}${which ? ` (${which})` : ''}`;
  }
  /** The release in view of an opened row's album, and whether it is another than the one in use.
   *  @typedef {{ part: number, chosen: any, other: boolean }} Seen */
  /** Use: the release a closed row names, or those in view in an opened one, one for each
   *  album of the folder; written at once, one not in use yet once it is looked up.
   *  @param {FolderRow} r @param {Seen[]} [seen] */
  async function use(r, seen = []) {
    if (r.proposal == null) return;
    const others = seen.filter((s) => s.other);
    const body = (/** @type {Seen} */ s) => ({ release: s.chosen.release, ...(s.part ? { part: s.part } : {}) });
    // A folder's albums are written together: all but the last are looked up before it.
    for (const s of others.slice(0, -1)) {
      let result = await api(`/api/proposals/${r.proposal}/pick`, body(s));
      let state = 'working';
      while (isOk(result.status) && state === 'working') {
        await new Promise((go) => setTimeout(go, 1000));
        result = await api(`/api/proposals/${r.proposal}`);
        state = result.data.proposal?.state;
      }
      if (!isOk(result.status)) failed(result, 'Its tags weren’t written');
      if (!isOk(result.status) || state !== 'picked') return void (await Promise.all([loadFolders(), loadProposals()]));
    }
    const last = others.at(-1) ?? seen[0];
    const result = await api(`/api/proposals/${r.proposal}/use`, last ? body(last) : {});
    if (!isOk(result.status)) {
      failed(result, 'Its tags weren’t written');
      return;
    }
    const which = listed((seen.length ? seen.map((s) => s.chosen) : r.release ? [r.release, ...r.parts.map((p) => p.release)] : [{ title: leaf(r.folder) }]).map(editionOf));
    const their = seen.length > 1 || (!seen.length && r.parts.length) ? 'their' : 'its';
    say(result.data.job?.kind === 'pick' ? `${which}: looking the release up, then ${their} tags are written` : `${which}: ${their} tags are being written`);
    ticked = ticked.filter((f) => f !== r.folder);
    await Promise.all([loadFolders(), loadProposals()]);
  }
  async function useMany() {
    const ids = (usingMany ?? []).map((x) => /** @type {number} */ (x.r.proposal));
    const result = await api(`/api/libraries/${library?.id ?? 0}/use`, { proposals: ids });
    usingMany = null;
    if (!isOk(result.status)) {
      failed(result, 'Their tags weren’t written');
      return;
    }
    say([startedOf(result.data.job), leftSays(result.data.left_out ?? 0), thereSays(result.data.there ?? 0), result.data.going ? `${result.data.going.toLocaleString('en-GB')} ${result.data.going === 1 ? 'was' : 'were'} on ${result.data.going === 1 ? 'its' : 'their'} way already` : '', 'progress in Jobs'].filter(Boolean).join(' · '));
    leftOutCouldnt(result.data.couldnt);
    ticked = [];
    await Promise.all([loadFolders(), loadProposals()]);
  }
  /** @param {FolderRow} r */
  async function keepOwn(r) {
    const result = await keepId(/** @type {number} */ (r.proposal));
    if (isOk(result.status)) say(`${r.title || leaf(r.folder)} keeps the MusicBrainz ID it has, and is ready to ${source?.mode ?? 'copy'}`);
    else failed(result, 'It wasn’t put back');
  }
  /** @param {FolderRow} r @param {boolean} [many] */
  async function addToLibrary(r, many = false) {
    if (r.proposal == null) return;
    const result = await api(`/api/proposals/${r.proposal}/add`, {});
    if (!isOk(result.status)) {
      failed(result, 'It wasn’t added to Library');
      return;
    }
    ticked = ticked.filter((f) => f !== r.folder);
    // From another folder it is Library's once it goes there: that is asked first (0092).
    if (source && !many && !r.copied) toMove = [r.folder];
    else say(source && !r.copied ? `${r.title || leaf(r.folder)} is ready to ${source.mode} into the library` : `${r.title || leaf(r.folder)} is in Library now`);
    await loadFolders();
  }
  async function addMany() {
    for (const x of bulk.edited) await addToLibrary(x.r, true);
  }
  async function lookUp() {
    if (!linking || linking.proposal == null) return;
    const result = await api(`/api/proposals/${linking.proposal}/pick`, { release: link });
    if (result.status === 422) {
      const says = 'That isn’t the address of a release.';
      linkBad = result.data.error === 'album link' ? sentence(result, says) : says;
      return;
    }
    if (!isOk(result.status)) {
      failed(result, 'The release wasn’t looked up');
      return;
    }
    const folder = linking.folder;
    // The one in view as soon as it is found.
    const { release } = result.data.job?.params ?? {};
    if (release) viewing = { ...viewing, [folder]: release };
    linking = null;
    link = '';
    linkBad = '';
    openFolder = folder;
    say(`${startedOf(result.data.job)} · it shows among the releases it could be, to use`);
    await Promise.all([loadFolders(), loadProposals()]);
  }
  async function checkNow() {
    const check = await checkLibrary();
    if (check) say(checkSaid(check));
  }
  /** @param {number} pid */
  async function undo(pid) {
    const result = await undoPick(pid);
    if (!isOk(result.status)) failed(result, 'The pick wasn’t undone');
    else say('Undone · the album uses the release it was identified as');
  }
  /** @param {number} pid @param {string} how */
  async function pairChoice(pid, how) {
    const result = await choosePair(pid, how);
    if (!isOk(result.status)) failed(result, 'That wasn’t kept');
    else say(how === 'wait' ? 'Undone · both wait for you to choose' : 'Chosen for the two');
  }
  /** @param {string} folder @param {boolean} on */
  async function apart(folder, on) {
    const result = await discsApart(folder, on);
    if (!isOk(result.status)) {
      failed(result, on ? 'The discs weren’t set apart' : 'The discs weren’t joined');
      return;
    }
    openFolder = null;
    say(on ? 'Each disc folder is an album of its own now · identify them to see what they are' : 'The discs are one album again · identify it to see what it is');
    identifying = result.data.folders;
  }
  /** @param {string} folder @param {boolean} on */
  async function leave(folder, on) {
    const result = await leaveTracks(folder, on);
    if (!isOk(result.status)) {
      failed(result, 'That wasn’t kept');
      return;
    }
    say(on ? 'They stay where they are · identify the album again to leave them out' : 'They go with their album · identify it again to gather them');
    identifying = result.data.folders;
  }
  const SEVERAL_SAYS = 'The folder is looked at song by song, each song on its own, as one that holds several albums.';
  /** What is done once Identify is confirmed for a folder, and not before: "It is one album" on a
   *  mixed folder's screen, or "It holds several albums" on a row, changes nothing if the sheet
   *  is cancelled. @type {(() => Promise<boolean>) | null} */
  let hinted = $state.raw(null);
  /** What the sheet says of how the folder is looked at, with a hint. */
  let hintSays = $state('');
  /** @param {string} folder @param {(folder: string, on: boolean) => Promise<{ status: number, data: Record<string, any> }>} hint @param {string} [says] */
  function afterAsking(folder, hint, says = '') {
    hintSays = says;
    hinted = async () => {
      const result = await hint(folder, true);
      if (isOk(result.status)) return true;
      failed(result, 'That wasn’t kept');
      return false;
    };
    identifying = [folder];
  }
  /** @param {string} folder @param {boolean} on */
  async function one(folder, on) {
    const result = await asOne(folder, on);
    if (!isOk(result.status)) {
      failed(result, 'That wasn’t kept');
      return;
    }
    say(on ? 'It is one album from now · identify it again to see what it is' : 'Its albums are split from now · identify it again to see them');
    identifying = result.data.folders;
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

  /** The opened row: the releases it could be, the one in view's tracks beside the folder's
   *  files, and what can be done. @param {typeof rows[number]} x */
  function opened(x) {
    const r = x.r;
    // The releases it was compared with aren't its own (decision 0097).
    if (r.loose) return { loading: false, blocks: [] };
    const d = r.proposal != null ? match.details[r.proposal] : null;
    const p = d?.proposal;
    if (r.proposal != null && !p) return { loading: true, blocks: [] };
    if (!p) return { loading: false, blocks: [] };
    const parts = /** @type {any[]} */ (p.chosen?.parts ?? []);
    const busy = ['working', 'editing', 'applying', 'applied', 'up to date'].includes(p.state);
    const blocks = (parts.length ? parts : [null]).map((part, n) => {
      const cands = /** @type {any[]} */ (part ? (part.candidates ?? []) : (p.candidates ?? []));
      const usedRelease = part ? part.release : p.chosen?.release;
      const used = usedRelease ? cands.findIndex((c) => c.release === usedRelease) : -1;
      const key = n ? `${r.folder}#${n}` : r.folder;
      const seen = cands.findIndex((c) => c.release === viewing[key]);
      const v = seen < 0 ? Math.max(used, 0) : seen;
      const c = cands[v];
      const best = cands[0];
      const list = cands.map((cand, i) => {
        const elsewhere = (cand.source ?? MB) !== MB;
        const fp = elsewhere ? '' : cand.acoustid?.files ? `Fingerprints agree on ${cand.acoustid.agree} of ${cand.acoustid.files}` : '';
        const missing = cand.missing_tracks ? `${count(cand.missing_tracks, 'track')} with no file` : '';
        const diff = differs(cand.penalties ?? {});
        return {
          pct: `${score(cand.distance)}%`,
          color: score(cand.distance) >= needed(folders.threshold) ? '#7ed6bc' : score(cand.distance) >= 85 ? '#b9d98c' : '#e0a758',
          title: cand.title ?? '',
          meta: [cand.artist, cand.year ?? 'no year', region(cand.country) || '', cand.media ?? '', `${cand.tracks} tracks`, elsewhere ? cand.source : ''].filter(Boolean).join(' · '),
          says: [fp, missing, diff ? `differs in: ${diff}` : '', i > 0 && Number(cand.distance) - Number(best.distance) < TIE ? 'as close as the best' : ''].filter(Boolean).join(' · '),
          sel: i === v,
          inUse: i === used,
          pick: () => (viewing = { ...viewing, [key]: cand.release }),
        };
      });
      /** @type {{ n: string, title: string, file: string, level: number, missing?: boolean, stays?: boolean, away?: boolean }[]} */
      let tracks = [];
      if (c) {
        tracks = [
          ...(c.files ?? []).map((/** @type {any} */ f) => ({ disc: f.disc ?? 1, n: String(f.track ?? ''), title: f.title ?? '', file: f.file, level: level(f), away: r.pulls.some((x) => `${x.folder}/${x.file}` === f.file) })),
          ...(c.missing ?? []).map((/** @type {any} */ t) => ({ disc: t.disc ?? 1, n: String(t.track ?? ''), title: t.title ?? '', file: 'No file', level: 0, missing: true })),
        ].sort((a, b) => a.disc - b.disc || Number(a.n) - Number(b.n));
        if (!(c.missing ?? []).length && c.missing_tracks) tracks.push({ n: '', title: `${count(c.missing_tracks, 'track')} of this release`, file: 'No file', level: 0, missing: true });
        for (const name of c.extra_files ?? []) tracks.push({ n: '', title: name, file: c.copies && name in c.copies ? `A second copy of track ${c.copies[name]} · stays where it is` : 'Fits no track · stays where it is', level: 0, stays: true });
        // Listed on their tracks too: which song each is has to be seen to be believed.
        for (const t of tracks) if ((c.stays ?? []).includes(t.file)) t.file = `${t.file} · another song, stays where it is`;
        // Of the folder, not of either album in it.
        for (const name of n ? [] : r.unread) tracks.push({ n: '', title: name, file: 'Can’t be read · stays where it is', level: 0, missing: true });
      }
      return {
        label: parts.length ? `Releases the ${count(part.files.length, 'file')} of ${(cands.find((x) => x.release === usedRelease) ?? best)?.title ?? ''} could be` : 'Releases it could be',
        cands: list,
        at: v,
        chosen: c,
        tracks,
        tracksLabel: c ? `${c.title}: its tracks and the folder’s files` : '',
        part: n,
        canUse: !!c && !busy && (v !== used || ['sure', 'picked', 'review'].includes(p.state)),
        other: !!c && v !== used,
      };
    });
    return { loading: false, blocks };
  }

  /** The note and buttons of an opened row. @param {typeof rows[number]} x @param {ReturnType<typeof opened>} o */
  function body(x, o) {
    const r = x.r;
    /** @type {{ label: string, cls: string, go: () => void }[]} */
    const acts = [];
    // Use: with the tracks of the release in view; for a folder of several albums, which are
    // written together, one beneath them all.
    /** @type {{ part: number, label: string, go: () => void } | null} */
    let useOne = null;
    /** @type {{ label: string, go: () => void } | null} */
    let useAll = null;
    let note = '';
    const first = o.blocks[0];
    const c = first?.chosen;
    const again = { label: 'Identify again', cls: 'cq-btn--primary', go: () => (identifying = [r.folder]) };
    if (x.st === 'stuck') {
      const there = r.stuck?.there;
      const both = there ? ` There: ${count(there.files, 'file')}${there.formats.length ? `, ${there.formats.join(' and ')}` : ''}. This one: ${count(r.files, 'file')}, ${r.formats.join(' and ')}.` : '';
      note = `${whyNot(r)}.${both}${r.stuck?.part ? '' : ' Nothing of it was changed.'}${r.stuck?.code === 'changed' ? ' Identified again, it is looked at as it is now.' : ''}`;
      const retry = { label: 'Try again', cls: 'cq-btn--primary', go: () => (retrying = [x]) };
      if (r.stuck?.at) acts.push({ label: 'See the one in Library', cls: 'cq-btn--primary', go: () => ((albums.open = r.stuck?.at ?? null), go('library')) }, { label: 'Leave this one here', cls: 'cq-btn--quiet', go: () => stay(r, true) }, { label: `${!source ? 'Write' : copies_ ? 'Copy' : 'Move'} it beside that one`, cls: 'cq-btn--quiet', go: () => tryAgain([r]) }, { ...retry, cls: 'cq-btn--ghost' });
      else acts.push(...(r.stuck?.code === 'changed' || r.stuck?.code === 'gone' ? [again, { ...retry, cls: 'cq-btn--quiet' }] : [retry]), { label: 'Edit', cls: 'cq-btn--ghost', go: () => (editing = r.folder) });
      if (findable(r)) acts.push({ label: 'Find the release…', cls: 'cq-btn--ghost', go: () => (finding = r) });
    } else if (['sure', 'picked', 'pick'].includes(x.st) && c) {
      const several = r.parts.length > 0;
      const which = several ? 'the albums’ tags' : `${c.title}’s tags`;
      // Those on a track of it: the others stay as they are.
      const on = o.blocks.reduce((sum, bl) => sum + (bl.chosen?.files?.length ?? 0), 0);
      const these = on === r.files ? `the folder’s ${count(on, 'file')}` : `${on} of the folder’s files`;
      note = `${x.st === 'pick' ? `${why(r)} ` : ''}${
        source
          ? `Use ${copies_ ? 'copies' : 'moves'} ${these} into ${source.copy_to}, with ${which}, and ${several ? 'they show' : 'the album shows'} in Library.`
          : `Use writes ${which} to ${these} now, and ${several ? 'they move' : 'the album moves'} to Library.`
      }${x.changed ? ' What was added since it was identified is left as it is.' : ''} Names, cover and the rest are done there, and its Changes can undo it.`;
      const seen = o.blocks.filter((bl) => bl.canUse && bl.chosen);
      if (r.parts.length && seen.length > 1) useAll = { label: seen.length === 2 ? 'Use both' : `Use all ${seen.length}`, go: () => use(r, seen) };
      else if (seen.length) useOne = { part: seen[0].part, label: `Use ${editionOf(seen[0].chosen)}`, go: () => use(r, seen) };
      if (findable(r)) acts.push({ label: 'Find the release…', cls: x.st === 'pick' ? 'cq-btn--quiet' : 'cq-btn--ghost', go: () => (finding = r) });
      if (x.st === 'pick' && !r.parts.length) acts.push({ label: 'It holds several albums', cls: 'cq-btn--ghost', go: () => afterAsking(r.folder, asSeveral, SEVERAL_SAYS) });
      acts.push({ label: 'Edit', cls: 'cq-btn--ghost', go: () => (editing = r.folder) });
      if (x.st !== 'sure' && r.proposal != null && !r.parts.length) acts.push({ label: 'Paste a release link', cls: 'cq-btn--ghost', go: () => ((linking = r), (link = ''), (linkBad = '')) });
      if (x.st === 'picked' && r.undo && r.proposal != null) acts.push({ label: 'Undo the pick', cls: 'cq-btn--ghost', go: () => undo(/** @type {number} */ (r.proposal)) });
    } else if (x.st === 'new') {
      note = `${x.is}. Identify looks it up on MusicBrainz and AcoustID; what it finds shows here.`;
      acts.push({ label: 'Identify', cls: 'cq-btn--primary', go: () => (identifying = [r.folder]) }, { label: 'Edit', cls: 'cq-btn--ghost', go: () => (editing = r.folder) });
    } else if (x.st === 'none' && broken(r)) {
      note = '';
    } else if (x.st === 'none' || x.st === 'failed') {
      note = x.st === 'failed' && r.loose?.broken ? (r.error ?? '') : x.st === 'failed' ? `The last look-up failed${r.error ? `: ${r.error.replace(/\.$/, '')}` : ''}. Identify tries again.` : `${x.is}. Find the release looks again by the names you type. Or edit its tags yourself, every field; the folder then stays here until you add it to Library.`;
      if (x.st === 'failed') acts.push({ label: 'Try again', cls: 'cq-btn--primary', go: () => (identifying = [r.folder]) });
      if (x.changed) acts.push(again);
      if (findable(r)) acts.push({ label: 'Find the release…', cls: x.st === 'failed' || x.changed ? 'cq-btn--ghost' : 'cq-btn--primary', go: () => (finding = r) });
      if (x.st === 'none' && !broken(r)) acts.push({ label: 'It holds several albums', cls: 'cq-btn--ghost', go: () => afterAsking(r.folder, asSeveral, SEVERAL_SAYS) });
      acts.push({ label: 'Edit', cls: 'cq-btn--ghost', go: () => (editing = r.folder) });
      if (r.proposal != null) acts.push({ label: 'Paste a release link', cls: 'cq-btn--ghost', go: () => ((linking = r), (link = ''), (linkBad = '')) });
    } else if (x.st === 'loose') {
      note = `${x.is}. Nothing is written by that.`;
      acts.push(again, { label: 'It is one album', cls: 'cq-btn--ghost', go: () => one(r.folder, true) }, { label: 'Edit', cls: 'cq-btn--ghost', go: () => (editing = r.folder) });
    } else if (x.st === 'edited') {
      note = `Its tags were written by hand: ${x.is}. It stays here until you add it to Library.`;
      acts.push({ label: 'Add to Library', cls: 'cq-btn--primary', go: () => addToLibrary(r) }, { label: 'Edit', cls: 'cq-btn--ghost', go: () => (editing = r.folder) });
    } else if (x.st === 'clash' && r.pair) {
      note = `${listed(r.pair.with.map(leaf))} matched the same release, so both would be renamed into one folder. Same new folder is set to Wait for you: choose what happens to the two.`;
      acts.push(
        { label: 'Leave one where it is', cls: 'cq-btn--primary', go: () => pairChoice(/** @type {number} */ (r.proposal), 'leave') },
        { label: 'Keep them apart', cls: 'cq-btn--quiet', go: () => pairChoice(/** @type {number} */ (r.proposal), 'apart') },
      );
      // One of them can be another release after all.
      if (first?.canUse && first.other && c) useOne = { part: 0, label: `Use ${editionOf(c)}`, go: () => use(r, [first]) };
      if (findable(r)) acts.push({ label: 'Find the release…', cls: 'cq-btn--ghost', go: () => (finding = r) });
      acts.push({ label: 'Edit', cls: 'cq-btn--ghost', go: () => (editing = r.folder) });
    } else if (x.st === 'left') {
      note = r.pair ? `${leaf(r.folder)} matched the same release as ${listed(r.pair.with.map(leaf))}. ${r.pair.with.length === 1 ? `${leaf(r.pair.with[0])} is the copy that is used` : 'One of them is the copy that is used'}, and this one stays as it is.` : 'Another copy of this release is the one used. This one stays as it is.';
      if (r.pair?.mode === 'wait' && r.chose) acts.push({ label: 'Undo', cls: 'cq-btn--quiet', go: () => pairChoice(/** @type {number} */ (r.proposal), 'wait') });
      else acts.push({ label: 'Change in Settings', cls: 'cq-btn--quiet', go: () => ((settingsView.tab = 'profiles'), go('settings')) });
      // What an ordinary copy offers: another release for it, a look for one, an edit, or both side by side.
      if (first?.canUse && first.other && c) useOne = { part: 0, label: `Use ${editionOf(c)}`, go: () => use(r, [first]) };
      if (r.proposal != null && r.pair) acts.push({ label: `${!source ? 'Write' : copies_ ? 'Copy' : 'Move'} it anyway beside it`, cls: 'cq-btn--quiet', go: () => pairChoice(/** @type {number} */ (r.proposal), 'apart') });
      if (findable(r)) acts.push({ label: 'Find the release…', cls: 'cq-btn--ghost', go: () => (finding = r) });
      acts.push({ label: 'Edit', cls: 'cq-btn--ghost', go: () => (editing = r.folder) });
    } else if (x.st === 'working') {
      note = 'The release is being looked up. One you used has its tags written next; one from a link you pasted shows here, to use.';
    } else if (x.st === 'writing') {
      note = source ? `Its release’s tags are written as it is ${copies_ ? 'copied' : 'moved'} into the library, when its turn comes. Progress in Jobs.` : 'Its tags are being written now. Progress in Jobs.';
    } else if (x.st === 'editing') {
      note = 'Its edit is being worked out, then written.';
    } else if (x.st === 'waiting') {
      note = 'One of Library’s actions is writing it now. Identify it once that is done.';
      acts.push({ label: 'Open Library', cls: 'cq-btn--quiet', go: () => go('library') });
    } else if (x.st === 'stays') {
      note = `${whyNot(r)}. This one stays where it is, and isn’t to do.`;
      if (r.stuck?.at) acts.push({ label: 'See the one in Library', cls: 'cq-btn--quiet', go: () => ((albums.open = r.stuck?.at ?? null), go('library')) }, { label: `${!source ? 'Write' : copies_ ? 'Copy' : 'Move'} it beside that one`, cls: 'cq-btn--quiet', go: () => tryAgain([r]) });
      acts.push({ label: 'List it again', cls: 'cq-btn--quiet', go: () => stay(r, false) });
    } else if (x.st === 'kept') {
      note = 'Library has this release too, and you keep both: this folder stays as it is, and isn’t to do.';
      acts.push({ label: 'List under Duplicates again', cls: 'cq-btn--quiet', go: async () => {
        if (r.release && (await keepBoth(r.release.release, false, 'Listed under Duplicates again'))) filter = 'dupes';
      } });
    } else if (x.st === 'copyhand') {
      note = 'Its tags were edited by hand, and this folder is never written to, so its copy carries the edit. The copy waits until you add it to Library; Edit changes the copy.';
      acts.push({ label: 'Add to Library', cls: 'cq-btn--primary', go: () => addToLibrary(r) }, { label: 'Edit', cls: 'cq-btn--ghost', go: () => (editing = r.folder) });
    } else if (x.st === 'ready' && r.copy_gone) {
      note = `Its copy is no longer in the library. It goes into ${library?.copy_to} again when you say so, in a folder named by the library’s pattern.`;
      acts.push({ label: r.goes === 'copy' ? 'Copy…' : 'Move…', cls: 'cq-btn--primary', go: () => (toMove = [r.folder]) });
    } else if (x.st === 'ready') {
      note = `Every file has a MusicBrainz release ID in its tags, so it wasn’t looked up. The ID itself isn’t checked: if you doubt it, Identify looks the folder up. It goes into ${library?.copy_to} when you say so, in a folder named by the library’s pattern, and shows in Library.`;
      acts.push({ label: r.goes === 'copy' ? 'Copy…' : 'Move…', cls: 'cq-btn--primary', go: () => (toMove = [r.folder]) }, { label: 'Identify', cls: 'cq-btn--ghost', go: () => (identifying = [r.folder]) });
    } else if (x.st === 'going') {
      note = 'It is on its way into the library. Progress in Jobs.';
    } else if (x.st === 'done') {
      const later = r.after?.length ?? 0;
      note = `Its tags are written. Names, cover and the rest are in Library.${later ? ` ${count(later, 'file')} came after it was copied, and ${later === 1 ? 'is' : 'are'} only in the folder it came from. Identify again looks at the folder as it is now.` : ''}`;
      if (later) acts.push({ label: 'Identify again', cls: 'cq-btn--primary', go: () => (identifying = [r.folder]) });
      acts.push({ label: 'Open in Library', cls: 'cq-btn--ghost', go: () => openInLibrary(r) });
      const n = r.loose?.left ?? 0;
      if (n && r.proposal != null) acts.push({ label: n === 1 ? 'List the track left out again' : `List the ${n.toLocaleString('en-GB')} tracks left out again`, cls: 'cq-btn--ghost', go: () => listLeft(/** @type {number} */ (r.proposal), x.name) });
    }
    // Looked up though its files name a release already: that one is a way back.
    if (source && r.named && r.proposal != null && ['sure', 'picked', 'pick', 'none', 'failed', 'loose'].includes(x.st)) {
      note = `${note} Its files had a MusicBrainz ID before it was looked up: Keep the ID it has puts it back under Has MusicBrainz ID.`.trim();
      acts.push({ label: 'Keep the ID it has', cls: 'cq-btn--quiet', go: () => keepOwn(r) });
    }
    // How folders make albums, as the user chose (0076 to 0078).
    const free = !['working', 'writing', 'editing', 'kept', 'stays', 'stuck', 'done', 'copyhand', 'ready', 'going'].includes(x.st);
    if (r.pieces.length > 1 && free) acts.push({ label: 'Identify each folder on its own', cls: 'cq-btn--ghost', go: () => apart(r.folder, true) });
    if (r.apart && free && r.pieces.length <= 1) acts.push({ label: 'Join the discs again', cls: 'cq-btn--ghost', go: () => apart(/** @type {string} */ (r.apart), false) });
    if (r.pulls.length && free) acts.push(r.leave ? { label: 'Move them here', cls: 'cq-btn--ghost', go: () => leave(r.folder, false) } : { label: 'Leave them there', cls: 'cq-btn--ghost', go: () => leave(r.folder, true) });
    if (r.parts.length && free && !r.whole) acts.push({ label: 'Identify as one album', cls: 'cq-btn--ghost', go: () => one(r.folder, true) });
    if (r.whole && free) acts.push({ label: r.parts.length ? 'Split into two albums' : 'It isn’t one album', cls: 'cq-btn--ghost', go: () => one(r.folder, false) });
    return { note, acts, useOne, useAll, again: x.changed && c ? again : null };
  }

  /** Another release in view: its tracks open under it on a phone, and what was open above it
   *  closes, so the one tapped is kept where it was. @param {MouseEvent} event @param {() => void} pick */
  async function look(event, pick) {
    const card = /** @type {HTMLElement} */ (event.currentTarget);
    const was = card.getBoundingClientRect().top;
    pick();
    await settled();
    window.scrollBy(0, card.getBoundingClientRect().top - was);
  }

  /** The row's own button, in the closed row. @param {typeof rows[number]} x */
  function main(x) {
    const r = x.r;
    if (x.changed) return openFolder === r.folder ? { label: 'Close', cls: 'cq-btn--quiet', go: () => toggle(r.folder) } : { label: 'Identify again', cls: 'cq-btn--primary', go: () => (identifying = [r.folder]) };
    // A folder that couldn’t be looked up says what it does: it is identified again.
    if (x.st === 'new' || x.st === 'failed') return { label: x.st === 'failed' ? 'Try again' : 'Identify', cls: 'cq-btn--quiet', go: () => (identifying = [r.folder]) };
    // Opened, its Use stands with the tracks of the release in view.
    if ((x.st === 'sure' || x.st === 'picked') && r.release) return openFolder === r.folder ? { label: 'Close', cls: 'cq-btn--quiet', go: () => toggle(r.folder) } : { label: 'Use', cls: 'cq-btn--primary', go: () => use(r) };
    if (x.st === 'stuck') return { label: openFolder === r.folder ? 'Close' : 'Choose', cls: 'cq-btn--quiet', go: () => toggle(r.folder) };
    if (x.st === 'stays') return { label: openFolder === r.folder ? 'Close' : 'Choose', cls: 'cq-btn--ghost', go: () => toggle(r.folder) };
    if ((x.st === 'going' || x.st === 'writing') && source) return { label: 'Open Jobs', cls: 'cq-btn--ghost', go: () => go('jobs') };
    if (x.st === 'loose') return { label: 'Identify again', cls: 'cq-btn--primary', go: () => (identifying = [r.folder]) };
    if (x.st === 'pick' || x.st === 'clash' || x.st === 'left') return { label: openFolder === r.folder ? 'Close' : x.st === 'pick' ? 'Pick a release' : 'Choose', cls: 'cq-btn--quiet', go: () => toggle(r.folder) };
    if (x.st === 'kept') return { label: openFolder === r.folder ? 'Close' : 'Choose', cls: 'cq-btn--ghost', go: () => toggle(r.folder) };
    if (x.st === 'none' && broken(r)) return null;
    if (x.st === 'none') return findable(r) ? { label: 'Find the release…', cls: 'cq-btn--quiet', go: () => (finding = r) } : { label: 'Edit', cls: 'cq-btn--quiet', go: () => (editing = r.folder) };
    if (x.st === 'edited') return { label: 'Add to Library', cls: 'cq-btn--primary', go: () => addToLibrary(r) };
    if (x.st === 'ready') return { label: r.goes === 'copy' ? 'Copy…' : 'Move…', cls: 'cq-btn--quiet', go: () => (toMove = [r.folder]) };
    if (x.st === 'copyhand') return { label: 'Add to Library', cls: 'cq-btn--primary', go: () => addToLibrary(r) };
    if (x.st === 'done') return { label: 'Open in Library', cls: 'cq-btn--ghost', go: () => openInLibrary(r) };
    if (x.st === 'waiting') return { label: 'Open Library', cls: 'cq-btn--ghost', go: () => go('library') };
    return null;
  }
  /** @param {FolderRow} r */
  function openInLibrary(r) {
    // A copy is an album of the library's, by the folder it has there (decision 0092).
    albums.open = r.copied ?? r.folder;
    go('library');
  }
  // The rows shown now: the first, up to the cap, group by group (0084).
  const list = $derived(shown.slice(0, cap));
  const parts = $derived.by(() => {
    let left = cap;
    const out = [];
    for (const g of groups) {
      if (left <= 0) break;
      out.push({ ...g, show: g.open ? g.rows.slice(0, left) : [] });
      left -= g.open ? g.rows.length : 1;
    }
    return out;
  });
  // The list moves by itself too, as folders are identified: its rows stay as they are, and
  // only a press on one that wasn't under the finger yet a moment ago is dropped.
  const MOVED = 400;
  /** @type {HTMLDivElement | undefined} */
  let listBox = $state();
  /** Where the rows were before each move of the last moment. @type {{ at: number, rows: { id: string, top: number, bottom: number }[] }[]} */
  let before = [];
  let beforeOf = '';
  $effect.pre(() => {
    void [list, parts];
    const of = `${library?.id} ${filter} ${by}`;
    const at = performance.now();
    const rows = [...(untrack(() => listBox)?.querySelectorAll('.id-row') ?? [])].map((el) => {
      const { top, bottom } = el.getBoundingClientRect();
      return { id: el.id, top, bottom };
    });
    // Another list, as asked for here, didn't move.
    before = of === beforeOf && rows.length ? [...before.filter((b) => at - b.at < MOVED), { at, rows }] : [];
    beforeOf = of;
  });
  /** @param {MouseEvent} event */
  function dropStray(event) {
    const el = /** @type {Element} */ (event.target);
    const row = el.closest('.cq-btn') && el.closest('.id-row');
    // From the keyboard, a press is on the button in focus, wherever that is by now.
    if (!row || !event.detail) return;
    const y = event.clientY;
    const now = performance.now();
    if (before.every((b) => now - b.at > MOVED || b.rows.some((r) => r.id === row.id && r.top <= y && y < r.bottom))) return;
    event.stopPropagation();
    say('The list moved just then, so nothing was done. Press again.');
  }
  const total = $derived(by === 'none' ? shown.length : groups.reduce((n, g) => n + (g.open ? g.rows.length : 0), 0));
  const more = $derived(Math.max(0, total - (by === 'none' ? list.length : parts.reduce((n, g) => n + g.show.length, 0))));
  const checkedSays = $derived(check ? `${checkFailed(check.scan) ? 'Couldn’t be checked' : 'Checked'} ${when(check.finished)}${counts.new ? ` · ${count(counts.new, 'folder')} not identified` : ''}` : 'Not checked yet');
</script>

{#snippet row(/** @type {typeof rows[number]} */ x)}
  {#if x.mixed}
    <MixedRow row={x.r} name={x.name} done={!source || source.mode === 'inplace' ? 'written' : source.mode === 'copy' ? 'copied' : 'moved'} changed={x.changed ? x.relSays : ''} identify={() => (identifying = [x.r.folder])} open={() => openHere({ mixed: x.r.proposal ?? undefined, from: 'Identify' })} />
  {:else}{@render plain(x)}{/if}
{/snippet}
{#snippet plain(/** @type {typeof rows[number]} */ x)}
  {@const isOpen = openFolder === x.r.folder}
  {@const b = main(x)}
  {@const canTick = canTickAll.has(x)}
  <div class="id-row {isOpen ? 'is-open' : ''}" style="--st: {x.color};" id={rowId(x.r.folder)}>
    <div class="id-main">
      <button type="button" class="cq-check {isTicked.has(x.r.folder) ? 'is-on' : ''} {canTick ? '' : 'is-none'}" aria-label="Tick {x.name}" disabled={!canTick} onclick={() => tick(x.r.folder)}><span class="cq-check__box"></span></button>
      <button type="button" class="id-text" aria-expanded={isOpen ? 'true' : 'false'} onclick={() => toggle(x.r.folder)}>
        <span class="id-sico"><svg viewBox="0 0 24 24" aria-hidden="true">{@html ICONS[x.icon]}</svg></span>
        <span class="id-name"><strong>{x.name}</strong><span class="cq-path">{x.pathSays}</span></span>
      </button>
      <div class="id-rel"><span class="id-st">{x.stSays}</span><span>{x.relSays}{x.uses && !isOpen ? ` ${x.uses}` : ''}</span>{#if x.dmg}<span class="id-dmg {x.dmg.cls}">{x.dmg.says}</span>{/if}</div>
      <div class="id-act">{#if b}<button type="button" class="cq-btn {b.cls}" disabled={held(x.r)} onclick={() => press(x.r.folder, b.go)}>{b.label}</button>{/if}</div>
    </div>
    {#if isOpen}
      {@const o = opened(x)}
      {@const bd = body(x, o)}
      <div class="id-body">
        {#if o.loading}
          <p class="cq-hint">Reading what was found…</p>
        {:else}
          <!-- The releases, and the tracks of the one in view: beside them, or on a phone under
               the one chosen, with Use below (0069, 0101; design/screens/Many.dc.html). -->
          {#each o.blocks as bl (bl.part)}
            {#if bl.cands.length}
              <span class="gx-label">{bl.label}</span>
              <div class="id-pick" style="grid-template-rows: repeat({bl.cands.length}, auto) 1fr;">
                <div class="id-cands" role="radiogroup" aria-label={bl.label}>
                  {#each bl.cands as c, ci (ci)}
                    <button type="button" role="radio" aria-checked={c.sel ? 'true' : 'false'} class="id-cand {c.sel ? 'is-on' : ''}" style="--st: {c.color}; order: {ci * 2};" onclick={(event) => look(event, c.pick)}>
                      <span class="id-pct">{c.pct}</span>
                      <strong>{c.title}{#if c.inUse}<span class="id-inuse">In use</span>{/if}</strong>
                      <span>{c.meta}</span>
                      {#if c.says}<em>{c.says}</em>{/if}
                    </button>
                  {/each}
                </div>
                <div class="id-side" style="order: {bl.at * 2 + 1}; grid-row: 1 / span {bl.cands.length + 1};">
                  <div class="id-sidehead">
                    <span class="gx-label">{bl.tracksLabel}</span>
                    {#if bd.again && bl.part === 0}<button type="button" class="cq-btn cq-btn--primary" onclick={bd.again.go}>{bd.again.label}</button>{/if}
                    {#if bd.useOne?.part === bl.part}{@const u = bd.useOne}<button type="button" class="cq-btn {bd.again ? 'cq-btn--quiet' : 'cq-btn--primary'}" disabled={held(x.r)} onclick={() => press(x.r.folder, u.go)}>{u.label}</button>{/if}
                  </div>
                  {#if bl.tracks.length}
                    <div class="id-tracks" role="table" aria-label={bl.tracksLabel}>
                      <div class="id-trk is-head" role="row"><span role="columnheader">#</span><span role="columnheader">Track</span><span role="columnheader" class="id-fcol">File</span><span role="columnheader"></span></div>
                      {#each bl.tracks as t, ti (ti)}
                        <div class="id-trk {t.missing ? 'is-miss' : ''} {t.stays ? 'is-stray' : ''} {t.away ? 'is-away' : ''}" role="row">
                          <span role="cell">{t.n}</span>
                          <span role="cell">{t.title}<small class="id-fin">{t.file}</small></span>
                          <small role="cell" class="id-fcol">{t.file}</small>
                          <span role="cell">{#if t.level}<span class="id-meter lv{t.level}" role="img" aria-label={LEVELS[t.level]} title={LEVELS[t.level]}><i></i><i></i><i></i><i></i><i></i></span>{/if}</span>
                        </div>
                      {/each}
                    </div>
                  {/if}
                </div>
              </div>
            {/if}
          {/each}
          {#if bd.useAll}{@const u = bd.useAll}<div class="id-bodyacts"><button type="button" class="cq-btn {bd.again ? 'cq-btn--quiet' : 'cq-btn--primary'}" disabled={held(x.r)} onclick={() => press(x.r.folder, u.go)}>{u.label}</button></div>{/if}
          {#each x.notes as n, ni (ni)}<p class="cq-hint">{n}</p>{/each}
          {#if bd.note}<p class="cq-hint">{bd.note}</p>{/if}
          <AlbumChanges folder={x.r.folder} title={x.name} quiet={true} />
          {#if bd.acts.length}
            <div class="id-bodyacts">
              {#each bd.acts as a, ai (ai)}<button type="button" class="cq-btn {a.cls}" disabled={held(x.r)} onclick={() => press(x.r.folder, a.go)}>{a.label}</button>{/each}
            </div>
          {/if}
        {/if}
      </div>
    {/if}
  </div>
{/snippet}

{#if mixed}
  <MixedScreen row={mixed.r} library={library?.id ?? 0} name={mixed.name} goes={source && source.mode !== 'inplace' ? source.mode : null} changed={mixed.changed ? mixed.relSays : ''} identify={() => (identifying = [mixed.r.folder])} oneAlbum={() => afterAsking(mixed.r.folder, asOne)} edit={() => (editing = mixed.r.folder)} />
{:else}
<div class="cq-page" style="max-width: none;">
  <div class="cq-pagehead">
    <div class="cq-stack" style="gap: 4px; min-width: 0;">
      <h1 class="cq-h1">Identify</h1>
      <p class="cq-sub" style="margin: 0;">
        {#if source}
          Every folder in <span class="cq-path">{source.folder}</span>, and the release it is. From here the albums are {source.mode === 'copy' ? 'copied' : 'moved'} into <span class="cq-path">{source.copy_to}</span>, and then show in Library.
        {:else}
          Every folder in {library?.name ?? 'the library'}, and the release it is. Use a release and its tags are written to the folder’s files at once; the album then moves to Library.
        {/if}
      </p>
    </div>
    <div class="id-checked"><span>{checkedSays}</span><button type="button" class="cq-btn cq-btn--quiet" onclick={() => (asking = true)}>Check again</button></div>
  </div>

  <EmptyNotice />
  {#if sides.length}
    <div class="id-by">
      <span id="id-where">Folders in</span>
      <div class="cq-seg" role="group" aria-labelledby="id-where">
        {#each sides as s (s.id)}<button type="button" class={library?.id === s.id ? 'is-on' : ''} aria-pressed={library?.id === s.id ? 'true' : 'false'} onclick={() => (identifyIn.id = s.id)}><span class="cq-path">{s.folder}</span> · {s.n.toLocaleString('en-GB')}</button>{/each}
      </div>
    </div>
  {/if}

  {#if !here}
    <ListWait what="list of folders" path="/matches" failed={folders.failed} again={loadFolders} />
  {:else if unchecked}
    <div class="cq-empty">
      <h2 class="cq-h2" style="margin: 0;">Nothing to identify yet</h2>
      <p class="cq-sub" style="margin: 0;">This page lists the folders a check finds in the library. Check the library first: it only reads, and writes nothing.</p>
      <button type="button" class="cq-btn cq-btn--primary" onclick={() => (asking = true)}>Check the library</button>
    </div>
  {:else}
    {#if source && (playing || hurt?.unplayed) && !OF_DAMAGED.includes(filter)}
      <div class="id-whole" role={playing ? 'status' : undefined}>
        {#if playing}
          {@const { done, failed: bad, total } = playing.units}
          <p><strong>Health check{playing.state === 'paused' ? ' paused' : ''} · {(done + bad).toLocaleString('en-GB')} of {count(total, 'folder')} played.</strong> {tracks['damaged-tracks'] ? `${count(tracks['damaged-tracks'], 'damaged track')} so far.` : 'Nothing damaged so far.'}</p>
          {#if tracks['damaged-tracks']}<button type="button" class="cq-btn cq-btn--quiet" onclick={() => ((filter = 'damaged-tracks'), (openFolder = null))}>Show {tracks['damaged-tracks'] === 1 ? 'it' : 'them'}</button>{/if}
          <button type="button" class="cq-btn cq-btn--ghost" onclick={() => go('jobs')}>Open Jobs</button>
          <div class="cq-bar {playing.state === 'paused' ? 'cq-bar--idle' : ''}" aria-hidden="true"><span style="width: {total ? Math.round((100 * (done + bad)) / total) : 0}%;"></span></div>
        {:else if hurt}
          <p>
            {#if hurt.played}<strong>{count(hurt.unplayed, 'folder')} {hurt.unplayed === 1 ? 'is' : 'are'} new or changed since the last health check.</strong> It plays every file whole, before anything is {copies_ ? 'copied' : 'moved'}.{:else}<strong>Is the music whole?</strong> Loading only listened to the first seconds of each file. A health check plays all of it, before anything is {copies_ ? 'copied' : 'moved'}.{/if}
          </p>
          <button type="button" class="cq-btn cq-btn--quiet" onclick={() => (checkingUp = true)}>Health check…</button>
        {/if}
      </div>
    {/if}
    <!-- Without what is damaged, its chips and list are missing: said, not left out unsaid. -->
    {#if damage.failed && !hurt}<ListWait line what="damaged music" path="/damage" failed again={loadDamage} />{/if}
    {#snippet chip(/** @type {string} */ id, /** @type {string} */ label, /** @type {string} */ color, /** @type {number} */ held)}
      {#if id === 'todo' || held || (['dupes', 'unread', ...OF_DAMAGED].includes(id) && filter === id)}
        <button type="button" class="id-chip {filter === id ? 'is-on' : ''}" style="--st: {color};" aria-pressed={filter === id ? 'true' : 'false'} onclick={() => ((filter = id), (openFolder = null))}
          ><i></i>{chipSays(id, label)} <b>{held.toLocaleString('en-GB')}</b></button
        >
      {/if}
    {/snippet}
    <div class="id-overview" role="group" aria-label="Show">
      <span class="id-of" id="id-of-releases">Releases</span>
      <div class="id-chips" role="group" aria-labelledby="id-of-releases">
        {#each CHIPS as [id, label, color] (id)}{@render chip(id, label, color, counts[id] ?? 0)}{/each}
      </div>
      {#if TRACKS.some(([id]) => tracks[id] || filter === id)}
        <span class="id-of" id="id-of-tracks">Tracks</span>
        <div class="id-chips" role="group" aria-labelledby="id-of-tracks">
          {#each TRACKS as [id, label, color] (id)}{@render chip(id, label, color, tracks[id] ?? 0)}{/each}
        </div>
      {/if}
    </div>

    {#if shown.length && !['dupes', 'unread', ...OF_DAMAGED].includes(filter)}
      <div class="id-by">
        <span id="id-by">Group by</span>
        <div class="cq-seg" role="group" aria-labelledby="id-by">
          {#each BYS as [id, label] (id)}<button type="button" class={by === id ? 'is-on' : ''} aria-pressed={by === id ? 'true' : 'false'} onclick={() => groupBy(id)}>{label}</button>{/each}
        </div>
      </div>
    {/if}

    {#if ['pick', 'none'].includes(filter) && shown.length}<OtherSource />{/if}

    {#if filter === 'dupes'}
      <IdentifyCopies />
    {:else if OF_DAMAGED.includes(filter) && library}
      <DamagedList library={library.id} check={() => (checkingUp = true)} changed={() => void Promise.all([loadFolders(), loadMoving()])} />
    {:else if filter === 'unread' && library}
      <UnreadList library={library.id} n={counts.unread} changed={loadFolders} />
    {:else if shown.length === 0}
      <div class="cq-empty" style="margin: 12px auto;">
        <h2 class="cq-h2" style="margin: 0;">{filter !== 'todo' ? 'No folder here' : heldSays ? 'Only damaged ones are left' : 'Every folder is identified'}</h2>
        <p class="cq-sub" style="margin: 0;">{filter !== 'todo' ? 'Choose another state above.' : heldSays ? heldSays : onTheirWay ? `${onTheirWay === 1 ? 'One album is' : `${onTheirWay.toLocaleString('en-GB')} albums are`} on ${onTheirWay === 1 ? 'its' : 'their'} way into the library. Progress in Jobs.` : 'Every album is in Library. Folders added later show here after the next check.'}</p>
        {#if filter === 'todo' && heldSays}<button type="button" class="cq-btn cq-btn--primary" onclick={() => (filter = 'damaged')}>Show the damaged ones</button>{:else if filter === 'todo'}<button type="button" class="cq-btn cq-btn--quiet" onclick={() => go('library')}>Open Library</button>{/if}
      </div>
    {:else}
      {#if afresh.length > 1}
        {@const n = afresh.length.toLocaleString('en-GB')}
        <div class="id-all">
          <p><strong>{n} folders {LEFT[filter]}.</strong> {filter === 'pick' ? 'Pick' : 'Find'} each one’s release, or have them all looked for again.</p>
          <button type="button" class="cq-btn cq-btn--quiet" onclick={() => (identifying = afresh)}>Identify all {n} again…</button>
        </div>
      {/if}
      {#if filter === 'todo' && source && canGo && canGo.n > 1}
        {@const act = copies_ ? 'copy' : 'move'}
        <div class="id-all">
          <p>
            <strong>{canGo.n.toLocaleString('en-GB')} albums are ready to {act} into {source.copy_to}.</strong>
            {[canGo.tagged ? `${canGo.tagged.toLocaleString('en-GB')} ${canGo.tagged === 1 ? 'has a match, and gets its release’s' : 'have a match, and get their release’s'} tags as ${canGo.tagged === 1 ? 'it goes' : 'they go'}.` : '', canGo.kept ? `${canGo.kept.toLocaleString('en-GB')} ${canGo.kept === 1 ? 'has' : 'have'} a MusicBrainz ID already: ${canGo.kept === 1 ? 'that one keeps its' : 'those keep their'} tags.` : '', heldSays, leftOut ? `${leftSays(leftOut)}.` : '', canGo.there ? `${thereSays(canGo.there)}.` : ''].filter(Boolean).join(' ')}
          </p>
          <button type="button" class="cq-btn cq-btn--primary" onclick={() => ([withSure, toMove] = [canGo.sure, canGo.ready])}>{copies_ ? 'Copy' : 'Move'} all {canGo.n.toLocaleString('en-GB')}…</button>
        </div>
      {:else if everySure.length > 1 || (filter === 'ready' && source && shown.length > 1)}
        {@const n = (everySure.length - thereAlready || everySure.length || shown.length).toLocaleString('en-GB')}
        {@const goes = source ? `${source.mode === 'copy' ? 'copies' : 'moves'} it into ${source.copy_to}` : ''}
        <div class="id-all">
          {#if everySure.length}
            <p><strong>{n} folders have a match.</strong> Use writes each one’s tags{goes ? ` and ${goes}` : ''}. {[leftSays(leftOut), thereSays(thereAlready)].filter(Boolean).map((t) => `${t}.`).join(' ')}</p>
            <button type="button" class="cq-btn cq-btn--primary" onclick={() => goWith(everySure, leftOut)}>Use all {n}…</button>
          {:else}
            <p><strong>{n} albums have a MusicBrainz ID already</strong>, and are ready to {source?.mode} into {source?.copy_to}.</p>
            <button type="button" class="cq-btn cq-btn--primary" onclick={() => ([withSure, toMove] = [[], shown.map((x) => x.r.folder)])}>{source?.mode === 'copy' ? 'Copy' : 'Move'} all {n}…</button>
          {/if}
        </div>
      {:else if filter === 'way'}
        <div class="id-all">
          <p><strong>{onTheirWay === 1 ? 'One album is' : `${onTheirWay.toLocaleString('en-GB')} albums are`} on {onTheirWay === 1 ? 'its' : 'their'} way.</strong> Nothing more is needed: each {source ? 'goes' : 'is written'} when its turn comes.</p>
          <button type="button" class="cq-btn cq-btn--quiet" onclick={() => go('jobs')}>Open Jobs</button>
        </div>
      {:else if filter === 'stuck'}
        <div class="id-all is-stuck">
          <p><strong>{shown.length === 1 ? 'One album wasn’t' : `${shown.length.toLocaleString('en-GB')} albums weren’t`} {source ? (copies_ ? 'copied' : 'moved') : 'written'}.</strong>{shown.some((x) => x.r.stuck?.part) ? '' : ` Nothing of ${shown.length === 1 ? 'it' : 'them'} was changed.`} {shown.length === 1 ? 'It says' : 'Each says'} why.</p>
          {#if already.length > 1}<button type="button" class="cq-btn cq-btn--quiet" onclick={() => stayAll(already, true)}>Leave the {already.length.toLocaleString('en-GB')} that are in Library already</button>{/if}
          <button type="button" class="cq-btn cq-btn--quiet" onclick={() => (retrying = shown)}>Try {shown.length === 1 ? 'it' : `all ${shown.length.toLocaleString('en-GB')}`} again…</button>
        </div>
      {/if}
      {#if filter === 'loose' && inMixed.albums > 1}
        {@const n = inMixed.albums.toLocaleString('en-GB')}
        <div class="id-all">
          <p><strong>{n} albums in these folders are complete.</strong> {source ? `They get their release’s tags as they are ${copies_ ? 'copied' : 'moved'}` : 'Each gets its release’s tags, and a folder of its own'}.</p>
          <button type="button" class="cq-btn cq-btn--primary" disabled={writing !== ''} onclick={() => all('albums', `${n} albums on their way`)}>{#if writing === 'albums'}<Asking what="Starting…" compact />{:else}{verb} all {n}{/if}</button>
        </div>
      {/if}
      {#if filter === 'loose' && inMixed.songs > 1}
        {@const n = inMixed.songs.toLocaleString('en-GB')}
        <div class="id-all">
          <p><strong>{n} single songs were recognised.</strong> They go as this library’s setting says: {wayName((source ? shownLibrary() : library)?.loose ?? 'albums').toLocaleLowerCase()}. In each folder you can choose another way.</p>
          <button type="button" class="cq-btn cq-btn--primary" disabled={writing !== ''} onclick={() => all('songs', `${n} single songs on their way`)}>{#if writing === 'songs'}<Asking what="Starting…" compact />{:else}{verb} all {n}{/if}</button>
        </div>
      {/if}
      <div class="id-list" bind:this={listBox} onclickcapture={dropStray}>
        {#if tickable.length > 1}
        <div class="id-head">
          <button type="button" class="cq-check {allOn ? 'is-on' : ''}" aria-label="Tick every folder shown" onclick={() => (ticked = allOn ? [] : tickable.map((x) => x.r.folder))}><span class="cq-check__box"></span></button>
          <span class="id-wide">Folder</span><span class="id-wide">Identified as</span><span class="id-wide"></span>
          <span class="id-every">{tickable.length === shown.length ? 'Select all' : 'Select the'} {tickable.length.toLocaleString('en-GB')}{tickable.length === shown.length ? '' : ' that can be ticked'}</span>
        </div>
        {/if}
        {#if by === 'none'}
          {#each list as x (x.r.folder)}{@render row(x)}{/each}
        {:else}
          {#each parts as g (g.key)}
            <div role="group" aria-label={g.name}>
              <div class="id-group {g.open ? 'is-open' : ''}">
                <button type="button" class="cq-check {g.on && g.on === g.can.length ? 'is-on' : g.on ? 'is-mixed' : ''} {g.can.length ? '' : 'is-none'}" aria-label="Tick every folder of {g.name}" disabled={!g.can.length} onclick={() => tickGroup(g.can, g.on === g.can.length)}><span class="cq-check__box"></span></button>
                <button type="button" class="id-fold" aria-expanded={g.open ? 'true' : 'false'} onclick={() => (folded = g.open ? [...folded, g.key] : folded.filter((k) => k !== g.key))}>
                  <i aria-hidden="true"></i><span><strong>{g.name}</strong> <small>{g.says}</small></span>
                </button>
                {#if g.fresh.length}<button type="button" class="cq-btn cq-btn--quiet" onclick={() => (identifying = g.fresh)}>Identify {count(g.fresh.length, 'folder')}</button>{/if}
              </div>
              {#if g.open}{#each g.show as x (x.r.folder)}{@render row(x)}{/each}{/if}
            </div>
          {/each}
        {/if}
      </div>
      {#if more || (by !== 'none' && parts.length < groups.length)}
        <div class="cq-row"><button type="button" class="cq-btn cq-btn--ghost" onclick={() => (cap += STEP)}>{more ? `Show ${Math.min(more, STEP)} more · ${more.toLocaleString('en-GB')} ${more === 1 ? 'folder' : 'folders'} not shown yet` : `Show more · ${count(groups.length - parts.length, 'group')} not shown yet`}</button></div>
      {/if}
    {/if}

    {#if tickedRows.length}
      <div class="id-bulk" role="region" aria-label="Ticked folders">
        <span><b>{tickedRows.length}</b> ticked{bulk.picks.length ? ` · ${bulk.picks.length === 1 ? '1 needs' : `${bulk.picks.length} need`} a release picked on its own` : ''}</span>
        {#if bulk.sure.length}<button type="button" class="cq-btn cq-btn--primary" onclick={() => goWith(bulk.sure, bulk.left)}>Use {count(bulk.sure.length, 'match', 'matches')}</button>{/if}
        {#if bulk.ready.length && source}<button type="button" class="cq-btn cq-btn--primary" onclick={() => ([withSure, toMove] = [[], bulk.ready.map((x) => x.r.folder)])}>{source.mode === 'copy' ? 'Copy' : 'Move'} {count(bulk.ready.length, 'album')}…</button>{/if}
        {#if bulk.stuck.length}<button type="button" class="cq-btn cq-btn--quiet" onclick={() => (retrying = bulk.stuck)}>Try {bulk.stuck.length} again…</button>{/if}
        {#if bulk.fresh.length}<button type="button" class="cq-btn cq-btn--quiet" onclick={() => (identifying = bulk.fresh.map((x) => x.r.folder))}>Identify {count(bulk.fresh.length, 'folder')}</button>{/if}
        {#if bulk.edited.length}<button type="button" class="cq-btn cq-btn--quiet" disabled={pressed.includes('')} onclick={() => press('', addMany)}>Add {bulk.edited.length} to Library</button>{/if}
        <button type="button" class="cq-btn cq-btn--ghost" onclick={() => (ticked = [])}>Clear</button>
      </div>
    {/if}
  {/if}
</div>

{/if}

{#if asking}
  <CheckSheet go={checkNow} close={() => (asking = false)} />
{/if}
{#if library}
  <Held of={identifying}>
    {#snippet children(which)}
      <MatchSheet library={library.id} folders={which} first={hinted} also={hintSays} close={() => ((identifying = null), (hinted = null), (hintSays = ''))} started={() => ((ticked = []), (hinted = null), (hintSays = ''))} />
    {/snippet}
  </Held>
{/if}
<Held of={editing}>
  {#snippet children(folder)}
    <EditSheet folder={folder} identify={true} close={() => ((editing = null), loadFolders())} />
  {/snippet}
</Held>
{#if usingMany}
  {@const many = usingMany}
  <ConfirmSheet
    title="Use {count(many.length, 'match', 'matches')}?"
    lines={[
      `Their tags are written into their files now: ${many.length > 3 ? `${many.slice(0, 3).map((x) => x.r.release?.title ?? leaf(x.r.folder)).join(', ')} and ${(many.length - 3).toLocaleString('en-GB')} more` : listed(many.map((x) => x.r.release?.title ?? leaf(x.r.folder)))}.`,
      'Names, covers and the rest are done in Library, where each album’s Changes can undo it.',
      ...(leaving ? [`${leaving}.`] : []),
    ]}
    note=""
    confirm="Use them"
    ready={true}
    go={useMany}
    close={() => (usingMany = null)}
  />
{/if}
<Held of={finding}>
  {#snippet children(r)}
    <FindSheet library={library?.id ?? 0} row={r} goes={source?.mode === 'copy' || source?.mode === 'move' ? source.mode : null} queue={lineOf} done={() => Promise.all([loadFolders(), loadProposals()])} close={() => (finding = null)} />
  {/snippet}
</Held>
{#if checkingUp && library}
  <HealthSheet library={library.id} folder={library.folder} goes={source ? (copies_ ? 'copy' : 'move') : null} unplayed={hurt?.unplayed ?? 0} close={() => (checkingUp = false)} />
{/if}
{#if toMove !== null && source && source.mode !== 'inplace'}
  <MoveSheet source={{ library: source.id, folder: source.folder, copy_to: source.copy_to ?? '', mode: source.mode }} folders={toMove} sure={withSure} close={() => ((toMove = null), (withSure = []), (ticked = []), loadFolders(), loadProposals())} />
{/if}
{#if retrying}
  {@const n = retrying.length}
  <ConfirmSheet
    title="Try {n === 1 ? leaf(retrying[0].r.folder) : `${n.toLocaleString('en-GB')} albums`} again?"
    lines={[`${n === 1 ? 'It is' : 'They are'} ${source ? `${copies_ ? 'copied' : 'moved'} into ${source.copy_to}` : 'written'} as before, once what runs now is done.`, `What stood in the way may still do so: ${n === 1 ? 'it' : 'an album'} then says why again.`]}
    note=""
    confirm={n === 1 ? 'Try it again' : 'Try them again'}
    ready={true}
    go={() => tryAgain()}
    close={() => (retrying = null)}
  />
{/if}
{#if linking}
  <button type="button" class="cq-scrim" aria-label="Cancel" onclick={() => (linking = null)}></button>
  <div class="cq-modal" role="dialog" aria-modal="true" aria-labelledby="id-link-title" tabindex="-1" style="outline: none;" use:onTop={() => (linking = null)}>
    <h2 class="cq-h2" id="id-link-title">The release it is</h2>
    <p class="cq-sub" style="margin: 0;">Paste the address of the release’s page. It is looked up and shown among the releases {leaf(linking.folder)} could be, with the same checks as the others; nothing is written until you use it.</p>
    <label class="cq-label" for="id-link-input">Release address</label>
    <input id="id-link-input" class="cq-input {linkBad ? 'is-bad' : ''}" type="url" placeholder="https://musicbrainz.org/release/…" aria-invalid={linkBad ? 'true' : 'false'} aria-describedby="id-link-err" bind:value={link} />
    {#if linkBad}<p id="id-link-err" class="cq-fielderr" role="alert">{linkBad}</p>{/if}
    <div class="cq-actions" style="justify-content: flex-end;">
      <button type="button" class="cq-btn cq-btn--ghost" onclick={() => (linking = null)}>Cancel</button>
      <button type="button" class="cq-btn cq-btn--primary" disabled={pressed.includes(linking.folder)} onclick={() => linking && press(linking.folder, lookUp)}>Look up</button>
    </div>
  </div>
{/if}

<style>
  .id-checked { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 12px; font-size: 14px; color: var(--ink-quiet); }
  .id-chips { display: flex; flex-wrap: wrap; gap: 8px; }
  .id-overview { display: grid; grid-template-columns: auto minmax(0, 1fr); gap: 10px 14px; align-items: baseline; }
  .id-of { font-size: 14px; color: var(--ink-quiet); }
  .id-whole { display: flex; flex-wrap: wrap; align-items: center; gap: 10px 12px; padding: 14px 16px; border-radius: var(--r-lg); border: 1px solid var(--line-strong); background: var(--fill-card); }
  .id-whole p { flex: 1 1 340px; margin: 0; font-size: 15px; color: var(--ink-body); }
  .id-whole strong { color: var(--ink); }
  .id-whole .cq-bar { flex: 1 1 100%; }
  .id-chip { --st: #93a3ad; display: inline-flex; align-items: center; gap: 8px; min-height: 38px; padding: 0 12px; border-radius: var(--r-pill); border: 1px solid var(--line-strong); background: var(--fill-card); color: var(--ink); font: inherit; font-size: 14px; cursor: pointer; }
  .id-chip i { width: 10px; height: 10px; border-radius: 50%; background: var(--st); flex: none; }
  .id-chip b { font: 700 13px var(--font-mono); color: var(--ink-muted); }
  .id-chip.is-on { border-color: var(--st); box-shadow: inset 0 0 0 1px var(--st); background: var(--fill-raised); }
  .id-list { display: flex; flex-direction: column; border-radius: var(--r-lg); border: 1px solid var(--line-strong); background: var(--fill-card); overflow: hidden; }
  .id-head, .id-main { display: grid; grid-template-columns: 44px minmax(0, 1fr) minmax(0, 1.05fr) 176px; gap: 12px; align-items: center; padding: 6px 16px 6px 8px; }
  .id-head { border-bottom: 1px solid var(--line); font-size: 13px; color: var(--ink-quiet); }
  .id-every { display: none; font-size: 15px; }
  .id-all { display: flex; flex-wrap: wrap; align-items: center; gap: 10px 16px; padding: 14px 16px; border-radius: var(--r-lg); border: 1px solid rgba(126, 214, 188, 0.45); background: rgba(126, 214, 188, 0.07); }
  .id-all p { flex: 1 1 260px; margin: 0; font-size: 15px; color: var(--ink-body); overflow-wrap: anywhere; }
  .id-all strong { color: var(--ink); }
  .id-all.is-stuck { border-color: rgba(242, 164, 143, 0.5); background: rgba(242, 164, 143, 0.07); }
  .id-row { --st: #93a3ad; border-bottom: 1px solid var(--line); }
  .id-list > .id-row:last-child, .id-list > [role='group']:last-child > :last-child { border-bottom: 0; }
  .id-row.is-open { background: color-mix(in srgb, var(--st) 6%, transparent); }
  .id-main .cq-check.is-none, .id-group .cq-check.is-none { visibility: hidden; }
  .id-by { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 14px; font-size: 14px; color: var(--ink-quiet); }
  .id-group { display: grid; grid-template-columns: 44px minmax(0, 1fr) auto; gap: 12px; align-items: center; padding: 6px 16px 6px 8px; background: var(--fill-raised); border-bottom: 1px solid var(--line); }
  .id-group > .cq-btn { min-height: 40px; padding: 0 14px; font-size: 15px; }
  .id-fold { display: flex; align-items: center; gap: 12px; min-width: 0; min-height: 44px; padding: 0; border: 0; background: transparent; color: var(--ink); font: inherit; text-align: left; cursor: pointer; }
  .id-fold i { flex: none; width: 9px; height: 9px; margin: 0 4px; border: solid var(--ink-quiet); border-width: 0 2px 2px 0; transform: rotate(-45deg); }
  .is-open > .id-fold i { transform: rotate(45deg); }
  .id-fold span { min-width: 0; overflow-wrap: anywhere; }
  .id-fold strong { font-size: 17px; }
  .id-fold small { font-size: 14px; color: var(--ink-quiet); margin-left: 4px; }
  .id-text { display: flex; align-items: center; gap: 12px; min-width: 0; padding: 4px 0; border: 0; background: transparent; color: var(--ink); font: inherit; text-align: left; cursor: pointer; }
  .id-name { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
  .id-name strong { font-size: 16px; overflow-wrap: anywhere; }
  .id-name .cq-path { font-size: 13px; overflow-wrap: anywhere; }
  .id-sico { flex: none; display: grid; place-items: center; width: 34px; height: 34px; border-radius: 50%; background: color-mix(in srgb, var(--st) 16%, transparent); }
  .id-sico svg { width: 19px; height: 19px; display: block; fill: none; stroke: var(--st); stroke-width: 1.8; stroke-linecap: round; stroke-linejoin: round; }
  .id-rel { display: flex; flex-direction: column; gap: 2px; min-width: 0; font-size: 14px; }
  .id-rel > span:last-child { color: var(--ink-body); overflow-wrap: anywhere; }
  .id-st { color: var(--st); font-weight: 700; font-size: 14px; }
  .id-act { display: flex; justify-content: flex-end; }
  .id-rel > .id-dmg:last-child { color: #8fc4d8; }
  .id-rel > .id-dmg.is-no:last-child { color: #1d1406; }
  .id-rel .id-dmg { align-self: flex-start; margin-top: 4px; padding: 3px 10px; border-radius: 99px; font-size: 13px; font-weight: 700; }
  .id-dmg.is-no { background: #e0a758; }
  .id-dmg.is-go { border: 1px solid #8fc4d8; }
  .id-act .cq-btn { min-height: 40px; padding: 0 14px; font-size: 15px; }
  .id-body { display: flex; flex-direction: column; gap: 12px; padding: 4px 16px 18px 106px; }
  .id-body .cq-hint { margin: 0; }
  .id-pick { display: grid; grid-template-columns: minmax(200px, 280px) minmax(0, 1fr); gap: 10px 16px; align-items: start; }
  .id-cands { display: contents; }
  .id-pick .id-cand { grid-column: 1; }
  .id-side { grid-column: 2; position: sticky; top: 12px; display: flex; flex-direction: column; gap: 8px; min-width: 0; }
  .id-sidehead { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px 14px; }
  .id-sidehead .gx-label { flex: 1 1 200px; min-width: 0; overflow-wrap: anywhere; }
  .id-sidehead .cq-btn { min-height: 42px; padding: 0 14px; font-size: 15px; overflow-wrap: anywhere; }
  .id-cand { --st: #7ed6bc; display: flex; flex-direction: column; gap: 3px; padding: 12px 14px; border-radius: var(--r-lg); border: 1px solid var(--line-strong); background: var(--bg-panel); color: var(--ink); font: inherit; text-align: left; cursor: pointer; min-width: 0; }
  .id-cand.is-on { border-color: var(--accent-lms); box-shadow: inset 0 0 0 1px var(--accent-lms); }
  .id-cand .id-pct { font: 700 20px var(--font-mono); color: var(--st); }
  .id-cand strong { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 8px; font-size: 15px; overflow-wrap: anywhere; }
  .id-cand span { font-size: 13px; color: var(--ink-quiet); overflow-wrap: anywhere; }
  .id-cand em { font-style: normal; font-size: 13px; color: var(--ink-body); overflow-wrap: anywhere; }
  .id-inuse { font: 700 11px var(--font-mono) !important; letter-spacing: var(--track-pill); text-transform: uppercase; color: var(--accent-lms) !important; border: 1px solid rgba(126, 214, 188, 0.5); border-radius: var(--r-pill); padding: 1px 8px; }
  .id-tracks { display: flex; flex-direction: column; padding: 4px 12px; border-radius: var(--r-lg); background: rgba(8, 12, 16, 0.3); }
  .id-trk { display: grid; grid-template-columns: 26px minmax(0, 1fr) minmax(0, 1fr) 30px; gap: 10px; align-items: center; padding: 6px 4px; border-bottom: 1px solid var(--line-faint); font-size: 14px; }
  .id-trk:last-child { border-bottom: 0; }
  .id-trk.is-head { font-size: 12px; font-weight: 700; letter-spacing: 0.04em; text-transform: uppercase; color: var(--ink-quiet); }
  .id-trk > span:first-child { font: 13px var(--font-mono); color: var(--ink-quiet); text-align: right; }
  .id-trk small { font: 12px var(--font-mono); color: var(--ink-quiet); overflow-wrap: anywhere; }
  .id-fin { display: none; }
  .id-trk.is-miss small { color: var(--accent-warn); font-family: inherit; font-size: 13px; }
  .id-trk.is-stray > span:nth-child(2) { color: var(--ink-muted); }
  .id-trk.is-away small { color: #c8a2d8; }
  .id-meter { display: inline-flex; align-items: flex-end; gap: 2px; height: 16px; }
  .id-meter i { width: 4px; border-radius: 1px; background: var(--track); }
  .id-meter i:nth-child(1) { height: 6px; }
  .id-meter i:nth-child(2) { height: 8px; }
  .id-meter i:nth-child(3) { height: 11px; }
  .id-meter i:nth-child(4) { height: 13px; }
  .id-meter i:nth-child(5) { height: 16px; }
  .id-meter.lv5 i { background: #7ed6bc; }
  .id-meter.lv4 i:nth-child(-n + 4) { background: #b9d98c; }
  .id-meter.lv3 i:nth-child(-n + 3) { background: #e0a758; }
  .id-meter.lv2 i:nth-child(-n + 2) { background: #f2a48f; }
  .id-meter.lv1 i:nth-child(1) { background: #f08a7a; }
  .id-bodyacts { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
  .id-bulk { position: sticky; bottom: 16px; z-index: 8; display: flex; flex-wrap: wrap; align-items: center; gap: 8px 10px; padding: 10px 12px 10px 18px; border-radius: var(--r-xl); background: var(--bg-panel); box-shadow: var(--lift-modal), var(--ring-strong); }
  .id-bulk > span { font-size: 15px; margin-right: auto; }
  .id-bulk b { font: 700 15px var(--font-mono); }
  .id-bulk .cq-btn { min-height: 42px; padding: 0 14px; font-size: 15px; }
  @media (max-width: 900px) {
    .id-pick { grid-template-columns: minmax(0, 1fr); }
    /* Under the release chosen, and part of it. */
    .id-pick .id-side { grid-column: 1; grid-row: auto !important; position: static; padding: 0 0 6px 10px; border-left: 2px solid var(--accent-lms); }
    .id-sidehead { order: 2; }
    .id-sidehead .gx-label { display: none; }
    .id-sidehead .cq-btn { width: 100%; }
  }
  @media (max-width: 640px) {
    .id-head { grid-template-columns: 40px minmax(0, 1fr); gap: 6px 10px; padding: 4px 12px 4px 4px; }
    .id-head .id-wide { display: none; }
    .id-head .id-every { display: block; }
    .id-main { grid-template-columns: 40px minmax(0, 1fr); gap: 6px 10px; padding: 8px 12px 10px 4px; }
    .id-rel, .id-act { grid-column: 2; }
    /* A row that can't be ticked keeps no room for the tick. */
    .id-main:has(> .cq-check.is-none) { grid-template-columns: minmax(0, 1fr); padding-left: 12px; }
    .id-main:has(> .cq-check.is-none) > .cq-check { display: none; }
    .id-main:has(> .cq-check.is-none) > .id-rel, .id-main:has(> .cq-check.is-none) > .id-act { grid-column: 1; }
    .id-chip { min-height: 44px; }
    .id-overview { grid-template-columns: minmax(0, 1fr); gap: 8px; }
    .id-whole .cq-btn { flex: 1 1 100%; }
    .id-group { grid-template-columns: 40px minmax(0, 1fr); gap: 4px 10px; padding: 6px 12px 10px 4px; }
    .id-group > .cq-btn { grid-column: 2; justify-self: start; }
    .id-act { justify-content: flex-start; }
    .id-body { padding: 0 12px 14px; }
    .id-bulk { bottom: 72px; padding: 10px 12px; }
    .id-bulk > span { flex: 1 1 100%; }
    .id-bulk .cq-btn { flex: 1 1 auto; white-space: nowrap; }
    .id-trk { grid-template-columns: 22px minmax(0, 1fr) 30px; }
    .id-fcol { display: none; }
    .id-fin { display: block; }
    .id-bodyacts .cq-btn { flex: 1 1 100%; }
  }
</style>
