<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- The damaged music of a folder (decision 0125; HC-found.dc.html on the canvas): how many
     files are damaged and how likely that is heard; from how likely on they mark their album,
     which then isn't copied into the library; and each album with its damaged files, how much
     of each is lost, and where. An album is marked whole, as it is replaced as one; of single
     tracks in one folder, those tracks are. Either way can be changed here. -->
<script>
  import { api, isOk } from '../../lib/api.js';
  import { failed, sentence } from '../../lib/toast.svelte.js';
  import { damage, loadDamage, GRADES, mark, markFrom, broken } from '../../lib/damage.svelte.js';
  import QuarantineSheet from '../shared/QuarantineSheet.svelte';

  /** @typedef {import('../../lib/damage.svelte.js').DamagedAlbum} DamagedAlbum */
  /** @typedef {import('../../lib/damage.svelte.js').DamagedFile} DamagedFile */
  /** changed: the marks did, which Identify's rows say too. @type {{ library: number, check: () => void, changed: () => Promise<any> }} */
  let { library, check, changed } = $props();
  const n = (/** @type {number} */ x) => x.toLocaleString('en-GB');
  const count = (/** @type {number} */ x, /** @type {string} */ one) => `${n(x)} ${x === 1 ? one : one + 's'}`;
  const data = $derived(damage.library === library ? damage.data : null);
  const goes = $derived(data?.goes ?? null);
  const taken = $derived(goes === 'move' ? 'moved' : 'copied');
  const plays = $derived(data ? data.grades[1] + data.grades[2] + data.grades[3] : 0);
  const silent = $derived(data?.grades[4] ?? 0);
  const hurt = $derived(plays + silent);

  let only = $state(0);
  const STEP = 100;
  let cap = $state(STEP);
  const rows = $derived((data?.rows ?? []).filter((r) => !only || r.worst === only));

  /** The albums opened, with their files once read. @type {Record<string, DamagedFile[] | null>} */
  let open = $state.raw({});
  let busy = $state('');
  /** @param {string} folder */
  async function read(folder) {
    const { status, data: found } = await api(`/api/libraries/${library}/damage?${new URLSearchParams({ folder })}`);
    if (folder in open) open = { ...open, [folder]: isOk(status) ? found.files : (open[folder] ?? []) };
  }
  /** @param {string} folder */
  function toggle(folder) {
    const { [folder]: was, ...rest } = open;
    open = folder in open ? rest : { ...open, [folder]: null };
    if (was === undefined) read(folder);
  }
  /** @param {string} what @param {Promise<{ status: number, data: any }>} asked @param {string[]} folders */
  async function keep(what, asked, folders) {
    if (busy) return;
    busy = what;
    const result = await asked;
    if (!isOk(result.status)) failed(result, 'That wasn’t kept');
    await Promise.all([loadDamage(), changed(), ...folders.filter((f) => f in open).map(read)]);
    busy = '';
  }
  /** @param {DamagedAlbum} r @param {'all' | 'tracks' | 'none' | undefined} how */
  const set = (r, how) => keep(r.folder, mark(library, [r.folder], how ? { how } : {}), [r.folder]);
  /** @param {DamagedAlbum} r @param {DamagedFile} f */
  const tick = (r, f) => keep(r.folder, mark(library, [r.folder], { name: f.name, on: !f.marked }), [r.folder]);
  const FROM = /** @type {[number, string][]} */ ([
    [1, 'damaged at all'],
    [2, 'probably audible, or worse'],
    [3, 'clearly audible, or worse'],
  ]);

  /** What of an album is marked. @param {DamagedAlbum} r */
  const markedSays = (r) => (r.marked === 'all' ? (r.loose ? 'Whole folder marked' : 'Whole album marked') : r.marked === 'tracks' ? `${count(r.names, 'track')} marked` : 'Not marked');
  /** Why it is, or isn't. @param {DamagedAlbum} r */
  const reason = (r) =>
    r.by_hand
      ? 'Marked as you chose.'
      : r.loose
        ? r.marked === 'none'
          ? 'Single tracks of many albums, none of them damaged enough to be marked.'
          : 'Single tracks of many albums, so only those damaged enough are marked.'
        : r.marked === 'all'
          ? `${r.damaged === 1 ? 'Its damaged track is' : 'One of its tracks is'} damaged enough, so the whole album is marked: an album is replaced as one.`
          : 'None of its tracks is damaged enough to mark the album.';
  /** @param {string} name */
  const leaf = (name) => name.slice(name.lastIndexOf('/') + 1).replace(/\.\w{2,5}$/, '');
  /** A folder of single tracks has no album's name. @param {DamagedAlbum} r */
  const folderOf = (r) => (r.loose ? '' : r.title) || r.folder.slice(r.folder.lastIndexOf('/') + 1) || 'The folder itself';

  let putting = $state(/** @type {{ files: any[], to: string, how: 'copy' | 'move', root: string } | null} */ (null));
  /** @param {DamagedAlbum} r */
  async function quarantine(r) {
    const result = await api(`/api/libraries/${library}/unreadable`);
    if (!isOk(result.status)) return failed(result, 'Where quarantine would be couldn’t be read');
    const files = (open[r.folder] ?? []).map((f) => {
      const at = f.name.lastIndexOf('/');
      return { folder: at < 0 ? r.folder : `${r.folder}/${f.name.slice(0, at)}`, name: f.name.slice(at + 1), kind: 'damaged', size: f.size, why: f.why };
    });
    putting = { files, to: result.data.to, how: result.data.how, root: result.data.root };
  }
  /** Where a file is damaged, as shares of its length. @param {DamagedFile} f */
  const spots = (f) => {
    const length = f.length || f.of || 1;
    const inside = (f.places ?? []).map(([at, took]) => [at / length, took / length]);
    return [...inside, ...(f.of ? [[(f.have ?? 0) / f.of, 1 - (f.have ?? 0) / f.of]] : [])];
  };
  const when = (/** @type {string} */ iso) => new Date(iso).toLocaleString('en-GB', { day: 'numeric', month: 'long', hour: '2-digit', minute: '2-digit' });
</script>

{#if !data}
  <p class="cq-hint" role="status" style="margin: 0;">{damage.failed ? 'What is damaged couldn’t be read.' : 'Reading what is damaged…'}</p>
  {#if damage.failed}<div class="cq-row"><button type="button" class="cq-btn cq-btn--quiet" onclick={loadDamage}>Try again</button></div>{/if}
{:else}
  <div class="dm-top">
    <p>
      <strong>{data.played ? `${count(data.played, 'file')} played whole, ` : ''}{plays || !silent ? (plays ? `${n(plays)} ${plays === 1 ? 'is' : 'are'} damaged` : 'none is damaged') : ''}{plays && silent ? ' and ' : ''}{silent ? `${n(silent)} ${silent === 1 ? 'doesn’t' : 'don’t'} play` : ''}.</strong>
      {data.last ? `Last checked ${when(data.last)}.` : 'Loading only listened to the first seconds of each file, and looked at its end.'}
      {data.unplayed && data.played ? `${count(data.unplayed, 'folder')} not checked yet.` : ''}
    </p>
    <button type="button" class="cq-btn {data.unplayed ? 'cq-btn--quiet' : 'cq-btn--ghost'}" onclick={check}>{data.unplayed ? 'Health check…' : 'Check again…'}</button>
  </div>
  {#if hurt}
    <div class="dm-grades">
      {#each [1, 2, 3, 4] as g (g)}
        <button type="button" class="dm-grade {only === g ? 'is-on' : ''}" style="--g: {GRADES[g][2]};" aria-pressed={only === g ? 'true' : 'false'} disabled={!data.grades[g]} onclick={() => ((only = only === g ? 0 : g), (cap = STEP))}><b>{n(data.grades[g])}</b><span>{GRADES[g][0]}</span><small>{GRADES[g][1]}</small></button>
      {/each}
    </div>
    {#if goes}
      <div class="dm-foot">
        <div class="dm-from">
          <span id="dm-from">Mark music that is</span>
          <div class="cq-seg" role="group" aria-labelledby="dm-from">
            {#each FROM as [id, label] (id)}<button type="button" class={data.from === id ? 'is-on' : ''} aria-pressed={data.from === id ? 'true' : 'false'} disabled={!!busy} onclick={() => data.from !== id && keep('from', markFrom(library, id), Object.keys(open))}>{label}</button>{/each}
          </div>
        </div>
        <p>
          <strong>{data.marked.albums || !data.marked.files ? count(data.marked.albums, 'album') : ''}{data.marked.albums && data.marked.files ? ' and ' : ''}{data.marked.files ? count(data.marked.files, 'single track') : ''} {data.marked.albums + data.marked.files === 1 ? 'is' : 'are'} marked.</strong>
          Marked music stays where it is and isn’t {taken}, until you replace it or take the mark off.
        </p>
        <a class="cq-btn cq-btn--quiet dm-save" href="/api/libraries/{library}/damage/list" download>Save the list</a>
      </div>
    {:else}
      <div class="cq-row"><a class="cq-btn cq-btn--quiet dm-save" href="/api/libraries/{library}/damage/list" download>Save the list</a></div>
    {/if}
    {#if only}<p class="cq-hint" style="margin: 0;">{count(rows.length, 'folder')} whose worst file is {GRADES[only][0].toLowerCase().replace('doesn’t play', 'one that doesn’t play')}. <button type="button" class="cq-btn cq-btn--ghost" style="min-height: 32px;" onclick={() => (only = 0)}>Show all</button></p>{/if}
    <div class="dm-list {goes ? '' : 'is-plain'}">
      {#each rows.slice(0, cap) as r (r.folder)}
        {@const isOpen = r.folder in open}
        {@const files = open[r.folder]}
        <div class="dm-row {isOpen ? 'is-open' : ''}">
          <div class="dm-main">
            {#if goes}<button type="button" class="cq-check {r.marked === 'all' ? 'is-on' : ''} {r.marked === 'tracks' ? 'is-mixed' : ''}" role="checkbox" aria-checked={r.marked === 'all' ? 'true' : r.marked === 'tracks' ? 'mixed' : 'false'} aria-label="Mark {folderOf(r)}" disabled={busy === r.folder} onclick={() => set(r, r.marked === 'none' ? (r.loose ? 'tracks' : 'all') : 'none')}><span class="cq-check__box"></span></button>{/if}
            <button type="button" class="dm-name" aria-expanded={isOpen ? 'true' : 'false'} onclick={() => toggle(r.folder)}><strong>{folderOf(r)}</strong><span class="cq-path">{r.folder}</span></button>
            <div class="dm-say"><span class="dm-badge" style="--g: {GRADES[r.worst][2]};"><i></i>{GRADES[r.worst][0]}{r.damaged > 1 ? ', at worst' : ''}</span><span>{n(r.damaged)} of {count(r.tracks, 'track')} damaged</span></div>
            {#if goes}<span class="dm-mark {r.marked === 'none' ? '' : 'is-on'}">{markedSays(r)}</span>{/if}
          </div>
          {#if isOpen}
            <div class="dm-body">
              {#if goes}<p class="cq-hint" style="margin: 0;">{reason(r)}</p>{/if}
              {#if !files}
                <p class="cq-hint" role="status" style="margin: 0;">Reading its files…</p>
              {:else}
                <div>
                  {#each files as f (f.name)}
                    <div class="dm-trk {goes ? '' : 'is-plain'}">
                      {#if goes}<button type="button" class="cq-check {f.marked ? 'is-on' : ''}" role="checkbox" aria-checked={f.marked ? 'true' : 'false'} aria-label="Mark {f.name}" disabled={busy === r.folder} onclick={() => tick(r, f)}><span class="cq-check__box"></span></button>{/if}
                      <div class="dm-file">{leaf(f.name)}<small>{f.format}{f.length ? ` · ${Math.floor(f.length / 60)}:${String(Math.round(f.length % 60)).padStart(2, '0')}` : ''}</small></div>
                      <div class="dm-where" style="--g: {GRADES[f.grade][2]};">
                        {#if f.grade < 4}<div class="dm-line" role="img" aria-label="Where it is damaged">{#each spots(f) as [at, took], i (i)}<i style="left: {Math.min(99.4, at * 100)}%; width: {took * 100}%;"></i>{/each}</div>{/if}
                        <small>{broken(f)}</small>
                      </div>
                      <span class="dm-badge" style="--g: {GRADES[f.grade][2]};"><i></i>{GRADES[f.grade][0]}</span>
                    </div>
                  {/each}
                </div>
                {#if r.tracks > r.damaged}<p class="cq-hint" style="margin: 0;">{r.tracks - r.damaged === 1 ? 'The other track is' : `The other ${n(r.tracks - r.damaged)} tracks are`} {data.unplayed ? 'whole, as far as they were checked' : 'whole'}.</p>{/if}
                <div class="cq-row">
                  {#if goes}
                    {#if r.marked !== 'all'}<button type="button" class="cq-btn cq-btn--quiet" disabled={!!busy} onclick={() => set(r, 'all')}>Mark the whole {r.loose ? 'folder' : 'album'}</button>{/if}
                    {#if r.marked === 'all'}<button type="button" class="cq-btn cq-btn--quiet" disabled={!!busy} onclick={() => set(r, 'tracks')}>Mark only the {r.damaged === 1 ? 'damaged track' : `${n(r.damaged)} damaged tracks`}</button>{/if}
                    {#if r.by_hand}<button type="button" class="cq-btn cq-btn--ghost" disabled={!!busy} onclick={() => set(r, undefined)}>Leave it to the setting above</button>{/if}
                  {:else}
                    <button type="button" class="cq-btn cq-btn--quiet" onclick={() => quarantine(r)}>Put {files.length === 1 ? 'it' : 'them'} in quarantine…</button>
                  {/if}
                </div>
              {/if}
            </div>
          {/if}
        </div>
      {/each}
    </div>
    {#if rows.length > cap}<div class="cq-row"><button type="button" class="cq-btn cq-btn--ghost" onclick={() => (cap += 200)}>Show more · {n(rows.length - cap)} not shown yet</button></div>{/if}
  {/if}
{/if}
{#if putting}
  <QuarantineSheet {library} files={putting.files} to={putting.to} how={putting.how} root={putting.root} close={() => ((putting = null), loadDamage(), changed())} />
{/if}

<style>
  .dm-top { display: flex; flex-wrap: wrap; gap: 12px; align-items: center; justify-content: space-between; padding: 14px 16px; border-radius: var(--r-lg); border: 1px solid var(--line-strong); background: var(--fill-card); }
  .dm-top p { margin: 0; flex: 1 1 340px; color: var(--ink-body); font-size: 15px; }
  .dm-top strong { color: var(--ink); }
  .dm-grades { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 10px; }
  .dm-grade { display: flex; flex-direction: column; gap: 3px; text-align: left; padding: 12px 14px; border-radius: var(--r-md); border: 1px solid var(--line-strong); background: var(--fill-card); color: var(--ink); font: inherit; cursor: pointer; }
  .dm-grade:disabled { cursor: default; opacity: 0.6; }
  .dm-grade.is-on { border-color: var(--g); box-shadow: inset 0 0 0 1px var(--g); }
  .dm-grade b { font: 700 22px var(--font-mono); color: var(--g); }
  .dm-grade span { font-weight: 700; font-size: 15px; }
  .dm-grade small { font-size: 13px; color: var(--ink-quiet); }
  .dm-foot { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; justify-content: space-between; padding: 14px 16px; border-radius: var(--r-lg); border: 1px solid rgba(224, 167, 88, 0.45); background: rgba(224, 167, 88, 0.08); }
  .dm-foot p { margin: 0; flex: 1 1 320px; font-size: 15px; color: var(--ink-body); }
  .dm-foot strong { color: var(--ink); }
  .dm-from { display: flex; flex-wrap: wrap; gap: 8px 12px; align-items: center; flex: 1 1 100%; font-size: 15px; }
  .dm-save { text-decoration: none; display: inline-flex; align-items: center; color: var(--ink); }
  .dm-list { border: 1px solid var(--line-strong); border-radius: var(--r-lg); background: var(--fill-card); overflow: hidden; }
  .dm-row { border-bottom: 1px solid var(--line); }
  .dm-row:last-child { border-bottom: 0; }
  .dm-row.is-open { background: rgba(233, 238, 242, 0.03); }
  .dm-main { display: grid; grid-template-columns: 44px minmax(0, 1.1fr) minmax(0, 1fr) 150px; gap: 12px; align-items: center; padding: 8px 16px 8px 8px; }
  .is-plain .dm-main { grid-template-columns: minmax(0, 1.1fr) minmax(0, 1fr); padding-left: 16px; }
  .dm-name { display: flex; flex-direction: column; gap: 2px; min-width: 0; padding: 4px 0; border: 0; background: none; color: var(--ink); font: inherit; text-align: left; cursor: pointer; overflow-wrap: anywhere; }
  .dm-name strong { font-size: 16px; }
  .dm-name .cq-path { font-size: 13px; color: var(--ink-quiet); }
  .dm-say { display: flex; flex-direction: column; gap: 2px; font-size: 14px; color: var(--ink-body); }
  .dm-badge { display: inline-flex; align-items: center; gap: 7px; font-weight: 700; font-size: 14px; color: var(--g); }
  .dm-badge i { width: 9px; height: 9px; border-radius: 50%; background: var(--g); flex: none; }
  .dm-mark { justify-self: end; font-size: 14px; font-weight: 600; padding: 6px 12px; border-radius: 99px; border: 1px solid var(--line-strong); color: var(--ink-quiet); }
  .dm-mark.is-on { color: #e0a758; border-color: rgba(224, 167, 88, 0.5); background: rgba(224, 167, 88, 0.08); }
  .dm-body { padding: 0 16px 16px 64px; display: flex; flex-direction: column; gap: 10px; }
  .is-plain .dm-body { padding-left: 16px; }
  .dm-trk { display: grid; grid-template-columns: 44px minmax(0, 1fr) minmax(0, 1.25fr) 150px; gap: 6px 14px; align-items: center; padding: 6px 0; border-top: 1px solid var(--line); font-size: 15px; }
  .dm-trk.is-plain { grid-template-columns: minmax(0, 1fr) minmax(0, 1.25fr) 150px; }
  .dm-trk:first-child { border-top: 0; }
  .dm-trk small { display: block; font-size: 13px; color: var(--ink-quiet); }
  .dm-file { min-width: 0; overflow-wrap: anywhere; }
  .dm-line { position: relative; height: 16px; border-radius: 4px; background: var(--fill-raised); overflow: hidden; margin-bottom: 3px; }
  .dm-line i { position: absolute; top: 0; bottom: 0; min-width: 3px; background: var(--g); }
  @media (max-width: 640px) {
    .dm-top .cq-btn, .dm-foot .cq-btn { flex: 1 1 100%; justify-content: center; }
    .dm-grades { grid-template-columns: 1fr 1fr; }
    .dm-from .cq-seg { width: 100%; flex-direction: column; }
    .dm-main { grid-template-columns: 40px minmax(0, 1fr); gap: 6px 10px; padding: 10px 12px 12px 4px; }
    .is-plain .dm-main { grid-template-columns: minmax(0, 1fr); padding-left: 12px; }
    .dm-list:not(.is-plain) .dm-say, .dm-mark { grid-column: 2; justify-self: start; }
    .dm-body, .is-plain .dm-body { padding: 0 12px 14px 4px; }
    .dm-trk { grid-template-columns: 40px minmax(0, 1fr); }
    .dm-trk.is-plain { grid-template-columns: minmax(0, 1fr); }
    .dm-trk:not(.is-plain) > .dm-where, .dm-trk:not(.is-plain) > .dm-badge { grid-column: 2; }
  }
</style>
