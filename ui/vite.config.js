// SPDX-License-Identifier: GPL-3.0-or-later
import { defineConfig } from 'vite';
import { svelte } from '@sveltejs/vite-plugin-svelte';

export default defineConfig({
  plugins: [svelte()],
  build: {
    // Everything hashed under assets/, so the service serves index.html,
    // /assets/* and the few plain files beside them (src/gexis_curator/app.py).
    assetsDir: 'assets',
    target: 'es2022',
    emptyOutDir: true,
  },
  server: {
    // `npm run dev` against a running service on this machine.
    proxy: { '/api': { target: process.env.CURATOR_SERVICE ?? 'http://localhost:8484', ws: true } },
  },
});
