// SPDX-License-Identifier: GPL-3.0-or-later
// What the guide's Markdown becomes on the site. Written so that GitHub shows it well too:
// > [!WARNING] is a note that stands out, a picture's title is its caption, and each ### of the
// FAQ is a question that opens.
import { existsSync, readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';

/** A WebP picture's width and height. @param {string} file */
export function sizeOf(file) {
  const b = readFileSync(file);
  if (b.toString('latin1', 0, 4) !== 'RIFF' || b.toString('latin1', 8, 12) !== 'WEBP') throw new Error(`${file}: not a WebP picture`);
  const kind = b.toString('latin1', 12, 16);
  if (kind === 'VP8X') return [1 + b.readUIntLE(24, 3), 1 + b.readUIntLE(27, 3)];
  if (kind === 'VP8 ') return [b.readUInt16LE(26) & 0x3fff, b.readUInt16LE(28) & 0x3fff];
  const n = b.readUInt32LE(21); // VP8L
  return [1 + (n & 0x3fff), 1 + ((n >> 14) & 0x3fff)];
}

const esc = (t) => t.replace(/[&<>"]/g, (c) => `&#${c.charCodeAt(0)};`);

/** @param {{ base: string }} options */
export function notesAndPictures({ base }) {
  return () => (tree, file) => {
    const folder = dirname(file.path);
    const walk = (node) => {
      for (const child of node.children ?? []) {
        if (child.type === 'blockquote') {
          const first = child.children[0]?.children?.[0];
          const m = first?.type === 'text' && /^\[!(NOTE|WARNING)\]\n?/.exec(first.value);
          if (m) {
            first.value = first.value.slice(m[0].length);
            child.data = { hName: 'aside', hProperties: { className: ['note', `note--${m[1].toLowerCase()}`], role: 'note' } };
          }
        }
        if (child.type === 'paragraph' && child.children.length === 1 && child.children[0].type === 'image' && child.children[0].url.startsWith('pictures/')) {
          const { url, alt, title } = child.children[0];
          if (!alt) throw new Error(`${file.path}: ${url} has no words for those who don't see it`);
          const [w, h] = sizeOf(join(folder, url));
          const phone = url.replace(/\.webp$/, '-phone.webp');
          const small = existsSync(join(folder, phone)) ? sizeOf(join(folder, phone)) : null;
          const source = small ? `<source media="(max-width: 560px)" srcset="${base}/${phone}" width="${small[0]}" height="${small[1]}">` : '';
          child.type = 'html';
          child.value = `<figure${small ? ' class="has-phone"' : ''} data-pagefind-ignore><picture>${source}<img src="${base}/${url}" alt="${esc(alt)}" width="${w}" height="${h}" loading="lazy" decoding="async"></picture>${title ? `<figcaption>${esc(title)}</figcaption>` : ''}</figure>`;
          delete child.children;
        } else walk(child);
      }
    };
    walk(tree);
  };
}

/** Each ### of the FAQ, with what follows it, as a question that opens. Runs once headings have their ids. */
export function questions() {
  return (tree, file) => {
    if (!/\/faq\.md$/.test(file.path ?? '')) return;
    const out = [];
    let into = null, group = null;
    for (const node of tree.children) {
      if (node.type === 'element' && node.tagName === 'h3') {
        if (!group) out.push((group = { type: 'element', tagName: 'div', properties: { className: ['qs'] }, children: [] }));
        into = { type: 'element', tagName: 'div', properties: {}, children: [] };
        const sign = { type: 'element', tagName: 'i', properties: { className: ['ch'] }, children: [] };
        group.children.push({ type: 'element', tagName: 'details', properties: { className: ['q'] }, children: [{ type: 'element', tagName: 'summary', properties: {}, children: [node, sign] }, into] });
      } else if (node.type === 'element' && node.tagName === 'h2') {
        into = group = null;
        out.push(node);
      } else (into?.children ?? out).push(node);
    }
    tree.children = out;
  };
}
