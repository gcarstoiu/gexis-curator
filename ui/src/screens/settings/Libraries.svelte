<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- The Libraries tab of design/screens/Settings.dc.html. -->
<script>
  import SettingRow from '../../lib/ds/SettingRow.svelte';
  import { say } from '../../lib/toast.svelte.js';
  import { PLAYERS } from './mock.js';

  let musicMode = $state('inplace');
  let incMode = $state('copy');
  let intoLib = $state(true);
  let music = $state(['Lyrion', 'Plex']);
  let inc = $state(['Plex']);
  let favour = $state({ music: 'apart', inc: 'apart' });

  const sheet = () => say('Opens a sheet to change it · designed with the settings details');
  const addLib = () => say('Add a library: a folder, what it does with the files, and the players that read it');

  const MODES = [
    ['inplace', 'Clean in place', 'Changes the files where they are, after a preview. The undo record keeps what each file had.'],
    ['copy', 'Build a clean copy', 'Leaves these files untouched and writes a tidied copy into another folder. Needs room for a second copy.'],
  ];

  /** @param {'music' | 'inc'} key @param {string} id */
  function pickMode(key, id) {
    const current = key === 'music' ? musicMode : incMode;
    if (current === id) return;
    if (key === 'music') musicMode = id;
    else incMode = id;
    say(
      id === 'copy'
        ? 'The copy is built on the next run · changes already made where the files are stay, and undo still works for them'
        : 'From the next run, changes are made where the files are, after a preview'
    );
  }

  /** @param {'music' | 'inc'} key @param {string} label */
  function flipPlayer(key, label) {
    const set = key === 'music' ? music : inc;
    const on = set.includes(label);
    if (on && set.length === 1) {
      say('At least one player reads a library');
      return;
    }
    const next = on ? set.filter((x) => x !== label) : [...set, label];
    if (key === 'music') music = next;
    else inc = next;
  }

  /** @param {'music' | 'inc'} key */
  function artists(key) {
    const set = key === 'music' ? music : inc;
    const plex = set.includes('Plex');
    const others = PLAYERS.filter((x) => x !== 'Plex' && set.includes(x));
    const conflict = plex && others.length > 0;
    const f = favour[key];
    const flip = () => (favour = { ...favour, [key]: f === 'apart' ? 'printed' : 'apart' });
    if (!conflict && !plex)
      return { conflict, agree: true, value: 'Kept apart', note: 'Written as separate artists, so “My Piano Sings, Part 4” shows Tryad and Joana Smith. Every ticked player shows both.', flip };
    if (!conflict)
      return { conflict, agree: true, value: 'As printed', note: 'Written as the release prints it, “Tryad feat. Joana Smith”, which is how Plex shows it.', flip };
    const names = others.length > 1 ? others.slice(0, -1).join(', ') + ' and ' + others[others.length - 1] : others[0];
    const verb = others.length > 1 ? ' show' : ' shows';
    return f === 'apart'
      ? { conflict, agree: false, value: 'Kept apart · Plex differs', note: 'Written as separate artists: Tryad and Joana Smith. ' + names + verb + ' both. Plex shows them run together as one name.', flip }
      : { conflict, agree: false, value: 'As printed · for Plex', note: 'Written as “Tryad feat. Joana Smith”, as the release prints it. Plex shows that; ' + names + verb + ' one artist with that whole name.', flip };
  }

  const musicCopy = $derived(musicMode === 'copy');
  const musicTo = $derived(musicCopy ? '/music-clean' : '/music');
  const incCopy = $derived(incMode === 'copy');
  const incTo = $derived(intoLib ? musicTo : '/downloads-clean');
  const inherits = $derived(incCopy && intoLib);
  const musicArt = $derived(artists('music'));
  const incArt = $derived(artists('inc'));
  const musicNames = $derived(PLAYERS.filter((x) => music.includes(x)).join(', '));
</script>

{#snippet flow(/** @type {boolean} */ copy, /** @type {string} */ fromLabel, /** @type {string} */ from, /** @type {string} */ fromNote, /** @type {string} */ to, /** @type {string} */ toNote)}
  <div class="cq-setrow cq-setrow--stack" data-unwired="ph-apply-undo">
    <span class="cq-setrow__label">Where the tidied files end up</span>
    <div class="cq-flow {copy ? '' : 'is-one'}">
      <div class="cq-flow__end">
        <span class="gx-label">{fromLabel}</span>
        <span class="cq-path cq-after">{from}</span>
        <span class="cq-hint">{fromNote}</span>
      </div>
      {#if copy}
        <span class="cq-flow__arrow" aria-hidden="true">→</span>
        <div class="cq-flow__end cq-flow__end--to">
          <span class="gx-label">Tidied copy</span>
          <span class="cq-path cq-after">{to}</span>
          <span class="cq-hint">{toNote}</span>
        </div>
      {/if}
    </div>
  </div>
{/snippet}

{#snippet modes(/** @type {'music' | 'inc'} */ key, /** @type {string} */ name)}
  {@const current = key === 'music' ? musicMode : incMode}
  <div class="cq-setrow cq-setrow--stack" data-unwired="ph-apply-undo">
    <span class="cq-setrow__label">What it does with the files</span>
    <div class="cq-choices" role="radiogroup" aria-label="What {name} does with the files">
      {#each MODES as [id, title, note] (id)}
        <button type="button" role="radio" aria-checked={current === id ? 'true' : 'false'} class="cq-choice {current === id ? 'is-on' : ''}" onclick={() => pickMode(key, id)}
          ><span class="cq-radio" aria-hidden="true"></span><span style="display: flex; flex-direction: column; gap: 2px;"><strong>{title}</strong><span class="cq-hint">{note}</span></span></button
        >
      {/each}
    </div>
  </div>
{/snippet}

{#snippet players(/** @type {'music' | 'inc'} */ key, /** @type {string} */ name)}
  {@const set = key === 'music' ? music : inc}
  <div class="cq-setrow" data-unwired="ph-player-profiles">
    <div class="cq-setrow__text">
      <span class="cq-setrow__label">Players that read it</span>
      <span class="cq-setrow__note">Tags are written so every ticked player reads them. Gexis Player reads its library through Lyrion.</span>
    </div>
    <div class="cq-checks" role="group" aria-label="Players that read {name}">
      {#each PLAYERS as label (label)}
        {@const on = set.includes(label)}
        <button type="button" role="checkbox" aria-checked={on ? 'true' : 'false'} class="cq-checkrow cq-checkrow--plain {on ? 'is-on' : ''}" onclick={() => flipPlayer(key, label)}
          ><span class="cq-check__box" aria-hidden="true"></span>{label}</button
        >
      {/each}
    </div>
  </div>
{/snippet}

{#snippet artistRows(/** @type {ReturnType<typeof artists>} */ art)}
  <div style="display: contents;" data-unwired="ph-player-profiles">
    {#if art.conflict}
      <SettingRow type="choice" label="Tracks with several artists" value={art.value} note={art.note} marks="N?" onTap={art.flip} />
    {/if}
    {#if art.agree}
      <SettingRow type="readonly" label="Tracks with several artists" value={art.value} note={art.note} marks="N" />
    {/if}
  </div>
{/snippet}

<div class="cq-stack">
  <div class="cq-card" style="gap: 0;">
    <SettingRow type="group" label="Music" accent="var(--group-audio)" />
    {@render flow(
      musicCopy,
      musicCopy ? 'Originals' : 'The files',
      '/music',
      musicCopy ? 'Read only from now on. Never written to again.' : 'Tidied where they are, after a preview.',
      '/music-clean',
      'Built on the next run: every album copied here, then tagged and named.'
    )}
    {@render modes('music', 'Music')}
    {#if musicCopy}
      <div style="display: contents;" data-unwired="ph-apply-undo">
        <SettingRow
          type="choice"
          label="Copies go to"
          value="/music-clean"
          note="Mounted into the container with write access, and empty. Only such folders can be picked, never /music itself or a folder inside it."
          marks="R"
          onTap={() => say('Lists the folders mounted with write access · /music and folders inside it aren’t offered')}
        />
      </div>
    {/if}
    {@render players('music', 'Music')}
    {@render artistRows(musicArt)}
    <div style="display: contents;" data-unwired="ph-apply-undo">
      <SettingRow
        type="text"
        label="Folder and file names"
        value="%albumartist%/%year% - %album%/%track% %title%"
        note={'Gives AAGSF/2009 - Galaxy Sleep/01 Star.mp3 inside ' + musicTo + '. That folder itself is never removed.'}
        marks="N"
        onTap={sheet}
      />
    </div>
    <div style="display: contents;" data-unwired="ph-player-profiles">
      <SettingRow type="choice" label="ID3 version for MP3" value="ID3v2.4" note="Some players read only ID3v2.3." marks="N?" onTap={sheet} />
    </div>
    <div style="display: contents;" data-unwired="ph-apply-undo">
      <SettingRow type="readonly" label="Artwork" value="Embedded and saved as cover.jpg" marks="R" />
    </div>
  </div>
  <div class="cq-card" style="gap: 0;">
    <SettingRow type="group" label="Incoming" accent="var(--group-sources)" />
    {@render flow(
      incCopy,
      incCopy ? 'Originals' : 'The files',
      '/downloads',
      incCopy ? 'Never written to.' : 'Tidied where they are, after a preview.',
      incTo,
      intoLib ? 'Among Music’s tidied files, tagged and named the way Music is.' : 'A folder of its own, with its own players and names.'
    )}
    {@render modes('inc', 'Incoming')}
    {#if incCopy}
      <div style="display: contents;" data-unwired="ph-apply-undo">
        <SettingRow
          type="choice"
          label="Copies go to"
          value={intoLib ? 'Music · ' + musicTo : '/downloads-clean'}
          note={intoLib ? 'Into the Music library, wherever Music keeps its tidied files.' : 'A folder of its own, mounted into the container with write access.'}
          marks="R"
          onTap={() => (intoLib = !intoLib)}
        />
      </div>
    {/if}
    {#if inherits}
      <div style="display: contents;" data-unwired="ph-player-profiles">
        <SettingRow
          type="readonly"
          label="Players that read it"
          value={musicNames + ' · set by Music'}
          note="Copies land among Music’s tidied files, so they are written the way Music is. One folder never mixes two styles."
          marks="R"
        />
        <SettingRow type="readonly" label="Folder and file names" value="Set by Music" marks="R" />
        <SettingRow type="readonly" label="ID3 version for MP3" value="Set by Music" marks="R" />
      </div>
    {:else}
      {@render players('inc', 'Incoming')}
      {@render artistRows(incArt)}
      <div style="display: contents;" data-unwired="ph-apply-undo">
        <SettingRow
          type="text"
          label="Folder and file names"
          value="%albumartist%/%year% - %album%/%track% %title%"
          note={'Gives AAGSF/2009 - Galaxy Sleep/01 Star.mp3 inside ' + (incCopy ? incTo : '/downloads') + '.'}
          marks="N"
          onTap={sheet}
        />
      </div>
      <div style="display: contents;" data-unwired="ph-player-profiles">
        <SettingRow type="choice" label="ID3 version for MP3" value="ID3v2.4" note="Some players read only ID3v2.3." marks="N?" onTap={sheet} />
      </div>
    {/if}
  </div>
  <button type="button" class="cq-btn cq-btn--quiet" style="align-self: flex-start;" onclick={addLib} data-unwired="ph-health-report">Add a library</button>
</div>
