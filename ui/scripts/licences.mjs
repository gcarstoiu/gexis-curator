// SPDX-License-Identifier: GPL-3.0-or-later
// Lists the licence of every package that ships in the built screens, writes
// it to dist/licences.json, and fails on a licence not checked against
// GPL-3.0-or-later (Phase 3, criterion 7). Shipped means not marked dev-only
// in package-lock.json: the runtime Svelte compiles in, and the fonts.
import { copyFileSync, existsSync, mkdirSync, readdirSync, readFileSync, writeFileSync } from 'node:fs';

const COMPATIBLE = new Set([
  '0BSD', 'Apache-2.0', 'BSD-2-Clause', 'BSD-3-Clause', 'CC0-1.0', 'ISC', 'MIT',
  'MPL-2.0', 'OFL-1.1', 'Python-2.0', 'Unlicense', 'Zlib',
]);

const compatible = (expression) =>
  !!expression &&
  expression
    .replace(/[()]/g, '')
    .split(/\s+AND\s+/)
    .every((part) => part.split(/\s+OR\s+/).some((choice) => COMPATIBLE.has(choice.trim())));

const lock = JSON.parse(readFileSync(new URL('../package-lock.json', import.meta.url)));
const shipped = Object.entries(lock.packages)
  .filter(([path, info]) => path.startsWith('node_modules/') && !info.dev)
  .map(([path, info]) => [path, info]);
// Each package's own licence files travel with the screens (dist/licences/<name>/): the
// fonts' OFL-1.1 asks for its text with every copy, and MIT and Apache-2.0 for their
// notices (ph-first-release, M16). A package that ships none takes the notice kept for it in
// licences/<name>/ (licences/README.md says where each comes from); else it is listed
// with no texts.
const rows = shipped
  .map(([path, info]) => {
    const name = path.slice(path.lastIndexOf('node_modules/') + 'node_modules/'.length);
    const own = new URL(`../${path}/`, import.meta.url);
    const kept = new URL(`../licences/${name}/`, import.meta.url);
    const pick = (/** @type {URL} */ at) => (existsSync(at) ? readdirSync(at).filter((file) => /^(licen[cs]e|copying|notice)/i.test(file)) : []);
    const found = pick(own);
    const from = found.length ? own : kept;
    const files = found.length ? found : pick(kept);
    const into = new URL(`../dist/licences/${name}/`, import.meta.url);
    if (files.length) mkdirSync(into, { recursive: true });
    for (const file of files) copyFileSync(new URL(file, from), new URL(file, into));
    return { name, version: info.version, licence: info.license ?? '', texts: files.map((file) => `${name}/${file}`) };
  })
  .sort((a, b) => a.name.localeCompare(b.name));

writeFileSync(new URL('../dist/licences.json', import.meta.url), JSON.stringify(rows, null, 2) + '\n');
const refused = rows.filter((row) => !compatible(row.licence));
for (const row of refused) {
  console.log(`${row.name} ${row.version}: ${row.licence || 'no licence found'} - check it against GPL-3.0 first`);
}
console.log(`${rows.length - refused.length} of ${rows.length} shipped packages have a compatible licence.`);
const bare = rows.filter((row) => !row.texts.length).map((row) => row.name);
if (bare.length) console.log(`No licence file in: ${bare.join(', ')}.`);
process.exit(refused.length ? 1 : 0);
