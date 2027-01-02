// SPDX-License-Identifier: GPL-3.0-or-later
// The API page's data: src/gexis_curator/openapi.yaml, read at build time and nothing else. It is
// checked as it is read: a file that doesn't parse, a $ref that leads nowhere, a call without a
// summary, a stability or a known group stops the build. Everything is made here as plain data
// and HTML strings; the page and its call component only lay them out.
import { readFileSync } from 'node:fs';
import { parseDocument } from 'yaml';

const esc = (t) => String(t).replace(/[&<>"]/g, (c) => `&#${c.charCodeAt(0)};`);

/** The Markdown the file uses: paragraphs, **bold** and `code`. @param {string} text */
export function inline(text) {
  return String(text)
    .split('`')
    .map((part, i) => (i % 2 ? `<code class="i">${esc(part)}</code>` : esc(part).replace(/\*\*(.+?)\*\*/g, '<b>$1</b>')))
    .join('');
}
/** @param {string} text */
export function paragraphs(text) {
  return String(text)
    .trim()
    .split(/\n\s*\n/)
    .map((p) => `<p>${inline(p.replace(/\s*\n\s*/g, ' ').trim())}</p>`)
    .join('');
}

/** A path with a place for a line break after each slash. @param {string} path */
export const breakable = (path) => path.split('/').map(esc).join('/<wbr>');

/** JSON as text, tinted: keys, texts and numbers. @param {unknown} value */
export function tinted(value) {
  const text = JSON.stringify(value, null, 2);
  let out = '';
  let at = 0;
  for (const m of text.matchAll(/("(?:\\.|[^"\\])*")(\s*:)?|\b(?:true|false|null)\b|-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?/g)) {
    out += esc(text.slice(at, m.index));
    const [all, str, colon] = m;
    if (str !== undefined) out += `<span class="${colon ? 'k' : 's'}">${esc(str)}</span>${esc(colon ?? '')}`;
    else out += `<span class="n">${esc(all)}</span>`;
    at = m.index + all.length;
  }
  return out + esc(text.slice(at));
}

const WORDS = { integer: 'Number', number: 'Number', string: 'Text', boolean: 'Yes or no', array: 'List', object: 'Object' };
const slug = (t) => t.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');

/** @param {string} file */
export function loadSpec(file) {
  const doc = parseDocument(readFileSync(file, 'utf8'));
  if (doc.errors.length) throw new Error(`${file} doesn’t parse:\n  ${doc.errors.map((e) => e.message).join('\n  ')}`);
  const root = doc.toJS();
  const fail = (where, what) => {
    throw new Error(`openapi.yaml, ${where}: ${what}`);
  };

  /** Follows $ref (only those inside the file). */
  const deref = (s, where) => {
    let hops = 0;
    while (s && typeof s === 'object' && s.$ref) {
      if (++hops > 20) fail(where, `${s.$ref} leads round in a circle`);
      const m = /^#\/(.+)$/.exec(s.$ref);
      if (!m) fail(where, `$ref ${s.$ref} isn’t one inside the file`);
      let at = root;
      for (const k of m[1].split('/').map((p) => p.replace(/~1/g, '/').replace(/~0/g, '~'))) {
        at = at?.[k];
        if (at === undefined) fail(where, `$ref ${s.$ref} leads nowhere`);
      }
      s = at;
    }
    return s;
  };

  /**
   * A schema with $ref, allOf and anyOf followed, as one flat description. Properties are not
   * opened here, only named: rows() opens them one level at a time.
   */
  const view = (schema, where) => {
    const v = { types: [], nullable: false, description: undefined, enum: undefined, const: undefined, props: new Map(), items: undefined, additional: undefined };
    const add = (s, w, outer) => {
      // A schema that isn't written yet (TODO) says nothing: its call shows what it has.
      if (s === true || s === undefined || s === null || typeof s !== 'object') return;
      if (s.description && (outer || v.description === undefined)) v.description = s.description;
      const base = deref(s, w);
      if (base !== s) {
        // Its own description outranks that of the named schema it points to.
        if (base.description && v.description === undefined) v.description = base.description;
        add({ ...base, description: undefined }, w, false);
        return;
      }
      const types = [].concat(s.type ?? []);
      if (s.const !== undefined) {
        v.const = s.const;
        types.push(typeof s.const === 'number' ? 'number' : typeof s.const === 'boolean' ? 'boolean' : 'string');
      }
      if (s.enum) v.enum = s.enum;
      for (const t of types) t === 'null' ? (v.nullable = true) : v.types.includes(t) || v.types.push(t);
      for (const k of ['minimum', 'maximum', 'default', 'minLength', 'maxLength', 'minItems', 'maxItems']) if (s[k] !== undefined) v[k] = s[k];
      for (const [n, p] of Object.entries(s.properties ?? {})) {
        const was = v.props.get(n);
        v.props.set(n, { schema: p, needed: was?.needed || (s.required ?? []).includes(n) });
      }
      for (const n of s.required ?? []) if (v.props.has(n)) v.props.get(n).needed = true;
      if (s.items) v.items = view(s.items, `${w}.items`);
      if (s.additionalProperties && typeof s.additionalProperties === 'object') v.additional = view(s.additionalProperties, `${w}.additionalProperties`);
      for (const a of s.allOf ?? []) add(a, `${w}.allOf`, false);
      if (s.anyOf || s.oneOf) {
        for (const a of s.anyOf ?? s.oneOf) {
          const t = deref(a, `${w}.anyOf`);
          if (t?.type === 'null') v.nullable = true;
          else add(a, `${w}.anyOf`, false);
        }
      }
    };
    add(schema, where, true);
    if (!v.types.length) v.types = v.props.size ? ['object'] : v.items ? ['array'] : v.enum ? ['string'] : [];
    return v;
  };

  const typeName = (v) => {
    const words = [...new Set(v.types.map((t) => WORDS[t] ?? t))];
    if (!words.length) words.push('Anything');
    if (v.types.length === 1 && v.types[0] === 'array' && v.items) {
      const t = v.items.types.length === 1 ? v.items.types[0] : '';
      if (t && t !== 'array' && t !== 'object') words[0] = `List of ${WORDS[t]}`;
    }
    return words.join(' or ') + (v.nullable ? ' or nothing' : '');
  };

  const code = (x) => `<code class="i">${esc(typeof x === 'string' ? (x === '' ? '""' : x) : JSON.stringify(x))}</code>`;
  /** What else is known of a value: the values it may have, its smallest, its largest, its default. */
  const facts = (v, described) => {
    const out = [];
    if (v.const !== undefined) out.push(`only ${code(v.const)}`);
    else if (v.enum && !v.enum.every((e) => described.includes(`\`${e}\``))) out.push(`one of ${v.enum.map(code).join(', ')}`);
    const range = (lo, hi, unit = '') => (lo !== undefined && hi !== undefined ? `${lo} to ${hi}${unit}` : lo !== undefined ? `at least ${lo}${unit}` : hi !== undefined ? `at most ${hi}${unit}` : '');
    for (const r of [range(v.minimum, v.maximum), range(v.minLength, v.maxLength, ' characters'), range(v.minItems, v.maxItems, ' items')]) if (r) out.push(r);
    if (v.default !== undefined) out.push(`${code(v.default)} if left out`);
    return out;
  };

  /** One line of a list: what a key is called, what it is, what it may be. */
  const row = (name, v, needed, where) => {
    const description = v.description ?? '';
    const bits = [typeName(v)];
    if (needed === true) bits[0] += ', needed';
    else if (needed === false) bits[0] += ', not needed';
    return { name, html: description ? paragraphs(description) : '', small: [bits[0], ...facts(v, description)].join(' · '), where };
  };

  /** Every part of a schema as rows, parts of parts as `units.done` or `albums[].title`. */
  const rows = (v, prefix, where, mode, depth = 0) => {
    if (depth > 10) fail(where, 'parts within parts go too deep (a circle?)');
    const out = [];
    for (const [name, { schema, needed }] of v.props) {
      const pv = view(schema, `${where}.${name}`);
      const flag = mode === 'take' ? needed : undefined;
      const r = row(prefix + name, pv, flag, `${where}.${name}`);
      if (mode === 'give' && !needed) r.small += ' · may be missing';
      out.push(r);
      out.push(...rows(pv, `${prefix}${name}.`, `${where}.${name}`, mode, depth + 1));
      if (pv.items) out.push(...rows(pv.items, `${prefix}${name}[].`, `${where}.${name}[]`, mode, depth + 1));
      if (pv.additional) {
        const sub = rows(pv.additional, `${prefix}${name}.{key}.`, `${where}.${name}.{key}`, mode, depth + 1);
        out.push(...sub);
      }
    }
    return out;
  };

  const info = root.info ?? fail('info', 'missing');
  const server = root.servers?.[0];
  const address = server ? server.url.replace(/\{(\w+)\}/g, (_, k) => server.variables?.[k]?.default ?? fail('servers', `no default for ${k}`)) : fail('servers', 'missing');

  const tags = (root.tags ?? []).map((t) => ({ name: t.name, id: `api-${slug(t.name)}`, description: t.description ?? '', calls: [], stable: 0 }));
  const ids = new Set(tags.map((t) => t.id));
  const byName = new Map(tags.map((t) => [t.name, t]));

  const example = (media) => (media?.example !== undefined ? media.example : media?.examples ? Object.values(media.examples)[0]?.value : undefined);
  const sample = (p, v) => {
    const e = p.example ?? p.schema?.example ?? v.default ?? v.enum?.[0];
    if (e !== undefined) return String(e);
    return v.types[0] === 'integer' || v.types[0] === 'number' ? '1' : p.name.toUpperCase();
  };

  /** The curl line for a stable call, from the examples in the file. */
  const curl = (method, path, op, params, bodyExample, primary) => {
    const query = [];
    let url = address + path;
    for (const p of params) {
      const v = view(p.schema, 'parameter');
      const explicit = p.example !== undefined || p.schema?.example !== undefined;
      if (p.in === 'path') url = url.replace(`{${p.name}}`, encodeURIComponent(sample(p, v)));
      else if (p.in === 'query' && (p.required || explicit)) query.push(`${encodeURIComponent(p.name)}=${encodeURIComponent(sample(p, v))}`);
    }
    if (query.length) url += `?${query.join('&')}`;
    const q = (t) => `'${t.replace(/'/g, `'\\''`)}'`;
    const parts = ['curl'];
    const open = JSON.stringify(op.security) === '[{}]';
    if (op.operationId === 'login') parts.push('-c cookies.txt');
    else if (!open) parts.push('-b cookies.txt');
    const kind = Object.keys(primary?.content ?? {})[0] ?? '';
    if (kind === 'text/event-stream') parts.push('-N');
    else if (kind.startsWith('image/')) parts.push(`-o cover.${kind.split('/')[1] === 'jpeg' ? 'jpg' : kind.split('/')[1]}`);
    else if (kind === 'text/csv') parts.push('-o report.csv');
    if (bodyExample !== undefined) parts.push(`-H 'Content-Type: application/json'`, `-d ${q(JSON.stringify(bodyExample))}`);
    else if (method === 'POST') parts.push('-X POST');
    parts.push(/[?&]/.test(url) ? `"${url}"` : url);
    return parts.join(' ');
  };

  const calls = [];
  const opIds = new Set();
  for (const [path, item] of Object.entries(root.paths ?? {})) {
    for (const [m, op] of Object.entries(item)) {
      if (!['get', 'post', 'put', 'patch', 'delete'].includes(m)) continue;
      const method = m.toUpperCase();
      const here = `${method} ${path}`;
      if (!op.operationId) fail(here, 'has no operationId');
      if (opIds.has(op.operationId)) fail(here, `operationId ${op.operationId} is used twice`);
      opIds.add(op.operationId);
      if (!op.summary?.trim()) fail(here, 'has no summary');
      if (!['stable', 'internal'].includes(op['x-stability'])) fail(here, 'x-stability is neither stable nor internal');
      const tag = byName.get(op.tags?.[0]) ?? fail(here, `its group ${JSON.stringify(op.tags?.[0])} isn’t one of the file’s tags`);
      const id = op.operationId.replace(/_/g, '-');
      if (ids.has(id)) fail(here, `the id ${id} is used twice`);
      ids.add(id);
      const stable = op['x-stability'] === 'stable';

      const params = [...(item.parameters ?? []), ...(op.parameters ?? [])].map((p, i) => ({ ...deref(p, `${here} parameter ${i + 1}`) }));
      const takes = params.map((p) => {
        const v = view(p.schema ?? {}, `${here} parameter ${p.name}`);
        if (p.description) v.description = p.description;
        return row(p.name, v, p.in === 'path' ? true : p.required === true, `${here} ${p.name}`);
      });

      let body = op.requestBody ? deref(op.requestBody, `${here} requestBody`) : undefined;
      let bodyExample;
      let bodyNote = '';
      if (body) {
        const media = Object.entries(body.content ?? {});
        const json = media.find(([t]) => t === 'application/json');
        if (json) {
          const v = view(json[1].schema ?? {}, `${here} body`);
          bodyExample = example(json[1]);
          const list = rows(v, '', `${here} body`, 'take');
          if (v.items) list.push(...rows(v.items, '[].', `${here} body[]`, 'take'));
          takes.push(...list);
          if (!list.length && body.description) bodyNote = paragraphs(body.description);
        } else if (media.length) {
          takes.push({ name: 'the body', html: body.description ? paragraphs(body.description) : '', small: `A file of the type ${media.map(([t]) => t).join(' or ')}${body.required ? ', needed' : ''}`, where: here });
        }
      }

      const statuses = Object.entries(op.responses ?? {});
      if (!statuses.length) fail(here, 'has no responses');
      const done = statuses.find(([s]) => /^2\d\d$/.test(s)) ?? statuses[0];
      const primary = deref(done[1], `${here} response ${done[0]}`);
      const comes = { sentence: primary.description ? inline(primary.description) : '', status: done[0], json: undefined, rows: [], types: [], text: undefined, lead: '' };
      for (const [type, media] of Object.entries(primary.content ?? {})) {
        comes.types.push(type);
        const ex = example(media);
        if (type === 'application/json') {
          const v = view(media.schema ?? {}, `${here} response ${done[0]}`);
          if (ex !== undefined) comes.json = tinted(ex);
          if (v.items) {
            comes.lead = `A list of ${v.items.types.length === 1 && v.items.types[0] === 'object' ? 'objects' : typeName(v.items).toLowerCase() + 's'}, each with:`;
            comes.rows.push(...rows(v.items, '[].', `${here} response`, 'give'));
          } else comes.rows.push(...rows(v, '', `${here} response`, 'give'));
        } else if (ex !== undefined) comes.text = esc(String(ex).replace(/\n+$/, ''));
      }

      const cant = statuses
        .filter(([s]) => /^[45]\d\d$/.test(s))
        .sort(([a], [b]) => a.localeCompare(b))
        .map(([s, r]) => {
          const d = deref(r, `${here} response ${s}`);
          if (!d?.description) fail(here, `the response ${s} has no description`);
          return { status: s, html: inline(d.description) };
        });

      const entry = {
        id,
        method,
        path,
        pathHtml: breakable(path),
        summary: op.summary.trim(),
        stable,
        descriptionHtml: op.description ? paragraphs(op.description) : '',
        takes,
        bodyNote,
        curl: stable ? curl(method, path, op, params, bodyExample, primary) : '',
        comes,
        cant,
        operationId: op.operationId,
        text: [op.summary, op.description ?? '', primary.description ?? ''].join(' '),
      };
      calls.push(entry);
      tag.calls.push(entry);
    }
  }

  for (const t of tags) {
    t.calls = [...t.calls.filter((c) => c.stable), ...t.calls.filter((c) => !c.stable)];
    t.stable = t.calls.filter((c) => c.stable).length;
  }
  const groups = tags.filter((t) => t.calls.length);

  const loose = info.description ?? '';
  const paras = loose.trim().split(/\n\s*\n/).map((p) => p.replace(/\s*\n\s*/g, ' ').trim());
  const login = paras.find((p) => p.startsWith('**Logging in.**')) ?? fail('info.description', 'has no paragraph that begins **Logging in.**');
  const where = paras[0];
  // The marks say what stable and internal are.
  const more = paras.filter((p) => p !== where && p !== login && !p.startsWith('**Stable and internal.**'));

  const find = (operationId) => calls.find((c) => c.operationId === operationId) ?? fail('the page', `needs the call ${operationId}`);
  const loginCall = find('login');
  const askCall = find('list_libraries');

  return {
    title: info.title,
    lead: info.summary ?? fail('info', 'has no summary'),
    address,
    where,
    login,
    more,
    groups,
    counts: { stable: calls.filter((c) => c.stable).length, all: calls.length },
    loginCurl: loginCall.curl,
    askCurl: askCall.curl,
  };
}
