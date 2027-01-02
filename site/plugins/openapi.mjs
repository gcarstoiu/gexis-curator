// SPDX-License-Identifier: GPL-3.0-or-later
// The API description the API page is made from, src/gexis_curator/openapi.yaml, goes into the built
// site as it is, for tools that read OpenAPI. It is read from the site's own folder, the one npm
// runs the build in.
import { copyFile } from 'node:fs/promises';
import { resolve } from 'node:path';

export const SPEC = resolve(process.cwd(), '../src/gexis_curator/openapi.yaml');

export function openapiFile() {
  return {
    name: 'openapi-file',
    hooks: {
      'astro:build:done': async ({ dir }) => {
        await copyFile(SPEC, new URL('openapi.yaml', dir));
      },
    },
  };
}
