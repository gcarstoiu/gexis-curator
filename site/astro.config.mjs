// SPDX-License-Identifier: GPL-3.0-or-later
// The curator's documentation site: docs/guide as pages, published on GitHub Pages.
import { existsSync } from 'node:fs';
import { defineConfig } from 'astro/config';
import { rehypeHeadingIds, unified } from '@astrojs/markdown-remark';
import starlight from '@astrojs/starlight';
import { notesAndPictures, questions } from './plugins/guide.mjs';
import { licences } from './plugins/licences.mjs';
import { followLinks, pageLinks } from './plugins/links.mjs';
import { openapiFile } from './plugins/openapi.mjs';

const base = '/gexis-curator';
const part = (name) => `./src/components/${name}.astro`;
/** A group of the menu; a page that isn't written yet is left out of it. */
const group = (label, slugs) => ({ label, items: slugs.filter((s) => typeof s !== 'string' || existsSync(new URL(`../docs/guide/${s}.md`, import.meta.url))).map((s) => (typeof s === 'string' ? { slug: s } : s)) });

export default defineConfig({
  site: 'https://gcarstoiu.github.io',
  base,
  trailingSlash: 'always',
  devToolbar: { enabled: false },
  markdown: { processor: unified({ remarkPlugins: [pageLinks({ base }), notesAndPictures({ base })], rehypePlugins: [rehypeHeadingIds, questions] }) },
  integrations: [
    starlight({
      title: 'The curator’s guide',
      disable404Route: true,
      customCss: ['@fontsource-variable/nunito-sans/wght.css', '@fontsource-variable/bricolage-grotesque/wght.css', '@fontsource/ibm-plex-mono/latin-400.css', '@fontsource/ibm-plex-mono/latin-600.css', './src/styles/site.css'],
      components: Object.fromEntries(['ContentPanel', 'Footer', 'Header', 'Hero', 'PageFrame', 'PageSidebar', 'Sidebar', 'TwoColumnContent'].map((c) => [c, part(c)])),
      tableOfContents: { minHeadingLevel: 2, maxHeadingLevel: 2 },
      expressiveCode: { themes: ['github-dark-default'], useStarlightUiThemeColors: false, useStarlightDarkModeSwitch: false, defaultProps: { frame: 'none' }, styleOverrides: { borderRadius: '13px', borderWidth: '0', codeBackground: '#0b1419', codeFontFamily: 'var(--mono)', codeFontSize: '14.5px', codePaddingBlock: '15px', codePaddingInline: '18px' } },
      sidebar: [
        group('Start', [{ label: 'Overview', link: '/' }, 'install', 'first-start']),
        group('Using it', ['home', 'identify', 'mixed-folders', 'library', 'history', 'jobs']),
        group('Looking after the music', ['refresh', 'covers', 'artists', 'lyrics', 'sound', 'health', 'duplicates']),
        group('Setting it up', ['libraries', 'services', 'plugins', 'access']),
        group('Help', ['faq', 'problems', 'whats-new']),
        group('For programs', [{ label: 'API', link: '/api/' }]),
      ],
    }),
    licences(),
    openapiFile(),
    followLinks({ base }),
  ],
});
