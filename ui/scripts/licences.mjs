// SPDX-License-Identifier: GPL-3.0-or-later
// Lists the licence of every package that ships in the built screens, writes
// it to dist/licences.json, and fails on a licence not checked against
// GPL-3.0-or-later (Phase 3, criterion 7). Shipped means not marked dev-only
// in package-lock.json: the runtime Svelte compiles in, and the fonts.
import { readFileSync, writeFileSync } from 'node:fs';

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
const rows = Object.entries(lock.packages)
  .filter(([path, info]) => path.startsWith('node_modules/') && !info.dev)
  .map(([path, info]) => ({
    name: path.slice(path.lastIndexOf('node_modules/') + 'node_modules/'.length),
    version: info.version,
    licence: info.license ?? '',
  }))
  .sort((a, b) => a.name.localeCompare(b.name));

writeFileSync(new URL('../dist/licences.json', import.meta.url), JSON.stringify(rows, null, 2) + '\n');
const refused = rows.filter((row) => !compatible(row.licence));
for (const row of refused) {
  console.log(`${row.name} ${row.version}: ${row.licence || 'no licence found'} - check it against GPL-3.0 first`);
}
console.log(`${rows.length - refused.length} of ${rows.length} shipped packages have a compatible licence.`);
process.exit(refused.length ? 1 : 0);
