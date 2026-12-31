<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- The damaged music of a folder (decisions 0125 and 0127; DC-damaged.dc.html on the canvas):
     what happens to each level of damage, and to one album or one track where the user says
     otherwise: it goes into the library all the same, or it is set aside, which leaves it where
     it is. Each album shows its tracks, those that go and those that stay. -->
<script>
  import { api, isOk } from '../../lib/api.js';
  import { failed, sentence } from '../../lib/toast.svelte.js';
  import { damage, loadDamage, GRADES, chooseLevel, chooseFor, outcome, broken } from '../../lib/damage.svelte.js';
  import { mmss } from '../../lib/tags.js';
  import QuarantineSheet from '../shared/QuarantineSheet.svelte';
  import { answerTo } from '../../lib/live.svelte.js';

  /** @typedef {import('../../lib/damage.svelte.js').DamagedAlbum} DamagedAlbum */
  /** @typedef {import('../../lib/damage.svelte.js').DamagedFile} DamagedFile */
  /** @typedef {import('../../lib/damage.svelte.js').Choice} Choice */
  /** changed: what goes into the library did. @type {{ library: number, check: () => void, changed: () => void }} */
  let { library, check, changed } = $props();
  const n = (/** @type {number} */ x) => x.toLocaleString('en-GB');
  const count = (/** @type {number} */ x, /** @type {string} */ one) => `${n(x)} ${x === 1 ? one : one + 's'}`;
  const data = $derived(damage.library === library ? damage.data : null);
  // What the curator said where it answered, but not with the figures.
  const told = $derived(answerTo('/damage'));
  const goes = $derived(data?.goes ?? null);
  const Goes = $derived(goes === 'move' ? 'Move' : 'Copy');
  const gone = $derived(goes === 'move' ? 'moved' : 'copied');
  const plays = $derived(data ? data.grades[1] + data.grades[2] + data.grades[3] : 0);
  const silent = $derived(data?.grades[4] ?? 0);
  const hurt = $derived(plays + silent);

  // The level whose albums are shown, and what comes of them: each all of them to begin with.
  let only = $state(0);
  let kind = $state('');
  const STEP = 100;
  let cap = $state(STEP);
  const ofLevel = $derived((data?.rows ?? []).filter((r) => !only || r.worst === only));
  const kinds = $derived.by(() => {
    /** @type {Record<string, number>} */
    const out = { '': ofLevel.length };
    for (const r of ofLevel) out[outcome(r)] = (out[outcome(r)] ?? 0) + 1;
    return out;
  });
  const KINDS = $derived(/** @type {[string, string][]} */ ([['', 'All'], ['waits', 'To decide'], ['release', 'Release set aside'], ['tracks', 'Tracks set aside'], ['copy', 'Goes anyway']]));
  const rows = $derived(ofLevel.filter((r) => !kind || outcome(r) === kind));
  // The last of a kind was given another choice: its list isn't left empty.
  $effect(() => {
    if (kind && !kinds[kind]) kind = '';
  });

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
    await Promise.all([loadDamage(), ...folders.filter((f) => f in open).map(read)]);
    busy = '';
    changed();
  }
  /** @param {number} level @param {Choice} how */
  const forLevel = (level, how) => data?.levels[level] !== how && keep(`level ${level}`, chooseLevel(library, level, how), Object.keys(open));
  /** @param {DamagedAlbum} r @param {Choice | undefined} how */
  const forAlbum = (r, how) => keep(r.folder, chooseFor(library, r.folder, how ? { how } : {}), [r.folder]);
  /** @param {DamagedAlbum} r @param {DamagedFile} f @param {boolean} aside */
  const forTrack = (r, f, aside) => (f.how === 'aside') !== aside || f.how === null ? keep(r.folder, chooseFor(library, r.folder, { name: f.name, aside }), [r.folder]) : null;
  const WAYS = $derived(/** @type {[Choice, string][]} */ ([['copy', `${Goes} anyway`], ['tracks', 'Set tracks aside'], ['release', 'Set release aside']]));
  const count_ = $derived({
    aside: (data?.rows ?? []).filter((r) => r.how === 'release').length,
    tracks: (data?.rows ?? []).reduce((sum, r) => sum + r.aside.length, 0),
    waits: (data?.rows ?? []).filter((r) => r.how === 'waits').length,
    whole: (data?.rows ?? []).filter((r) => outcome(r) === 'copy').length,
    part: (data?.rows ?? []).filter((r) => outcome(r) === 'tracks').length,
  });
  /** What the choices make of it all. */
  const sums = $derived.by(() => {
    const { aside, tracks, waits, whole, part } = count_;
    const stay = [aside ? count(aside, 'release') : '', tracks ? count(tracks, 'single track') : ''].filter(Boolean).join(' and ');
    const go = [whole ? `${n(whole)} as ${whole === 1 ? 'it is' : 'they are'}` : '', part ? `${n(part)} without the tracks set aside` : ''].filter(Boolean).join(', ');
    return {
      head: stay ? `${stay} ${aside + tracks === 1 ? 'is' : 'are'} set aside.` : waits ? `${count(waits, 'release')} ${waits === 1 ? 'waits' : 'wait'} for your choice.` : 'Nothing is set aside.',
      rest: [
        stay ? `${aside + tracks === 1 ? 'It stays' : 'They stay'} where ${aside + tracks === 1 ? 'it is' : 'they are'} and ${aside + tracks === 1 ? 'isn’t' : 'aren’t'} ${gone}.` : '',
        stay && waits ? `${count(waits, 'release')} ${waits === 1 ? 'waits' : 'wait'} for your choice.` : '',
        go ? `In To do again: ${go}.` : '',
      ].filter(Boolean).join(' '),
    };
  });

  /** What comes of an album, on its label. @param {DamagedAlbum} r */
  const tagOf = (r) => {
    const how = outcome(r);
    return how === 'waits' ? 'To decide' : how === 'release' ? (r.loose ? 'Folder set aside' : 'Release set aside') : how === 'tracks' ? `${count(r.aside.length, 'track')} set aside` : 'Goes anyway';
  };
  /** Its tracks one by one, where they aren't too many. @param {DamagedAlbum} r */
  const strip = (r) => {
    if (r.loose || r.tracks > 60) return [];
    const aside = new Set(r.aside);
    return Array.from({ length: r.tracks }, (_, i) => ({ n: r.numbers?.[i] ?? i + 1, cls: r.how === 'waits' ? 'is-un' : r.how === 'release' || aside.has(i + 1) ? 'is-no' : 'is-go' }));
  };
  /** @param {DamagedAlbum} r */
  const goesSay = (r) => (['waits', 'release'].includes(r.how) ? (r.went ? `${count(r.went, 'file')} ${gone} before, the rest ${r.how === 'waits' ? 'waits' : 'stays'}` : `nothing is ${gone}${r.how === 'waits' ? ' yet' : ''}`) : r.aside.length ? `${count(r.aside.length, 'track')} set aside · ${n(r.tracks - r.aside.length)} of ${n(r.tracks)} will go` : r.tracks === 1 ? 'it will go' : `all ${n(r.tracks)} will go`);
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
  <p class="cq-hint" role="status" style="margin: 0;">{damage.failed ? `What is damaged couldn’t be read. ${told ? (told.text ? told.text.charAt(0).toUpperCase() + told.text.slice(1) : 'The curator answered, but not with it.') : 'The curator didn’t answer.'}` : 'Reading what is damaged…'}</p>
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
  {#if hurt && goes}
    <div class="dm-card">
      <p class="dm-lead"><strong>{count_.waits === data.rows.length ? 'What should happen to damaged releases?' : 'What happens to damaged releases.'}</strong> {count_.waits ? 'They aren’t in To do until you choose.' : ''} Each release goes by its worst track. What a later check finds goes by this too, until you choose otherwise for a release or a track.</p>
      {#each [1, 2, 3, 4] as g (g)}
        <div class="dm-level">
          <button type="button" class="dm-of {only === g ? 'is-on' : ''}" aria-pressed={only === g ? 'true' : 'false'} disabled={!data.albums[g]} onclick={() => ((only = only === g ? 0 : g), (cap = STEP))}>
            <span class="dm-badge" style="--g: {GRADES[g][2]};"><i></i>{GRADES[g][0]}</span>
            <small>{data.grades[g] ? count(data.grades[g], 'track') : 'No track'}.{data.albums[g] ? ` ${count(data.albums[g], 'release')} ${data.albums[g] === 1 ? 'goes' : 'go'} by this level.` : ''} {GRADES[g][1]}.</small>
          </button>
          <div class="cq-seg dm-seg" role="group" aria-label={GRADES[g][0]}>
            {#each WAYS as [id, label] (id)}<button type="button" class={data.levels[g] === id ? (id === 'copy' ? 'is-on is-go' : 'is-on is-no') : ''} aria-pressed={data.levels[g] === id ? 'true' : 'false'} disabled={!!busy} onclick={() => forLevel(g, id)}>{label}</button>{/each}
          </div>
        </div>
      {/each}
    </div>
    <div class="dm-top">
      <p><strong>{sums.head}</strong> {sums.rest}</p>
      <a class="cq-btn cq-btn--quiet dm-save" href="/api/libraries/{library}/damage/list" download>Save the list</a>
    </div>
    <div class="dm-kinds" role="group" aria-label="Show">
      {#each KINDS as [id, label] (id)}{#if !id || kinds[id]}<button type="button" class="dm-kind {kind === id ? 'is-on' : ''}" aria-pressed={kind === id ? 'true' : 'false'} onclick={() => ((kind = id), (cap = STEP))}>{label} <b>{n(kinds[id] ?? 0)}</b></button>{/if}{/each}
      {#if only}<span class="dm-badge" style="--g: {GRADES[only][2]};"><i></i>{GRADES[only][0]}</span><button type="button" class="cq-btn cq-btn--ghost" style="min-height: 32px;" onclick={() => (only = 0)}>Show every level</button>{/if}
    </div>
  {:else if hurt}
    <div class="cq-row"><a class="cq-btn cq-btn--quiet dm-save" href="/api/libraries/{library}/damage/list" download>Save the list</a></div>
  {/if}
  {#if hurt}
    <div class="dm-list">
      {#each rows.slice(0, cap) as r (r.folder)}
        {@const isOpen = r.folder in open}
        {@const files = open[r.folder]}
        {@const how = outcome(r)}
        {@const tracks = goes ? strip(r) : []}
        <div class="dm-row {isOpen ? 'is-open' : ''}">
          <div class="dm-main">
            <button type="button" class="dm-name" aria-expanded={isOpen ? 'true' : 'false'} onclick={() => toggle(r.folder)}><strong>{folderOf(r)}</strong><span class="cq-path">{r.folder}</span></button>
            <span class="dm-badge" style="--g: {GRADES[r.worst][2]};"><i></i>{n(r.damaged)} of {count(r.tracks, 'track')} damaged · {r.damaged > 1 ? 'at worst ' : ''}{GRADES[r.worst][0].toLowerCase()}</span>
            {#if goes}<span class="dm-out"><span class="dm-mark {how === 'copy' ? 'is-go' : how === 'waits' ? '' : 'is-no'}">{tagOf(r)}</span>{#if how !== 'waits'}<small>{r.by_hand ? 'your choice' : 'by its level'}</small>{/if}</span>{/if}
            <button type="button" class="cq-btn cq-btn--quiet" aria-label="{isOpen ? 'Close' : goes ? 'Change' : 'Show'} {folderOf(r)}" onclick={() => toggle(r.folder)}>{isOpen ? 'Close' : goes ? 'Change' : 'Show'}</button>
          </div>
          {#if goes}
            <div class="dm-strip">
              {#each tracks as t, i (i)}<i class={t.cls}>{t.n}</i>{/each}
              <span>{goesSay(r)}</span>
            </div>
          {/if}
          {#if isOpen}
            <div class="dm-body">
              {#if goes}
                <div class="dm-one">
                  <strong>{r.loose ? 'The folder' : 'The release'}</strong>
                  <div class="cq-seg dm-seg" role="group" aria-label={folderOf(r)}>
                    {#each WAYS as [id, label] (id)}<button type="button" class={r.how === id ? (id === 'copy' ? 'is-on is-go' : 'is-on is-no') : ''} aria-pressed={r.how === id ? 'true' : 'false'} disabled={!!busy} onclick={() => r.how !== id && forAlbum(r, id)}>{r.loose && id === 'release' ? 'Set folder aside' : label}</button>{/each}
                  </div>
                </div>
              {/if}
              {#if !files}
                <p class="cq-hint" role="status" style="margin: 0;">Reading its files…</p>
              {:else}
                {#each files as f (f.name)}
                  <div class="dm-trk {goes ? '' : 'is-plain'}">
                    <div class="dm-file">{leaf(f.name)}<small>{f.format}{f.length ? ` · ${mmss(f.length)}` : ''}</small></div>
                    <div class="dm-where" style="--g: {GRADES[f.grade][2]};">
                      <span class="dm-badge"><i></i>{GRADES[f.grade][0]}</span>
                      {#if f.grade < 4}<div class="dm-line" role="img" aria-label="Where it is damaged">{#each spots(f) as [at, took], i (i)}<i style="left: {Math.min(99.4, at * 100)}%; width: {took * 100}%;"></i>{/each}</div>{/if}
                      <small>{broken(f)}</small>
                    </div>
                    {#if goes && f.stays}
                      <small class="dm-stays">It can’t be opened, so it stays where it is, whatever you choose.</small>
                    {:else if goes}
                      <div class="cq-seg dm-seg" role="group" aria-label={leaf(f.name)}>
                        <button type="button" class={f.how === 'copy' ? 'is-on is-go' : ''} aria-pressed={f.how === 'copy' ? 'true' : 'false'} disabled={!!busy} onclick={() => forTrack(r, f, false)}>{Goes} anyway</button>
                        <button type="button" class={f.how === 'aside' ? 'is-on is-no' : ''} aria-pressed={f.how === 'aside' ? 'true' : 'false'} disabled={!!busy} onclick={() => forTrack(r, f, true)}>Set aside</button>
                      </div>
                    {/if}
                  </div>
                {/each}
                {#if r.tracks > r.damaged}<p class="cq-hint" style="margin: 0;">{r.tracks - r.damaged === 1 ? 'The other track is' : `The other ${n(r.tracks - r.damaged)} tracks are`} {data.unplayed ? 'whole, as far as they were checked' : 'whole'}.{r.loose && goes ? ' These are single tracks of many albums, so a level only ever sets the damaged ones aside.' : ''}</p>{/if}
                {#if !goes}
                  <div class="cq-row"><button type="button" class="cq-btn cq-btn--quiet" onclick={() => quarantine(r)}>Put {files.length === 1 ? 'it' : 'them'} in quarantine…</button></div>
                {:else if r.by_hand}
                  <div class="cq-row"><button type="button" class="cq-btn cq-btn--ghost" disabled={!!busy} onclick={() => forAlbum(r, undefined)}>Go by its level again</button></div>
                {/if}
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
  .dm-top strong, .dm-lead strong { color: var(--ink); }
  .dm-save { text-decoration: none; display: inline-flex; align-items: center; color: var(--ink); }
  .dm-card, .dm-list { border: 1px solid var(--line-strong); border-radius: var(--r-lg); background: var(--fill-card); overflow: hidden; }
  .dm-lead { margin: 0; padding: 14px 16px; font-size: 15px; color: var(--ink-body); }
  .dm-level { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 8px 16px; align-items: center; padding: 8px 16px; border-top: 1px solid var(--line); }
  .dm-of { display: flex; flex-direction: column; gap: 2px; min-width: 0; padding: 6px 0; border: 0; background: none; color: var(--ink); font: inherit; text-align: left; cursor: pointer; }
  .dm-of:disabled { cursor: default; }
  .dm-of.is-on .dm-badge { text-decoration: underline; text-underline-offset: 4px; }
  .dm-of small { font-size: 14px; color: var(--ink-quiet); }
  .dm-seg { flex-wrap: nowrap; }
  .dm-seg .is-go { background: #8fc4d8; color: #10201b; }
  .dm-seg .is-no { background: #e0a758; color: #1d1406; }
  .dm-kinds { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
  .dm-kind { min-height: 38px; padding: 0 14px; border-radius: 99px; border: 1px solid var(--line-strong); background: none; color: var(--ink); font: inherit; font-size: 15px; cursor: pointer; }
  .dm-kind.is-on { background: var(--fill-press); border-color: var(--ink-quiet); }
  .dm-kind b { font: 600 13px var(--font-mono); color: var(--ink-quiet); margin-left: 4px; }
  .dm-row { display: flex; flex-direction: column; gap: 10px; padding: 12px 16px; border-bottom: 1px solid var(--line); }
  .dm-row:last-child { border-bottom: 0; }
  .dm-row.is-open { background: rgba(233, 238, 242, 0.03); }
  .dm-main { display: grid; grid-template-columns: minmax(0, 1.1fr) minmax(0, 1fr) auto 92px; gap: 6px 14px; align-items: center; }
  .dm-name { display: flex; flex-direction: column; gap: 2px; min-width: 0; padding: 4px 0; border: 0; background: none; color: var(--ink); font: inherit; text-align: left; cursor: pointer; overflow-wrap: anywhere; }
  .dm-name strong { font-size: 16px; }
  .dm-name .cq-path { font-size: 13px; color: var(--ink-quiet); }
  .dm-badge { display: inline-flex; align-items: center; gap: 7px; font-weight: 700; font-size: 14px; color: var(--g); }
  .dm-badge i { width: 9px; height: 9px; border-radius: 50%; background: var(--g); flex: none; }
  .dm-out { display: flex; flex-direction: column; align-items: flex-end; gap: 2px; }
  .dm-out small { font-size: 13px; color: var(--ink-quiet); }
  .dm-mark { font-size: 14px; font-weight: 700; padding: 6px 12px; border-radius: 99px; border: 1px dashed var(--line-strong); color: var(--ink-body); white-space: nowrap; }
  .dm-mark.is-go { border: 1px solid #8fc4d8; color: #8fc4d8; }
  .dm-mark.is-no { border: 1px solid #e0a758; background: #e0a758; color: #1d1406; }
  .dm-strip { display: flex; flex-wrap: wrap; gap: 4px; align-items: center; font-size: 14px; color: var(--ink-body); }
  .dm-strip i { min-width: 26px; height: 26px; padding: 0 4px; box-sizing: border-box; border-radius: 6px; display: grid; place-items: center; font: 700 12px var(--font-mono); }
  .dm-strip .is-go { background: #8fc4d8; color: #10201b; }
  .dm-strip .is-no { background: #e0a758; color: #1d1406; }
  .dm-strip .is-un { border: 1px dashed var(--ink-quiet); color: var(--ink-body); }
  .dm-strip i + span { margin-left: 8px; }
  .dm-body { display: flex; flex-direction: column; gap: 10px; padding: 14px; border-radius: var(--r-md); background: rgba(8, 12, 16, 0.28); }
  .dm-one { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 8px 14px; align-items: center; }
  .dm-trk { display: grid; grid-template-columns: minmax(0, 0.8fr) minmax(0, 1.2fr) 230px; gap: 6px 16px; align-items: center; padding: 10px 0 0; border-top: 1px solid var(--line); font-size: 15px; }
  .dm-trk .dm-seg, .dm-one .dm-seg { justify-self: end; }
  .dm-trk.is-plain { grid-template-columns: minmax(0, 0.8fr) minmax(0, 1.2fr); }
  .dm-trk small { display: block; font-size: 13px; color: var(--ink-quiet); }
  .dm-trk .dm-stays { font-size: 14px; color: var(--ink-body); }
  .dm-file { min-width: 0; overflow-wrap: anywhere; }
  .dm-line { position: relative; height: 16px; border-radius: 4px; background: var(--fill-raised); overflow: hidden; margin: 3px 0; }
  .dm-line i { position: absolute; top: 0; bottom: 0; min-width: 3px; background: var(--g); }
  @media (max-width: 900px) {
    .dm-level, .dm-one, .dm-trk, .dm-trk.is-plain { grid-template-columns: minmax(0, 1fr); }
    .dm-seg, .dm-trk .dm-seg, .dm-one .dm-seg { display: grid; grid-auto-flow: column; grid-auto-columns: minmax(0, 1fr); justify-self: stretch; }
    .dm-seg button { padding: 4px 6px; font-size: 14px; line-height: 1.2; min-height: 48px; }
    .dm-main { grid-template-columns: minmax(0, 1fr) auto; }
    .dm-main > .dm-badge { grid-column: 1 / -1; grid-row: 2; }
    .dm-out { align-items: flex-end; }
    .dm-main > .cq-btn { grid-column: 1 / -1; }
  }
  @media (max-width: 640px) {
    .dm-top .cq-btn { flex: 1 1 100%; justify-content: center; }
    .dm-card, .dm-list { margin: 0; }
    .dm-level, .dm-row { padding-left: 12px; padding-right: 12px; }
    .dm-body { padding: 12px 10px; }
  }
</style>
