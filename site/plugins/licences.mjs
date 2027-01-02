// SPDX-License-Identifier: GPL-3.0-or-later
// What the published pages hold of others goes out with its licence (licences/NAME, a file or a folder of them): the
// OFL asks for its text with every copy of a font, MIT for its notice with the code. (yaml reads the
// API description while the site is built and isn't in the pages, but its notice goes with them.)
import { cp, mkdir } from 'node:fs/promises';

const SHIPPED = ['@astrojs/starlight', '@fontsource-variable/bricolage-grotesque', '@fontsource-variable/nunito-sans', '@fontsource/ibm-plex-mono', 'astro-expressive-code', 'pagefind', 'yaml'];

export function licences() {
  return {
    name: 'licences',
    hooks: {
      'astro:build:done': async ({ dir }) => {
        const into = new URL('licences/', dir);
        await mkdir(into, { recursive: true });
        for (const name of SHIPPED) await cp(new URL(`../node_modules/${name}/LICENSE`, import.meta.url), new URL(name.replace(/^@/, '').replace('/', '-'), into), { recursive: true });
      },
    },
  };
}
