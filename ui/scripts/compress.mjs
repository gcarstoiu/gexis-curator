// SPDX-License-Identifier: GPL-3.0-or-later
// A compressed copy beside each script and style sheet, which the service sends in its place
// (aiohttp's FileResponse): 600 KB of script is 190 KB so. Fonts are compressed already.
import { readdirSync, readFileSync, writeFileSync } from 'node:fs';
import { gzipSync, constants } from 'node:zlib';

const assets = new URL('../dist/assets/', import.meta.url);
let before = 0;
let after = 0;
for (const name of readdirSync(assets).filter((n) => /\.(js|css|svg)$/.test(n))) {
  const plain = readFileSync(new URL(name, assets));
  const small = gzipSync(plain, { level: constants.Z_BEST_COMPRESSION });
  writeFileSync(new URL(`${name}.gz`, assets), small);
  before += plain.length;
  after += small.length;
}
console.log(`compressed ${Math.round(before / 1024)} KB of scripts and styles to ${Math.round(after / 1024)} KB`);
