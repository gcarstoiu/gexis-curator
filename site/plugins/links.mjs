// SPDX-License-Identifier: GPL-3.0-or-later
// The guide's links between pages are written for GitHub too (history.md#put-back). Here they
// become the site's addresses, and after the build each one is followed: a page or a heading
// that isn't there stops the build.
import { readFile, readdir } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { join, relative } from 'node:path';

/** @param {{ base: string }} options */
export function pageLinks({ base }) {
  const turn = (node) => {
    if (node.type === 'link' || node.type === 'definition') {
      const m = /^(?:\.\/)?([\w-]+)\.md(#.*)?$/.exec(node.url);
      if (m) node.url = `${base}/${m[1] === 'index' ? '' : `${m[1]}/`}${m[2] ?? ''}`;
    }
    for (const child of node.children ?? []) turn(child);
  };
  return () => (tree) => turn(tree);
}

/** @param {{ base: string }} options */
export function followLinks({ base }) {
  return {
    name: 'follow-links',
    hooks: {
      'astro:build:done': async ({ dir, logger }) => {
        const root = fileURLToPath(dir);
        const files = (await readdir(root, { recursive: true })).map((f) => f.replaceAll('\\', '/'));
        const held = new Set(files);
        const pages = new Map();
        for (const f of files.filter((f) => f.endsWith('.html'))) pages.set(f, await readFile(join(root, f), 'utf8'));
        const ids = new Map([...pages].map(([f, html]) => [f, new Set([...html.matchAll(/\sid="([^"]+)"/g)].map((m) => m[1]))]));
        const dead = new Set();
        let count = 0;
        for (const [f, html] of pages) {
          const here = f === '404.html' ? `${base}/` : `${base}/${f.replace(/index\.html$/, '')}`;
          for (const [, href] of html.matchAll(/<a\s[^>]*?href="([^"]+)"/g)) {
            const to = new URL(href.replaceAll('&amp;', '&'), `https://site.invalid${here}`);
            if (to.host !== 'site.invalid') continue;
            count += 1;
            const path = decodeURIComponent(to.pathname);
            const inside = path === base || path.startsWith(`${base}/`) ? relative(base, path) : null;
            const page = href.startsWith('#') ? f : inside === null ? null : held.has(inside) && !inside.endsWith('/') && /\.\w+$/.test(inside) ? inside : join(inside, 'index.html');
            if (page === null || !held.has(page)) dead.add(`${f}: ${href}`);
            else if (to.hash && to.hash !== '#_top' && !ids.get(page)?.has(decodeURIComponent(to.hash.slice(1)))) dead.add(`${f}: ${href} (no such heading)`);
          }
        }
        if (dead.size) throw new Error(`Links that lead nowhere:\n  ${[...dead].join('\n  ')}`);
        logger.info(`${count} links followed on ${pages.size} pages`);
      },
    },
  };
}
