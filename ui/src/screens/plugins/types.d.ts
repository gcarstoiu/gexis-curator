// SPDX-License-Identifier: GPL-3.0-or-later
// A plugin as GET /api/plugins describes it (src/gexis_curator/plugins.py).

export type Row = {
  key: string;
  type: 'toggle' | 'text' | 'number' | 'choice';
  label: string;
  scope: 'global' | 'library';
  secret: boolean;
  note: string;
  options: string[];
  // The lowest and highest a number may be, where the plugin says.
  min: number | null;
  max: number | null;
  onlyWhen: [string, unknown] | null;
  set: boolean;
  value: any;
  end?: string | null;
};

export type Plugin = {
  id: string;
  name: string;
  version: string;
  licence: string;
  kinds: string[];
  form: string;
  hosts: { host: string; per_second: number }[];
  // Who else it contacts, when its settings say (Phase 10), such as "the services you set".
  contacts: string;
  enabled: boolean;
  builtin: boolean;
  settings: Row[];
  // Where it came from, and what the catalogue says of it (Phase 9).
  origin: 'builtin' | 'catalogue' | 'hand';
  update: string | null;
  withdrawn: string | null;
  blocked: string | null;
  // A notifier's last message: when, and whether it was sent or why not.
  last: { at: string; ok: boolean; error: string | null } | null;
};

// A plugin the catalogue offers, as GET /api/catalogue lists it (src/gexis_curator/catalogue.py).
export type Listing = {
  id: string;
  name: string;
  summary: string;
  author: string;
  source: string;
  licence: string;
  version: string;
  kinds: string[];
  hosts: { host: string; per_second: number }[];
  contacts: string;
  installed: string | null;
  origin: 'catalogue' | 'hand' | null;
  update: string | null;
  ever: boolean;
};

export type Catalogue = {
  read: string | null;
  serial: number;
  error: { kind: string; reason: string; at: string } | null;
  plugins: Listing[];
};
