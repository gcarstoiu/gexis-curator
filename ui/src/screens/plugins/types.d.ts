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
  enabled: boolean;
  builtin: boolean;
  settings: Row[];
};
