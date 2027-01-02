// SPDX-License-Identifier: GPL-3.0-or-later
// The pages are the repository's own Markdown, read where it is: docs/guide.
import { defineCollection } from 'astro:content';
import { glob } from 'astro/loaders';
import { docsSchema } from '@astrojs/starlight/schema';

export const collections = {
  docs: defineCollection({ loader: glob({ base: '../docs/guide', pattern: '**/*.md' }), schema: docsSchema() }),
};
