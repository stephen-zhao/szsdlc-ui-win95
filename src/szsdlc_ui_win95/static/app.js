/* szsdlc-ui-win95: trait-driven frontend. No build step, no framework. Design: SPK-0005 in szsdlc-szsdlc.
 *
 * Rule of the house: nothing below names an entity type. Every window is
 * assembled from the schema descriptor (/api/schema): a type's capability
 * flags, declared fields, workflow, layouts and relations.
 */
(function () {
  'use strict';

  // ------------------------------------------------------------------ utils
  function h(tag, props, ...kids) {
    const el = document.createElement(tag);
    if (props) for (const [k, v] of Object.entries(props)) {
      if (v == null || v === false) continue;
      if (k === 'class') el.className = v;
      else if (k === 'style' && typeof v === 'object') Object.assign(el.style, v);
      else if (k.startsWith('on') && typeof v === 'function') el.addEventListener(k.slice(2), v);
      else el.setAttribute(k, v === true ? '' : v);
    }
    for (const kid of kids.flat(Infinity)) {
      if (kid == null || kid === false) continue;
      el.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
    }
    return el;
  }
  const svg = (markup) => { const t = document.createElement('template'); t.innerHTML = markup.trim(); return t.content.firstChild; };
  // A document root id in today's words. `store` and `code` are the ids before
  // WI-0069, still found in copied links (`#<project>--doc:store:<path>`).
  const LEGACY_ROOTS = { store: 'sdlc', code: 'assets', 'code?': 'assets?' };
  const rootId = (root) => LEGACY_ROOTS[root] || root;
  const WHERE_TIP = { sdlc: 'In the project sdlc root', assets: 'In a project asset root', 'assets?': 'In a project asset root' };
  const normId = (ref) => { const m = /^\s*([A-Za-z][A-Za-z0-9]*)-0*(\d+)\s*$/.exec(String(ref || '')); return m ? `${m[1].toUpperCase()}-${+m[2]}` : null; };
  const humanize = (s) => { const t = String(s).replace(/[_-]+/g, ' ').trim(); return t.charAt(0).toUpperCase() + t.slice(1); };
  const counted = (n, one) => `${n} ${one}${n === 1 ? '' : 's'}`;
  // "a" or "an", by how the word sounds as far as its spelling tells: "an idea", "a user story".
  const withArticle = (noun) => `${/^(?!uni|us|eu|one)[aeiou]/i.test(noun) ? 'an' : 'a'} ${noun}`;
  const basename = (p) => String(p).split('/').pop();
  const dirname = (p) => { const i = String(p).lastIndexOf('/'); return i < 0 ? '' : p.slice(0, i); };
  function joinPath(base, rel) {
    const out = [];
    for (const part of (rel.startsWith('/') ? rel.slice(1) : (base ? base + '/' : '') + rel).split('/')) {
      if (!part || part === '.') continue;
      if (part === '..') { if (!out.length) return null; out.pop(); } else out.push(part);
    }
    return out.join('/');
  }
  const store = {
    get(k) { try { return localStorage.getItem('szv:' + k); } catch { return null; } },
    set(k, v) { try { localStorage.setItem('szv:' + k, v); } catch { /* storage unavailable */ } },
  };
  const fmtSize = (n) => n == null ? '' : n < 1024 ? `${n} bytes` : `${(n / 1024).toFixed(1)} KB`;

  // -------------------------------------------------------------------- api
  // The viewer is a multiplexer: one instance, many projects. Everything below
  // the project list is scoped to one project id (`/api/p/<id>/…`).
  const SNAP = window.SZ_SNAPSHOT || null;
  const TOKEN = document.querySelector('meta[name="viewer-token"]')?.content || '';
  async function get(path, params) {
    const qs = params ? '?' + new URLSearchParams(params) : '';
    const r = await fetch('/api/' + path + qs, { headers: { Accept: 'application/json' } });
    if (!r.ok && r.status !== 404) throw new Error(`${path}: HTTP ${r.status}`);
    return r.json();
  }
  // Every POST carries this launch's token. A refusal is thrown with its
  // problem: status, title, fix (text) and, when szsdlc refused, the refusal as data.
  async function post(path, body, signal) {
    const r = await fetch('/api/' + path, { method: 'POST', signal, headers: { 'Content-Type': 'application/json', 'X-Viewer-Token': TOKEN },
      body: JSON.stringify(body || {}) });
    const out = await r.json();
    if (!r.ok) {
      throw Object.assign(new Error(out.detail || out.title || `HTTP ${r.status}`),
        { status: r.status, title: out.title, fix: out.fix, refusal: out.refusal || null });
    }
    return out;
  }
  const P = (pid) => 'p/' + encodeURIComponent(pid) + '/';
  const hub = SNAP ? {
    meta: async () => SNAP.meta || {},
    projects: async () => SNAP.projects,
    skipped: async () => [],
    open: async () => { throw new Error('A snapshot cannot open more projects.'); },
    refresh: async () => { throw new Error('A snapshot cannot be refreshed.'); },
  } : {
    meta: () => get('meta'),
    projects: () => get('projects'),
    // Projects this launch could not open, each with its problem and fix.
    skipped: () => get('projects/skipped'),
    open: (location, assetRoot, finish = false) => post('projects', { location, asset_root: assetRoot || null, finish }),
    // Take the sdlc backend's latest. Nothing is sent. A 409
    // means unsent changes would be replaced; the caller asks, then sets replace.
    refresh: (pid, replace = false) => post(P(pid) + 'refresh', { replace }),
    // One szsdlc operation on one item: set, tag, untag, assign, unassign, or one
    // of a review's (`review/claim`). `body` carries `expect`.
    edit: (pid, ref, op, body) => post(P(pid) + 'entities/' + encodeURIComponent(ref) + '/' + op, body),
    // szsdlc sync, once: everything unsent, as one record.
    send: (pid) => post(P(pid) + 'send', {}),
    // szsdlc migrate: the plan or the questions before it; with `apply`, carried out;
    // with `finish`, only what was cut short.
    migrate: (pid, body) => post(P(pid) + 'migrate', body),
    // szsdlc capture: a thought into the intake type (named when there are several).
    capture: (pid, text, type) => post(P(pid) + 'capture', { text, type: type || null }),
    // szsdlc refine, then link to a parent by the project's parent relation.
    refine: (pid, ref, body) => post(P(pid) + 'entities/' + encodeURIComponent(ref) + '/refine', body),
    // Agentic work (✦): an agent drafts from an idea and changes its draft; neither
    // writes anything. Then what the person reviewed is made, through szsdlc.
    assist: (pid, ref, feature, body, signal) => post(P(pid) + 'entities/' + encodeURIComponent(ref) + '/assist/' + feature, body, signal),
    assistReply: (pid, session, body, signal) => post(P(pid) + 'assist/' + encodeURIComponent(session) + '/reply', body, signal),
    assistApply: (pid, ref, feature, body) => post(P(pid) + 'entities/' + encodeURIComponent(ref) + '/assist/' + feature + '/apply', body),
    // szsdlc drop: abandon an item, with a reason.
    drop: (pid, ref, body) => post(P(pid) + 'entities/' + encodeURIComponent(ref) + '/drop', body),
    // szsdlc schedule: place an item on a roadmap.
    schedule: (pid, ref, body) => post(P(pid) + 'entities/' + encodeURIComponent(ref) + '/schedule', body),
  };
  function apiFor(pid) {
    if (SNAP) {
      const D = SNAP.data[pid];
      return {
        project: async () => D.project, schema: async () => D.schema, entities: async () => D.entities,
        roadmaps: async () => D.roadmaps, docs: async () => D.docs_list,
        entity: async (id) => D.details[id] || null,
        doc: async (root, path) => D.docs[`${rootId(root)}:${path}`] || { root: rootId(root), path, exists: false, asset_root: false },
        raw: () => null,
        changes: async () => NOTHING_UNSENT, findings: async () => null,
      };
    }
    const base = 'p/' + encodeURIComponent(pid) + '/';
    return {
      project: () => get(base + 'project'), schema: () => get(base + 'schema'), entities: () => get(base + 'entities'),
      roadmaps: () => get(base + 'roadmaps'), docs: () => get(base + 'docs'),
      entity: (id) => get(base + 'entities/' + encodeURIComponent(id)),
      doc: (root, path, fallback) => get(base + 'doc', { root, path, fallback: fallback ? '1' : '0' }),
      raw: (root, path) => '/api/' + base + 'raw?' + new URLSearchParams({ root, path }),
      changes: () => get(base + 'changes'), findings: () => get(base + 'findings'),
    };
  }

  // ------------------------------------------------------------------ state
  // S is the *current* project's context; CTX holds every project loaded so far.
  let S = null;
  const CTX = new Map();
  // Per project: whether it has unsent changes, and the edits this viewer made (GET changes).
  const UNSENT = new Map();
  let PROJECTS = [];
  let SKIPPED = [];  // projects this launch could not open
  let META = {};
  const typeOf = (row) => S.types.get(row.type);
  const rowsOfType = (prefix) => S.rows.filter((r) => r.type === prefix);
  const schemaFromConfig = () => S.schema.source !== 'inferred';
  // Editing is always on, except in a snapshot, in a viewer started --read-only,
  // and while szsdlc would refuse every change to this project (stuckStrip says why).
  const canWrite = () => !SNAP && !META.readonly;
  const canEdit = () => canWrite() && !S?.project.unwritable;
  const NOTHING_UNSENT = { unsent: false, edits: [], outside: false };

  // ------------------------------------------------------------------ icons
  // Original 16px pixel art. A type's glyph comes from its traits; its colour from its prefix.
  // A dark mark that lies on the window itself, not on an icon's own paper, names an
  // --ico-* color: only the dark scheme sets those, so the light one has the fallback.
  const PAL = ['#000080', '#008000', '#800000', '#808000', '#800080', '#008080', '#a05000', '#404090'];
  const hashColor = (s) => { let x = 7; for (const c of String(s)) x = (x * 31 + c.charCodeAt(0)) >>> 0; return PAL[x % PAL.length]; };
  const PAGE = '<path d="M3.5 1.5h6l3 3v10h-9z" fill="#fff" stroke="#000"/><path d="M9.5 1.5v3h3" fill="#c0c0c0" stroke="#000"/>';
  const LINES = '<rect x="5" y="7" width="6" height="1" fill="#808080"/><rect x="5" y="9" width="6" height="1" fill="#808080"/><rect x="5" y="11" width="4" height="1" fill="#808080"/>';
  const ICONS = {
    computer: (c) => `<rect x="1" y="1" width="14" height="10" fill="#c0c0c0"/><rect x="1" y="1" width="14" height="1" fill="#fff"/><rect x="1" y="1" width="1" height="10" fill="#fff"/><rect x="14" y="1" width="1" height="10" fill="#000"/><rect x="1" y="10" width="14" height="1" fill="#000"/><rect x="3" y="3" width="10" height="6" fill="${c || '#008080'}"/><rect x="3" y="3" width="10" height="1" fill="#000"/><rect x="5" y="11" width="6" height="1" fill="#808080"/><rect x="2" y="12" width="12" height="3" fill="#c0c0c0"/><rect x="2" y="12" width="12" height="1" fill="#fff"/><rect x="2" y="14" width="12" height="1" fill="#000"/><rect x="10" y="13" width="2" height="1" fill="#00a000"/>`,
    folder: (c) => `<rect x="1" y="3" width="6" height="2" fill="#c8a030"/><rect x="1" y="4" width="14" height="10" fill="#f2d65c"/><rect x="1" y="5" width="13" height="1" fill="#fff6b0"/><rect x="14" y="4" width="1" height="10" fill="#7a5c00"/><rect x="1" y="13" width="14" height="1" fill="#7a5c00"/>${c ? `<rect x="9" y="8" width="5" height="5" fill="${c}"/><rect x="9" y="8" width="5" height="1" fill="#fff" opacity=".45"/>` : ''}`,
    doc: (c) => `${PAGE}${LINES}${c ? `<rect x="5" y="4" width="3" height="2" fill="${c}"/>` : ''}`,
    stack: (c) => `<path d="M5.5 .5h6l2 2v9h-8z" fill="#e0e0e0" stroke="#000"/><path d="M2.5 3.5h6l3 3v9h-9z" fill="#fff" stroke="#000"/><rect x="4" y="9" width="6" height="1" fill="#808080"/><rect x="4" y="11" width="6" height="1" fill="#808080"/><rect x="4" y="13" width="4" height="1" fill="#808080"/><rect x="4" y="6" width="3" height="2" fill="${c || '#000080'}"/>`,
    checklist: (c) => `${PAGE}<rect x="5" y="5" width="2" height="2" fill="${c || '#008000'}"/><rect x="8" y="5" width="3" height="1" fill="#808080"/><rect x="5" y="8" width="2" height="2" fill="${c || '#008000'}"/><rect x="8" y="8" width="3" height="1" fill="#808080"/><rect x="5" y="11" width="2" height="2" fill="none" stroke="#808080" stroke-width=".8"/><rect x="8" y="11" width="3" height="1" fill="#808080"/>`,
    note: (c) => `<path d="M2.5 2.5h11v8l-3 3h-8z" fill="#ffff88" stroke="#806000"/><path d="M10.5 13.5v-3h3" fill="#e0e060" stroke="#806000"/><rect x="4" y="6" width="7" height="1" fill="#a09040"/><rect x="4" y="8" width="5" height="1" fill="#a09040"/><rect x="7" y="1" width="2" height="3" fill="${c || '#800000'}"/>`,
    scroll: (c) => `${PAGE}${LINES}<circle cx="10.5" cy="12" r="2.5" fill="${c || '#800000'}" stroke="var(--ico-ink, #000)" stroke-width=".6"/>`,
    calendar: () => '<rect x="1.5" y="2.5" width="13" height="12" fill="#fff" stroke="var(--ico-ink, #000)"/><rect x="2" y="3" width="12" height="3" fill="#800000"/><rect x="4" y="1" width="1" height="3" fill="var(--ico-ink, #000)"/><rect x="11" y="1" width="1" height="3" fill="var(--ico-ink, #000)"/><g fill="#808080"><rect x="3" y="8" width="2" height="2"/><rect x="7" y="8" width="2" height="2"/><rect x="11" y="8" width="2" height="2"/><rect x="3" y="11" width="2" height="2"/><rect x="7" y="11" width="2" height="2"/></g><rect x="11" y="11" width="2" height="2" fill="#000080"/>',
    inbox: () => '<path d="M1.5 9.5l2-6h9l2 6v5h-13z" fill="#c0c0c0" stroke="#000"/><rect x="5" y="4" width="6" height="4" fill="#fff"/><rect x="6" y="5" width="4" height="1" fill="#808080"/><path d="M1.5 9.5h4l1 2h3l1-2h4" fill="none" stroke="#000"/>',
    person: () => '<circle cx="8" cy="4.5" r="3" fill="#ffe0b0" stroke="var(--ico-ink, #000)"/><path d="M2.5 14.5c0-4 2-6 5.5-6s5.5 2 5.5 6z" fill="#000080" stroke="var(--ico-ink, #000)"/>',
    views: () => `${PAGE}<rect x="5" y="7" width="6" height="1" fill="#000080"/><rect x="5" y="9" width="4" height="1" fill="#000080"/><path d="M11 8.5l-2.5 3.5h2l-1 3.5 3.5-4.5h-2l1.2-2.5z" fill="#ffc000" stroke="#604000" stroke-width=".6"/>`,
    globe: () => '<circle cx="8" cy="8" r="6.5" fill="#3a78d0" stroke="var(--ico-ink, #000)"/><path d="M4 5h3v2h2v3H6v3H4zM10 4h2v2h-2zM10 9h3v2h-3z" fill="#3aa03a"/>',
    missing: () => `<path d="M3.5 1.5h6l3 3v10h-9z" fill="#fff" stroke="#808080" stroke-dasharray="1 1"/><path d="M6 6l4 4M10 6l-4 4" stroke="#c00000" stroke-width="1.5"/>`,
    warn: () => '<path d="M8 1L15.5 14.5H.5z" fill="#ffd800" stroke="#000"/><rect x="7" y="5" width="2" height="5" fill="#000"/><rect x="7" y="11" width="2" height="2" fill="#000"/>',
    info: () => '<circle cx="8" cy="8" r="7" fill="#fff" stroke="#000080"/><rect x="7" y="7" width="2" height="5" fill="#000080"/><rect x="7" y="4" width="2" height="2" fill="#000080"/>',
    error: () => '<circle cx="8" cy="8" r="7" fill="#d00000" stroke="var(--ico-ink, #600000)"/><path d="M5 5l6 6M11 5l-6 6" stroke="#fff" stroke-width="2"/>',
    gear: () => '<g fill="var(--ico-ink, #606060)"><rect x="7" y="1" width="2" height="3"/><rect x="7" y="12" width="2" height="3"/><rect x="1" y="7" width="3" height="2"/><rect x="12" y="7" width="3" height="2"/><rect x="3" y="3" width="2" height="2"/><rect x="11" y="11" width="2" height="2"/><rect x="11" y="3" width="2" height="2"/><rect x="3" y="11" width="2" height="2"/></g><circle cx="8" cy="8" r="4.5" fill="#909090" stroke="var(--ico-ink, #000)"/><circle cx="8" cy="8" r="1.8" fill="#e0e0e0" stroke="#000" stroke-width=".6"/>',
    help: () => '<rect x="2.5" y="1.5" width="11" height="13" fill="#000080" stroke="var(--ico-ink, #000)"/><rect x="3" y="2" width="2" height="12" fill="#4040c0"/><path d="M7 6a2 2 0 1 1 3 1.7c-.8.5-1 .8-1 1.8" fill="none" stroke="#ffff00" stroke-width="1.6"/><rect x="8.2" y="11" width="1.6" height="1.6" fill="#ffff00"/>',
    details: () => '<g fill="var(--ico-blue, #000080)"><rect x="1" y="2" width="3" height="2"/><rect x="1" y="7" width="3" height="2"/><rect x="1" y="12" width="3" height="2"/></g><g fill="var(--ico-ink, #404040)"><rect x="6" y="2" width="9" height="2"/><rect x="6" y="7" width="9" height="2"/><rect x="6" y="12" width="9" height="2"/></g>',
    board: () => '<rect x=".5" y="1.5" width="4" height="13" fill="#fff" stroke="#404040"/><rect x="6" y="1.5" width="4" height="13" fill="#fff" stroke="#404040"/><rect x="11.5" y="1.5" width="4" height="13" fill="#fff" stroke="#404040"/><rect x="1.5" y="3" width="2" height="2" fill="#000080"/><rect x="1.5" y="6" width="2" height="2" fill="#000080"/><rect x="7" y="3" width="2" height="2" fill="#008080"/><rect x="12.5" y="3" width="2" height="2" fill="#800000"/>',
    graphv: () => '<path d="M4 4L12 8M4 12L12 8" stroke="var(--ico-ink, #404040)"/><rect x="1" y="2" width="5" height="4" fill="#c0c0c0" stroke="#000" stroke-width=".8"/><rect x="1" y="10" width="5" height="4" fill="#c0c0c0" stroke="#000" stroke-width=".8"/><rect x="10" y="6" width="5" height="4" fill="#000080" stroke="var(--ico-ink, #000)" stroke-width=".8"/>',
    back: () => '<path d="M2 8l6-6v4h6v4H8v4z" fill="var(--ico-green, #008000)" stroke="#003000" stroke-width=".8"/>',
    // Two arrows chasing each other round a circle: the top one heads right, the bottom one left.
    refresh: () => '<path d="M3 7a5 5 0 0 1 8.6-3.4" fill="none" stroke="#003000" stroke-width="3"/><path d="M3 7a5 5 0 0 1 8.6-3.4" fill="none" stroke="var(--ico-green, #008000)" stroke-width="1.6"/><path d="M14.5 1.5v5h-5z" fill="var(--ico-green, #008000)" stroke="#003000" stroke-width=".8"/><path d="M13 9a5 5 0 0 1-8.6 3.4" fill="none" stroke="#003000" stroke-width="3"/><path d="M13 9a5 5 0 0 1-8.6 3.4" fill="none" stroke="var(--ico-green, #008000)" stroke-width="1.6"/><path d="M1.5 14.5v-5h5z" fill="var(--ico-green, #008000)" stroke="#003000" stroke-width=".8"/>',
    fwd: () => '<path d="M14 8L8 2v4H2v4h6v4z" fill="var(--ico-green, #008000)" stroke="#003000" stroke-width=".8"/>',
    up: () => '<rect x="1" y="5" width="6" height="2" fill="#c8a030"/><rect x="1" y="6" width="14" height="8" fill="#f2d65c"/><rect x="1" y="13" width="14" height="1" fill="#7a5c00"/><path d="M8 3l-3 4h2v4h2V7h2z" fill="#000" stroke="var(--ico-ink, none)" stroke-width=".8"/>',
    newwin: () => '<rect x="1.5" y="3.5" width="10" height="9" fill="#fff" stroke="#000"/><rect x="2" y="4" width="9" height="2" fill="var(--ico-blue, #000080)"/><rect x="5.5" y=".5" width="10" height="9" fill="#fff" stroke="#000"/><rect x="6" y="1" width="9" height="2" fill="var(--ico-blue, #000080)"/>',
    copy: () => '<path d="M2.5 1.5h6v9h-6z" fill="#fff" stroke="#000"/><path d="M6.5 5.5h7v9h-7z" fill="#fff" stroke="#000"/><rect x="8" y="8" width="4" height="1" fill="#808080"/><rect x="8" y="10" width="4" height="1" fill="#808080"/><rect x="8" y="12" width="3" height="1" fill="#808080"/>',
    tag: () => '<path d="M1.5 2.5h6l7 7-5 5-7-7z" fill="#f2d65c" stroke="#7a5c00"/><circle cx="5" cy="6" r="1.3" fill="#7a5c00"/>',
    network: () => '<rect x="1" y="2" width="7" height="5" fill="#c0c0c0" stroke="#000" stroke-width=".8"/><rect x="2" y="3" width="5" height="3" fill="#008080"/><rect x="8" y="8" width="7" height="5" fill="#c0c0c0" stroke="#000" stroke-width=".8"/><rect x="9" y="9" width="5" height="3" fill="#000080"/><path d="M4.5 7v4.5H8M11.5 8V5.5H8" fill="none" stroke="var(--ico-ink, #000)"/><rect x="1" y="13" width="6" height="2" fill="#808080"/>',
    power: () => '<path d="M5 4.5a5 5 0 1 0 6 0" fill="none" stroke="var(--ico-red, #800000)" stroke-width="2"/><rect x="7" y="1" width="2" height="7" fill="var(--ico-red, #800000)"/>',
    // An envelope with an arrow leaving it: changes waiting to be sent.
    unsent: () => '<rect x="1.5" y="4.5" width="10" height="8" fill="#fff" stroke="#000"/><path d="M1.5 4.5l5 4 5-4" fill="none" stroke="#000"/><path d="M10 1.5h4v4" fill="none" stroke="var(--ico-green, #008000)" stroke-width="1.6"/><path d="M14 1.5l-5 5" stroke="var(--ico-green, #008000)" stroke-width="1.6"/>',
    pencil: () => '<path d="M2 14l1-4 8-8 3 3-8 8z" fill="#f2d65c" stroke="#000" stroke-width=".8"/><path d="M2 14l1-4 3 3z" fill="#e0c090" stroke="#000" stroke-width=".8"/><path d="M10 3l3 3" stroke="#000" stroke-width=".8"/>',
    logo: () => '<rect x="1.5" y="2.5" width="9" height="3" fill="#00a0a0" stroke="var(--ico-ink, #000)"/><rect x="3.5" y="6.5" width="10" height="3" fill="#2040c0" stroke="var(--ico-ink, #000)"/><rect x="5.5" y="10.5" width="9" height="3" fill="#c03020" stroke="var(--ico-ink, #000)"/>',
  };
  function icon(spec, size = 16) {
    const [name, color] = Array.isArray(spec) ? spec : [spec];
    const draw = ICONS[name] || ICONS.doc;
    return svg(`<svg class="ico" xmlns="http://www.w3.org/2000/svg" width="${size}" height="${size}" viewBox="0 0 16 16" shape-rendering="crispEdges" aria-hidden="true">${draw(color)}</svg>`);
  }
  function typeIcon(t) {
    const f = t.flags, c = hashColor(t.prefix);
    const name = f.can_parent ? 'folder' : f.intake ? 'note' : f.tracks_progress ? 'checklist'
      : f.persistent ? 'scroll' : t.layouts.includes('directory') ? 'stack' : 'doc';
    return [name, c];
  }
  const GLYPH = {
    min: '<svg width="8" height="7" aria-hidden="true"><rect x="1" y="5" width="6" height="2" fill="currentColor"/></svg>',
    max: '<svg width="9" height="8" aria-hidden="true"><rect x=".5" y=".5" width="8" height="7" fill="none" stroke="currentColor"/><rect width="9" height="2" fill="currentColor"/></svg>',
    restore: '<svg width="9" height="9" aria-hidden="true"><rect x="2.5" y=".5" width="6" height="5" fill="none" stroke="currentColor"/><rect x="2" width="7" height="2" fill="currentColor"/><rect x=".5" y="3.5" width="6" height="5" fill="var(--face)" stroke="currentColor"/><rect y="3" width="7" height="2" fill="currentColor"/></svg>',
    close: '<svg width="8" height="7" aria-hidden="true"><path d="M0 0h2l2 2 2-2h2L5 3.5 8 7H6L4 5 2 7H0l3-3.5z" fill="currentColor"/></svg>',
  };

  // --------------------------------------------------------- window manager
  const TASKBAR = 30;  // its height, in win95.css
  const WM = { z: 10, list: [], cascade: 0, active: null };
  const tasks = () => document.getElementById('tasks');

  // A window belongs to the project that was current when it opened, unless it
  // is global (dialogs, the Projects window). Keys are scoped the same way.
  const scopedKey = (key, global) => key && (global ? key : `${S ? S.pid : '-'}|${key}`);
  const findWin = (key, global) => WM.list.find((w) => w.key === scopedKey(key, global));
  function openWindow(o) {
    const pid = o.global || o.dialog ? null : (S ? S.pid : null);
    o = { ...o, key: scopedKey(o.key, o.global || o.dialog) };
    if (o.key) {
      const ex = WM.list.find((w) => w.key === o.key);
      if (ex) { ex.restore(); ex.focus(); ex.reused = true; return ex; }
    }
    const vw = innerWidth, vh = innerHeight - TASKBAR;
    const width = Math.min(o.width || 560, vw - 8), height = Math.min(o.height || 420, vh - 8);
    let x = o.x, y = o.y;
    if (o.dialog) { x = (vw - width) / 2; y = Math.max(8, Math.min(vh / 2 - 140, vh - height)); }  // its body is filled in later
    if (x == null) { x = 60 + (WM.cascade % 7) * 26; y = 20 + (WM.cascade % 7) * 26; WM.cascade++; }

    const titleText = h('span', { class: 't' }, o.title);
    const ctrls = [];
    if (!o.dialog) {
      ctrls.push(h('button', { class: 'tb-btn min', type: 'button', 'aria-label': 'Minimize', title: 'Minimize', onclick: () => w.minimize() }));
      ctrls.push(h('button', { class: 'tb-btn max', type: 'button', 'aria-label': 'Maximize', title: 'Maximize', onclick: () => w.toggleMax() }));
    }
    ctrls.push(h('button', { class: 'tb-btn close', type: 'button', 'aria-label': 'Close', title: 'Close', onclick: () => w.close() }));
    ctrls.forEach((b) => { b.innerHTML = GLYPH[b.classList[1]]; });
    const bar = h('div', { class: 'titlebar' }, o.icon ? icon(o.icon) : null, titleText, ctrls);
    const body = h('div', { class: 'wbody' });
    const status = o.status ? h('div', { class: 'statusbar' }) : null;
    const el = h('section', {
      class: 'window' + (o.dialog ? ' dialog' : ''), role: o.dialog ? 'dialog' : 'region', 'aria-label': o.title,
      style: { height: 'auto' },
    }, bar, o.menu ? menubar(o.menu) : null, body, status, o.dialog ? null : h('div', { class: 'grip', 'aria-hidden': 'true' }));
    document.body.append(el);

    const taskBtn = o.dialog ? null : h('button', { class: 'btn', type: 'button', title: o.title, onclick: () => {
      if (WM.active === w && !el.classList.contains('minimized')) w.minimize(); else { w.restore(); w.focus(); }
    } }, o.icon ? icon(o.icon) : null, h('span', null, o.title));
    if (taskBtn) tasks().append(taskBtn);

    const w = {
      key: o.key, pid, el, body, reused: false,
      want: { x, y, width, height: o.dialog ? null : height },
      setTitle(t) { titleText.textContent = t; el.setAttribute('aria-label', t); if (taskBtn) { taskBtn.title = t; taskBtn.lastChild.textContent = t; } },
      setStatus(parts) { if (status) status.replaceChildren(...parts.map((p) => h('div', null, p))); },
      focus() {
        if (WM.active && WM.active !== w) { WM.active.el.classList.remove('active'); WM.active.taskBtn?.classList.remove('on'); }
        WM.active = w; el.classList.add('active'); taskBtn?.classList.add('on'); el.style.zIndex = ++WM.z;
      },
      minimize() { el.classList.add('minimized'); el.classList.remove('active'); taskBtn?.classList.remove('on'); if (WM.active === w) WM.active = null; focusTop(); },
      restore() { el.classList.remove('minimized'); },
      toggleMax() {
        el.classList.toggle('maximized');
        const b = bar.querySelector('.tb-btn.max');
        if (b) b.innerHTML = GLYPH[el.classList.contains('maximized') ? 'restore' : 'max'];
      },
      close() {
        el.remove(); taskBtn?.remove(); WM.list.splice(WM.list.indexOf(w), 1);
        if (WM.active === w) { WM.active = null; focusTop(); }
        o.onclose?.();
        draftsChanged();
      },
      taskBtn,
    };
    el.addEventListener('pointerdown', () => w.focus(), true);
    bar.addEventListener('dblclick', (e) => { if (!o.dialog && !e.target.closest('button')) w.toggleMax(); });
    drag(bar, el, (dx, dy, start) => {
      if (el.classList.contains('maximized')) return;
      w.want.x = Math.max(-start.w + 60, Math.min(innerWidth - 60, start.l + dx));
      w.want.y = Math.max(0, Math.min(innerHeight - 50, start.t + dy));
      el.style.left = w.want.x + 'px'; el.style.top = w.want.y + 'px';
    });
    const grip = el.querySelector('.grip');
    if (grip) drag(grip, el, (dx, dy, start) => {
      w.want = { x: start.l, y: start.t, width: Math.max(260, start.w + dx), height: Math.max(160, start.h + dy) };
      el.style.width = w.want.width + 'px'; el.style.height = w.want.height + 'px';
    });
    layOut(w);
    WM.list.push(w); w.focus();
    return w;
  }
  // Put a window where it is wanted, or as near as keeps all of it on the desktop. Only a
  // person's drag changes `want`, so a window pushed in by a smaller browser goes back when
  // it grows; and nothing visible is measured, so a minimized window is laid out right too.
  function layOut(w) {
    const vw = innerWidth, vh = innerHeight - TASKBAR, { x, y, width, height } = w.want;
    const wd = Math.min(width, vw - 8), ht = height == null ? w.el.offsetHeight : Math.min(height, vh - 8);
    w.el.style.width = wd + 'px';
    if (height != null) w.el.style.height = ht + 'px';
    w.el.style.left = Math.max(0, Math.min(x, vw - wd)) + 'px';
    w.el.style.top = Math.max(0, Math.min(y, vh - ht)) + 'px';
  }
  addEventListener('resize', () => WM.list.forEach(layOut));
  function focusTop() {
    const vis = WM.list.filter((w) => !w.el.classList.contains('minimized') && !w.el.classList.contains('elsewhere'));
    vis.sort((a, b) => +a.el.style.zIndex - +b.el.style.zIndex);
    vis.at(-1)?.focus();
  }
  function drag(handle, el, move) {
    handle.addEventListener('pointerdown', (e) => {
      if (e.button !== 0 || e.target.closest('button')) return;
      const start = { x: e.clientX, y: e.clientY, l: el.offsetLeft, t: el.offsetTop, w: el.offsetWidth, h: el.offsetHeight };
      handle.setPointerCapture(e.pointerId);
      dragging = true;  // a background redraw waits until the drag ends
      const mv = (ev) => move(ev.clientX - start.x, ev.clientY - start.y, start);
      const up = () => { dragging = false; handle.removeEventListener('pointermove', mv); handle.removeEventListener('pointerup', up); };
      handle.addEventListener('pointermove', mv); handle.addEventListener('pointerup', up);
      e.preventDefault();
    });
  }

  // ------------------------------------------------------------------ menus
  // One menu is open at a time, with at most one submenu. Items are
  // { label, action, icon, disabled, default, items } or '-' or { head }.
  let openMenuEl = null;
  function closeMenus() {
    if (!openMenuEl) return;
    const m = openMenuEl; openMenuEl = null;
    m.el.remove(); m.sub?.el.remove(); m.anchor?.setAttribute('aria-expanded', 'false');
    // Focus goes back to where the menu was opened, unless something took it since.
    const lost = !document.activeElement || document.activeElement === document.body;
    if (lost && m.ret && m.ret.isConnected && typeof m.ret.focus === 'function') m.ret.focus({ preventScroll: true });
    setTimeout(() => flushPending(), 0);  // a redraw that waited for the menu
  }
  // Put a menu at (x, y), flipping it to the other side of (fx, fy) when it would leave the screen,
  // and never past an edge: what it opens from may itself be partly off the screen.
  function placeMenu(el, x, y, fx = x, fy = y) {
    const w = el.offsetWidth, ht = el.offsetHeight;
    el.style.left = Math.max(0, Math.min(x + w > innerWidth ? fx - w : x, innerWidth - w)) + 'px';
    el.style.top = Math.max(0, Math.min(y + ht > innerHeight ? fy - ht : y, innerHeight - ht)) + 'px';
  }
  const menuLabel = (b) => (b.dataset.label || '').replace(/^[^\p{L}\p{N}]+/u, '').toLowerCase();
  function menuKeys(el, e) {
    const btns = [...el.querySelectorAll(':scope > ul > li > button:not(:disabled)')];
    if (!btns.length) return;
    const n = btns.length, i = btns.indexOf(document.activeElement);
    const to = (j) => { btns[((j % n) + n) % n].focus(); e.preventDefault(); e.stopPropagation(); };
    if (e.key === 'ArrowDown') return to(i + 1);
    if (e.key === 'ArrowUp') return to(i < 0 ? n - 1 : i - 1);
    if (e.key === 'Home') return to(0);
    if (e.key === 'End') return to(n - 1);
    if (e.key === 'Tab') return e.preventDefault();
    if (e.key.length === 1 && /\S/.test(e.key) && !e.ctrlKey && !e.metaKey && !e.altKey) {
      const c = e.key.toLowerCase();
      for (let k = 1; k <= n; k++) if (menuLabel(btns[(i + k + n) % n]).startsWith(c)) return to(i + k);
    }
  }
  function menuList(items, opts, onSub) {
    const size = opts.big ? 24 : 16;
    const gutter = items.some((it) => it && it.icon);  // labels line up when some items have icons
    const list = h('ul', { role: 'menu' }, items.filter(Boolean).map((it) => {
      if (it === '-') return h('li', { class: 'sep', role: 'separator' });
      if (it.head) return h('li', { class: 'head' }, it.head);
      const b = h('button', {
        type: 'button', role: 'menuitem', disabled: it.disabled || null, title: it.title || null, 'data-label': it.label,
        class: [it.default ? 'default' : '', it.items ? 'sub' : ''].join(' ').trim() || null, 'aria-haspopup': it.items ? 'menu' : null,
        onclick: () => { if (it.items) return onSub(b, it.items, true); closeMenus(); it.action?.(); },
      }, it.icon ? icon(it.icon, size) : gutter ? h('i', { class: 'gap', style: { width: size + 'px' }, 'aria-hidden': 'true' }) : null, h('span', null, it.label), it.items ? h('i', { class: 'arrow', 'aria-hidden': 'true' }, '▸') : null);
      b.addEventListener('mouseenter', () => onSub(it.items ? b : null, it.items, false));
      if (it.items) b.addEventListener('keydown', (e) => { if (e.key === 'ArrowRight') { e.preventDefault(); e.stopPropagation(); onSub(b, it.items, true); } });
      return h('li', { role: 'none' }, b);
    }));
    return h('div', { class: 'menu' + (opts.big ? ' big' : '') + (opts.scroll ? ' scroll' : '') }, opts.banner || null, list);
  }
  // `anchor` is the button the menu drops from; `opts.at` ({x, y}) places it at a point instead.
  function popMenu(anchor, items, opts = {}) {
    closeMenus();
    const ret = opts.ret || anchor || (document.activeElement !== document.body ? document.activeElement : null);
    function closeSub() { if (openMenuEl?.sub) { openMenuEl.sub.btn.setAttribute('aria-expanded', 'false'); openMenuEl.sub.el.remove(); openMenuEl.sub = null; } }
    function openSub(btn, subItems, focus) {
      if (openMenuEl?.sub?.btn === btn && btn) { if (focus) openMenuEl.sub.el.querySelector('button:not(:disabled)')?.focus(); return; }
      closeSub();
      if (!btn || !subItems || btn.disabled) return;
      const sub = menuList(subItems, {}, () => {});
      sub.classList.add('submenu');
      document.body.append(sub);
      const r = btn.getBoundingClientRect();
      placeMenu(sub, r.right - 3, r.top - 3, r.left + 3, r.bottom + 3);
      sub.addEventListener('keydown', (e) => {
        if (e.key === 'ArrowLeft' || e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); closeSub(); btn.focus(); return; }
        menuKeys(sub, e);
      });
      btn.setAttribute('aria-expanded', 'true');
      openMenuEl.sub = { el: sub, btn };
      if (focus) sub.querySelector('button:not(:disabled)')?.focus();
    }
    const el = menuList(items, opts, openSub);
    document.body.append(el);
    if (opts.at) placeMenu(el, opts.at.x, opts.at.y);
    else {
      const r = anchor.getBoundingClientRect();
      placeMenu(el, r.left, opts.above ? r.top - el.offsetHeight : r.bottom, r.right, r.top);
      anchor.setAttribute('aria-expanded', 'true');
    }
    el.addEventListener('keydown', (e) => menuKeys(el, e));
    openMenuEl = { el, anchor, ret, sub: null };
    el.querySelector('button:not(:disabled)')?.focus();
  }
  function menubar(spec) {
    return h('div', { class: 'menubar', role: 'menubar' }, spec.map((m) => h('button', {
      type: 'button', 'aria-haspopup': 'menu', 'aria-expanded': 'false',
      onclick: (e) => { e.stopPropagation(); if (openMenuEl?.anchor === e.currentTarget) closeMenus(); else popMenu(e.currentTarget, typeof m.items === 'function' ? m.items() : m.items); },
    }, h('u', null, m.label[0]), m.label.slice(1))));
  }
  document.addEventListener('pointerdown', (e) => {
    const m = openMenuEl;
    if (m && !m.el.contains(e.target) && !m.sub?.el.contains(e.target) && !(m.anchor && m.anchor.contains(e.target))) closeMenus();
  });
  document.addEventListener('keydown', (e) => {
    if (e.key !== 'Escape') return;
    if (openMenuEl) return closeMenus();
    const dlg = WM.list.filter((w) => w.el.classList.contains('dialog')).at(-1);
    dlg?.close();
  });

  // --------------------------------------------------------- context menus
  // Right-click, Shift+F10, the Menu key or a long press opens a menu for what
  // is under it, as in Windows 95; Alt+Space opens the active window's menu.
  // Text fields, document text and selected text keep the browser's own menu.
  const winOf = (el) => (el instanceof Element ? WM.list.find((w) => w.el.contains(el) || w.taskBtn === el || w.taskBtn?.contains(el)) : null) || null;
  function ctxTarget(el) {
    if (!(el instanceof Element)) return null;
    const at = (sel) => el.closest(sel);
    let t;
    if ((t = at('button.link[data-ref], .gnode[data-k], .card[data-k], tr[data-ref]'))) return { kind: 'item', ref: t.dataset.ref || t.dataset.k, el: t };
    if ((t = at('.edge[data-a], .elabel[data-a], .dep[data-a], tr[data-a]'))) return { kind: 'edge', a: t.dataset.a, b: t.dataset.b, rel: t.dataset.kind || '', el: t };
    if ((t = at('tr[data-doc-path]'))) return { kind: 'doc', root: t.dataset.docRoot, path: t.dataset.docPath, el: t };
    if ((t = at('.tree .node[data-node]'))) {
      const node = t.dataset.node;
      return node.startsWith('item:') ? { kind: 'item', ref: node.slice(5), el: t } : { kind: 'folder', node, path: t.dataset.path, kids: !!t.dataset.kids, el: t };
    }
    if ((t = at('tr[data-node]'))) return { kind: 'folder', node: t.dataset.node, el: t };
    if ((t = at('.crumb[data-node]'))) return { kind: 'crumb', node: t.dataset.node, path: t.dataset.path, text: t.dataset.text, el: t };
    if ((t = at('.item-page[data-item] .tab[data-id]'))) return { kind: 'tab', id: t.dataset.id, ref: t.closest('.item-page').dataset.item, el: t };
    if ((t = at('.titlebar, #tasks > button'))) { const w = winOf(t); return w ? { kind: 'window', w, el: t } : null; }
    if ((t = at('.desk-icon'))) return { kind: 'icon', node: t.dataset.node, el: t };
    if (el.id === 'desktop') return { kind: 'desktop', el };
    return null;
  }
  function keepBrowserMenu(el) {
    if (!(el instanceof Element)) return false;
    if (el.closest('input, textarea, select, [contenteditable=""], [contenteditable="true"]')) return true;
    const sel = getSelection();
    if (sel && !sel.isCollapsed && String(sel).trim()) return true;
    return !!el.closest('.page') && !el.closest('button.link[data-ref]');
  }

  // Copying, with the fallback for a page the clipboard API refuses (http, a file).
  function execCopy(text) {
    const ta = h('textarea', { style: { position: 'fixed', left: '-9999px', top: '0' } });
    ta.value = text; document.body.append(ta); ta.select();
    let ok = false;
    try { ok = document.execCommand('copy'); } catch { ok = false; }
    ta.remove();
    return ok;
  }
  async function copyPlain(text, src) {
    let ok = false;
    try { await navigator.clipboard.writeText(text); ok = true; } catch { ok = execCopy(text); }
    const w = winOf(src);
    const host = w && w.el.querySelector(':scope > .statusbar') ? w : explorerFor(src);
    host?.setStatus([ok ? `Copied: ${text}` : 'The browser blocked the clipboard.']);
    return ok;
  }
  // A link that opens what it names: an item, a folder or a document (see openTarget).
  const linkTo = (target) => location.href.split('#')[0] + '#' + S.pid + '--' + encodeURI(target);

  // Open an item on a given tab of its page.
  function openItemOn(ref, tab, src, { newWindow = false } = {}) {
    const row = S.byKey.get(normId(ref));
    if (!row) return openItem(ref, src);
    const x = newWindow ? null : explorerFor(src);
    if (x) { x.tabFor.set(normId(row.id), tab); return go('item:' + row.id, src); }
    const w = openExplorer('item:' + row.id);  // the page reads its tab once the item arrives
    w.tabFor.set(normId(row.id), tab);
    return w;
  }
  // The collection key a folder's view is stored under (see collectionView).
  function viewKeyOf(node) {
    const [k, v] = splitNode(node);
    if (k === 'type') { const t = S.types.get(v); return t ? { key: node, def: t.flags.actionable ? 'board' : 'details' } : null; }
    if (k === 'tag') return { key: 'tag', def: 'details' };
    if (k === 'roadmap') return { key: 'roadmap', def: 'board' };
    if (k === 'inbox') return { key: 'inbox', def: 'details' };
    if (k === 'owner') return { key: 'owner', def: 'details' };
    return null;
  }
  function viewAsMenu(node, src) {
    const vk = viewKeyOf(node);
    if (!vk) return [];
    const cur = store.get('view:' + vk.key) || vk.def;
    return [{ label: 'View as', items: VIEWS.map(([v, label, ic]) => ({ label: (cur === v ? '● ' : ' ') + label, icon: ic, action: () => {
      store.set('view:' + vk.key, v);
      const x = go(node, src);
      explorersHere().forEach((o) => { if (o !== x) o.redraw(); });
    } })) }, '-'];
  }

  function itemMenu(ref, src) {
    const r = S.byKey.get(normId(ref));
    if (!r) return [{ label: 'Open', default: true, disabled: true, title: `${ref} is not in this project` }, '-', { label: 'Copy ID', action: () => copyPlain(String(ref), src) }];
    const t = typeOf(r);
    const show = (tab) => () => openItemOn(r.id, tab, src);
    return [
      { label: 'Open', default: true, action: () => openItem(r.id, src) },
      { label: 'Open in new window', icon: 'newwin', action: () => openItem(r.id, null, { newWindow: true }) },
      '-',
      { label: 'Show relations', action: show('relations') },
      { label: 'Show documents', action: show('documents') },
      { label: 'Show children', disabled: !(t.flags.can_parent || childrenOf(r.id).length), action: show('children') },
      '-',
      ...(canRefine(r) ? [{ label: 'Refine…', title: 'Turn this into work', action: () => refineIdea(r, src) },
        ...(canAssist(r) ? [{ label: '✦ Refine…', title: ASSIST_TIP, action: () => assistRefine(r, src) }] : []), '-'] : []),
      ...(canDrop(r) ? [{ label: 'Drop…', title: `Abandon this, with a reason: ${labelIn(typeOf(r), abandonedStatus(r))}`, action: () => dropItem(r, src) }, '-'] : []),
      { label: 'Copy ID', icon: 'copy', action: () => copyPlain(r.id, src) },
      { label: 'Copy link', action: () => copyPlain(linkTo(r.id), src) },
      '-',
      { label: 'Properties', action: () => openProperties(r) },
    ];
  }
  function ctxItems(t) {
    const src = t.el;
    switch (t.kind) {
      case 'item': return itemMenu(t.ref, src);
      case 'folder': {
        const x = winOf(src)?.explorer ? winOf(src) : null;
        return [
          { label: 'Open', default: true, action: () => (x && t.path ? (x.navigateTo(t.node, t.path), x) : go(t.node, src)) },
          { label: 'Open in new window', icon: 'newwin', action: () => openExplorer(t.node) },
          '-',
          ...(x && t.kids ? [{ label: x.isExpanded(t.path) ? 'Collapse' : 'Expand', action: () => x.toggleNode(t.path) }, '-'] : []),
          ...viewAsMenu(t.node, src),
          ...(capturesInto(t.node) ? [{ label: `New ${captureNoun()}…`, icon: 'note', action: () => captureIdea(src, t.node) }] : []),
          { label: 'Copy link', action: () => copyPlain(linkTo(t.node), src) },
        ];
      }
      case 'doc': return [
        { label: 'Open', default: true, action: () => openPath(t.root, t.path, src) },
        { label: 'Open in Document Viewer', icon: 'doc', action: () => openDoc(t.root, t.path, { fallback: true }) },
        '-',
        { label: 'Show source', action: () => openDoc(t.root, t.path, { fallback: true, mode: 'source' }) },
        { label: 'Show rendered', action: () => openDoc(t.root, t.path, { fallback: true, mode: 'rendered' }) },
        '-',
        { label: 'Copy path', icon: 'copy', action: () => copyPlain(t.path, src) },
        { label: 'Copy link', action: () => copyPlain(linkTo(`doc:${t.root}:${t.path}`), src) },
      ];
      case 'edge': {
        const id = (k) => S.byKey.get(normId(k))?.id || k;
        return [
          { label: 'Open source', default: true, disabled: !S.byKey.has(normId(t.a)), action: () => openItem(t.a, src) },
          { label: 'Open target', disabled: !S.byKey.has(normId(t.b)), action: () => openItem(t.b, src) },
          '-',
          { label: 'Copy as text', icon: 'copy', action: () => copyPlain(`${id(t.a)} ${t.rel} ${id(t.b)}`.replace(/\s+/g, ' '), src) },
        ];
      }
      case 'tab': return [
        { label: 'Show', default: true, action: () => t.el.click() },
        { label: 'Open in new window', icon: 'newwin', action: () => openItemOn(t.ref, t.id, null, { newWindow: true }) },
      ];
      case 'crumb': return [
        { label: 'Open', default: true, action: () => t.el.click() },
        { label: 'Open in new window', icon: 'newwin', action: () => openExplorer(t.node) },
        '-',
        { label: 'Copy path', icon: 'copy', action: () => copyPlain(t.text, src) },
      ];
      case 'window': {
        const w = t.w, el = w.el, dlg = el.classList.contains('dialog');
        const min = el.classList.contains('minimized'), max = el.classList.contains('maximized');
        return [
          { label: 'Restore', disabled: dlg || !(min || max), action: () => { if (min) { w.restore(); w.focus(); } else w.toggleMax(); } },
          { label: 'Minimize', disabled: dlg || min, action: () => w.minimize() },
          { label: 'Maximize', disabled: dlg || max, action: () => { w.restore(); w.focus(); w.toggleMax(); } },
          '-',
          { label: 'Close', default: true, action: () => w.close() },
        ];
      }
      case 'icon': {
        const node = t.node;
        if (!node) return [{ label: 'Open', default: true, action: () => t.el.dispatchEvent(new MouseEvent('dblclick', { bubbles: true })) }];
        return [
          { label: 'Open', default: true, action: () => go(node, null) },
          { label: 'Open in new window', icon: 'newwin', action: () => openExplorer(node) },
        ];
      }
      case 'desktop': return [
        ...(canCapture() ? [{ label: `New ${captureNoun()}…`, icon: 'note', action: () => captureIdea(src) }, '-'] : []),
        ...(SNAP ? [] : [{ label: 'Refresh', icon: 'refresh', action: () => refreshProject() }, '-']),
        { label: 'Display settings…', icon: 'gear', action: openDisplay },
      ];
      default: return null;
    }
  }
  // When a key or a long press last opened a menu: the browser may follow either
  // with its own contextmenu event for the same gesture, which is swallowed.
  let ctxAt = 0;
  function openCtx(t, x, y) {
    if (!S) return false;
    const items = ctxItems(t);
    if (!items || !items.length) return false;
    // As in Explorer, what you right-click becomes the selection.
    if (t.el.matches('tr, .desk-icon, .card')) {
      t.el.parentElement?.querySelectorAll(':scope > .sel').forEach((s) => s.classList.remove('sel'));
      t.el.classList.add('sel');
    }
    popMenu(null, items, { at: { x, y }, ret: t.el.matches('button, [tabindex]') ? t.el : null });
    return true;
  }
  function ctxAtElement(el) {
    const r = el.getBoundingClientRect();
    return { x: Math.round(r.left + Math.min(24, r.width / 2)), y: Math.round(r.top + Math.min(r.height, 28)) };
  }
  document.addEventListener('contextmenu', (e) => {
    clearTimeout(press.timer);
    if (keepBrowserMenu(e.target)) return;
    if (Date.now() - ctxAt < 500) { ctxAt = 0; e.preventDefault(); return; }
    e.preventDefault();
    if (e.target instanceof Element && e.target.closest('.menu')) return;
    const t = ctxTarget(e.target);
    if (t) openCtx(t, e.clientX, e.clientY); else closeMenus();
  });
  document.addEventListener('keydown', (e) => {
    const kb = e.key === 'ContextMenu' || (e.key === 'F10' && e.shiftKey);
    if (kb) {
      const el = document.activeElement;
      if (keepBrowserMenu(el) || (el && el.closest('.menu'))) return;
      e.preventDefault();
      const t = ctxTarget(el);
      if (t) { const p = ctxAtElement(t.el); if (openCtx(t, p.x, p.y)) ctxAt = Date.now(); }
      return;
    }
    if (e.key === ' ' && e.altKey && !e.ctrlKey && !e.metaKey) {
      const w = WM.active;
      if (!w) return;
      e.preventDefault();
      const bar = w.el.querySelector('.titlebar');
      const r = bar.getBoundingClientRect();
      if (openCtx({ kind: 'window', w, el: bar }, Math.round(r.left), Math.round(r.bottom))) ctxAt = Date.now();
    }
  });
  // A long press on a touch screen is a right-click.
  const press = { timer: 0, x: 0, y: 0, fired: 0 };
  document.addEventListener('pointerdown', (e) => {
    clearTimeout(press.timer);
    if (e.pointerType !== 'touch' || keepBrowserMenu(e.target)) return;
    const t = ctxTarget(e.target);
    if (!t) return;
    press.x = e.clientX; press.y = e.clientY;
    press.timer = setTimeout(() => { if (openCtx(t, press.x, press.y)) press.fired = ctxAt = Date.now(); }, 500);
  });
  document.addEventListener('pointermove', (e) => { if (press.timer && Math.hypot(e.clientX - press.x, e.clientY - press.y) > 10) clearTimeout(press.timer); });
  ['pointerup', 'pointercancel'].forEach((ev) => document.addEventListener(ev, () => clearTimeout(press.timer)));
  // The tap that ends a long press does not also open what it pressed.
  document.addEventListener('click', (e) => {
    if (press.fired && Date.now() - press.fired < 800 && !(e.target instanceof Element && e.target.closest('.menu'))) { e.preventDefault(); e.stopPropagation(); }
    press.fired = 0;
  }, true);

  // A read-only property sheet, as Windows' Properties dialog.
  function openProperties(r) {
    const t = typeOf(r);
    const w = openWindow({ key: 'props:' + S.pid + ':' + normId(r.id), title: `${r.id} Properties`, dialog: true, width: 420 });
    if (w.reused) return w;
    const ctx = { root: 'sdlc', path: r.path };
    const rels = (r.relations || []).length + (S.incoming.get(normId(r.id)) || []).length;
    const none = (x) => x || h('span', { class: 'muted' }, '(none)');
    const rows = [
      ['ID', r.id], ['Title', plain(r.title)], ['Type', `${t.label} (${t.prefix})`], ['Status', none(r.status && withStored(statusLabel(r), r.status))],
      ...t.fields.map((f) => [humanize(f.name), fieldValue(f, (r.fields || {})[f.name], ctx)]),
      ['Tags', none((r.tags || []).join(', '))],
      [humanize(S.schema.parent_relation || 'parent'), r.parent ? entLink(r.parent) : none(null)],
      ['Children', String(r.children || 0)], ['Relations', String(rels)], ['Path', r.path],
    ];
    w.body.append(
      h('div', { class: 'dialog-body props' }, icon(typeIcon(t), 32), h('dl', { class: 'kv grow' }, rows.map(([k, v]) => [h('dt', null, k), h('dd', null, v)]))),
      h('div', { class: 'row end' }, h('button', { class: 'btn default', type: 'button', onclick: () => w.close() }, 'OK')));
    w.body.querySelector('.btn.default').focus();
    return w;
  }

  // --------------------------------------------------------------- dialogs
  function messageBox({ title, kind = 'info', text, buttons }) {
    const w = openWindow({ title: title || 'szsdlc Viewer', dialog: true, width: 400 });
    const paras = (Array.isArray(text) ? text : [text]).map((t) => t instanceof Node ? t : h('p', null, t));
    w.body.append(
      h('div', { class: 'dialog-body' }, icon(kind, 32), h('div', { class: 'grow' }, paras)),
      h('div', { class: 'row', style: { justifyContent: 'center' } }, (buttons || [{ label: 'OK', default: true }]).map((b) =>
        h('button', { class: 'btn' + (b.default ? ' default' : ''), type: 'button', onclick: () => { w.close(); b.action?.(); } }, b.label))),
    );
    w.body.querySelector('.btn.default')?.focus();
    return w;
  }

  // ---------------------------------------------------------------- drafts
  // Text typed into an open editor and not saved yet is unsaved work, as an
  // unsent change is. Each editor registers here when it opens; the tray, Shut
  // down, the leave-page prompt and the switcher all read this one list.
  // `el` is what holds the text: a draft counts while it is on the page. Text
  // typed in an item page counts for as long as its window keeps it (keepTyped).
  const DRAFTS = new Set();
  function trackDraft({ el, name, dirty }) { DRAFTS.add({ pid: S.pid, el, name, dirty }); }
  function draftsIn(pid = null) {
    for (const d of DRAFTS) if (!d.el.isConnected) DRAFTS.delete(d);
    return [...[...DRAFTS].filter((d) => d.dirty()), ...WM.list.flatMap((w) => [...(w.typed?.values() || [])])]
      .filter((d) => pid === null || d.pid === pid);
  }
  const countDrafts = (n) => `${n} draft${n === 1 ? '' : 's'}`;
  const projectName = (pid) => PROJECTS.find((p) => p.id === pid)?.name || pid;
  async function showDraft(d) {
    if (S.pid !== d.pid) await switchProject(d.pid);
    const w = d.win || winOf(d.el);
    if (!w) return;
    w.restore(); w.focus();
    if (d.el.isConnected) return d.el.focus();
    // Typed on an item, or a tab of it, that the window has since left.
    d.wanted = true;
    if (d.tab) w.tabFor.set(normId(d.ref), d.tab);
    w.navigate('item:' + d.ref);
  }
  // Repaints what counts drafts, only when the count changed: called on every keystroke.
  let draftsShown = '';
  function draftsChanged() {
    if (!S) return;
    const now = draftsIn().map((d) => `${d.pid} ${d.name}`).join('\n');
    if (now === draftsShown) return;
    draftsShown = now;
    updateTray(); paintSwitcher();
  }
  document.addEventListener('input', () => draftsChanged());

  // ---------------------------------------------- text typed in an item page
  // An item page is drawn again whenever its project changes. What is typed in
  // one belongs to its window (`w.typed`), not to the page, and an editor drawn
  // again takes it back. An editor on an item page calls keepTyped, and opens
  // itself when typedAt has something for it.
  const typedIn = (input) => (input.type === 'checkbox' ? input.checked : input.value);
  const putIn = (input, value) => { if (input.type === 'checkbox') input.checked = value; else input.value = value; };
  const trimmed = (value) => (typeof value === 'string' ? value.trim() : value);
  const typedKey = (ref, editor) => `${normId(ref)} ${editor}`;
  const typedAt = (host, ref, editor) => host.typed.get(typedKey(ref, editor));
  // `input` holds the value it edits. `tab` is the page's tab it is on, if any,
  // and `about` whatever the editor wants back with the text.
  function keepTyped(host, input, { ref, editor, name, tab, about }) {
    const key = typedKey(ref, editor);
    const now = trimmed(typedIn(input));
    const held = host.typed.get(key);
    if (held) { putIn(input, held.text); held.el = input; }
    input.addEventListener('input', () => {
      const text = typedIn(input);
      if (trimmed(text) === now) { host.typed.delete(key); return; }
      if (!host.typed.has(key)) host.typed.set(key, { key, ref, editor, name, tab, about, was: now, pid: host.pid, win: host });
      Object.assign(host.typed.get(key), { text, el: input });
    });
    return {
      now,
      same: !!held && trimmed(held.text) === now,
      changed: !!held && held.was !== now,
      forget() { host.typed.delete(key); },
      // Saves `value` with `op`, one save at a time: the editor stays open until
      // szsdlc answers, so Enter can come again before then.
      async save(op, value, body) {
        if (host.saving.has(key)) return;
        host.saving.add(key);
        try {
          await edit(op, ref, body, { saved: () => {
            const left = host.typed.get(key);
            if (left && trimmed(left.text) === value) host.typed.delete(key);
            else if (left) left.was = value;  // typed since then, and still not saved
          } });
        } finally { host.saving.delete(key); }
      },
    };
  }
  // The focus, and the caret, before a page is drawn again; the function
  // returned gives them to the editor that took the text over.
  function holdFocus(host, ref) {
    const el = document.activeElement;
    const held = [...host.typed.values()].find((e) => e.el === el);
    const caret = held && el.selectionStart != null ? [el.selectionStart, el.selectionEnd, el.selectionDirection] : null;
    return () => {
      const to = held || [...host.typed.values()].find((e) => e.wanted && normId(e.ref) === normId(ref));
      if (!to || host.typed.get(to.key) !== to || !to.el.isConnected) return;
      delete to.wanted;
      to.el.focus();
      if (caret && to.el.setSelectionRange) to.el.setSelectionRange(...caret);
    };
  }
  // Text whose editor is gone: the field, or the whole item. Shown, never dropped.
  function typedLeft(host, ref, hasPlace = () => false) {
    const left = [...host.typed.values()].filter((e) => normId(e.ref) === normId(ref) && !hasPlace(e));
    if (!left.length) return '';
    const box = h('section', { class: 'left typed-left', role: 'status', 'aria-label': 'Typed and not saved' },
      h('b', null, 'Typed here and not saved. Its field is gone:'),
      h('ul', { class: 'left-list' }, left.map((e) => {
        const copy = h('button', { class: 'btn small', type: 'button', onclick: () => copyText(String(e.text), copy) }, 'Copy');
        const li = h('li', null, h('span', { class: 'grow' }, `${e.name}: `, h('b', null, String(e.text))), copy,
          h('button', { class: 'btn small', type: 'button', onclick: () => {
            host.typed.delete(e.key);
            if (li.parentNode.children.length > 1) li.remove(); else box.remove();
            draftsChanged();
          } }, 'Discard'));
        e.el = copy;
        return li;
      })));
    return box;
  }

  // ----------------------------------------------------------------- edits
  // Every change is one szsdlc operation, called by the viewer's server; the
  // page never writes anything itself. Each carries the hash the page was drawn
  // from (`expect`), so a change made since is refused rather than overwritten.
  // The server answers with the post-state; the project's lists are then read
  // again and every window of it redraws in place, as after a Refresh.
  function changeWords(op, out) {
    if (op !== 'set') return `tags: ${(out.result.tags || []).map((t) => '#' + t).join(' ') || '(none)'}`;
    return out.result.changes.map((c) => `${c.field} → ${c.after ?? '(not set)'}${c.forced ? ' (forced)' : ''}${c.notes?.length ? ` (${c.notes.join('; ')})` : ''}`).join(', ');
  }
  // `prefetched` is the item an edit was made on, as it is now; what the edit
  // left to finish is then kept with it, for its page (or showLeft) to show.
  async function reloadProject(pid, message, prefetched) {
    const before = CTX.get(pid)?.findings?.rows;
    CTX.delete(pid);
    const ctx = await loadProject(pid);
    if (prefetched) {
      ctx.prefetched.set(normId(prefetched.id), prefetched);
      ctx.left = { ref: normId(prefetched.id), rows: newFindings(before, ctx.findings?.rows) };
    }
    applyRefresh(pid, ctx, message);
  }
  // `saved` runs once szsdlc has taken the edit, before anything is drawn again.
  async function edit(op, ref, body, { saved } = {}) {
    const pid = S.pid;
    let out;
    try { out = await hub.edit(pid, ref, op, body); } catch (err) { refusalBox(err, pid, ref); return null; }
    saved?.();
    await reloadProject(pid, `${out.result.id}: ${changeWords(op, out)}`, out.entity);
    return out;
  }
  function refusalBox(err, pid, ref) {
    if (err.refusal?.class === 'stale_precondition') {
      return messageBox({ kind: 'warn', title: 'Changed on disk', text: ['This item changed on disk. Reload?',
        `${ref} was changed elsewhere since this page was drawn, so nothing was changed.`],
      buttons: [{ label: 'Yes', default: true, action: () => reloadProject(pid, 'Reloaded') }, { label: 'No' }] });
    }
    // The project changed under this page: read it again, so that it says so and stops offering edits.
    if (STUCK[err.refusal?.class] && pid && pid === S?.pid) {
      return messageBox({ kind: 'warn', title: err.title, text: [STUCK[err.refusal.class], sentence(err.message), 'Nothing was changed.'],
        buttons: [{ label: 'OK', default: true, action: () => reloadProject(pid, 'Reloaded') }] });
    }
    return messageBox({ kind: err.status === 422 ? 'warn' : 'error', title: err.title || 'Cannot change that',
      text: [String(err.message || err), err.fix ? `Fix: ${err.fix}` : null].filter(Boolean) });
  }
  // ------------------------------------------------- what is left to finish
  // An action is never blocked for what it leaves: szsdlc validate's findings
  // are shown where it happened, each with its next step or its fix.
  //
  // The findings in `after` that `before` did not have. One whose message only
  // follows the item's status is the same finding, so a kind counts as new on
  // an item only when the item has more of that kind than it had.
  function newFindings(before, after) {
    if (!before || !after) return [];
    const kindOf = (f) => `${f.kind} ${normId(f.ref) || f.ref}`;
    const tally = (rows) => rows.reduce((m, f) => m.set(kindOf(f), (m.get(kindOf(f)) || 0) + 1), new Map());
    const was = tally(before), now = tally(after);
    const texts = new Set(before.map((f) => `${kindOf(f)} ${f.message}`));
    return after.filter((f) => now.get(kindOf(f)) > (was.get(kindOf(f)) || 0) && !texts.has(`${kindOf(f)} ${f.message}`));
  }
  // The next step the viewer has for a finding, by the finding's kind. Any
  // other kind shows szsdlc's own fix.
  const NEXT_STEPS = {
    'roadmap-missing': { label: 'Schedule…', title: 'Place it on a roadmap: szsdlc schedule', run: (f, src) => scheduleItem(S.byKey.get(normId(f.ref)), src) },
  };
  function findingList(rows, { self = null, onStep = null } = {}) {
    return h('ul', { class: 'left-list' }, rows.map((f) => {
      const row = S.byKey.get(normId(f.ref));
      const step = canEdit() && row ? NEXT_STEPS[f.kind] : null;
      return h('li', null, icon(f.level === 'error' ? 'error' : 'warn'),
        h('span', { class: 'grow' }, row && normId(f.ref) !== self ? entLink(f.ref) : f.ref, ` ${f.message}`,
          !step && f.fix ? h('span', { class: 'fix' }, ` Fix: ${f.fix}`) : null),
        step ? h('button', { class: 'btn small', type: 'button', title: step.title, onclick: (e) => { const src = e.currentTarget; step.run(f, src); onStep?.(); } }, step.label) : null);
    }));
  }
  // On an item's page: what the last change to it left, then its other findings.
  function findingStrip(row) {
    const key = normId(row.id);
    const left = S.left?.ref === key ? S.left.rows : [];
    const others = (S.findings?.rows || []).filter((f) => normId(f.ref) === key && !left.includes(f));
    if (!left.length && !others.length) return null;
    return h('section', { class: 'left', role: 'status', 'aria-label': 'Findings on this item' },
      left.length ? [h('b', null, 'This change left something to finish:'), findingList(left, { self: key })] : null,
      others.length ? [left.length ? h('b', null, 'Also to finish:') : null, findingList(others, { self: key })] : null);
  }
  // After an edit made away from the item's page: the same list, in a dialog.
  function showLeft(pid) {
    if (S.pid !== pid || !S.left?.rows.length) return;
    const onPage = [...document.querySelectorAll('.window:not(.elsewhere) .item-page')].some((el) => normId(el.dataset.item) === S.left.ref);
    if (onPage) return;
    const w = messageBox({ kind: 'warn', title: 'Left to finish', text: ['The change was made. It left something to finish:', findingList(S.left.rows, { onStep: () => w.close() })] });
  }

  // --------------------------------------------------------------- schedule
  // Place an item on a roadmap, through szsdlc schedule. The roadmaps, their
  // horizons and what is on them are the project's own.
  const onRoadmap = (ref, name) => !!S.roadmaps.find((m) => m.name === name)?.horizons.some((z) => z.items.some((x) => normId(x) === normId(ref)));
  function scheduleItem(r, src) {
    if (!canEdit() || !r || !S.roadmaps.length) return null;
    const pid = S.pid, ref = r.id, maps = S.roadmaps;
    const from = winOf(src) || explorerFor(src);
    // The precondition is the item as it was when the dialog opened, so a change made since is refused.
    const seen = S.api.entity(ref).then((d) => d?.hash);
    const needs = stateOf(r)?.needs_roadmap || [];
    const first = maps.find((m) => needs.includes(m.name) && !onRoadmap(ref, m.name)) || maps[0];
    const w = openWindow({ title: `Schedule ${ref}`, dialog: true, width: 460 });
    const msg = h('div', { class: 'editor-msg', role: 'alert', hidden: true });
    const roadmap = h('select', { class: 'field', id: uid() }, maps.map((m) => h('option', { value: m.name, selected: m === first || null }, m.title || humanize(m.name))));
    const horizon = h('select', { class: 'field', id: uid() });
    const place = h('select', { class: 'field', id: uid() });
    const picked = () => maps.find((m) => m.name === roadmap.value);
    function fillPlaces() {
      const items = (picked().horizons.find((z) => z.name === horizon.value)?.items || []).filter((x) => normId(x) !== normId(ref));
      place.replaceChildren(h('option', { value: 'end' }, 'At the end'), items.length ? h('option', { value: 'top' }, 'At the top') : '',
        ...items.map((x) => h('option', { value: 'after:' + x }, `After ${x}  ${plain(S.byKey.get(normId(x))?.title || '')}`)));
    }
    function fillHorizons() {
      const names = picked().horizons.map((z) => z.name);
      horizon.replaceChildren(...names.map((n) => h('option', { value: n }, humanize(n))));
      horizon.value = names[names.length - 1];  // the one szsdlc's own fix names
      fillPlaces();
    }
    roadmap.addEventListener('change', fillHorizons);
    horizon.addEventListener('change', fillPlaces);
    const ok = h('button', { class: 'btn default', type: 'button', onclick: () => run() }, 'Schedule');
    const cancel = h('button', { class: 'btn', type: 'button', onclick: () => w.close() }, 'Cancel');
    const busy = (on) => [roadmap, horizon, place, ok, cancel].forEach((x) => { x.disabled = on; });
    async function run() {
      if (ok.disabled) return;
      msg.hidden = true;
      busy(true);
      let out;
      try {
        out = await hub.schedule(pid, ref, { expect: await seen, roadmap: roadmap.value, horizon: horizon.value,
          top: place.value === 'top', after: place.value.startsWith('after:') ? place.value.slice(6) : null });
      } catch (err) {
        busy(false);
        msg.replaceChildren(icon('error'), h('span', null, String(err.message || err), err.fix ? h('span', { class: 'fix' }, ` Fix: ${err.fix}`) : null));
        msg.hidden = false;
        return;
      }
      w.close();
      const said = `${ref} scheduled: ${humanize(out.result.horizon)} #${out.result.index + 1}`;
      await reloadProject(pid, said, out.entity);
      if (from?.setStatus && S.pid === pid) from.setStatus([said]);
      showLeft(pid);
    }
    w.body.append(h('div', { class: 'refine schedule' }, msg,
      h('p', { class: 'drop-what' }, `${ref}  ${plain(r.title)}`),
      maps.length > 1 ? h('label', { class: 'row', for: roadmap.id }, h('span', null, 'Roadmap:'), roadmap) : null,
      h('label', { class: 'row', for: horizon.id }, h('span', null, 'Horizon:'), horizon),
      h('label', { class: 'row', for: place.id }, h('span', null, 'Position:'), place)),
    h('div', { class: 'row end' }, ok, cancel));
    fillHorizons();
    horizon.focus();
    return w;
  }

  // Send changes names the errors that go with them first, and still sends.
  async function sendChanges() {
    const pid = S.pid;
    const [changes, found] = await Promise.all([S.api.changes().catch(() => null), S.api.findings().catch(() => null)]);
    // Those on the items this viewer changed come first.
    const changed = new Set((changes?.edits || []).map((e) => normId(e.ref)));
    const errors = changes?.unsent === false ? [] : (found?.rows || []).filter((f) => f.level === 'error')
      .sort((a, b) => changed.has(normId(b.ref)) - changed.has(normId(a.ref)));
    if (!errors.length || S.pid !== pid) return sendNow(pid);
    const w = messageBox({ kind: 'warn', title: 'Send changes', text: [
      `This project has ${errors.length} error${errors.length === 1 ? '' : 's'}, to finish now or after sending:`,
      findingList(errors, { onStep: () => w.close() })],
    buttons: [{ label: 'Send', default: true, action: () => sendNow(pid) }, { label: 'Not now' }] });
    return w;
  }
  async function sendNow(pid) {
    let out;
    try { out = await hub.send(pid); } catch (err) {
      return messageBox({ kind: 'error', title: 'Send changes', text: [String(err.message || err), err.fix ? `Fix: ${err.fix}` : null,
        'Your changes are kept here, to send next time.'].filter(Boolean) });
    }
    UNSENT.set(pid, out.changes);
    if (out.arrived) return reloadProject(pid, 'Sent; changes arrived');
    updateTray();
    quietStatus(out.sent ? 'Sent' : 'Nothing to send');
  }
  const unsentHere = () => !!(S && UNSENT.get(S.pid)?.unsent);
  function unsentMenu() {
    const c = UNSENT.get(S.pid) || NOTHING_UNSENT;
    const open = draftsIn(S.pid);
    return [...(open.length ? [{ head: 'Drafts, not saved yet' }, ...open.map((d) => ({ label: d.name, icon: 'pencil', title: 'Show this draft', action: () => showDraft(d) })), '-'] : []),
      { head: c.unsent ? 'Unsent changes' : 'No unsent changes' },
      ...c.edits.map((e) => ({ label: `${e.ref}: ${e.summary}`, title: e.at, action: () => openItem(e.ref) })),
      c.outside ? { label: 'Changes made outside this viewer', disabled: true } : null,
      '-', { label: 'Send changes', icon: 'unsent', action: sendChanges },
      { label: 'Findings…', icon: 'warn', action: openFindings }];
  }
  // A status as szsdlc says to show it. Commands and files use its stored name.
  const stateOf = (r) => typeOf(r)?.workflow.statuses.find((s) => s.name === r.status) || null;
  const labelIn = (t, status) => t?.workflow.statuses.find((s) => s.name === status)?.label || status;
  const statusLabel = (r) => labelIn(typeOf(r), r.status);
  // For a tooltip: the stored name, where the label is not it.
  const storedAs = (label, status) => (label === status ? null : `Stored as ${status}`);
  const withStored = (label, status) => (label === status ? label : `${label} (${status})`);

  // The workflow's own moves from here, each with its gate, then any other
  // declared status, which is a forced move and asks for a reason.
  // Those of the status itself, and of the step it leaves where they are checked there.
  function gateHint(t, from, s) {
    const checked = [s, ...(from && from.step !== s.step && !s.abandoned ? [from.leaving] : [])];
    const files = [...new Set(checked.flatMap((x) => x.requires_artifact))];
    return [files.length ? `needs ${files.join(', ')}` : null,
      checked.some((x) => x.requires_tasks_complete) ? 'needs every task checked' : null].filter(Boolean).join('; ');
  }
  // Whether moving to `s` takes a roadmap slot the item does not have: 'first'
  // when szsdlc refuses the move without one, 'after' when it allows it.
  function slotNeeded(d, from, s) {
    const names = s.needs_roadmap.filter((n) => !from?.needs_roadmap.includes(n) && !onRoadmap(d.id, n));
    return !names.length ? null : names.some((n) => from?.leaving.needs_roadmap.includes(n)) ? 'first' : 'after';
  }
  const SLOT = {
    first: [' — schedule it first', 'szsdlc refuses this move until the item is on the roadmap'],
    after: [' — needs a roadmap slot', 'Move it now, then schedule it'],
  };
  function statusControl(d, t) {
    if (!d.status) return null;
    const label = labelIn(t, d.status), stored = storedAs(label, d.status);
    if (!canEdit() || !t.workflow.statuses.length) return h('span', { class: 'pill', title: stored }, label);
    const b = h('button', { class: 'pill pick', type: 'button', 'aria-haspopup': 'menu', 'aria-expanded': 'false', title: ['Change the status', stored].filter(Boolean).join('\n'),
      onclick: (e) => { e.stopPropagation(); if (openMenuEl?.anchor === b) closeMenus(); else popMenu(b, statusMenu(d, t)); } },
    label, h('span', { class: 'caret', 'aria-hidden': 'true' }, '▾'));
    return b;
  }
  function statusMenu(d, t) {
    const states = new Map(t.workflow.statuses.map((s) => [s.name, s]));
    const all = (states.get(d.status)?.to || []).filter((n) => states.has(n) && n !== d.status);
    // Reviewers send work back to its author with a verdict; szsdlc refuses a move there.
    const sentBack = (n) => stepIn(t, states.get(d.status).step).holder === 'reviewers' && stepIn(t, states.get(n).step).holder === 'author';
    const moves = all.filter((n) => !sentBack(n)), back = moves.length < all.length && d.review?.reviewers.length;
    return [{ head: moves.length || back ? 'Move to' : 'No moves from here' },
      back ? { label: 'Ask for changes…', title: 'A verdict sends it back to its author', action: () => giveVerdict(d, 'request-changes') } : null,
      ...moves.map((n) => {
        const from = states.get(d.status), to = states.get(n), hint = gateHint(t, from, to), [slot, why] = SLOT[slotNeeded(d, from, to)] || ['', null];
        const { says, asks } = moveIn(d, t, to);
        return { label: `${says}${asks ? '…' : ''}${hint ? ` (${hint})` : ''}${slot}`, title: [why, storedAs(says, n)].filter(Boolean).join('\n') || null,
          action: asks || (() => edit('set', d.id, { expect: d.hash, values: { status: n } })) };
      }),
      '-', { label: 'Other…', title: 'Any other status: overrides the workflow, and asks why', action: () => otherStatus(d, t) }];
  }
  // --------------------------------------------------- who has it, who reviews it
  // A move in words, from who has the item in the step it goes to and how far
  // along it is there. `asks` is the dialog of a move that takes somebody.
  const stepIn = (t, name) => t.workflow.steps.find((s) => s.name === name);
  const byAssignee = (t, step) => t.assignable && ['assignee', 'author'].includes(step.holder);
  function moveIn(d, t, to) {
    const step = stepIn(t, to.step);
    if (to.phase === 'finished') return { says: `Finish ${step.doing}` };
    if (to.phase && byAssignee(t, step)) {
      const queue = to.phase === 'queued';
      return { says: `${queue ? 'Assign for' : 'Start'} ${step.doing}`, asks: () => assignItem(d, t, { step, queue }) };
    }
    if (to.phase === 'active' && step.holder === 'reviewers') return { says: `Start ${step.doing}`, asks: () => claimReview(d, step.name) };
    return { says: to.label };
  }
  // The ways to assign an item from where it is: to start now or later, in its
  // own step or, once that is finished, in the next. None: not an assignee's.
  function assignWays(d, t) {
    const here = t.workflow.statuses.find((s) => s.name === d.status);
    if (!t.assignable || !here || here.terminal) return [];
    const own = stepIn(t, here.step), states = here.phase && here.phase !== 'finished' ? (byAssignee(t, own) ? own.phases.map((p) => p.status) : []) : here.to;
    const ways = states.map((n) => t.workflow.statuses.find((s) => s.name === n))
      .filter((s) => s && ['queued', 'active'].includes(s.phase) && byAssignee(t, stepIn(t, s.step)))
      .map((s) => ({ step: stepIn(t, s.step), queue: s.phase === 'queued' }));
    return ways.length || here.phase ? ways : [{ step: null, queue: false }];  // a plain status is only held
  }
  function whoField(value) {
    const list = h('datalist', { id: uid() }, S.schema.people.map((p) => h('option', { value: p })));
    const input = h('input', { class: 'field', id: uid(), list: list.id, value: value || store.get('who') || '', autocomplete: 'off' });
    return { input, row: formRow('Who:', input, list) };
  }
  const formRow = (label, input, ...more) => h('label', { class: 'row', for: input.id }, h('span', null, label), input, ...more);
  // A small form for one of these. szsdlc sends them at once, with everything
  // unsent. `send` makes the call's body, or null while something is missing.
  // `caughtUp` runs when the item was read again, and may say what it did.
  function shareDialog(d, { title, okLabel, rows, op, send, said, caughtUp = null }) {
    const pid = S.pid;
    const w = openWindow({ title, dialog: true, width: 460 });
    const msg = h('div', { class: 'editor-msg', role: 'alert', hidden: true });
    const ok = h('button', { class: 'btn default', type: 'button', onclick: () => run() }, okLabel);
    const cancel = h('button', { class: 'btn', type: 'button', onclick: () => w.close() }, 'Cancel');
    const form = h('div', { class: 'refine share' }, msg, h('p', { class: 'drop-what' }, `${d.id}  ${plain(d.title)}`), rows,
      op !== 'set' && unsentHere() ? h('p', { class: 'muted' }, 'szsdlc sends this at once, together with your unsent changes.') : null);
    const inputs = () => [...form.querySelectorAll('input, select, textarea'), ok, cancel];
    const check = () => { ok.disabled = !send(); };
    async function run() {
      if (ok.disabled) return;
      const body = send();
      msg.hidden = true;
      inputs().forEach((x) => { x.disabled = true; });
      let out;
      try { out = await hub.edit(pid, d.id, op, { expect: d.hash, ...body }); } catch (err) {
        let problem = String(err.message || err), { fix } = err;
        // Changed elsewhere, as every heartbeat does: what was typed stays, to send again.
        if (err.refusal?.class === 'stale_precondition' && await readAgain(pid, d)) {
          problem = `${d.id} was changed elsewhere, so nothing was changed. The page now shows it as it is.`;
          fix = `check it, then press ${okLabel} again`;
          const added = caughtUp?.();
          if (added) problem += ` ${added}`;
        }
        inputs().forEach((x) => { x.disabled = false; });
        msg.replaceChildren(icon('error'), h('span', null, problem, fix ? h('span', { class: 'fix' }, ` Fix: ${fix}`) : null));
        msg.hidden = false;
        check();
        return;
      }
      if (body.who) store.set('who', body.who);
      const notes = out.result.notes || [];
      // Closed once the page shows the item as it is now: a step taken from the
      // old page would be refused, as if somebody else had changed the item.
      try { await reloadProject(pid, [said(out.result), ...notes].join('; '), out.entity); } finally { w.close(); }
      // Every verdict is in and it has not moved: szsdlc says what is in the way.
      const { review } = out.entity;
      if (op.startsWith('review/') && notes.length && review?.open && review.reviewers.length && review.reviewers.every((r) => r.verdict)) {
        messageBox({ kind: 'warn', title: `${d.id} stays in review`, text: [notes[notes.length - 1]] });
      }
      showLeft(pid);
    }
    form.addEventListener('input', check);
    form.addEventListener('keydown', (e) => { if (e.key === 'Enter' && e.target.tagName === 'INPUT') { e.preventDefault(); run(); } });
    w.body.append(form, h('div', { class: 'row end' }, ok, cancel));
    check();
    form.querySelector('input, select, textarea')?.focus();
    return w;
  }
  // Brings the page, and `d` itself, up to date. False when it could not be read.
  async function readAgain(pid, d) {
    try {
      await reloadProject(pid, 'Reloaded');
      const now = await CTX.get(pid).api.entity(d.id);
      return !!now && !!Object.assign(d, now);
    } catch { return false; }
  }
  const isNow = (d, result) => `${d.id}: ${labelIn(S.types.get(d.type), result.status)}`;
  function assignItem(d, t, only) {
    const ways = only ? [only] : assignWays(d, t), first = ways[0].step;
    const who = whoField(d.assignment.who || (first?.holder === 'author' ? d.assignment.author : null));
    const way = h('select', { class: 'field', id: uid() }, ways.map((x, i) => h('option', { value: i, selected: (!x.queue && ways.findIndex((y) => !y.queue) === i) || null }, x.step ? `${x.queue ? 'Later: assign for' : 'Now: start'} ${x.step.doing}` : '')));
    const verb = only && !only.queue ? `Start ${first.doing}` : only ? `Assign for ${first.doing}` : 'Assign';
    return shareDialog(d, { title: `${verb}: ${d.id}`, okLabel: only && !only.queue ? 'Start' : 'Assign', op: 'assign',
      rows: [who.row, only || !first ? null : formRow('Start:', way)],
      send: () => { const x = ways[only ? 0 : +way.value]; return who.input.value.trim() ? { who: who.input.value.trim(), step: x.step?.name || null, queue: x.queue } : null; },
      said: (r) => `${isNow(d, r)}, assigned to ${r.assignee}` });
  }
  function letGo(d) {
    const holder = () => d.assignment.who, who = whoField(store.get('who') || holder());
    const why = h('textarea', { class: 'field', id: uid(), rows: '3', placeholder: 'Why it is taken from its holder' });
    trackDraft({ el: why, name: `Reason for taking ${d.id}`, dirty: () => !!why.value.trim() });
    const whyRow = formRow('Reason:', why), other = () => who.input.value.trim() !== holder();
    const send = () => {
      whyRow.hidden = !other();
      const name = who.input.value.trim(), reason = why.value.trim();
      return !name || (other() && !reason) ? null : { who: name, ...(other() ? { reason } : {}) };
    };
    return shareDialog(d, { title: `Let go of ${d.id}`, okLabel: 'Let go', op: 'unassign', rows: [who.row, whyRow], send, said: () => `${d.id}: unassigned (was ${holder()})` });
  }
  function claimReview(d, step = null) {
    const who = whoField();
    return shareDialog(d, { title: `Review ${d.id}`, okLabel: 'Start', op: 'review/claim', rows: who.row,
      send: () => (who.input.value.trim() ? { who: who.input.value.trim(), step } : null), said: (r) => `${isNow(d, r)}, being reviewed` });
  }
  const pickReviewer = (d) => h('select', { class: 'field', id: uid() }, [...d.review.reviewers].sort((a, b) => !!a.verdict - !!b.verdict || (b.who === store.get('who')) - (a.who === store.get('who')))
    .map((r) => h('option', { value: r.who }, r.who)));
  // Pull requests with their commits, one to a line, starting with the known ones.
  const commitLine = (c) => `${c.pr}@${c.at}`;
  const commitsField = (d) => h('textarea', { class: 'field', id: uid(), rows: '3', spellcheck: 'false', placeholder: 'owner/repo#7@1a2b3c4, one to a line' }, d.review.commits.map(commitLine).join('\n'));
  const linesOf = (el) => el.value.split('\n').map((x) => x.trim()).filter(Boolean);
  function giveVerdict(d, chosen = '') {
    const who = pickReviewer(d), at = commitsField(d);
    const verdict = h('select', { class: 'field', id: uid() }, h('option', { value: '' }, '(choose)'), S.schema.verdicts.map((v) => h('option', { value: v, selected: v === chosen || null }, humanize(v))));
    return shareDialog(d, { title: `Verdict on ${d.id}`, okLabel: 'Give verdict', op: 'review/verdict',
      // A verdict is on the commits that were read. So what is new is only named,
      // and szsdlc refuses the verdict until the person has added it.
      caughtUp: () => {
        const unread = d.review.commits.map(commitLine).filter((x) => !linesOf(at).includes(x));
        return unread.length ? `Recorded meanwhile: ${unread.join(', ')}. Read it, then put it under Commits.` : '';
      },
      rows: [formRow('Reviewer:', who), formRow('Verdict:', verdict), formRow('Commits:', at)],
      send: () => (verdict.value && linesOf(at).length ? { who: who.value, verdict: verdict.value, at: linesOf(at) } : null), said: (r) => isNow(d, r) });
  }
  // The box holds every pull request there is, so one recorded meanwhile joins
  // it. What the person wrote or took off stays so; a line still as in `was` is
  // brought up to date. Says what is new in the box.
  const isIn = (c, lines) => lines.some((x) => x.startsWith(c.pr + '@'));
  function joinCommits(at, was, now) {
    const lines = linesOf(at);
    const own = lines.filter((x) => !was.some((c) => commitLine(c) === x));
    const takenOff = was.filter((c) => !isIn(c, lines)).map((c) => c.pr);
    const theirs = now.filter((c) => !isIn(c, own) && !takenOff.includes(c.pr)).map(commitLine);
    at.value = [...theirs, ...own].join('\n');
    const added = theirs.filter((x) => !lines.includes(x));
    return added.length ? `New under Commits: ${added.join(', ')}.` : '';
  }
  function newCommits(d) {
    const at = commitsField(d);
    let shown = d.review.commits;  // what the box was filled from: only these can be taken off
    return shareDialog(d, { title: `New commits for ${d.id}`, okLabel: 'Update', op: 'review/update',
      caughtUp: () => { const added = joinCommits(at, shown, d.review.commits); shown = d.review.commits; return added; },
      rows: [h('p', null, 'Whoever had finished looks again at a new commit.'), formRow('Commits:', at)],
      send: () => ({ at: linesOf(at), without: shown.filter((c) => !isIn(c, linesOf(at))).map((c) => c.pr) }), said: (r) => isNow(d, r) });
  }
  function leaveReview(d) {
    const who = pickReviewer(d);
    return shareDialog(d, { title: `Leave the review of ${d.id}`, okLabel: 'Leave', op: 'review/leave', rows: formRow('Reviewer:', who),
      send: () => ({ who: who.value }), said: (r) => `${isNow(d, r)}, ${who.value} left` });
  }
  const actButtons = (...pairs) => (canEdit() && pairs.some(Boolean) ? h('div', { class: 'row acts' }, pairs.filter(Boolean).map(([label, action]) => h('button', { class: 'btn small', type: 'button', onclick: action }, label))) : null);
  function assignmentBox(d, t) {
    const a = d.assignment;
    if (!a) return null;
    const state = t.workflow.statuses.find((s) => s.name === d.status), taken = a.who && !a.stale && state?.phase !== 'queued';
    const said = [['Since', a.since], ['Last seen', a.seen && new Date(a.seen).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' })], ['Session', a.session], ['Worktree', a.worktree], ['Branch', a.branch]];
    return h('fieldset', null, h('legend', null, 'Assignment'),
      h('dl', { class: 'kv' }, h('dt', null, 'Assignee'), h('dd', null, a.who || h('span', { class: 'muted' }, '(nobody)'), a.stale ? h('span', { class: 'muted' }, ' — not heard from; anyone may take it') : null),
        said.filter(([, v]) => a.who && v).map(([k, v]) => [h('dt', null, k), h('dd', null, String(v))])),
      actButtons(!taken && assignWays(d, t).length ? ['Assign…', () => assignItem(d, t)] : null, a.who ? ['Let go…', () => letGo(d)] : null));
  }
  function reviewBox(d, t) {
    const r = d.review;
    if (!r || !(r.open || r.reviewers.length || r.commits.length)) return null;  // not there yet
    const step = stepIn(t, stateOf(d)?.step), at = r.open ? step : null;
    const doing = { active: 'reviewing', queued: 'to look at it' };
    return h('fieldset', null, h('legend', null, 'Review'),
      h('dl', { class: 'kv' }, r.reviewers.length ? r.reviewers.map((x) => [h('dt', null, x.who), h('dd', null, x.verdict ? humanize(x.verdict) : doing[x.phase])]) : [h('dt', null, 'Reviewers'), h('dd', null, h('span', { class: 'muted' }, '(nobody)'))],
        r.workers.length ? [h('dt', { title: 'They may not review it' }, 'Executed by'), h('dd', null, r.workers.join(', '))] : null,
        r.commits.length ? [h('dt', null, 'Commits'), h('dd', null, r.commits.map((c) => h('div', { title: c.at }, `${c.pr} at ${c.at.slice(0, 7)}`)))] : null,
        at ? [h('dt', null, 'Takes'), h('dd', null, `${at.approvals} approval${at.approvals === 1 ? '' : 's'}, up to ${at.max_reviewers} at once`)] : null),
      actButtons(r.open ? ['Review it…', () => claimReview(d)] : null, r.open && r.reviewers.length ? ['Verdict…', () => giveVerdict(d)] : null,
        r.open || (r.commits.length && !stateOf(d)?.terminal) ? ['New commits…', () => newCommits(d)] : null, r.open && r.reviewers.length ? ['Leave…', () => leaveReview(d)] : null));
  }
  // The same form for a forced move. Whether szsdlc sends it at once depends on the move.
  function otherStatus(d, t) {
    const what = h('p', { style: { margin: '0' } }), pick = h('select', { class: 'field', id: uid() }, t.workflow.statuses.filter((s) => s.name !== d.status).map((s) => h('option', { value: s.name }, withStored(s.label, s.name))));
    const why = h('textarea', { class: 'field', id: uid(), rows: '3', placeholder: 'Why this move skips the workflow' });
    trackDraft({ el: why, name: `Reason for changing ${d.id}'s status`, dirty: () => !!why.value.trim() });
    return shareDialog(d, { title: `Change ${d.id}'s status`, okLabel: 'Move', op: 'set',
      rows: [what, formRow('Status:', pick), formRow('Reason:', why)],
      send: () => {  // also asked when the item was read again: it may have moved
        what.textContent = `Moving to a status the workflow does not offer from ${labelIn(t, d.status)} is recorded as forced, with your reason. A gate still applies.`;
        return why.value.trim() ? { values: { status: pick.value }, force: true, reason: why.value.trim() } : null;
      },
      said: (r) => `${r.id}: ${changeWords('set', { result: r })}` });
  }
  // Tags: × removes one; + Tag opens a field that suggests the project's tags.
  function tagChips(d, host) {
    const chip = (tg) => h('button', { class: 'chip', type: 'button', onclick: (e) => go('tag:' + tg, e.currentTarget) }, '#' + tg);
    if (!canEdit()) return (d.tags || []).map(chip);
    const add = h('button', { class: 'chip add', type: 'button', title: 'Add a tag', onclick: () => {
      const { wrap, field } = tagEditor(add, d, host);
      add.replaceWith(wrap);
      field.focus();
    } }, '+ Tag');
    const held = typedAt(host, d.id, 'tag');
    // Added elsewhere since it was typed: nothing left to save.
    if (held && (d.tags || []).includes(asTag(held.text)) && !held.about.includes(asTag(held.text))) host.typed.delete(held.key);
    return [...(d.tags || []).map((tg) => h('span', { class: 'tagged' }, chip(tg),
      h('button', { class: 'untag', type: 'button', title: `Remove #${tg}`, 'aria-label': `Remove tag ${tg}`,
        onclick: () => edit('untag', d.id, { expect: d.hash, tags: [tg] }) }, '×'))), typedAt(host, d.id, 'tag') ? tagEditor(add, d, host).wrap : add];
  }
  const asTag = (text) => text.trim().replace(/^#/, '');
  function tagEditor(btn, d, host) {
    const list = h('datalist', { id: uid() }, [...S.tags.keys()].filter((t) => !(d.tags || []).includes(t)).sort().map((t) => h('option', { value: t })));
    const field = h('input', { class: 'field tag-field', type: 'text', list: list.id, placeholder: 'tag', 'aria-label': 'New tag', autocomplete: 'off', spellcheck: 'false' });
    const wrap = h('span', { class: 'tag-add' }, field, list);
    const typed = keepTyped(host, field, { ref: d.id, editor: 'tag', name: `New tag on ${d.id}`, about: d.tags || [] });
    const close = () => { if (!wrap.isConnected) return; typed.forget(); wrap.replaceWith(btn); draftsChanged(); };
    field.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && asTag(field.value)) {
        e.preventDefault();
        const text = field.value.trim();
        typed.save('tag', text, { expect: d.hash, tags: [asTag(text)] });
      }
      if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close(); btn.focus(); }
    });
    // Leaving it empty closes it; text typed is kept, to come back to.
    field.addEventListener('blur', () => setTimeout(() => { if (!field.value.trim()) close(); }, 150));
    return { wrap, field };
  }
  // Fields: every declared scalar field gets an editor of its kind. A list or
  // nested value has none: szsdlc itself edits those by hand (C3).
  const SCALAR = new Set(['date', 'string', 'text', 'number', 'bool', 'ref', 'url']);
  const fieldEditable = (f, v) => canEdit() && (SCALAR.has(f.kind) || f.enum) && (v == null || typeof v !== 'object');
  // The input for a field's kind, holding `v`, and the suggestions it needs on the page.
  function fieldInput(f, v) {
    if (f.enum) return [h('select', { class: 'field' }, f.enum.map((o) => h('option', { value: String(o), selected: String(o) === String(v ?? '') || null }, String(o))))];
    if (f.kind === 'bool') return [h('input', { type: 'checkbox', checked: v === true || null })];
    if (f.kind === 'date') return [h('input', { class: 'field', type: 'date', value: v ? String(v).slice(0, 10) : '' })];
    if (f.kind === 'number') return [h('input', { class: 'field', type: 'number', step: 'any', value: v ?? '' })];
    const list = f.kind === 'ref' ? h('datalist', { id: uid() }, S.rows.map((r) => h('option', { value: r.id }, plain(r.title)))) : null;
    return [h('input', { class: 'field', type: 'text', value: v ?? '', list: list ? list.id : null, autocomplete: 'off' }), list];
  }
  // Whether what was typed can still go back into the item's editors as they are now.
  function typedFits({ editor, text }, d, t) {
    if (editor === 'tag') return canEdit();
    const f = t.fields.find((x) => `field:${x.name}` === editor);
    if (!f || !fieldEditable(f, d.fields[f.name])) return false;
    const [input] = fieldInput(f, null);
    putIn(input, text);
    return typedIn(input) === text;
  }
  function fieldCellEditable(f, d, ctx, host) {
    const v = d.fields[f.name];
    const dd = h('dd', { class: 'editable' });
    const show = () => {
      dd.replaceChildren(fieldValue(f, v, ctx), fieldEditable(f, v)
        ? h('button', { class: 'tbtn icon edit', type: 'button', title: `Edit ${humanize(f.name)}`, 'aria-label': `Edit ${humanize(f.name)}`, onclick: () => editNow()?.focus() }, icon('pencil')) : '');
    };
    function editNow() {
      const [input, list] = fieldInput(f, v);
      input.setAttribute('aria-label', humanize(f.name));
      const typed = keepTyped(host, input, { ref: d.id, editor: `field:${f.name}`, name: `${humanize(f.name)} of ${d.id}`, tab: 'overview' });
      const close = () => { typed.forget(); show(); draftsChanged(); };
      if (typed.same) { close(); return null; }  // changed elsewhere, to just this
      const save = () => {
        const x = trimmed(typedIn(input));
        if (x === '' || (v != null && x === typed.now)) return close();  // szsdlc has no "unset"; nothing changed
        typed.save('set', x, { expect: d.hash, values: { [f.name]: x } });
      };
      input.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') { e.preventDefault(); save(); }
        if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close(); }
      });
      const now = v == null || v === '' ? '(not set)' : f.kind === 'bool' ? (v ? 'Yes' : 'No') : String(typed.now);
      dd.replaceChildren(input, list || '', h('button', { class: 'btn small', type: 'button', onclick: save }, 'OK'), h('button', { class: 'btn small', type: 'button', onclick: close }, 'Cancel'),
        typed.changed ? h('span', { class: 'changed-note', role: 'status' }, `Changed elsewhere to ${now}`) : '');
      return input;
    }
    const held = typedAt(host, d.id, `field:${f.name}`);
    if (held && typedFits(held, d, { fields: [f] })) editNow(); else show();
    return dd;
  }
  // szsdlc validate, as a window: what is wrong, where, and the fix.
  function openFindings() {
    const w = openWindow({ key: 'findings', title: `Findings - ${S.project.name}`, icon: 'warn', width: 780, height: 380, status: true });
    w.redraw = () => {
      const pid = S.pid;
      w.body.replaceChildren(h('p', { class: 'muted pad' }, 'Validating…'));
      S.api.findings().then((f) => {
        if (S.pid !== pid || !f) return;
        w.body.replaceChildren(listView({ sortKey: 'findings', rows: f.rows, empty: 'No findings: szsdlc validate is clean.',
          ctx: (r) => itemCtx(S.byKey.get(normId(r.ref))),
          columns: [
            { key: 'level', label: 'Level', render: (r) => cell(r.level === 'error' ? 'error' : 'warn', r.level), width: '90px' },
            { key: 'ref', label: 'Where', render: (r) => (S.byKey.has(normId(r.ref)) ? entLink(r.ref) : r.ref), width: '110px' },
            { key: 'message', label: 'Finding', wrap: true }, { key: 'fix', label: 'Fix', wrap: true, get: (r) => r.fix || '' }],
          onOpen: (r) => { if (S.byKey.has(normId(r.ref))) openItem(r.ref); } }));
        w.setStatus([`${counted(f.errors, 'error')}, ${counted(f.warnings, 'warning')}`, f.total > f.rows.length ? `showing ${f.rows.length} of ${f.total}` : counted(f.total, 'finding')]);
      });
    };
    w.redraw();
    return w;
  }
  // ------------------------------------------------------------- migrating
  // szsdlc refuses every write to a project that its config has outgrown, or
  // that is in another format. Its explorer windows then say why, and the
  // wizard asks szsdlc's `migrate` for the way out (WI-0162). Every question,
  // answer, step and refusal shown here is szsdlc's; nothing is decided here.
  const STUCK = {
    needs_migrating: 'This project has to be migrated before it can be changed.',
    migration_unfinished: 'A migration of this project was cut short.',
    newer_project: 'This project needs a newer viewer.',
  };
  const THE_REST = 'Finish migrating does the rest of it, as it was decided then.';
  const sentence = (text) => String(text).charAt(0).toUpperCase() + String(text).slice(1);
  function stuckStrip() {
    const why = SNAP ? null : S.project.unwritable;
    if (!why) return null;
    const [label, act] = { needs_migrating: ['Migrate…', () => openMigration()], migration_unfinished: ['Finish migrating', finishMigration] }[why.class] || [];
    return h('section', { class: 'stuck', role: 'status', 'aria-label': 'Why this project cannot be changed' }, icon('warn'),
      h('div', { class: 'grow' }, h('b', null, STUCK[why.class] || 'This project cannot be changed now.'), ` ${why.class === 'migration_unfinished' ? THE_REST : sentence(why.problem)}`,
        !act && why.fix ? h('span', { class: 'fix' }, ` Fix: ${why.fix}`) : null,
        act && !canWrite() ? ' This viewer was started with --read-only, so it cannot do that.' : null),
      act && canWrite() ? h('button', { class: 'btn', type: 'button', onclick: async (e) => { const b = e.currentTarget; b.disabled = true; try { await act(); } finally { b.disabled = false; } } }, label) : null);
  }
  async function finishMigration() {
    const pid = S.pid;
    let out;
    try { out = await hub.migrate(pid, { finish: true }); } catch (err) { return refusalBox(err, pid); }
    await reloadProject(pid, out.result ? 'Migration finished' : 'The migration was finished already');
    if (out.result && S.pid === pid) openMigration({ done: out.result });
    return null;
  }
  // Another format is only offered where szsdlc knows more than one.
  const canChangeFormat = () => canWrite() && S.project.formats?.length > 1 && (canEdit() || S.project.unwritable?.class === 'needs_migrating');
  const formatName = (f) => `Format ${f.format} (${f.szsdlc ? `szsdlc ${f.szsdlc}` : 'the newest'})`;
  const WHAT = { added: 'new', changed: 'changed', moved: 'moved', removed: 'removed' };
  function fileList(changes) {
    return changes.length ? h('details', null, h('summary', null, counted(changes.length, 'file')),
      h('ul', { class: 'files' }, changes.map((c) => h('li', null, h('span', { class: 'kind' }, WHAT[c.kind] || c.kind), ' ', c.source ? `${c.source} → ${c.path}` : c.path)))) : null;
  }
  const stepList = (plan) => h('ol', { class: 'mig-steps' },
    plan.steps.map((s) => h('li', null, h('b', null, s.title), s.notes.length ? h('ul', null, s.notes.map((n) => h('li', null, n))) : null, fileList(s.changes))),
    plan.after.length ? h('li', null, h('b', null, 'Journals and views are brought up to date'), fileList(plan.after)) : null);

  function openMigration({ pick = false, done = null } = {}) {
    const open = findWin('migrate');
    if (open && (open.finished || done)) open.close();
    const pid = S.pid, { name, format, formats, backend } = S.project;
    const w = openWindow({ key: 'migrate', title: `Migrate - ${name}`, icon: 'gear', width: 600, height: 480 });
    if (w.reused) return w;
    // One round is what szsdlc asked at once, and what was answered.
    let rounds = [], to = null, plan = null, typedWho = store.get('who') || '';
    const before = {};  // answers given to an earlier plan
    const given = (upTo = rounds.length) => Object.assign({}, ...rounds.slice(0, upTo).map((r) => r.answers));
    const msg = h('div', { class: 'editor-msg', role: 'alert', hidden: true });
    const page = h('div', { class: 'mig-page' });
    const wait = h('span', { class: 'mig-wait', role: 'status', hidden: true });
    const back = h('button', { class: 'btn', type: 'button' }, '< Back');
    const next = h('button', { class: 'btn default', type: 'button' }, 'Next >');
    const cancel = h('button', { class: 'btn', type: 'button', onclick: () => w.close() }, 'Cancel');
    w.body.append(h('div', { class: 'mig' }, msg, page, h('div', { class: 'row end' }, wait, back, next, cancel)));
    let ready = () => true, goBack = null, goOn = null;

    const check = () => { back.disabled = !goBack; next.disabled = !ready(); };
    function say(problem) {
      msg.hidden = !problem;
      if (problem) { msg.replaceChildren(icon('error'), h('span', null, sentence(problem))); }
    }
    function show(content, { onBack, onNext, label = 'Next >', isReady = () => true }) {
      page.replaceChildren(...content.flat().filter(Boolean));
      page.scrollTop = 0;
      goBack = onBack; goOn = onNext; ready = isReady;
      next.textContent = label;
      check();
      (page.querySelector('input:checked, input, select') || next).focus();
    }
    async function busy(text, work) {
      const controls = [...w.body.querySelectorAll('button, input, select, textarea')];
      say(null);
      wait.textContent = text; wait.hidden = false;
      controls.forEach((x) => { x.disabled = true; });
      try { return await work(); } finally {
        wait.hidden = true;
        controls.forEach((x) => { x.disabled = false; });
        check();
      }
    }
    back.addEventListener('click', () => { say(null); goBack?.(); });
    next.addEventListener('click', () => goOn?.());
    page.addEventListener('input', () => check());
    page.addEventListener('keydown', (e) => { if (e.key === 'Enter' && e.target.tagName === 'INPUT' && !next.disabled) { e.preventDefault(); goOn?.(); } });

    // Ask szsdlc for the plan with every answer so far. It gives the next questions, or all it would do.
    async function ask() {
      let result;
      try { ({ result } = await busy('Working out what changes…', () => hub.migrate(pid, { to, answers: given() }))); } catch (err) {
        const problem = String(err.message || err), why = err.refusal?.class;
        if (why === 'migration_unfinished' || why === 'newer_project') {
          await readAnew();
          showStuck(why, problem);
          return false;
        }
        // A refused answer comes with its question's id in front.
        const at = rounds.findIndex((r) => r.questions.some((q) => problem.startsWith(`${q.id}:`)));
        if (at < 0 && err.status === 400 && rounds.length) {
          // A question is gone, since the project changed after it was answered. Start over, with what was answered chosen.
          Object.assign(before, given());
          rounds = [];
          if (!await ask()) return false;
          if (rounds.length || !nothingIn(plan)) say('The project changed after you answered, so this is worked out anew.');
          return 'anew';
        }
        if (at >= 0) showRound(at);
        else if (!goOn || !rounds.length) show([h('p', null, 'szsdlc could not work out the migration.')], { label: 'Try again', onBack: pick ? showFormats : null, onNext: ask });
        say(at >= 0 ? problem.slice(problem.indexOf(': ') + 2) : problem);
        return false;
      }
      if (result.questions.length) {
        rounds.push({ questions: result.questions, answers: Object.fromEntries(result.questions.map((q) => [q.id, fits(q, before[q.id]) ? before[q.id] : q.recommended ?? ''])) });
        showRound(rounds.length - 1);
      } else {
        plan = result;
        if (nothingIn(plan)) await readAnew();
        showReview();
      }
      return true;
    }
    const nothingIn = (p) => !p.steps.length && p.start === p.to;
    const fits = (q, answer) => answer != null && (q.free || q.options.some((o) => o.value === answer));
    // What szsdlc says now may differ from what the page was drawn from, the strip that opened this window too.
    const readAnew = (message) => busy('Reading the project again…', () => reloadProject(pid, message)).catch(() => {});
    // Cut short, here or by another process, or taken to a format this viewer does not know.
    function showStuck(why, problem) {
      const cut = why === 'migration_unfinished';
      show([h('p', null, h('b', null, STUCK[why])), h('p', null, cut ? THE_REST : `${sentence(problem)} Update the viewer to go on.`)],
      cut ? { label: 'Finish migrating', onNext: finish } : { label: 'Close', onNext: () => w.close() });
    }
    async function finish() {
      let out;
      try { out = await busy('Migrating…', () => hub.migrate(pid, { finish: true })); } catch (err) { say(String(err.message || err)); return; }
      await settle(out, 'Migration finished');
    }
    async function settle(out, message) {
      UNSENT.set(pid, out.changes);
      await readAnew(message);
      if (S.pid === pid) updateTray();
      showDone(out.result);
    }

    function showFormats() {
      const choices = formats.filter((f) => f.format !== format);
      to ??= choices.at(-1).format;
      show([h('p', null, `${name} is in format ${format}. Which format should it be in?`),
        h('div', { class: 'mig-options', role: 'radiogroup', 'aria-label': 'Format' }, choices.map((f) => radio('format', formatName(f), null, to === f.format, () => { to = f.format; }))),
        h('p', { class: 'muted' }, 'An older format is for going back to an older szsdlc. Everyone who works on the project then needs one.')],
      { onNext: () => { rounds = []; ask(); } });
    }
    function radio(group, label, text, on, pickIt) {
      return h('label', null, h('input', { type: 'radio', name: `${group}-${w.nth}`, checked: on, onchange: pickIt }),
        h('span', null, label, text && label ? h('span', { class: 'muted' }, ` (${text})`) : text));
    }
    w.nth = uid();

    // An option such as `-` says nothing by itself: its text does.
    const wordy = (o) => /[\p{L}\p{N}]/u.test(o.value);
    function field(q, answers) {
      const set = (value) => { answers[q.id] = value; check(); };
      const best = (o) => (o.value === q.recommended ? 'recommended' : null);
      const words = (o) => [o.text, best(o)].filter(Boolean).join('; ');
      if (q.free) {
        const list = uid();
        return h('div', null, h('input', { class: 'field', type: 'text', list: q.options.length ? list : null, 'aria-label': q.text, value: answers[q.id], oninput: (e) => set(e.target.value) }),
          q.options.length ? h('datalist', { id: list }, q.options.map((o) => h('option', { value: o.value }, o.text))) : null);
      }
      if (q.options.length > 8) {
        return h('select', { class: 'field', 'aria-label': q.text, onchange: (e) => set(e.target.value) },
          answers[q.id] ? null : h('option', { value: '', selected: true, disabled: true }, 'Choose one'),
          q.options.map((o) => h('option', { value: o.value, selected: answers[q.id] === o.value }, wordy(o) ? `${o.value}${words(o) ? ` (${words(o)})` : ''}` : words(o))));
      }
      return h('div', { class: 'mig-options', role: 'radiogroup', 'aria-label': q.text }, q.options.map((o) =>
        radio(q.id, wordy(o) ? o.value : '', wordy(o) ? words(o) : sentence(words(o)), answers[q.id] === o.value, () => set(o.value))));
    }
    function showRound(at) {
      rounds = rounds.slice(0, at + 1);  // later questions may depend on these answers
      const { questions, answers } = rounds[at];
      show(questions.map((q) => h('section', { class: 'mig-q' }, h('p', null, h('b', null, q.text)), field(q, answers))), {
        onBack: at ? () => showRound(at - 1) : pick ? showFormats : null,
        onNext: ask,
        isReady: () => questions.every((q) => String(answers[q.id]).trim()),
      });
    }

    function showReview() {
      const asked = rounds.flatMap((r) => r.questions.map((q) => [q, r.answers[q.id]]));
      const nothing = nothingIn(plan);
      const who = h('input', { class: 'field', id: uid(), value: typedWho, autocomplete: 'off', oninput: (e) => { typedWho = e.target.value; } });
      const wrong = plan.errors.length;
      show([
        nothing ? h('p', null, 'There is nothing to migrate: the project’s files fit its config.') : h('p', null, plan.start === plan.to ? `This brings ${name} in line with its config:` : `This brings ${name} from format ${plan.start} to format ${plan.to}:`),
        nothing ? null : stepList(plan),
        asked.length ? [h('p', null, h('b', null, 'Your answers')), h('dl', { class: 'mig-answers' }, asked.map(([q, a]) => { const o = q.options.find((x) => x.value === a); return [h('dt', null, q.text), h('dd', null, o && !wordy(o) ? sentence(o.text) : a)]; }))] : null,
        wrong ? h('div', { class: 'mig-wrong', role: 'alert' }, h('p', null, h('b', null, `The project would then have ${counted(plan.errors.length, 'new error')}, so this cannot be applied.`), ' Go back to answer otherwise, or correct the project first.'),
          h('ul', null, plan.errors.map((e) => h('li', null, e)))) : null,
        asked.length && !wrong ? h('label', { class: 'row', for: who.id }, h('span', null, 'Your name:'), who) : null,
        asked.length && !wrong ? h('p', { class: 'muted' }, 'The project’s history says who decided.') : null,
        nothing || wrong || !backend.relocated ? null : h('p', null, `${UNSENT.get(pid)?.unsent ? 'Your unsent changes are sent first, as a change of their own. ' : ''}The result is sent at once, so everyone who works on the project gets it.`),
      ], nothing ? { onBack: null, onNext: () => w.close(), label: 'Close' } : {
        onBack: rounds.length ? () => showRound(rounds.length - 1) : pick ? showFormats : null,
        onNext: apply, label: 'Migrate', isReady: () => !wrong && (!asked.length || !!typedWho.trim()),
      });
    }

    async function apply() {
      const who = typedWho.trim() || null;
      let out;
      try { out = await busy('Migrating…', () => hub.migrate(pid, { apply: true, to, answers: given(), who })); } catch (err) {
        // Something may have arrived since the plan, and bring up a question or settle one. Or it
        // stopped part way. So read the project again, and ask anew.
        await readAnew();
        if (await ask() === true && !nothingIn(plan)) say(String(err.message || err));
        return;
      }
      if (who) store.set('who', who);
      await settle(out, 'Migrated');
    }

    function showDone(result) {
      w.finished = true;
      if (!result) return show([h('p', null, 'The migration was finished already.')], { onBack: null, onNext: () => w.close(), label: 'Close' });
      const copy = h('button', { class: 'btn', type: 'button', onclick: (e) => copyText(result.message, e.currentTarget) }, 'Copy');
      show([
        h('p', null, h('b', null, result.resumed ? 'The migration is finished.' : result.applied ? `${name} is migrated.` : 'There was nothing to migrate.')),
        result.writable_by ? h('p', null, `It is now in format ${result.to}, for szsdlc ${result.writable_by}. This viewer can only read it now: change it with that szsdlc, or a viewer that has it.`) : null,
        result.problem ? h('p', null, icon('warn'), ` It is not sent yet: ${result.problem} It is kept here. File → Send changes sends it.`) : null,
        result.steps.length ? stepList(result) : null,
        result.message ? h('section', null, h('p', null, 'This project’s files are yours to commit. Put this in the message, since not every item has a journal:'),
          h('pre', { class: 'mig-message' }, result.message), copy) : null,
      ], { onBack: null, onNext: () => w.close(), label: 'Close' });
      back.hidden = cancel.hidden = true;
      next.focus();
      return null;
    }

    if (done) showDone(done); else if (pick) showFormats(); else { check(); ask(); }
    return w;
  }

  addEventListener('beforeunload', (e) => {
    if ([...UNSENT.values()].some((c) => c.unsent) || draftsIn().length) { e.preventDefault(); e.returnValue = ''; }
  });

  // ------------------------------------------------------------ text editor
  // One plain-text editor for every piece of text the viewer writes: capture
  // now, new documents and body editing later. It knows nothing about what the
  // text is for: the caller validates it (onValidate) and saves it (onSave, a
  // promise). A refusal is shown inside the window and the text stays; a draft
  // is kept per tab (sessionStorage), so a reload or a crash offers it back.
  const drafts = {
    get(key) { try { return sessionStorage.getItem('szv:draft:' + key); } catch { return null; } },
    set(key, text) {
      try { if (text) sessionStorage.setItem('szv:draft:' + key, text); else sessionStorage.removeItem('szv:draft:' + key); } catch { /* storage blocked: only the draft is lost */ }
    },
  };
  // `required`: Save stays disabled while the text is blank. `saveLabel` names the button for what it does.
  function openTextEditor({ title, text = '', placeholder = '', header = null, onSave, onValidate = null, draftKey = null, icon: ic = 'note', required = false, saveLabel = 'Save' }) {
    const restored = draftKey ? drafts.get(draftKey) : null;
    const w = openWindow({ title, icon: ic, width: 580, height: 400, status: true });
    const msg = h('div', { class: 'editor-msg', role: 'alert', hidden: true });
    const ta = h('textarea', { class: 'editor-text field', placeholder, spellcheck: 'true', 'aria-label': title });
    ta.value = restored ?? text;
    const bSave = h('button', { class: 'btn default', type: 'button', title: `${saveLabel} (Ctrl+Enter)`, onclick: () => save() }, saveLabel);
    const blank = () => required && !ta.value.trim();
    const bCancel = h('button', { class: 'btn', type: 'button', title: 'Cancel (Esc)', onclick: () => w.close() }, 'Cancel');
    w.body.append(h('div', { class: 'editor' }, header, msg, ta, h('div', { class: 'row end' }, bSave, bCancel)));
    const dirty = () => ta.value !== text;
    trackDraft({ el: ta, name: title, dirty });
    function paint() {
      const before = ta.value.slice(0, ta.selectionStart);
      const line = before.split('\n').length, col = before.length - before.lastIndexOf('\n');
      w.setStatus([`Ln ${line}, Col ${col}`, `${ta.value.length} character${ta.value.length === 1 ? '' : 's'}`, restored != null ? 'Draft restored' : '']);
    }
    function show(problem, fix) {
      msg.replaceChildren(icon('error'), h('span', null, problem, fix ? h('span', { class: 'fix' }, ` Fix: ${fix}`) : null));
      msg.hidden = false;
    }
    function busy(on) {
      [ta, bCancel, ...w.body.querySelectorAll('select, input')].forEach((x) => { x.disabled = on; });
      bSave.disabled = on || blank();
    }
    const realClose = w.close;
    const finish = () => { if (draftKey) drafts.set(draftKey, ''); realClose(); };
    // Closing with text that would be lost asks first; the draft is cleared either way it ends.
    w.close = () => {
      if (!dirty()) return finish();
      messageBox({ kind: 'warn', title, text: 'Discard this text?', buttons: [{ label: 'Discard', action: finish }, { label: 'Keep editing', default: true, action: () => ta.focus() }] });
    };
    async function save() {
      if (bSave.disabled) return;
      const value = ta.value;
      const problem = onValidate ? onValidate(value) : null;
      if (problem) { show(problem); ta.focus(); return; }
      msg.hidden = true;
      busy(true);
      try { await onSave(value); finish(); } catch (err) { busy(false); show(String(err.message || err), err.fix); ta.focus(); }
    }
    ta.addEventListener('input', () => { if (draftKey) drafts.set(draftKey, dirty() ? ta.value : ''); bSave.disabled = blank(); paint(); });
    bSave.disabled = blank();
    ['keyup', 'click', 'select'].forEach((ev) => ta.addEventListener(ev, paint));
    w.el.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); save(); }
      else if (e.key === 'Escape' && !openMenuEl) { e.preventDefault(); e.stopPropagation(); w.close(); }
    });
    paint();
    draftsChanged();  // a restored draft counts at once
    ta.focus();
    return w;
  }

  // ---------------------------------------------------------------- capture
  // A thought into the type the schema marks intake, through szsdlc capture.
  // Never a type found by name: with several intake types the editor asks which.
  const intakeTypes = () => (S ? S.schema.types.filter((t) => t.flags.intake) : []);
  const canCapture = () => canEdit() && intakeTypes().length > 0;
  // What a capture makes, for labels: the intake type's own name when there is one.
  const captureNoun = () => { const ts = intakeTypes(); return ts.length === 1 ? ts[0].label.toLowerCase() : 'thought'; };
  function capturesInto(node) {
    const [k, v] = splitNode(node);
    return canCapture() && (k === 'inbox' || (k === 'type' && !!S.types.get(v)?.flags.intake));
  }
  function captureAction(node) {
    return capturesInto(node) ? { label: 'New…', title: `Capture a new ${captureNoun()} (Alt+I)`, run: (el) => captureIdea(el, node) } : null;
  }
  function captureIdea(src, node = null) {
    if (!canCapture()) return null;
    const types = intakeTypes();
    const pid = S.pid;
    const [k, v] = node ? splitNode(node) : [null, null];
    const from = winOf(src) || explorerFor(src);
    let pick = null;
    let header = null;
    if (types.length > 1) {
      pick = h('select', { class: 'field', id: uid() }, types.map((t) => h('option', { value: t.name, selected: (k === 'type' && t.prefix === v) || null }, t.label)));
      header = h('label', { class: 'row', for: pick.id }, h('span', null, 'Type:'), pick);
    }
    return openTextEditor({
      title: `New ${captureNoun()} - ${S.project.name}`, icon: 'note', header, draftKey: `${pid}:capture`,
      placeholder: 'The first line is its summary; anything after it, the detail.',
      onSave: async (text) => {
        const out = await hub.capture(pid, text, pick ? pick.value : null);
        const id = out.result.id;
        await reloadProject(pid, `${id} captured`, out.entity);
        if (from?.setStatus && S.pid === pid) from.setStatus([`${id} captured`]);
        showLeft(pid);
      },
    });
  }
  document.addEventListener('keydown', (e) => {
    // Alt+I, anywhere outside a text field (Ctrl+Shift+I is the browser's).
    if (e.altKey && !e.ctrlKey && !e.metaKey && e.code === 'KeyI' && !keepBrowserMenu(e.target) && canCapture()) {
      e.preventDefault();
      captureIdea(document.activeElement);
    }
  });

  // ----------------------------------------------------------------- refine
  // An idea into work, through szsdlc refine, then link to a parent by the
  // project's parent relation. Offered for any type the schema marks intake,
  // never one found by name; not for an abandoned idea (szsdlc refuses it).
  const refineTypes = () => S.schema.types.filter((t) => !t.flags.intake);
  function canRefine(r) {
    const t = typeOf(r);
    if (!canEdit() || !t.flags.intake || !refineTypes().length) return false;
    return !stateOf(r)?.abandoned;
  }
  // The items the parent relation lets an entity of type `t` point at.
  function parentChoices(t, self) {
    const rel = S.schema.relations.find((x) => x.name === S.schema.parent_relation);
    if (!rel || !t.relations_out.includes(rel.name)) return null;
    if (rel.source_types.length && !rel.source_types.includes(t.prefix)) return null;
    return S.rows.filter((r) => normId(r.id) !== normId(self) && (!rel.target_types.length || rel.target_types.includes(r.type)));
  }
  function refineIdea(r, src) {
    if (!canRefine(r)) return null;
    const pid = S.pid, ref = r.id;
    const from = winOf(src) || explorerFor(src);
    const types = refineTypes();
    const first = types.find((t) => t.flags.actionable) || types[0];
    // The precondition is the idea as it was when the dialog opened, so a change made since is refused.
    const seen = S.api.entity(ref).then((d) => d?.hash);
    const w = openWindow({ title: `Refine ${ref}`, dialog: true, width: 460 });
    const msg = h('div', { class: 'editor-msg', role: 'alert', hidden: true });
    const type = h('select', { class: 'field', id: uid() }, types.map((t) => h('option', { value: t.name, selected: t === first || null }, t.label)));
    const title = h('input', { class: 'field', id: uid(), value: plain(r.title), 'aria-label': 'Title' });
    const filter = h('input', { class: 'field', id: uid(), type: 'search', placeholder: 'Filter by ID or title', 'aria-label': 'Filter parents' });
    const parent = h('select', { class: 'field', id: uid(), size: '6', 'aria-label': 'Parent' });
    const parentRow = h('div', { class: 'refine-parent' },
      h('label', { for: filter.id }, `${humanize(S.schema.parent_relation)} (optional):`), filter, parent);
    function fill() {
      const t = types.find((x) => x.name === type.value);
      const choices = parentChoices(t, ref);
      parentRow.hidden = !choices;
      if (!choices) return;
      const was = parent.value, q = filter.value.trim().toLowerCase();
      const shown = choices.filter((c) => !q || c.id.toLowerCase().includes(q) || plain(c.title).toLowerCase().includes(q));
      parent.replaceChildren(h('option', { value: '' }, 'None'),
        ...shown.map((c) => h('option', { value: c.id }, `${c.id}  ${plain(c.title)}`)));
      parent.value = shown.some((c) => c.id === was) ? was : '';
    }
    type.addEventListener('change', fill);
    filter.addEventListener('input', fill);
    const ok = h('button', { class: 'btn default', type: 'button', onclick: () => run() }, 'OK');
    const cancel = h('button', { class: 'btn', type: 'button', onclick: () => w.close() }, 'Cancel');
    function show(problem, fix) {
      msg.replaceChildren(icon('error'), h('span', null, problem, fix ? h('span', { class: 'fix' }, ` Fix: ${fix}`) : null));
      msg.hidden = false;
    }
    const busy = (on) => [type, title, filter, parent, ok, cancel].forEach((x) => { x.disabled = on; });
    async function run() {
      if (ok.disabled) return;
      msg.hidden = true;
      busy(true);
      let out;
      try {
        const expect = await seen;
        out = await hub.refine(pid, ref, { expect, into: type.value, title: title.value.trim() || null, parent: parentRow.hidden ? null : parent.value || null });
      } catch (err) { busy(false); show(String(err.message || err), err.fix); return; }
      w.close();
      const id = out.result.id;
      await reloadProject(pid, `${ref} refined into ${id}`, out.entity);
      if (S.pid !== pid) return;
      openItem(id, from?.explorer ? from.el : null);
      showLeft(pid);
      if (out.link_refusal) {
        messageBox({ kind: 'warn', title: `${id} has no ${humanize(S.schema.parent_relation).toLowerCase()}`,
          text: [`${id} was made, but szsdlc refused the link: ${out.link_refusal.problem}`,
            out.link_refusal.fix ? `Fix: ${out.link_refusal.fix}` : null].filter(Boolean) });
      }
    }
    w.body.append(h('div', { class: 'refine' }, msg,
      h('label', { class: 'row', for: type.id }, h('span', null, 'Type:'), type),
      h('label', { class: 'row', for: title.id }, h('span', null, 'Title:'), title),
      parentRow),
    h('div', { class: 'row end' }, ok, cancel));
    w.el.addEventListener('keydown', (e) => { if (e.key === 'Enter' && e.target !== parent && e.target.tagName !== 'SELECT') { e.preventDefault(); run(); } });
    fill();
    trackDraft({ el: title, name: `Refine ${ref}`, dirty: () => title.value !== plain(r.title) || !!parent.value });
    type.focus();
    return w;
  }

  // -------------------------------------------------------------- ✦ refine
  // ✦ marks agentic work, and is the only thing that does: nothing here names an
  // agent. One drafts what an idea should become; the person edits the items, or
  // replies to have them changed; only Apply writes, through szsdlc.
  const ASSIST_TIP = 'Have an agent draft what this becomes, for you to review';
  const canAssist = (r) => !!META.agentic && canRefine(r);
  function assistRefine(r, src) {
    if (!canAssist(r)) return null;
    const pid = S.pid, ref = r.id, types = refineTypes();
    const from = winOf(src) || explorerFor(src);
    const where = META.agents.refine;  // the computer that answers, by the name the viewer was given for it
    let waiting = null;  // the turn being waited for: { abort, timer }
    const w = openWindow({ key: 'assist:' + ref, title: `✦ Refine ${ref}`, icon: typeIcon(typeOf(r)), width: 680, height: 580, status: true, onclose: () => settle() });
    if (w.reused) return w;
    // The draft as the person has it. Kept for this tab, as a text editor's is: a turn is slow to run again.
    const draftKey = `assist:${pid}:${ref}`;
    // `made`: what an Apply made before szsdlc refused a step. From then on the draft is only finished here.
    let d = { session: null, expect: null, items: [], log: [], text: '', made: [] };
    try { d = { ...d, ...JSON.parse(drafts.get(draftKey) || '{}') }; } catch { /* not readable: start afresh */ }
    const keep = () => drafts.set(draftKey, d.items.length || d.log.length || d.text ? JSON.stringify(d) : '');

    const msg = h('div', { class: 'editor-msg', role: 'alert', hidden: true });
    const log = h('div', { class: 'assist-log', role: 'log', 'aria-label': 'What was said' });
    const cards = h('div', { class: 'assist-items' });
    const main = h('div', { class: 'assist-main' }, log, cards);
    const say = h('textarea', { class: 'field', id: uid(), rows: '3', spellcheck: 'true' });
    const sayLabel = h('label', { for: say.id });
    const wait = h('div', { class: 'assist-wait', role: 'status', hidden: true });
    const ask = h('div', { class: 'assist-say' }, sayLabel, say, wait);
    const bSay = h('button', { class: 'btn', type: 'button', onclick: () => turn() });
    const bApply = h('button', { class: 'btn', type: 'button', title: 'Make these items, through szsdlc', onclick: () => apply() }, 'Apply');
    const bCancel = h('button', { class: 'btn', type: 'button', title: 'Cancel (Esc)', onclick: () => w.close() }, 'Cancel');
    w.body.append(h('div', { class: 'assist' }, msg, main, ask,
      h('div', { class: 'row end' }, bSay, bApply, bCancel)));

    function show(problem, fix) {
      msg.replaceChildren(icon('error'), h('span', null, problem, fix ? h('span', { class: 'fix' }, ` Fix: ${fix}`) : null));
      msg.hidden = false;
    }
    function paint() {
      const drafted = d.items.length > 0, on = !!waiting;
      ask.hidden = bSay.hidden = d.made.length > 0;  // an agent would draft what is made already again
      sayLabel.textContent = d.session ? 'Ask for a change, or about it:' : 'What do you want from it? (optional)';
      bSay.textContent = d.session ? '✦ Reply' : '✦ Draft';
      bSay.title = d.session ? 'Send this, with the items as they are now (Ctrl+Enter)' : 'Have it drafted; this changes nothing in the project (Ctrl+Enter)';
      bSay.disabled = on || (!!d.session && !say.value.trim());
      bSay.classList.toggle('default', !drafted);
      bApply.classList.toggle('default', drafted);
      bApply.hidden = !drafted;
      bApply.disabled = on;
      say.disabled = on;
      cards.querySelectorAll('input, select, textarea, button').forEach((x) => { x.disabled = on; });
      w.setStatus([drafted ? `${d.items.length} item${d.items.length === 1 ? '' : 's'} ${d.made.length ? 'left' : 'drafted'}` : 'Nothing drafted yet', d.made.length ? `${d.made.join(', ')} made` : 'Nothing is written yet', `✦ Runs on ${where}`]);
      draftsChanged();
    }
    function paintLog() {
      log.replaceChildren(...(d.log.length ? d.log.map((x) => h('div', { class: x.mine ? 'mine' : 'theirs' },
        h('b', null, x.mine ? 'You' : '✦'), x.mine ? h('div', { class: 'said' }, x.text) : renderMarkdown(x.text, { root: 'sdlc', path: '' })))
        : [h('p', null, `An agent on ${where} reads `, h('b', null, `${ref} ${plain(r.title)}`), ' and drafts the work it should become. You can edit the draft, or ask for changes, before anything is made.')]));
    }
    // One card per item. Its inputs write straight to the draft, so what is on screen is what is sent.
    function paintItems() {
      cards.replaceChildren(...d.items.map(card));
      paint();
    }
    function card(item, i) {
      const t = types.find((x) => x.name === item.type) || types[0];
      const row = (label, field) => { field.id = uid(); return h('label', { class: 'row', for: field.id }, h('span', null, `${label}:`), field); };
      const on = (field, write, ev = 'input') => { field.addEventListener(ev, () => { write(field.value); keep(); }); return field; };
      const type = item.made ? null : on(h('select', { class: 'field' }, types.map((x) => h('option', { value: x.name, selected: x === t || null }, x.label))), (v) => {
        item.type = v;
        // Keep what the new type also has.
        const to = types.find((x) => x.name === v);
        item.fields = Object.fromEntries(Object.entries(item.fields).filter(([k]) => to.fields.some((f) => f.name === k)));
        if (!(parentChoices(to, ref) || []).some((c) => c.id === item.parent)) item.parent = null;
        const fresh = card(item, i);
        el.replaceWith(fresh);
        fresh.querySelector('select').focus();
      }, 'change');
      const title = item.made ? null : on(h('input', { class: 'field', value: item.title }), (v) => { item.title = v; });
      const choices = parentChoices(t, ref);
      const parent = choices && on(h('select', { class: 'field' }, h('option', { value: '' }, 'None'),
        choices.map((c) => h('option', { value: c.id, selected: c.id === item.parent || null }, `${c.id}  ${plain(c.title)}`))), (v) => { item.parent = v || null; }, 'change');
      const tags = on(h('input', { class: 'field', value: item.tags.join(' '), placeholder: 'separated by spaces', autocomplete: 'off', spellcheck: 'false' }),
        (v) => { item.tags = v.split(/[\s,]+/).map((x) => x.replace(/^#/, '')).filter(Boolean); });
      // Only the fields the draft gives a value; the rest are filled in on the item's own page.
      const fields = t.fields.filter((f) => f.name in item.fields).map((f) => {
        const v = item.fields[f.name];
        const options = f.enum ? f.enum.map(String) : f.kind === 'bool' ? ['true', 'false'] : null;
        const field = options ? h('select', { class: 'field' }, options.map((o) => h('option', { value: o, selected: o === v || null }, o)))
          : h('input', { class: 'field', type: f.kind === 'date' ? 'date' : 'text', value: v });
        if (field.value !== v) { field.type = 'text'; field.value = v; }  // a date field shows an impossible one as empty
        return row(humanize(f.name), on(field, (x) => { item.fields[f.name] = x; }, options ? 'change' : 'input'));
      });
      const text = on(h('textarea', { class: 'field assist-source', rows: '12', spellcheck: 'true', 'aria-label': `Text of item ${i + 1}`, hidden: true }), (v) => { item.body = v; });
      text.value = item.body;
      const read = h('div', { class: 'assist-read' });
      const mode = (source) => {
        text.hidden = !source; read.hidden = source;
        bR.setAttribute('aria-pressed', String(!source)); bS.setAttribute('aria-pressed', String(source));
        if (!source) read.replaceChildren(item.body.trim() ? renderMarkdown(item.body, { root: 'sdlc', path: '' }) : h('p', { class: 'muted' }, 'No text'));
      };
      const bR = h('button', { class: 'tbtn', type: 'button', onclick: () => mode(false) }, 'Rendered');
      const bS = h('button', { class: 'tbtn', type: 'button', title: 'Edit the text', onclick: () => { mode(true); text.focus(); } }, 'Source');
      const el = h('section', { class: 'assist-item', 'aria-label': `Item ${i + 1}` },
        h('div', { class: 'row' }, icon(typeIcon(t)), h('b', { class: 'grow' }, item.made ? `${item.made} ${item.title}, to finish` : `Item ${i + 1}${d.items.length > 1 ? ` of ${d.items.length}` : ''}`),
          d.items.length > 1 ? h('button', { class: 'btn small', type: 'button', title: item.made ? `Leave ${item.made} as it is` : 'Leave this item out', onclick: () => { d.items.splice(d.items.indexOf(item), 1); keep(); paintItems(); } }, 'Remove') : null),
        type && row('Type', type), title && row('Title', title), parent ? row(humanize(S.schema.parent_relation), parent) : null, row('Tags', tags), fields,
        h('div', { class: 'row' }, h('span', { class: 'grow' }, 'Text:'), bR, bS), read, text);
      mode(false);
      return el;
    }

    // Stop waiting for a turn, answered or not.
    function settle() {
      if (!waiting) return;
      clearInterval(waiting.timer);
      waiting.abort.abort();
      waiting = null;
      wait.hidden = true;
    }
    async function turn() {
      if (bSay.disabled) return;
      const text = say.value.trim(), session = d.session;
      const mine = { abort: new AbortController() };
      const began = Date.now(), secs = h('span', { 'aria-hidden': 'true' }, '0 s');  // not read out each second
      mine.timer = setInterval(() => { secs.textContent = `${Math.round((Date.now() - began) / 1000)} s`; }, 1000);
      wait.replaceChildren(h('div', { class: 'progress working', 'aria-hidden': 'true' }, h('b')), h('span', { class: 'grow' }, session ? 'Working on it… ' : 'Drafting… ', secs),
        h('button', { class: 'btn small', type: 'button', title: 'Stop the agent. The draft stays as it is', onclick: () => { settle(); paint(); say.focus(); } }, 'Stop'));
      wait.hidden = false;
      waiting = mine;
      msg.hidden = true;
      paint();
      let out = null, failed = null;
      try {
        const draft = d.items.length ? { items: d.items } : null;
        const start = () => hub.assist(pid, ref, 'refine', { note: text || null, draft }, mine.abort.signal);
        out = !session ? await start() : await hub.assistReply(pid, session, { message: text, draft }, mine.abort.signal).catch((err) => {
          if (err.status !== 404) throw err;
          return start();  // the viewer restarted, or let the conversation go: a new one goes on from this draft
        });
      } catch (err) { failed = err; }
      if (waiting !== mine) return;  // stopped, or the window was closed
      settle();
      if (failed) {
        show(String(failed.message || failed), failed.fix);
        paint(); focusSay();
        return;
      }
      d.session = out.session;
      if (text) d.log.push({ mine: true, text });
      if (out.text.trim()) d.log.push({ text: out.text });
      // An answer that only talked leaves the draft, and what it was drafted from, as they are.
      if (out.draft) { d.items = out.draft.items; d.expect = out.expect; }
      say.value = d.text = '';
      keep();
      paintLog();
      paintItems();
      // To the newest exchange: its question, then its answer, then the items.
      const last = [...log.querySelectorAll('.mine')].at(-1);
      main.scrollTop = session && last ? last.offsetTop - log.firstChild.offsetTop : 0;
      focusSay();
    }
    // Back to the message box after a turn, unless the person has gone on to something else meanwhile.
    function focusSay() {
      const at = document.activeElement;
      if (w.el.classList.contains('active') && !w.el.classList.contains('minimized') && (!at || at === document.body || w.el.contains(at))) say.focus();
    }
    async function apply() {
      if (bApply.disabled || bApply.hidden) return;
      msg.hidden = true;
      waiting = { abort: new AbortController() };  // holds every control, and is not stopped: a write is quick
      paint();
      let out;
      try { out = await hub.assistApply(pid, ref, 'refine', { expect: d.expect, draft: { items: d.items } }); } catch (err) {
        waiting = null;
        paint();
        if (err.refusal?.class === 'stale_precondition' && d.made.length) {
          // Nothing left can be drafted again, so going on is the person's to decide.
          const hash = async (id) => (await apiFor(pid).entity(id)).hash;
          d.expect = await hash(ref);
          for (const it of d.items) if (it.made) it.expect = await hash(it.made);
          keep();
          show(`${err.message} Look at what changed, then press Apply again to go on.`);
        } else if (err.refusal?.class === 'stale_precondition') show(`${ref} changed since this was drafted, so nothing was made. Ask for the draft again, and it is made from what ${ref} says now.`);
        else show(String(err.message || err), err.fix);
        return;
      }
      waiting = null;
      const made = [...d.made, ...out.made];
      if (out.left) {  // refused part way: what is not done stays here, to correct and go on with
        d = { ...d, made, expect: out.left.expect, items: out.left.draft.items };
        keep();
        paintItems();
        show(`${made.join(', ')} ${made.length === 1 ? 'was' : 'were'} made. szsdlc refused the next step: ${out.refusal.problem} What is left is below: correct it, and press Apply to go on.`);
        main.scrollTop = 0;
        await reloadProject(pid, `${ref} refined into ${made.join(', ')}`, out.entity);
        return;
      }
      finish();
      await reloadProject(pid, `${ref} refined into ${made.join(', ')}`, out.entity);
      if (S.pid !== pid) return;
      openItem(made[0], from?.explorer ? from.el : null);
      showLeft(pid);
    }

    const realClose = w.close;
    const finish = () => { drafts.set(draftKey, ''); realClose(); };
    w.close = () => {
      if (waiting && !waiting.timer) return;  // applying
      if (!d.items.length && !say.value.trim()) { finish(); return; }
      messageBox({ kind: 'warn', title: `✦ Refine ${ref}`, text: d.made.length ? `Discard what is left? ${d.made.join(', ')} ${d.made.length === 1 ? 'stays' : 'stay'}.` : d.items.length ? 'Discard this draft?' : 'Discard this text?', buttons: [{ label: 'Discard', action: finish }, { label: 'Keep editing', default: true, action: () => w.focus() }] });
    };
    say.addEventListener('input', () => { d.text = say.value; keep(); paint(); });
    w.el.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && (e.ctrlKey || e.metaKey) && e.target === say) { e.preventDefault(); turn(); }
      else if (e.key === 'Escape' && !openMenuEl) { e.preventDefault(); e.stopPropagation(); w.close(); }
    });
    trackDraft({ el: say, name: `✦ Refine ${ref}`, dirty: () => d.items.length > 0 || !!say.value.trim() });
    say.value = d.text;
    paintLog();
    paintItems();
    say.focus();
    return w;
  }

  // ------------------------------------------------------------------- drop
  // Abandon an item, with a reason, through szsdlc drop. Offered wherever the
  // item's workflow declares an abandoned status and its current status has a
  // move there, never by type name; szsdlc makes the move through the same
  // checks as set (so a done or refined item cannot be dropped), and keeps the reason.
  const abandonedStatus = (r) => typeOf(r)?.workflow.statuses.find((s) => s.abandoned)?.name || null;
  function canDrop(r) {
    const to = canEdit() ? abandonedStatus(r) : null;
    if (!to || r.status === to) return false;
    return (stateOf(r)?.to || []).includes(to);
  }
  function dropItem(r, src) {
    if (!canDrop(r)) return null;
    const pid = S.pid, ref = r.id, to = abandonedStatus(r);
    const from = winOf(src) || explorerFor(src);
    // The precondition is the item as it was when the dialog opened, so a change made since is refused.
    const seen = S.api.entity(ref).then((d) => d?.hash);
    const header = h('p', { class: 'drop-what' }, `${ref}  ${plain(r.title)}`, h('br'),
      `Moves it from ${humanize(statusLabel(r) || 'none')} to ${humanize(labelIn(typeOf(r), to))}. Why?`);
    return openTextEditor({
      title: `Drop ${ref}`, icon: 'note', header, required: true, saveLabel: 'Drop',
      placeholder: 'The reason, kept with the item: so the same thought arriving again is recognisable.',
      onSave: async (reason) => {
        const out = await hub.drop(pid, ref, { expect: await seen, reason });
        const notes = out.result.notes || [];
        await reloadProject(pid, `${ref} dropped`, out.entity);
        if (from?.setStatus && S.pid === pid) from.setStatus([`${ref} dropped`, ...notes]);
        showLeft(pid);
      },
    });
  }

  // -------------------------------------------------------------- markdown
  function slugger() {
    const seen = new Map();
    return (text) => {
      let s = text.toLowerCase().trim().replace(/[^\p{L}\p{N}\s-]/gu, '').replace(/\s/g, '-');
      const n = seen.get(s) || 0; seen.set(s, n + 1);
      return n ? `${s}-${n}` : s;
    };
  }
  function entLink(ref, label) {
    const row = S.byKey.get(normId(ref));
    const b = h('button', { class: 'link', type: 'button', 'data-ref': ref, title: row ? `${row.title} (${statusLabel(row) || 'no status'})` : 'Not found in this project',
      onclick: (e) => { e.preventDefault(); openItem(ref, e.currentTarget); } }, label || ref);
    if (!row) b.classList.add('bad');
    return b;
  }
  function linkifyIds(root) {
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
      acceptNode: (n) => n.parentElement.closest('a, pre, button, .fm') ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT,
    });
    const hits = [];
    while (walker.nextNode()) if (/\b[A-Z][A-Z0-9]*-\d+\b/.test(walker.currentNode.nodeValue)) hits.push(walker.currentNode);
    for (const node of hits) {
      const frag = document.createDocumentFragment();
      let last = 0;
      const text = node.nodeValue;
      for (const m of text.matchAll(/\b([A-Z][A-Z0-9]*-\d+)\b/g)) {
        if (!S.byKey.has(normId(m[1]))) continue;
        frag.append(text.slice(last, m.index));
        const a = h('a', { href: '#' + m[1], class: 'ent', title: S.byKey.get(normId(m[1])).title });
        a.textContent = m[1];
        a.addEventListener('click', (e) => { e.preventDefault(); openItem(m[1], e.currentTarget); });
        frag.append(a);
        last = m.index + m[1].length;
      }
      if (last) { frag.append(text.slice(last)); node.replaceWith(frag); }
    }
  }
  function renderMarkdown(md, ctx, { inline = false } = {}) {
    const html = inline ? marked.parseInline(md || '', { gfm: true }) : marked.parse(md || '', { gfm: true });
    const el = h(inline ? 'span' : 'div', { class: inline ? 'md-inline' : 'md' });
    el.innerHTML = DOMPurify.sanitize(html);
    const slug = slugger();
    el.querySelectorAll('h1,h2,h3,h4,h5,h6').forEach((x) => { x.id = 'h-' + slug(x.textContent); });
    el.querySelectorAll('table').forEach((t) => t.replaceWith(h('div', { class: 'tablewrap' }, t.cloneNode(true))));
    el.querySelectorAll('a[href]').forEach((a) => wireLink(a, ctx, el));
    el.querySelectorAll('img[src]').forEach((img) => {
      const src = img.getAttribute('src');
      if (/^(https?:|data:)/i.test(src)) return;
      const p = joinPath(dirname(ctx.path || ''), src);
      const url = p && S.api.raw(ctx.root, p);
      if (url) img.src = url;
    });
    linkifyIds(el);
    return el;
  }
  function wireLink(a, ctx, container) {
    const href = a.getAttribute('href');
    if (/^[a-z][a-z0-9+.-]*:/i.test(href)) { a.target = '_blank'; a.rel = 'noopener noreferrer'; a.title = href; return; }
    if (href.startsWith('#')) {
      a.addEventListener('click', (e) => {
        e.preventDefault();
        container.querySelector('#h-' + CSS.escape(decodeURIComponent(href.slice(1))))?.scrollIntoView({ block: 'start' });
      });
      return;
    }
    const [p] = href.split('#');
    let root = ctx.root, path = joinPath(dirname(ctx.path || ''), decodeURIComponent(p));
    if (path == null) { root = 'assets'; path = decodeURIComponent(p).replace(/^(\.\.\/)+/, ''); }
    a.title = `${WHERE_TIP[rootId(root)] || 'In a project asset root'}: ${path}`;
    a.addEventListener('click', (e) => { e.preventDefault(); openPath(root, path, e.currentTarget); });
  }
  function openPath(root, path, src) {
    const ent = root === 'sdlc' && S.byPath.get(path);
    if (ent && ent.layout !== 'section') return openItem(ent.id, src);
    openDoc(root, path, { fallback: true });
  }

  // ------------------------------------------------------------- listview
  // `ctx(row)` gives a row's data attributes, which say what its context menu is
  // for; by default a row whose id names an item is that item.
  const itemCtx = (r) => (r && r.id && S.byKey.has(normId(r.id)) ? { 'data-ref': r.id } : null);
  function listView({ columns, rows, onOpen, empty = 'This folder is empty.', sortKey = 'listview', ctx = itemCtx }) {
    const box = h('div', { class: 'lv' });
    let sort = null;
    try { sort = JSON.parse(store.get('sort:' + sortKey) || 'null'); } catch { sort = null; }
    function draw() {
      let data = rows.slice();
      if (sort) {
        const col = columns.find((c) => c.key === sort.key);
        if (col) {
          const val = (r) => { const v = col.sort ? col.sort(r) : col.get ? col.get(r) : r[col.key]; return v == null ? '' : v; };
          data.sort((a, b) => { const x = val(a), y = val(b); return (typeof x === 'number' && typeof y === 'number' ? x - y : String(x).localeCompare(String(y), undefined, { numeric: true })) * sort.dir; });
        }
      }
      const thead = h('thead', null, h('tr', null, columns.map((c) => h('th', {
        scope: 'col', 'data-sort': sort && sort.key === c.key ? (sort.dir > 0 ? '▲' : '▼') : null, style: c.width ? { width: c.width } : null,
        onclick: () => { sort = sort && sort.key === c.key ? { key: c.key, dir: -sort.dir } : { key: c.key, dir: 1 }; store.set('sort:' + sortKey, JSON.stringify(sort)); draw(); },
      }, c.label))));
      const tbody = h('tbody', null, data.length ? data.map((r) => {
        const tr = h('tr', { tabindex: '0', ...(ctx(r) || {}) }, columns.map((c) => {
          const v = c.render ? c.render(r) : c.get ? c.get(r) : r[c.key];
          return h('td', { class: c.wrap ? 'wrap' : null, title: typeof v === 'string' ? v : null }, v);
        }));
        tr.addEventListener('click', () => { box.querySelectorAll('tr.sel').forEach((x) => x.classList.remove('sel')); tr.classList.add('sel'); if (matchMedia('(pointer: coarse)').matches) onOpen?.(r); });
        tr.addEventListener('dblclick', () => onOpen?.(r));
        tr.addEventListener('keydown', (e) => {
          if (e.key === 'Enter') onOpen?.(r);
          if (e.key === 'ArrowDown') { tr.nextElementSibling?.focus(); e.preventDefault(); }
          if (e.key === 'ArrowUp') { tr.previousElementSibling?.focus(); e.preventDefault(); }
        });
        return tr;
      }) : h('tr', null, h('td', { class: 'empty', colspan: columns.length }, empty)));
      box.replaceChildren(h('table', null, thead, tbody));
    }
    draw();
    return box;
  }
  const cell = (ic, ...txt) => h('span', { class: 'cell' }, ic ? icon(ic) : null, txt);
  function miniProgress(p) {
    if (!p || !p.total) return h('span', { class: 'muted' }, p ? '0/0' : '');
    return h('span', { class: 'cell', title: `${p.done} of ${p.total} checked in ${basename(p.source)}` },
      h('span', { class: 'progress mini' }, h('b', { style: { width: Math.round(100 * p.done / p.total) + '%' } })), `${p.done}/${p.total}`);
  }
  const COL = {
    id: () => ({ key: 'id', label: 'ID', render: (r) => cell(typeIcon(typeOf(r)), r.id), sort: (r) => `${r.type}-${String(r.id.split('-')[1]).padStart(8, '0')}` }),
    title: () => ({ key: 'title', label: 'Title', get: (r) => String(r.title || '').replace(/`/g, '') }),
    type: () => ({ key: 'type', label: 'Type', get: (r) => typeOf(r).label }),
    status: () => ({ key: 'status', label: 'Status', get: statusLabel, sort: (r) => r.status }),
    progress: () => ({ key: 'progress', label: 'Progress', render: (r) => miniProgress(r.progress), sort: (r) => r.progress && r.progress.total ? r.progress.done / r.progress.total : -1 }),
    children: () => ({ key: 'children', label: 'Children' }),
    parent: () => ({ key: 'parent', label: 'Parent', render: (r) => r.parent ? entLink(r.parent) : '', sort: (r) => r.parent || '' }),
    horizon: () => ({ key: 'horizon', label: 'Horizon', get: (r) => r.placement ? `${r.placement.horizon} #${r.placement.position}` : '', sort: (r) => r.placement ? `${r.placement.roadmap}:${r.placement.horizon}:${String(r.placement.position).padStart(4, '0')}` : '~' }),
    tags: () => ({ key: 'tags', label: 'Tags', get: (r) => (r.tags || []).join(', ') }),
    field: (f) => ({ key: 'f:' + f.name, label: humanize(f.name), render: (r) => fieldCell(f, r.fields[f.name]), sort: (r) => r.fields[f.name] == null ? '' : String(r.fields[f.name]) }),
  };
  function fieldCell(f, v) {
    if (v == null) return '';
    if (f.kind === 'ref') return entLink(v);
    if (Array.isArray(v)) return v.join(', ');
    if (typeof v === 'boolean') return v ? 'Yes' : 'No';
    if (typeof v === 'object') return JSON.stringify(v);
    return String(v);
  }
  // A list szsdlc keeps for itself (reviews): shown on the item, no use as a column.
  const isRecords = (f) => f.managed && f.kind === 'list';
  function typeColumns(t) {
    const cols = [COL.id(), COL.title(), COL.status()];
    if (t.flags.tracks_progress) cols.push(COL.progress());
    if (t.flags.can_parent) cols.push(COL.children());
    if (t.relations_out.includes(S.schema.parent_relation)) cols.push(COL.parent());
    if (t.flags.schedulable) cols.push(COL.horizon());
    for (const f of t.fields) if (!['text', 'map'].includes(f.kind) && !isRecords(f)) cols.push(COL.field(f));
    cols.push(COL.tags());
    return cols;
  }
  const mixedColumns = () => [COL.id(), COL.title(), COL.type(), COL.status(), COL.progress()];

  // -------------------------------------------------------------- explorer
  // The Explorer is the viewer's main window, and there may be many of them.
  // Each keeps its own location, history, tree state and remembered tabs.
  // A location is a node id:
  //   project · type:<PREFIX> · item:<ID> · tags · tag:<name> · roadmap · inbox · owner · docs
  const plain = (t) => String(t || '').replace(/`/g, '').replace(/\*\*/g, '');
  const esc = (t) => String(t ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
  const splitNode = (node) => { const i = node.indexOf(':'); return i < 0 ? [node, ''] : [node.slice(0, i), node.slice(i + 1)]; };
  const childrenOf = (id) => S.children.get(normId(id)) || [];
  let uidN = 0;
  const uid = () => 'u' + (++uidN);

  function explorersHere() { return WM.list.filter((w) => w.explorer && w.pid === S.pid); }
  // Which Explorer a click should drive: the one it happened in, else the frontmost.
  function explorerFor(src) {
    const el = src instanceof Element ? src.closest('.window') : null;
    const w = el && WM.list.find((x) => x.el === el);
    if (w && w.explorer) return w;
    const xs = explorersHere().sort((a, b) => +b.el.style.zIndex - +a.el.style.zIndex);
    return xs.find((x) => !x.el.classList.contains('minimized')) || xs[0] || null;
  }
  function go(node, src, { newWindow = false } = {}) {
    const x = newWindow ? null : explorerFor(src);
    if (x) { x.restore(); x.focus(); x.navigate(node); return x; }
    return openExplorer(node);
  }
  function openItem(ref, src, opts) {
    const row = S.byKey.get(normId(ref));
    if (!row) return missingItem(ref, 'A relation that points at a missing id is a dangling reference; szsdlc validate reports it with a fix.');
    return go('item:' + row.id, src, opts);
  }
  function missingItem(ref, why) {
    return messageBox({ kind: 'warn', title: 'Item not found', text: [`“${ref}” does not name an item in ${S.project.name}.`, why] });
  }
  const openRoadmap = (src) => go('roadmap', src);

  function nodeLabel(node) {
    const [k, v] = splitNode(node);
    if (k === 'project') return S.project.name;
    if (k === 'type') return S.types.get(v)?.plural || v;
    if (k === 'item') return v;
    if (k === 'tag') return '#' + v;
    return { tags: 'Tags', roadmap: 'Roadmap', inbox: 'Inbox', owner: 'Waiting for the owner', docs: 'Views & documents' }[k] || node;
  }
  function nodeIcon(node) {
    const [k, v] = splitNode(node);
    if (k === 'type') return typeIcon(S.types.get(v));
    if (k === 'item') { const r = S.byKey.get(normId(v)); return r ? typeIcon(typeOf(r)) : 'doc'; }
    return { project: 'computer', tags: 'tag', tag: ['folder'], roadmap: 'calendar', inbox: 'inbox', owner: 'person', docs: 'views' }[k] || 'doc';
  }
  function upOf(node) {
    const [k, v] = splitNode(node);
    if (k === 'item') { const r = S.byKey.get(normId(v)); return r && r.parent && S.byKey.has(normId(r.parent)) ? 'item:' + S.byKey.get(normId(r.parent)).id : 'type:' + (r ? r.type : ''); }
    if (k === 'tag') return 'tags';
    return k === 'project' ? null : 'project';
  }
  function defaultPath(node) {
    const [k, v] = splitNode(node);
    if (k === 'project') return '/project';
    if (k === 'item') { const r = S.byKey.get(normId(v)); return `/project/type:${r ? r.type : ''}/item:${v}`; }
    if (k === 'tag') return `/project/tags/tag:${v}`;
    return '/project/' + node;
  }

  const hasOwnerStep = (t) => t.workflow.steps.some((s) => s.holder === 'owner');
  function treeRoots({ hideClosed = false } = {}) {
    const keep = (rows) => (hideClosed ? rows.filter((r) => !isClosed(r)) : rows);
    const itemNodes = (rows, seen) => keep(rows).map((r) => {
      const key = normId(r.id);
      const kids = keep(childrenOf(r.id)).filter((c) => !seen.has(normId(c.id)));
      const next = new Set(seen).add(key);
      return { id: 'item:' + r.id, label: `${r.id}  ${plain(r.title)}`, icon: typeIcon(typeOf(r)), title: `${r.title} (${statusLabel(r) || 'no status'})`,
        kids: kids.length ? () => itemNodes(kids, next) : null };
    });
    const tags = [...S.tags.keys()].sort();
    return [{ id: 'project', label: S.project.name, icon: 'computer', kids: () => [
      ...S.schema.types.map((t) => ({ id: 'type:' + t.prefix, label: t.plural, icon: typeIcon(t), kids: () => itemNodes(rowsOfType(t.prefix), new Set()) })),
      { id: 'roadmap', label: 'Roadmap', icon: 'calendar' },
      S.schema.types.some((t) => t.flags.intake) ? { id: 'inbox', label: 'Inbox', icon: 'inbox' } : null,
      S.schema.types.some(hasOwnerStep) ? { id: 'owner', label: 'Waiting for the owner', icon: 'person' } : null,
      tags.length ? { id: 'tags', label: 'Tags', icon: 'tag', kids: () => tags.map((tg) => ({ id: 'tag:' + tg, label: tg, icon: ['folder'], kids: () => itemNodes(S.tags.get(tg), new Set()) })) } : null,
      { id: 'docs', label: 'Views & documents', icon: 'views' },
    ].filter(Boolean) }];
  }

  function openExplorer(node = 'project') {
    const vw = innerWidth, vh = innerHeight - TASKBAR;
    const w = openWindow({
      title: nodeLabel(node), icon: 'computer', width: Math.min(1180, vw - 104), height: Math.min(760, vh - 10), status: true,
      menu: [
        { label: 'File', items: () => [
          { label: 'New window', icon: 'newwin', action: () => openExplorer(cur) },
          ...(canWrite() ? ['-', { label: unsentHere() ? 'Send changes' : 'Send changes (none unsent)', icon: 'unsent', action: sendChanges },
            { label: 'Findings…', icon: 'warn', action: openFindings },
            canChangeFormat() ? { label: 'Change format…', icon: 'gear', action: () => openMigration({ pick: true }) } : null].filter(Boolean) : []),
          '-', { head: 'Switch project' }, ...projectMenuItems(),
          '-', { label: 'Close', action: () => w.close() }] },
        { label: 'View', items: () => [
          { label: 'Back', disabled: !back.length, action: goBack }, { label: 'Forward', disabled: !fwd.length, action: goFwd },
          { label: 'Up one level', disabled: !canUp(), action: goUp }, '-',
          ...(SNAP ? [] : [{ label: 'Refresh (F5)', action: () => refreshProject() }]),
          { label: (w.hideClosed ? '● ' : ' ') + 'Hide closed', action: () => setHideClosed(!w.hideClosed) }, '-',
          { label: 'Roadmap', icon: 'calendar', action: () => navigate('roadmap') },
          ...S.schema.types.map((t) => ({ label: t.plural, icon: typeIcon(t), action: () => navigate('type:' + t.prefix) })),
          '-', { label: 'Display settings…', icon: 'gear', action: openDisplay }] },
        { label: 'Help', items: () => [{ label: 'About szsdlc Viewer', icon: 'help', action: openAbout }] },
      ],
    });
    w.explorer = true;
    w.tabFor = new Map();
    w.typed = new Map();  // text typed in its item pages and not saved (keepTyped)
    w.saving = new Set();  // the ones of those being saved now
    // The key keeps its original name so a saved setting survives the rename.
    w.hideClosed = store.get('hideDone') === '1';
    let cur = null, selPath = null;
    const back = [], fwd = [];
    const expanded = new Set(['/project']);

    const tb = (ic, label, fn) => h('button', { class: 'tbtn icon', type: 'button', title: label, 'aria-label': label, onclick: fn }, icon(ic));
    const bBack = tb('back', 'Back', () => goBack()), bFwd = tb('fwd', 'Forward', () => goFwd()), bUp = tb('up', 'Up one level', () => goUp());
    // A snapshot has nothing to refresh from, so it gets no button (as it gets no menu entry).
    const bRefresh = SNAP ? null : tb('refresh', 'Refresh (F5)', () => refreshProject());
    if (bRefresh) { bRefresh.disabled = scheduler ? scheduler.buttonDisabled() : false; w.refreshBtn = bRefresh; paintRefresh(w); bRefresh.addEventListener('pointerenter', () => paintRefresh(w)); }
    // The other half of a split button, as in Grafana: how often to refresh by itself.
    const bInterval = SNAP ? null : h('button', { class: 'tbtn interval', type: 'button', 'aria-haspopup': 'menu', 'aria-expanded': 'false',
      onclick: (e) => { e.stopPropagation(); if (openMenuEl?.anchor === bInterval) closeMenus(); else popMenu(bInterval, intervalMenu()); } });
    if (bInterval) { w.intervalBtn = bInterval; paintInterval(bInterval); }
    const crumbs = h('div', { class: 'field crumbbar', role: 'navigation', 'aria-label': 'Address' });
    const search = h('input', { class: 'field', id: uid(), type: 'search', placeholder: 'Find in folder', 'aria-label': 'Find in this folder', style: { width: '140px', flex: 'none' } });
    const hideId = uid();
    const hideBox = h('input', { type: 'checkbox', id: hideId, checked: w.hideClosed || null, onchange: () => setHideClosed(hideBox.checked) });
    const tree = h('div', { class: 'tree', role: 'tree', 'aria-label': 'Folders' });
    const splitter = h('div', { class: 'splitter', role: 'separator', 'aria-orientation': 'vertical', 'aria-label': 'Resize folders pane', tabindex: '0' });
    const strip = h('div', { class: 'stuck-at' });
    const pane = h('div', { class: 'pane' });
    const split = h('div', { class: 'split' }, tree, splitter, pane);
    const foldersBtn = h('button', { class: 'tbtn only-phone', type: 'button', onclick: () => split.classList.toggle('show-tree') }, 'Folders');
    w.body.append(h('div', { class: 'toolbar' }, bBack, bFwd, bUp, h('span', { class: 'btn-group', role: 'group', 'aria-label': 'Refresh' }, bRefresh, bInterval), h('span', { class: 'tsep' }), crumbs, search,
      h('label', { class: 'tbtn check-tb', for: hideId, title: 'Hide closed items (any terminal status: done, dropped, …) everywhere in this window' }, hideBox, 'Hide closed'), foldersBtn), strip, split);

    // The folders pane is resizable; its width is remembered per browser.
    const savedW = +store.get('treeWidth');
    if (savedW) tree.style.width = savedW + 'px';
    drag(splitter, tree, (dx, dy, start) => {
      const max = Math.max(160, split.clientWidth * 0.6);
      tree.style.width = Math.max(120, Math.min(max, start.w + dx)) + 'px';
      store.set('treeWidth', String(tree.offsetWidth));
    });
    splitter.addEventListener('keydown', (e) => {
      if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return;
      tree.style.width = Math.max(120, tree.offsetWidth + (e.key === 'ArrowLeft' ? -16 : 16)) + 'px';
      store.set('treeWidth', String(tree.offsetWidth)); e.preventDefault();
    });

    function setHideClosed(on) {
      w.hideClosed = on; hideBox.checked = on; store.set('hideDone', on ? '1' : '0'); // original key; see above
      drawTree(); drawPane();
    }
    const roots = () => treeRoots({ hideClosed: w.hideClosed });
    // The tree nodes under a path ("/project/type:EPIC/item:EPIC-0007"), or null.
    function nodeAt(path) {
      let nodes = roots(), found = null;
      for (const seg of path.split('/').filter(Boolean)) {
        found = nodes.find((n) => n.id === seg);
        if (!found) return null;
        nodes = found.kids ? found.kids() : [];
      }
      return found ? { node: found, kids: nodes } : null;
    }

    function toggle(path, force) {
      if (force === true || (force == null && !expanded.has(path))) expanded.add(path); else expanded.delete(path);
      drawTree();
    }
    function drawTree() {
      const build = (nodes, parent) => h('ul', { role: 'group' }, nodes.map((n) => {
        const path = parent + '/' + n.id;
        const open = expanded.has(path);
        const tw = h('span', { class: 'tw' + (n.kids ? '' : ' none'), 'aria-hidden': 'true' }, n.kids ? (open ? '−' : '+') : '');
        const btn = h('button', {
          class: 'node' + (path === selPath ? ' sel' : ''), type: 'button', role: 'treeitem', title: n.title || null,
          'data-node': n.id, 'data-path': path, 'data-kids': n.kids ? '1' : null,
          'aria-expanded': n.kids ? String(open) : null, 'aria-selected': String(path === selPath),
          onclick: (e) => { if (e.target === tw) toggle(path); else navigate(n.id, { path }); },
          ondblclick: (e) => { if (n.kids && e.target !== tw) toggle(path); },
        }, tw, icon(n.icon), h('span', { class: 'lbl' }, n.label));
        return h('li', null, btn, n.kids && open ? build(n.kids(), path) : null);
      }));
      tree.replaceChildren(build(roots(), ''));
      tree.querySelector('.node.sel')?.scrollIntoView({ block: 'nearest' });
    }

    // Where in the tree a navigation lands. An item opened from inside a
    // folder or a parent stays under it; an ancestor on the current path is
    // found on that path; anything else goes to its own type folder.
    function contextualPath(node) {
      const segs = (selPath || '').split('/').filter(Boolean);
      const at = segs.indexOf(node);
      if (at >= 0) return '/' + segs.slice(0, at + 1).join('/');
      const [k, v] = splitNode(node);
      if (k === 'item' && cur) {
        const r = S.byKey.get(normId(v));
        const [ck, cv] = splitNode(cur);
        const inside = r && ((ck === 'item' && normId(r.parent) === normId(cv)) || (ck === 'type' && r.type === cv)
          || (ck === 'tag' && (r.tags || []).includes(cv)) || ['inbox', 'owner', 'roadmap'].includes(ck));
        if (inside) return selPath + '/' + node;
      }
      return defaultPath(node);
    }
    function navigate(node, { path, push = true } = {}) {
      if (push && cur && (cur !== node || (path && path !== selPath))) { back.push({ node: cur, path: selPath }); fwd.length = 0; }
      const nextPath = path || contextualPath(node);
      cur = node;
      selPath = nextPath;
      const parts = selPath.split('/').filter(Boolean);
      for (let i = 1; i < parts.length; i++) expanded.add('/' + parts.slice(0, i).join('/'));
      split.classList.remove('show-tree');
      search.value = '';
      drawTree(); drawPane();
    }
    const canUp = () => selPath && selPath.split('/').filter(Boolean).length > 1;
    function goBack() { if (!back.length) return; fwd.push({ node: cur, path: selPath }); const b = back.pop(); navigate(b.node, { path: b.path, push: false }); }
    function goFwd() { if (!fwd.length) return; back.push({ node: cur, path: selPath }); const f = fwd.pop(); navigate(f.node, { path: f.path, push: false }); }
    // Up follows the address bar: one segment back along the path you came by.
    function goUp() {
      const segs = selPath.split('/').filter(Boolean);
      if (segs.length > 1) navigate(segs.at(-2), { path: '/' + segs.slice(0, -1).join('/') });
    }

    // ---- the address bar: a breadcrumb, or a typed path ----
    const crumbLabel = (seg) => { const [k, v] = splitNode(seg); return k === 'item' ? v : nodeLabel(seg); };
    const pathText = () => S.project.name + ':\\' + selPath.split('/').filter(Boolean).slice(1).map(crumbLabel).join('\\');
    function drawCrumbs() {
      const segs = selPath.split('/').filter(Boolean);
      const parts = [icon(nodeIcon(cur))];
      const chev = (items, label) => h('button', { class: 'chev', type: 'button', 'aria-label': label, title: label,
        onclick: (e) => { e.stopPropagation(); if (openMenuEl?.anchor === e.currentTarget) closeMenus(); else popMenu(e.currentTarget, items(), { scroll: true }); } }, '›');
      segs.forEach((seg, i) => {
        const path = '/' + segs.slice(0, i + 1).join('/');
        parts.push(h('button', { class: 'crumb' + (i === segs.length - 1 ? ' last' : ''), type: 'button', title: nodeLabel(seg),
          'data-node': seg, 'data-path': path, 'data-text': S.project.name + ':\\' + segs.slice(1, i + 1).map(crumbLabel).join('\\'),
          onclick: (e) => { e.stopPropagation(); navigate(seg, { path }); } }, i === 0 ? S.project.name : crumbLabel(seg)));
        const here = nodeAt(path);
        if (here && here.node.kids) parts.push(chev(() => (nodeAt(path)?.kids || []).map((k) => ({
          label: (segs[i + 1] === k.id ? '● ' : ' ') + k.label, icon: k.icon, action: () => navigate(k.id, { path: path + '/' + k.id }),
        })), `Go to an item inside ${nodeLabel(seg)}`));
      });
      parts.push(h('span', { class: 'crumb-fill', title: 'Click to type a path' }));
      crumbs.replaceChildren(...parts);
      crumbs.scrollLeft = crumbs.scrollWidth;
    }
    function editCrumbs() {
      const input = h('input', { class: 'crumb-edit', type: 'text', id: uid(), 'aria-label': 'Path', spellcheck: 'false', value: pathText() });
      crumbs.replaceChildren(icon(nodeIcon(cur)), input);
      input.focus(); input.select();
      let done = false;
      const finish = (go) => { if (done) return; done = true; if (go) goToText(input.value); else drawCrumbs(); };
      input.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); finish(true); } if (e.key === 'Escape') { e.preventDefault(); finish(false); } });
      input.addEventListener('blur', () => finish(false));
    }
    crumbs.addEventListener('click', (e) => { if (e.target === crumbs || e.target.classList.contains('crumb-fill')) editCrumbs(); });
    // Accepts "szsdlc:\Epics\EPIC-0007\WI-0029", "Epics/EPIC-7", or just "wi-29".
    function goToText(text) {
      const t = text.trim();
      const direct = normId(t);
      if (direct && S.byKey.has(direct)) return navigate('item:' + S.byKey.get(direct).id);
      let parts = t.split(/[\\/]+/).filter(Boolean);
      if (parts.length && (parts[0].replace(/:$/, '').toLowerCase() === S.project.name.toLowerCase() || /:$/.test(parts[0]))) parts = parts.slice(1);
      let path = '/project', nodes = roots()[0].kids(), node = 'project';
      for (const part of parts) {
        const p = part.toLowerCase(), pid = normId(part);
        const hit = nodes.find((n) => {
          const [k, v] = splitNode(n.id);
          return n.id.toLowerCase() === p || crumbLabel(n.id).toLowerCase() === p || n.label.toLowerCase() === p
            || (k === 'type' && v.toLowerCase() === p) || (k === 'tag' && '#' + v.toLowerCase() === p) || (k === 'item' && pid && normId(v) === pid);
        });
        if (!hit) { drawCrumbs(); return messageBox({ kind: 'warn', title: 'Address', text: [`Cannot find “${part}” in ${nodeLabel(node)}.`, 'Type a folder or item name from the path, or just an item ID such as WI-0029.'] }); }
        node = hit.id; path += '/' + hit.id; nodes = hit.kids ? hit.kids() : [];
      }
      navigate(node, { path });
    }

    function drawPane() {
      const [k, v] = splitNode(cur);
      w.setTitle(nodeLabel(cur));
      drawCrumbs();
      bBack.disabled = !back.length; bFwd.disabled = !fwd.length; bUp.disabled = !canUp();
      search.hidden = k === 'item';
      let status = '';
      if (k === 'item') {
        const row = S.byKey.get(normId(v));
        if (!row) { pane.replaceChildren(h('div', { class: 'item-page' }, h('p', { class: 'muted pad' }, `${v} is not in this project.`), typedLeft(w, v))); return; }
        setHash(row.id);
        const shown = pane.querySelector(':scope > .item-page');
        const page = itemPage(row, w, shown?.dataset.item === row.id ? shown : undefined);
        if (page !== shown) pane.replaceChildren(page);
        status = `${row.id} · ${typeOf(row).label} · ${row.path}`;
      } else {
        const c = folderContent(k, v);
        pane.replaceChildren(c.el);
        status = c.status;
      }
      w.setStatus([status, S.schema.source !== 'inferred' ? `Read by szsdlc ${S.schema.szsdlc_version || ''}` : 'Schema: inferred from files', `Backend: ${S.project.backend.kind}`]);
    }
    function folderContent(k, v) {
      const q = search.value.trim().toLowerCase();
      const match = (r) => !q || `${r.id} ${r.title} ${r.status} ${statusLabel(r)} ${(r.tags || []).join(' ')}`.toLowerCase().includes(q);
      const visible = (rows) => rows.filter(match).filter((r) => !(w.hideClosed && isClosed(r)));
      const hiddenBy = (all) => (w.hideClosed ? all.filter(match).filter(isClosed).length : 0);
      const hiddenNote = (all) => { const n = hiddenBy(all); return n ? ` (${n} closed hidden)` : ''; };
      // In place of a list that only the search emptied; undefined leaves the list's own words.
      const noMatch = (all, what) => (q && all.length ? h('div', { class: 'no-match' }, h('p', null, `No ${what} match '${search.value.trim()}'.`),
        h('button', { class: 'btn', type: 'button', onclick: () => { search.value = ''; drawPane(); search.focus(); } }, 'Clear')) : undefined);
      const coll = (all, opts) => collectionView(visible(all), { host: w, noMatch: noMatch(all, hiddenBy(all) ? 'open items' : 'items'), ...opts });
      if (k === 'project') {
        const flags = (t) => Object.entries(t.flags).filter(([, x]) => x).map(([f]) => humanize(f)).join(', ');
        return {
          el: listView({ rows: S.schema.types.filter((t) => !q || `${t.plural} ${t.prefix}`.toLowerCase().includes(q)), sortKey: 'project', empty: noMatch(S.schema.types, 'types'), onOpen: (t) => navigate('type:' + t.prefix), ctx: (t) => ({ 'data-node': 'type:' + t.prefix }),
            columns: [
              { key: 'plural', label: 'Name', render: (t) => cell(typeIcon(t), t.plural) },
              { key: 'prefix', label: 'Prefix' }, { key: 'count', label: 'Items' },
              { key: 'layouts', label: 'Layout', get: (t) => t.layouts.join(', ') },
              { key: 'traits', label: 'Traits', get: flags },
              { key: 'statuses', label: 'Statuses in use', get: (t) => t.workflow.steps.map((s) => s.name).join(', ') },
            ] }),
          status: `${counted(S.schema.types.length, 'type')}, ${counted(S.rows.length, 'item')}`,
        };
      }
      if (k === 'type') {
        const t = S.types.get(v), all = rowsOfType(v), rows = visible(all);
        return { el: coll(all, { key: 'type:' + v, columns: typeColumns(t), defaultView: t.flags.actionable ? 'board' : 'details', action: captureAction('type:' + v) }), status: counted(rows.length, 'item') + hiddenNote(all) };
      }
      if (k === 'tags') {
        const rows = [...S.tags.entries()].map(([tag, rs]) => ({ tag, count: rs.length, types: [...new Set(rs.map((r) => typeOf(r).plural))].join(', ') })).filter((r) => !q || r.tag.includes(q));
        return { el: listView({ rows, sortKey: 'tags', empty: noMatch([...S.tags], 'tags'), onOpen: (r) => navigate('tag:' + r.tag), ctx: (r) => ({ 'data-node': 'tag:' + r.tag }),
          columns: [{ key: 'tag', label: 'Tag', render: (r) => cell(['folder'], r.tag) }, { key: 'count', label: 'Items' }, { key: 'types', label: 'Types' }] }), status: counted(rows.length, 'tag') };
      }
      if (k === 'tag') {
        const all = S.tags.get(v) || [], rows = visible(all);
        return { el: coll(all, { key: 'tag' }), status: `${counted(rows.length, 'item')} tagged ${v}${hiddenNote(all)}` };
      }
      if (k === 'inbox') {
        const types = S.schema.types.filter((t) => t.flags.intake);
        const all = S.rows.filter((r) => types.some((t) => t.prefix === r.type)), rows = visible(all);
        return { el: coll(all, { key: 'inbox', columns: types.length === 1 ? typeColumns(types[0]) : null, action: captureAction('inbox') }), status: counted(rows.length, 'captured thought') + hiddenNote(all) };
      }
      if (k === 'owner') {
        const all = S.rows.filter((r) => stepIn(typeOf(r), stateOf(r)?.step)?.holder === 'owner'), rows = visible(all);
        return { el: coll(all, { key: 'owner' }), status: `${counted(rows.length, 'item')} waiting for the owner${hiddenNote(all)}` };
      }
      if (k === 'roadmap') {
        // The roadmap is the schedulable items, viewed by default as a board grouped by horizon.
        const all = S.rows.filter((r) => typeOf(r).flags.schedulable || r.placement);
        const el = h('div', { class: 'pane' },
          S.roadmaps.length ? null : h('p', { class: 'muted' }, 'This project has no roadmap yet. szsdlc schedule places the first item.'),
          coll(all, { key: 'roadmap', defaultView: 'board', defaultGroup: 'horizon' }));
        return { el, status: S.roadmaps.length ? `Placement lives in ${S.roadmaps.map((r) => r.path).join(', ')} and nowhere else; szsdlc schedule writes it.` : 'No roadmap' };
      }
      if (k === 'docs') {
        const rows = S.docs.filter((d) => !q || `${d.title} ${d.path}`.toLowerCase().includes(q));
        return { el: listView({ rows, sortKey: 'docs', empty: noMatch(S.docs, 'documents'), onOpen: (d) => openDoc(d.root, d.path), ctx: (d) => ({ 'data-doc-root': d.root, 'data-doc-path': d.path }),
          columns: [{ key: 'title', label: 'Name', render: (d) => cell(d.generated ? 'views' : 'doc', d.title) }, { key: 'path', label: 'File' }, { key: 'generated', label: 'Kind', get: (d) => d.generated ? 'Generated view' : 'Document' }] }),
          status: `${counted(rows.length, 'document')}; generated views are rendered by szsdlc, never edited by hand` };
      }
      return { el: h('div'), status: '' };
    }
    search.addEventListener('input', drawPane);
    w.navigate = (n) => navigate(n);
    w.navigateTo = (n, path) => navigate(n, { path });
    w.isExpanded = (path) => expanded.has(path);
    w.toggleNode = (path) => toggle(path);
    // After a refresh: the project's data was reloaded, so draw again in place.
    w.redraw = () => { strip.replaceChildren(...[stuckStrip()].filter(Boolean)); drawTree(); drawPane(); };  // keeps each item's chosen tab
    strip.replaceChildren(...[stuckStrip()].filter(Boolean));
    navigate(node, { push: false });
    return w;
  }

  // -------------------------------------------------------------- item page
  // An item is shown as a page, not a property sheet. Its tabs follow traits:
  // children for a parent, a checklist for the progress artifact, one tab per
  // Markdown artifact, a relations graph, and the documents list.
  const FLAG_LABELS = {
    intake: 'Accepts typeless capture (intake)', actionable: 'Shows in the next-up queue (actionable)',
    tracks_progress: 'Tracks progress from checkboxes', can_parent: 'Can be a parent',
    persistent: 'Never archived (persistent)', schedulable: 'Can be placed on a roadmap',
  };
  function check(state, label, title) {
    const cls = state === true ? 'on' : state == null ? 'unknown' : '';
    return h('span', { class: `check ${cls}${state === false ? ' dim' : ''}`, title: title || null, role: 'img', 'aria-label': `${label}: ${state == null ? 'unknown' : state ? 'yes' : 'no'}` }, h('i'), label);
  }
  function fieldValue(f, v, ctx) {
    if (v == null || v === '' || (Array.isArray(v) && !v.length)) return h('span', { class: 'muted' }, '(not set)');
    if (f.kind === 'ref' || (typeof v === 'string' && S.byKey.has(normId(v)))) return entLink(v);
    if (Array.isArray(v)) return h('span', { class: 'chips' }, v.map((x) => typeof x === 'string' && S.byKey.has(normId(x)) ? entLink(x) : h('span', { class: 'chip' }, typeof x === 'object' ? JSON.stringify(x) : String(x))));
    if (typeof v === 'string' && /^https?:\/\//.test(v)) return h('a', { href: v, target: '_blank', rel: 'noopener noreferrer' }, v);
    if (typeof v === 'boolean') return check(v, v ? 'Yes' : 'No');
    if (typeof v === 'object') return h('code', null, JSON.stringify(v));
    if (f.kind === 'text') return renderMarkdown(String(v), ctx, { inline: true });
    return String(v);
  }
  function tabbed(tabs, initial, onSelect) {
    const sheet = h('div', { class: 'sheet', role: 'tabpanel' });
    const bar = h('div', { class: 'tabs', role: 'tablist' });
    const cache = new Map();
    const select = (id) => {
      const tab = tabs.find((x) => x.id === id) || tabs[0];
      bar.querySelectorAll('.tab').forEach((b) => b.setAttribute('aria-selected', String(b.dataset.id === tab.id)));
      if (!cache.has(tab.id)) cache.set(tab.id, tab.render());
      sheet.replaceChildren(cache.get(tab.id));
      onSelect?.(tab.id);
    };
    tabs.forEach((t) => bar.append(h('button', { class: 'tab', type: 'button', role: 'tab', 'data-id': t.id, onclick: () => select(t.id) }, t.label)));
    const wrap = h('div', { class: 'tabbed' }, bar, sheet);
    wrap.select = select;
    select(initial);
    return wrap;
  }
  function workflowStrip(t, status) {
    const sts = t.workflow.statuses;
    if (!sts.length) return null;
    const ordered = t.workflow.ordered;
    const guessed = sts.some((s) => s.source === 'guessed');
    return h('div', { class: 'wf', title: guessed ? 'Each state declares `terminal` in szsdlc config. This prototype cannot read szsdlc’s built-in defaults, so states it could not see are guessed from their names.' : 'Workflow, as config declares it' },
      t.workflow.steps.map((step, i) => {
        // A flat status is a step of one. With phases, the box stands for them all.
        const of = sts.filter((s) => s.step === step.name), on = of.find((s) => s.name === status), last = of.at(-1);
        const phased = !!step.phases.length, check = phased ? 'Finishing' : 'Entering';
        const needs = phased && last.phase !== 'finished' ? last.leaving : last;
        return [i && ordered ? h('span', { class: 'wf-arrow', 'aria-hidden': 'true' }, '›') : null,
          h('span', { class: 'wf-step' + (on ? ' on' : '') + (last.terminal ? ' terminal' : ''), title: [
            of.some((s) => s.name === t.workflow.initial) ? 'Initial state' : null, last.terminal ? (last.abandoned ? 'Terminal (abandoned)' : 'Terminal') : null,
            phased ? `Phases: ${of.map((s) => s.label).join(', ')}` : null,
            needs.requires_artifact.length ? `${check} needs ${needs.requires_artifact.join(', ')}` : null,
            needs.requires_tasks_complete ? `${check} needs every task checked` : null,
            step.to.length ? `Next: ${step.to.join(', ')}` : null, step.description || null].filter(Boolean).join('\n') || null }, on ? on.label : step.name)];
      }),
      guessed ? h('span', { class: 'muted wf-note' }, '(guessed: defaults not readable)') : null);
  }

  // With `root`, that page of the same item is drawn again. It stays as it is
  // until the item has been read, so nothing typed meanwhile is lost.
  function itemPage(row, host, root = h('div', { class: 'item-page', 'data-item': row.id }, h('p', { class: 'muted pad' }, `Reading ${row.id}…`))) {
    const t = typeOf(row);
    const key = normId(row.id);
    const turn = root.turn = {};
    const pid = S.pid;
    // Right after an edit the server already sent the item as it is now.
    const pre = S.prefetched.get(key);
    (pre ? Promise.resolve(pre) : S.api.entity(row.id)).then((d) => {
      if (!root.isConnected || root.turn !== turn || S.pid !== pid) return;
      if (!d) { root.replaceChildren(h('p', { class: 'bad pad' }, `Could not read ${row.id}.`), typedLeft(host, row.id)); return; }
      const ctx = { root: 'sdlc', path: d.path };
      const kids = childrenOf(row.id);
      const tabs = [];
      const overview = { id: 'overview', label: 'Overview', render: () => overviewTab(d, t, ctx, host) };
      const children = t.flags.can_parent || kids.length ? { id: 'children', label: `Children (${kids.length})`, render: () => childrenTab(kids, host) } : null;
      // A parent opens on its children; its own content is one tab away.
      if (children && kids.length) tabs.push(children, overview); else tabs.push(overview, ...(children ? [children] : []));
      const arts = d.documents.filter((x) => x.kind === 'artifact' && /\.(md|markdown)$/i.test(x.path))
        .sort((a, b) => (d.progress && b.path === d.progress.source) - (d.progress && a.path === d.progress.source) || a.path.localeCompare(b.path));
      for (const a of arts) {
        const name = humanize(basename(a.path).replace(/\.(md|markdown)$/i, ''));
        const isChecklist = d.progress && d.progress.source === a.path;
        tabs.push({ id: 'art:' + basename(a.path), label: isChecklist ? `${name} ${d.progress.done}/${d.progress.total}` : name,
          render: () => isChecklist ? checklistTab(a.path, host) : artifactTab(a.path) });
      }
      tabs.push({ id: 'relations', label: `Relations (${d.relations.length})`, render: () => relationsTab(row, host) });
      tabs.push({ id: 'documents', label: `Documents (${d.documents.length})`, render: () => documentsTab(d) });
      const refocus = holdFocus(host, row.id);
      root.replaceChildren(itemHeader(row, d, t, host), typedLeft(host, row.id, (e) => typedFits(e, d, t)), findingStrip(row) || '',
        tabbed(tabs, host?.tabFor?.get(key), (id) => host?.tabFor?.set(key, id)));
      refocus();
      draftsChanged();
    });
    return root;
  }
  function itemHeader(row, d, t, host) {
    // The address bar is the one trail. Here, only what this is and its parent,
    // in the word the project has for it.
    const up = d.parent && S.byKey.get(normId(d.parent));
    const ident = h('div', { class: 'item-id' }, h('b', null, row.id),
      d.parent ? h('span', { class: 'item-parent' }, h('span', { class: 'muted' }, humanize(S.schema.parent_relation)),
        entLink(up ? up.id : d.parent, up ? `${up.id} ${plain(up.title)}` : null)) : null);
    const meta = h('div', { class: 'meta' },
      statusControl(d, t),
      d.progress ? miniProgress(d.progress) : null,
      d.placement ? h('button', { class: 'chip', type: 'button', title: `Position ${d.placement.position} on ${d.placement.roadmap}`, onclick: (e) => openRoadmap(e.currentTarget) }, icon('calendar'), ` ${humanize(d.placement.horizon)} #${d.placement.position}`) : null,
      tagChips(d, host));
    return h('header', { class: 'item-head' },
      icon(typeIcon(t), 32),
      h('div', { class: 'grow', style: { minWidth: 0 } }, ident,
        h('h2', null, renderMarkdown(d.title, { root: 'sdlc', path: d.path }, { inline: true })),
        meta, workflowStrip(t, d.status)),
      h('div', { class: 'head-actions' },
        canRefine(row) ? h('button', { class: 'btn', type: 'button', title: 'Turn this into work: szsdlc refine', onclick: (e) => refineIdea(row, e.currentTarget) }, 'Refine…') : null,
        canAssist(row) ? h('button', { class: 'btn', type: 'button', title: ASSIST_TIP, onclick: (e) => assistRefine(row, e.currentTarget) }, '✦ Refine…') : null,
        canDrop(row) ? h('button', { class: 'btn', type: 'button', title: `Abandon this, with a reason: szsdlc drop (to ${abandonedStatus(row)})`, onclick: (e) => dropItem(row, e.currentTarget) }, 'Drop…') : null,
        h('button', { class: 'btn', type: 'button', title: 'Open this item in a new Explorer window', onclick: () => openItem(row.id, null, { newWindow: true }) }, icon('newwin'), ' New window')));
  }
  function overviewTab(d, t, ctx, host) {
    const parentRel = S.schema.parent_relation;
    const details = h('fieldset', null, h('legend', null, 'Details'), h('dl', { class: 'kv' },
      h('dt', null, 'Type'), h('dd', null, `${t.label} (${t.prefix})`),
      h('dt', null, 'Status'), h('dd', null, d.status ? withStored(labelIn(t, d.status), d.status) : h('span', { class: 'muted' }, '(none)')),
      h('dt', null, 'Layout'), h('dd', null, humanize(d.layout)),
      h('dt', null, 'File'), h('dd', null, h('button', { class: 'link', type: 'button', title: d.path, onclick: () => openDoc('sdlc', d.path) }, basename(d.path))),
      t.relations_out.includes(parentRel) || d.parent ? [h('dt', null, humanize(parentRel)), h('dd', null, d.parent ? entLink(d.parent) : h('span', { class: 'muted' }, '(none)'))] : null,
      t.flags.schedulable ? [h('dt', null, 'Roadmap'), h('dd', null, d.placement ? `${humanize(d.placement.horizon)} #${d.placement.position}` : h('span', { class: 'muted' }, 'Not scheduled'))] : null));
    const own = t.fields.filter((f) => !f.managed);  // the rest have boxes of their own
    const fields = own.length ? h('fieldset', null, h('legend', null, 'Fields'),
      h('dl', { class: 'kv' }, own.map((f) => [h('dt', null, humanize(f.name)), fieldCellEditable(f, d, ctx, host)]))) : null;
    const byKind = new Map();
    for (const r of d.relations) { const k = r.direction === 'out' ? `→ ${humanize(r.kind)}` : `← ${humanize(r.inverse || r.kind + ' (from)')}`; if (!byKind.has(k)) byKind.set(k, []); byKind.get(k).push(r.id); }
    const links = h('fieldset', null, h('legend', null, 'Connections'), byKind.size
      ? h('dl', { class: 'kv' }, [...byKind].map(([k, ids]) => [h('dt', null, k), h('dd', null, h('span', { class: 'chips' }, ids.map((x) => entLink(x))))]))
      : h('span', { class: 'muted' }, 'No relations.'));
    const decl = t.derived || [];
    const derivedVal = (dd, v) => {
      if (v == null) return h('span', { class: 'muted' }, '—');
      if (typeof v === 'boolean') return check(v, v ? 'Yes' : 'No');
      if (Array.isArray(v)) return v.length ? h('span', { class: 'chips' }, v.map((x) => entLink(x))) : h('span', { class: 'muted' }, 'none');
      if (typeof v === 'object' && 'children' in v) {
        const pct = v.children ? Math.round(100 * v.terminal / v.children) : 0;
        return h('span', { class: 'cell', title: v.tasks ? `${v.tasks.done}/${v.tasks.total} tasks across children` : null },
          h('span', { class: 'progress mini' }, h('b', { style: { width: pct + '%' } })), `${v.terminal}/${v.children} children done`);
      }
      return typeof v === 'object' ? h('code', null, JSON.stringify(v)) : String(v);
    };
    const derived = decl.length ? h('fieldset', null, h('legend', null, 'Derived'),
      h('dl', { class: 'kv' }, decl.map((dd) => [h('dt', { title: dd.description || `${dd.kind} over ${dd.relation}` }, humanize(dd.name)), h('dd', null, derivedVal(dd, (d.derived || {})[dd.name]))])),
      h('p', { class: 'muted', style: { margin: '6px 0 0' } }, 'Computed from the relation graph by szsdlc; never stored.')) : null;
    const traits = h('details', { class: 'traits' }, h('summary', null, `What ${withArticle(t.label.toLowerCase())} can do`),
      h('div', { class: 'trait-list' }, Object.keys(FLAG_LABELS).map((k) => check(t.flags[k], FLAG_LABELS[k], t.flag_source?.[k]))));
    const aside = h('aside', { class: 'facts' }, details, assignmentBox(d, t), reviewBox(d, t), derived, fields, links, traits);
    const savedW = +store.get('factsWidth');
    if (savedW) aside.style.width = savedW + 'px';
    const handle = h('div', { class: 'splitter', role: 'separator', 'aria-orientation': 'vertical', 'aria-label': 'Resize the details panel', tabindex: '0' });
    const wrap = h('div', { class: 'overview' }, docBlock({ text: d.body, ctx, empty: '(This item has no description.)', open: () => openDoc('sdlc', d.path) }), handle, aside);
    const setW = (px) => { aside.style.width = Math.max(180, Math.min(px, Math.max(220, wrap.clientWidth - 260))) + 'px'; store.set('factsWidth', String(aside.offsetWidth)); };
    drag(handle, aside, (dx, dy, start) => setW(start.w - dx));
    handle.addEventListener('keydown', (e) => { if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') { setW(aside.offsetWidth + (e.key === 'ArrowLeft' ? 16 : -16)); e.preventDefault(); } });
    return wrap;
  }
  function childrenTab(kids, host) {
    const shown = host?.hideClosed ? kids.filter((r) => !isClosed(r)) : kids;
    return h('div', { class: 'panel-fill' }, statusBar(kids),
      host?.hideClosed && shown.length < kids.length ? h('p', { class: 'muted', style: { margin: 0 } }, `${kids.length - shown.length} closed hidden.`) : null,
      collectionView(shown, { key: 'children', host }));
  }
  const STATUS_PAL = ['#000080', '#008080', '#808000', '#800080', '#008000', '#800000', '#404040'];
  function statusBar(rows, { compact = false } = {}) {
    const counts = new Map();
    rows.forEach((r) => { const s = statusLabel(r) || '(none)'; counts.set(s, (counts.get(s) || 0) + 1); });
    const total = rows.length || 1;
    const order = [...counts.keys()];
    const bar = h('div', { class: 'stackbar' + (compact ? ' mini' : ''), role: 'img', 'aria-label': order.map((s) => `${s}: ${counts.get(s)}`).join(', ') },
      order.map((s, i) => h('b', { style: { width: (100 * counts.get(s) / total) + '%', background: STATUS_PAL[i % STATUS_PAL.length] }, title: `${s}: ${counts.get(s)}` })));
    if (compact) return bar;
    return h('div', { class: 'stackwrap' }, bar, h('div', { class: 'chips' }, order.map((s, i) =>
      h('span', { class: 'chip' }, h('i', { class: 'swatch', style: { background: STATUS_PAL[i % STATUS_PAL.length] } }), ` ${s}: ${counts.get(s)}`))));
  }
  function artifactTab(path) {
    const root = h('div', { class: 'panel-fill' }, h('p', { class: 'muted pad' }, 'Reading…'));
    S.api.doc('sdlc', path).then((doc) => root.replaceChildren(docBlock({ text: doc.text, raw: doc.raw, ctx: { root: 'sdlc', path }, front: doc.frontmatter, title: path, open: () => openDoc('sdlc', path) })));
    return root;
  }

  // A checklist artifact is shown as steps, not as a rendered list: what is
  // done, what is next, and the notes around them.
  function parseChecklist(md) {
    const segs = []; let buf = []; let cur = null;
    const flush = () => { if (buf.join('').trim()) segs.push({ kind: 'md', text: buf.join('\n') }); buf = []; };
    for (const line of md.split('\n')) {
      const m = /^(\s*)[-*+]\s+\[( |x|X)\]\s+(.*)$/.exec(line);
      if (m) { flush(); cur = { kind: 'task', indent: m[1].replace(/\t/g, '    ').length, done: m[2] !== ' ', text: m[3] }; segs.push(cur); continue; }
      if (cur && /^\s+\S/.test(line)) { cur.text += '\n' + line.replace(/^\s{1,8}/, ''); continue; }
      cur = null; buf.push(line);
    }
    flush();
    return segs;
  }
  function checklistTab(path, host) {
    const root = h('div', { class: 'panel-fill' }, h('p', { class: 'muted pad' }, 'Reading…'));
    S.api.doc('sdlc', path).then((doc) => {
      const ctx = { root: 'sdlc', path };
      const segs = parseChecklist(doc.text || '');
      const tasks = segs.filter((s) => s.kind === 'task');
      const done = tasks.filter((s) => s.done).length;
      const next = tasks.find((s) => !s.done);
      const pct = tasks.length ? Math.round(100 * done / tasks.length) : 0;
      const hideId = uid();
      const hide = h('input', { type: 'checkbox', id: hideId, checked: host?.hideClosed || null });
      const list = h('ol', { class: 'steps' });
      let nextEl = null;
      function draw() {
        nextEl = null;
        list.replaceChildren(...segs.map((s) => {
          if (s.kind === 'md') return h('li', { class: 'step-note' }, renderMarkdown(s.text, ctx));
          if (hide.checked && s.done) return null;
          const li = h('li', { class: 'step' + (s.done ? ' done' : '') + (s === next ? ' next' : ''), style: s.indent ? { marginLeft: Math.min(s.indent, 16) * 3 + 'px' } : null },
            h('span', { class: 'check' + (s.done ? ' on' : ''), role: 'img', 'aria-label': s.done ? 'done' : 'not done' }, h('i')),
            h('span', { class: 'step-n' }, String(tasks.indexOf(s) + 1)),
            h('div', { class: 'step-body' }, s === next ? h('span', { class: 'pill next-pill' }, 'Next') : null, renderMarkdown(s.text, ctx)));
          if (s === next) nextEl = li;
          return li;
        }).filter(Boolean));
      }
      hide.addEventListener('change', draw);
      draw();
      const summary = h('div', { class: 'cl-summary' },
        h('div', { class: 'row' }, h('b', { class: 'big' }, `${done} of ${tasks.length} done`), h('span', { class: 'muted' }, `${pct}%`), h('span', { class: 'grow' }),
          next ? h('button', { class: 'btn', type: 'button', onclick: () => nextEl?.scrollIntoView({ block: 'center', behavior: 'smooth' }) }, 'Go to next step') : h('span', { class: 'pill' }, 'All done'),
          h('label', { class: 'row', for: hideId }, hide, 'Hide closed'),
          h('button', { class: 'btn', type: 'button', onclick: () => openDoc('sdlc', path) }, icon('doc'), ' As document')),
        h('div', { class: 'progress big', role: 'progressbar', 'aria-valuenow': String(pct), 'aria-valuemin': '0', 'aria-valuemax': '100' }, h('b', { style: { width: pct + '%' } })),
        h('p', { class: 'muted', style: { margin: 0 } }, `Parsed from ${basename(path)}. Progress is counted from its checkboxes, never typed in.`));
      root.replaceChildren(summary, h('div', { class: 'page' }, h('div', { class: 'page-inner' }, list)));
    });
    return root;
  }

  // ---------------------------------------------------------- relations graph
  // An ego graph: the item in the middle, what it names to the right, what
  // names it to the left, and (at depth 2) their neighbours beyond.
  function relationsTab(row, host) {
    const root = h('div', { class: 'panel-fill' });
    const center = normId(row.id);
    let depth = 1, asList = false;
    const hidden = new Set();
    const kinds = [...new Set(S.schema.relations.map((r) => r.name))];
    function edgesOf(k) {
      const out = [];
      const r = S.byKey.get(k);
      if (r) for (const [kind, tgt] of r.relations || []) out.push({ a: k, b: S.byKey.has(normId(tgt)) ? normId(tgt) : String(tgt), kind });
      for (const [kind, src] of S.incoming.get(k) || []) out.push({ a: normId(src), b: k, kind });
      return out.filter((e) => !hidden.has(e.kind)).filter((e) => {
        if (!host?.hideClosed) return true;
        const other = S.byKey.get(e.a === k ? e.b : e.a);
        return !(other && normId(other.id) !== center && isClosed(other));
      });
    }
    function build() {
      const col = new Map([[center, 0]]);
      const edges = new Map();
      let frontier = [center];
      for (let dd = 1; dd <= depth; dd++) {
        const next = [];
        for (const k of frontier) for (const e of edgesOf(k)) {
          edges.set(`${e.a}|${e.kind}|${e.b}`, e);
          const other = e.a === k ? e.b : e.a;
          if (!col.has(other)) { col.set(other, col.get(k) + (e.a === k ? 1 : -1)); next.push(other); }
        }
        frontier = next;
      }
      return { col, edges: [...edges.values()].filter((e) => col.has(e.a) && col.has(e.b)) };
    }
    const box = h('div', { class: 'graph' });
    const seg = (label, on, fn) => h('button', { class: 'tbtn', type: 'button', 'aria-pressed': String(on), onclick: fn }, label);
    const controls = h('div', { class: 'toolbar wrap' });
    function drawControls() {
      controls.replaceChildren(
        h('span', null, 'Depth'), h('span', { class: 'seg' }, seg('1', depth === 1, () => { depth = 1; redraw(); }), seg('2', depth === 2, () => { depth = 2; redraw(); })),
        h('span', { class: 'tsep' }),
        h('span', { class: 'seg' }, seg('Graph', !asList, () => { asList = false; redraw(); }), seg('List', asList, () => { asList = true; redraw(); })),
        h('span', { class: 'tsep' }),
        ...kinds.map((k) => h('button', { class: 'tbtn', type: 'button', 'aria-pressed': String(!hidden.has(k)), title: `Show or hide “${k}” edges`, onclick: () => { hidden.has(k) ? hidden.delete(k) : hidden.add(k); redraw(); } }, humanize(k))),
        h('span', { class: 'grow' }),
        h('span', { class: 'muted' }, 'Arrows run from where a relation is written to what it names.'));
    }
    function redraw() {
      drawControls();
      const g = build();
      if (asList) {
        const rows = g.edges.map((e) => ({ ...e, ar: S.byKey.get(e.a), br: S.byKey.get(e.b) }));
        box.replaceChildren(listView({ sortKey: 'edges', rows, empty: 'No relations.', ctx: (r) => ({ 'data-a': r.a, 'data-b': r.b, 'data-kind': r.kind }),
          columns: [{ key: 'a', label: 'From', render: (r) => r.ar ? cell(typeIcon(typeOf(r.ar)), r.ar.id) : r.a }, { key: 'kind', label: 'Relation', get: (r) => humanize(r.kind) },
            { key: 'b', label: 'To', render: (r) => r.br ? cell(typeIcon(typeOf(r.br)), r.br.id) : h('span', { class: 'bad' }, `${r.b} (not found)`) },
            { key: 'bt', label: 'Title', get: (r) => plain((normId(r.a) === center ? r.br : r.ar)?.title || '') }],
          onOpen: (r) => openItem(normId(r.a) === center ? r.b : r.a, root) }));
        return;
      }
      box.replaceChildren(graphSvg(g, center, (k) => openItem(k, root)));
      requestAnimationFrame(() => {
        const c = box.querySelector('.gnode.center');
        if (c) { const r = c.getBBox(); box.scrollLeft = Math.max(0, r.x + r.width / 2 - box.clientWidth / 2); box.scrollTop = Math.max(0, r.y + r.height / 2 - box.clientHeight / 2); }
      });
    }
    root.append(controls, box);
    redraw();
    return root;
  }
  function graphSvg({ col, edges }, center, onOpen, { order = null, outside = new Set() } = {}) {
    const NW = 196, NH = 46, GX = 120, GY = 16, PAD = 28;
    const cols = new Map();
    for (const [k, c] of col) { if (!cols.has(c)) cols.set(c, []); cols.get(c).push(k); }
    const keys = [...cols.keys()].sort((a, b) => a - b);
    const minC = keys[0], maxC = keys.at(-1);
    const kindOf = (k) => (edges.find((e) => e.a === k || e.b === k) || {}).kind || '';
    for (const [c, ks] of cols) {
      if (order) ks.sort((x, y) => order.get(x) - order.get(y));
      else ks.sort((x, y) => kindOf(x).localeCompare(kindOf(y)) || String(x).localeCompare(String(y), undefined, { numeric: true }));
      if (center != null && c === 0) { ks.splice(ks.indexOf(center), 1); ks.splice(Math.floor(ks.length / 2), 0, center); }
    }
    const maxN = Math.max(...[...cols.values()].map((v) => v.length));
    const H = PAD * 2 + maxN * NH + (maxN - 1) * GY + 20;
    const W = PAD * 2 + (maxC - minC + 1) * NW + (maxC - minC) * GX;
    const pos = new Map();
    for (const [c, ks] of cols) {
      const y0 = (H - (ks.length * NH + (ks.length - 1) * GY)) / 2;
      ks.forEach((k, i) => pos.set(k, { x: PAD + (c - minC) * (NW + GX), y: y0 + i * (NH + GY) }));
    }
    const mid = uid();
    const parts = [`<svg xmlns="http://www.w3.org/2000/svg" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" role="img" aria-label="Relations graph">`,
      `<defs><marker id="${mid}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" class="arrowhead"/></marker></defs>`];
    const labels = [];
    const labelled = new Set();
    edges.forEach((e, i) => {
      const A = pos.get(e.a), B = pos.get(e.b), ca = col.get(e.a), cb = col.get(e.b);
      let p0, p3, c1, c2;
      if (ca < cb) { p0 = [A.x + NW, A.y + NH / 2]; p3 = [B.x - 2, B.y + NH / 2]; const dx = (p3[0] - p0[0]) / 2; c1 = [p0[0] + dx, p0[1]]; c2 = [p3[0] - dx, p3[1]]; }
      else if (ca > cb) { p0 = [A.x, A.y + NH / 2]; p3 = [B.x + NW + 2, B.y + NH / 2]; const dx = (p0[0] - p3[0]) / 2; c1 = [p0[0] - dx, p0[1]]; c2 = [p3[0] + dx, p3[1]]; }
      else { p0 = [A.x + NW, A.y + NH / 2]; p3 = [B.x + NW + 2, B.y + NH / 2]; const bulge = 40 + Math.abs(p3[1] - p0[1]) / 4; c1 = [p0[0] + bulge, p0[1]]; c2 = [p3[0] + bulge, p3[1]]; }
      // Edges converging on one item share a label, placed near that item.
      const tt = 0.78, u = 1 - tt;
      const lx = u * u * u * p0[0] + 3 * u * u * tt * c1[0] + 3 * u * tt * tt * c2[0] + tt * tt * tt * p3[0];
      const ly = u * u * u * p0[1] + 3 * u * u * tt * c1[1] + 3 * u * tt * tt * c2[1] + tt * tt * tt * p3[1];
      parts.push(`<g class="edge" data-a="${esc(e.a)}" data-b="${esc(e.b)}" data-kind="${esc(e.kind)}"><path d="M${p0} C${c1} ${c2} ${p3}" marker-end="url(#${mid})"/></g>`);
      const group = `${e.b}|${e.kind}|${Math.sign(cb - ca)}`;
      if (labelled.has(group)) return;
      labelled.add(group);
      const text = humanize(e.kind);
      const tw = text.length * 6 + 8;
      labels.push(`<g class="elabel" data-a="${esc(e.a)}" data-b="${esc(e.b)}" data-kind="${esc(e.kind)}"><rect x="${lx - tw / 2}" y="${ly - 8}" width="${tw}" height="15"/><text x="${lx}" y="${ly + 3}" text-anchor="middle">${esc(text)}</text></g>`);
    });
    parts.push(...labels);
    for (const [k, p] of pos) {
      const r = S.byKey.get(k);
      const isC = k === center;
      const t = r && typeOf(r);
      const [iname, icol] = t ? typeIcon(t) : ['missing'];
      const title = r ? plain(r.title) : 'not found in this project';
      const short = title.length > 30 ? title.slice(0, 29) + '…' : title;
      parts.push(`<g class="gnode${isC ? ' center' : ''}${r ? '' : ' dangling'}${outside.has(k) ? ' outside' : ''}${r && isClosed(r) ? ' done' : ''}" data-k="${esc(k)}" tabindex="0" role="link" aria-label="${esc((r ? r.id : k) + ': ' + title)}">`,
        `<title>${esc((r ? r.id : k) + ' — ' + title + (r && r.status ? ` (${statusLabel(r)})` : ''))}</title>`,
        `<rect class="gbox" x="${p.x}" y="${p.y}" width="${NW}" height="${NH}"/>`,
        `<path class="hi" d="M${p.x + .5},${p.y + NH - .5} V${p.y + .5} H${p.x + NW - .5}"/><path class="lo" d="M${p.x + NW - .5},${p.y + .5} V${p.y + NH - .5} H${p.x + .5}"/>`,
        `<svg x="${p.x + 6}" y="${p.y + 6}" width="16" height="16" viewBox="0 0 16 16" shape-rendering="crispEdges">${(ICONS[iname] || ICONS.doc)(icol)}</svg>`,
        `<text class="gid" x="${p.x + 27}" y="${p.y + 18}">${esc(r ? r.id : k)}</text>`,
        r && r.status ? `<text class="gstatus" x="${p.x + NW - 7}" y="${p.y + 18}" text-anchor="end">${esc(statusLabel(r))}</text>` : '',
        `<text class="gtitle" x="${p.x + 8}" y="${p.y + 36}">${esc(short)}</text></g>`);
    }
    parts.push('</svg>');
    const el = svg(parts.join(''));
    const hl = (k, on) => el.querySelectorAll('.edge, .elabel').forEach((g) => { if (g.dataset.a === k || g.dataset.b === k) g.classList.toggle('hl', on); });
    el.querySelectorAll('.gnode').forEach((n) => {
      const k = n.dataset.k;
      n.addEventListener('mouseenter', () => hl(k, true)); n.addEventListener('mouseleave', () => hl(k, false));
      n.addEventListener('focus', () => hl(k, true)); n.addEventListener('blur', () => hl(k, false));
      if (k === center || !S.byKey.has(k)) return;
      n.addEventListener('click', () => onOpen(k));
      n.addEventListener('keydown', (e) => { if (e.key === 'Enter') onOpen(k); });
    });
    return el;
  }

  // Which root a document comes from, in szsdlc's glossary words (WI-0069).
  const WHERE = { sdlc: 'SDLC', assets: 'Assets', 'assets?': 'Assets', web: 'Web' };
  function documentsTab(d) {
    const docs = d.documents;
    const root = h('div', { class: 'panel-fill' });
    const n = (k) => docs.filter((x) => (WHERE[x.root] || '') === k).length;
    const iconFor = (x) => x.kind === 'link' ? 'globe' : x.exists === false ? 'missing' : x.kind === 'entity' ? typeIcon(typeOf(S.byKey.get(normId(x.entity)))) : x.kind === 'record' ? typeIcon(typeOf(d)) : 'doc';
    root.append(
      h('div', { class: 'row', style: { flexWrap: 'wrap' } },
        h('span', { class: 'badge', title: WHERE_TIP.sdlc }, `SDLC: ${n('SDLC')}`), h('span', { class: 'badge out', title: WHERE_TIP.assets }, `Assets: ${n('Assets')}`), h('span', { class: 'badge' }, `Web: ${n('Web')}`),
        S.project.asset_root ? null : h('span', { class: 'muted' }, 'No asset root: paths outside the project sdlc root cannot be opened.')),
      listView({
        sortKey: 'documents', rows: docs, empty: 'No documents.',
        ctx: (x) => (x.kind === 'entity' ? { 'data-ref': x.entity } : x.kind === 'link' || !x.path ? null : { 'data-doc-root': x.root, 'data-doc-path': x.path }),
        columns: [
          { key: 'name', label: 'Name', render: (x) => cell(iconFor(x), x.name) },
          { key: 'where', label: 'Where', get: (x) => WHERE[x.root] || x.root },
          { key: 'kind', label: 'Kind', get: (x) => ({ record: 'The record', artifact: 'Artifact', reference: 'Referenced', entity: 'Item record', link: 'Link' })[x.kind] || x.kind },
          { key: 'exists', label: 'Status', render: (x) => x.exists === false ? h('span', { class: 'bad' }, 'Not found') : x.exists ? 'Present' : '', sort: (x) => String(x.exists) },
          { key: 'size', label: 'Size', get: (x) => fmtSize(x.size), sort: (x) => x.size || 0 },
          { key: 'mentioned_in', label: 'Mentioned in', get: (x) => x.mentioned_in ? basename(x.mentioned_in) : '' },
        ],
        onOpen: (x) => {
          if (x.kind === 'link') { const a = h('a', { href: x.url, target: '_blank', rel: 'noopener noreferrer' }); document.body.append(a); a.click(); a.remove(); return; }
          if (x.kind === 'entity') return openItem(x.entity, root);
          if (x.exists === false) return missingDoc(x.root, x.path);
          openDoc(x.root, x.path);
        },
      }));
    return root;
  }
  function missingDoc(root, path) {
    const out = rootId(root) !== 'sdlc';
    messageBox({ kind: 'warn', title: 'Document not found', text: [
      `Cannot find “${path}”.`,
      out && !S.project.asset_root ? (SNAP ? 'It lives outside the project sdlc root. This snapshot carries only the sdlc root; the local viewer resolves it against the asset root you start it with.' : 'It lives outside the project sdlc root. Restart the viewer with LOCATION::ASSET_ROOT pointing at the folder it describes.')
        : 'It is mentioned by the item but no file exists at that path.',
    ] });
  }

  // ---------------------------------------------------------- document block
  // Every Markdown shown anywhere can flip between rendered and source, and its
  // raw text can be copied.
  async function copyText(text, btn) {
    const label = btn.lastChild.textContent;
    const flash = (msg) => { btn.lastChild.textContent = ' ' + msg; setTimeout(() => { btn.lastChild.textContent = label; }, 1600); };
    try { await navigator.clipboard.writeText(text); flash('Copied'); return; } catch { /* fall back below */ }
    flash(execCopy(text) ? 'Copied' : 'Blocked: use Source and select');
  }
  function docBlock({ text, raw, ctx, empty, open, front, title, lead, mode = 'rendered' }) {
    const source = raw ?? text ?? '';
    const page = h('div', { class: 'page', tabindex: '0' });
    const bR = h('button', { class: 'tbtn', type: 'button', 'aria-pressed': String(mode === 'rendered'), onclick: () => set('rendered') }, 'Rendered');
    const bS = h('button', { class: 'tbtn', type: 'button', 'aria-pressed': String(mode === 'source'), onclick: () => set('source') }, 'Source');
    const copy = h('button', { class: 'tbtn', type: 'button', title: 'Copy the raw Markdown', onclick: (e) => copyText(source, e.currentTarget) }, icon('copy'), ' Copy raw');
    function set(m) { mode = m; bR.setAttribute('aria-pressed', String(m === 'rendered')); bS.setAttribute('aria-pressed', String(m === 'source')); draw(); }
    function draw() {
      const inner = h('div', { class: 'page-inner' }, lead || null);
      if (!source.trim()) inner.append(h('p', { class: 'muted' }, empty || '(empty)'));
      else if (mode === 'source') inner.append(h('pre', { class: 'src' }, source));
      else {
        if (front && Object.keys(front).length) inner.append(h('details', { class: 'fm' }, h('summary', null, 'Front matter'),
          h('dl', { class: 'kv' }, Object.entries(front).map(([k, v]) => [h('dt', null, k), h('dd', null, typeof v === 'object' ? h('code', null, JSON.stringify(v)) : String(v))]))));
        inner.append(renderMarkdown(text || '', ctx));
      }
      page.replaceChildren(inner);
    }
    draw();
    const block = h('div', { class: 'docblock' },
      h('div', { class: 'toolbar' }, h('span', { class: 'seg' }, bR, bS), copy,
        open ? h('button', { class: 'tbtn', type: 'button', onclick: open }, icon('doc'), ' Open in Document Viewer') : null,
        h('span', { class: 'grow' }), title ? h('span', { class: 'muted ellip' }, title) : null),
      page);
    block.setMode = set;
    return block;
  }

  // ------------------------------------------------------------- doc viewer
  async function openDoc(root, path, { fallback = false, mode } = {}) {
    const d = await S.api.doc(root, path, fallback);
    if (!d || !d.exists) return missingDoc(root, path);
    const out = d.root !== 'sdlc';
    const w = openWindow({
      key: `doc:${d.root}:${d.path}`, title: `${basename(d.path)} - Document Viewer`, icon: out ? ['doc', '#a05000'] : 'doc', width: 720, height: 560, status: true,
      menu: [{ label: 'File', items: () => [d.entity ? { label: `Open ${d.entity}`, action: () => openItem(d.entity) } : null, { label: 'Close', action: () => w.close() }].filter(Boolean) }],
    });
    if (w.reused) { if (mode) w.setDocMode?.(mode); return w; }
    const lead = d.entity ? h('p', null, h('button', { class: 'btn', type: 'button', onclick: () => openItem(d.entity) }, icon(typeIcon(typeOf(S.byKey.get(normId(d.entity))))), ` Open ${d.entity}`)) : null;
    w.body.append(
      h('div', { class: 'addr' }, h('span', null, 'Address'), h('div', { class: 'field' }, h('span', { class: 'badge' + (out ? ' out' : ''), title: WHERE_TIP[out ? 'assets' : 'sdlc'] }, out ? 'Assets' : 'SDLC'), `${d.root}:/${d.path}`, d.asset_root ? h('span', { class: 'muted' }, `  in ${d.asset_root}`) : null)),
      w.docBlock = d.kind === 'markdown'
        ? docBlock({ text: d.text, raw: d.raw, ctx: { root: d.root, path: d.path }, front: d.frontmatter, lead, mode })
        : docBlock({ text: '```\n' + (d.text || '') + '\n```', raw: d.raw ?? d.text, ctx: { root: d.root, path: d.path }, mode }));
    w.setDocMode = w.docBlock.setMode;
    w.setStatus([d.kind === 'markdown' ? 'GitHub-flavoured Markdown' : 'Plain text', out ? 'Assets' : 'SDLC', fmtSize(d.size)]);
    return w;
  }

  // ------------------------------------------------------------ collections
  // Any set of items can be looked at three ways, as Explorer's View menu
  // offers: Details (a table), Board (a column per group) and Graph (nodes and
  // edges). The choice and the grouping are remembered per folder.
  function isClosed(r) {
    return !!stateOf(r)?.terminal;
  }
  const VIEWS = [['details', 'Details', 'details'], ['board', 'Board', 'board'], ['graph', 'Graph', 'graphv']];
  function groupOptions(rows) {
    const types = [...new Set(rows.map((r) => r.type))].map((p) => S.types.get(p));
    const opts = [['status', 'Status']];
    if (types.length > 1) opts.push(['type', 'Type']);
    if (rows.some((r) => r.parent)) opts.push(['parent', humanize(S.schema.parent_relation)]);
    if (S.roadmaps.length && rows.some((r) => typeOf(r).flags.schedulable || r.placement)) opts.push(['horizon', 'Roadmap horizon']);
    if (rows.some((r) => (r.tags || []).length)) opts.push(['tag', 'Tag']);
    const seen = new Set();
    for (const t of types) for (const f of t.fields) if (!seen.has(f.name) && !isRecords(f) && ['string', 'date', 'number', 'ref', 'bool', 'list'].includes(f.kind)) { seen.add(f.name); opts.push(['f:' + f.name, humanize(f.name)]); }
    return opts;
  }
  // Columns for a grouping, in a meaningful order, and which column(s) a row falls in.
  function groupSpec(rows, group) {
    const NONE = '\u0000none';
    if (group === 'status') {
      // A column per step. Types that name a step alike share it, and its phases.
      const cols = new Map();
      for (const p of new Set(rows.map((r) => r.type))) for (const s of S.types.get(p).workflow.statuses) {
        if (!cols.has(s.step)) cols.set(s.step, { key: s.step, label: s.step, terminal: s.terminal, phases: [] });
        const c = cols.get(s.step);
        if (s.phase && !c.phases.includes(s.phase)) c.phases.push(s.phase);
      }
      const all = [...cols.values()];
      return { cols: [...all.filter((c) => !c.terminal), ...all.filter((c) => c.terminal)].concat(rows.some((r) => !r.status) ? [{ key: NONE, label: '(no status)' }] : []),
        of: (r) => [stateOf(r)?.step || r.status || NONE] };
    }
    if (group === 'type') return { cols: S.schema.types.filter((t) => rows.some((r) => r.type === t.prefix)).map((t) => ({ key: t.prefix, label: t.plural, icon: typeIcon(t) })), of: (r) => [r.type] };
    if (group === 'parent') {
      const ps = [...new Set(rows.map((r) => r.parent).filter(Boolean))].sort((a, b) => a.localeCompare(b, undefined, { numeric: true }));
      return { cols: ps.map((p) => { const pr = S.byKey.get(normId(p)); return { key: p, label: pr ? `${pr.id} ${plain(pr.title)}` : p, icon: pr ? typeIcon(typeOf(pr)) : null }; }).concat([{ key: NONE, label: '(no parent)' }]), of: (r) => [r.parent || NONE] };
    }
    if (group === 'horizon') {
      const cols = [];
      for (const rm of S.roadmaps) for (const hz of rm.horizons) cols.push({ key: `${rm.name}:${hz.name}`, label: S.roadmaps.length > 1 ? `${rm.name}: ${humanize(hz.name)}` : humanize(hz.name), ordered: true });
      cols.push({ key: NONE, label: 'Not scheduled', collapsed: true });
      return { cols, of: (r) => [r.placement ? `${r.placement.roadmap}:${r.placement.horizon}` : NONE], position: (r) => r.placement ? r.placement.position : 1e9 };
    }
    if (group === 'tag') {
      const tags = [...new Set(rows.flatMap((r) => r.tags || []))].sort();
      return { cols: tags.map((t) => ({ key: t, label: '#' + t })).concat([{ key: NONE, label: '(untagged)' }]), of: (r) => (r.tags && r.tags.length ? r.tags : [NONE]) };
    }
    if (group.startsWith('f:')) {
      const f = group.slice(2);
      const val = (r) => { const v = r.fields ? r.fields[f] : undefined; return v == null || v === '' ? [NONE] : (Array.isArray(v) ? (v.length ? v.map(String) : [NONE]) : [String(v)]); };
      const vals = [...new Set(rows.flatMap(val))].filter((x) => x !== NONE).sort((a, b) => a.localeCompare(b, undefined, { numeric: true }));
      return { cols: vals.map((x) => ({ key: x, label: x })).concat([{ key: NONE, label: '(not set)' }]), of: val };
    }
    return groupSpec(rows, 'status');
  }

  // The steps and phases a set of items can be narrowed to: none where no type in it has phases.
  function stepsAndPhases(rows) {
    const flows = [...new Set(rows.map((r) => r.type))].map((p) => S.types.get(p).workflow);
    const all = flows.flatMap((f) => f.steps);
    if (!all.some((s) => s.phases.length)) return null;
    return { step: [...new Set(all.map((s) => s.name))], phase: ['queued', 'active', 'finished'].filter((p) => all.some((s) => s.phases.some((x) => x.phase === p))) };
  }

  function collectionView(rows, { key, host, columns = null, defaultView = 'details', defaultGroup = 'status', action = null, noMatch = null }) {
    const root = h('div', { class: 'collection' });
    let view = store.get('view:' + key) || defaultView;
    let group = store.get('group:' + key) || defaultGroup;
    const options = groupOptions(rows);
    if (!options.some(([g]) => g === group)) group = options.some(([g]) => g === defaultGroup) ? defaultGroup : 'status';
    let linked = store.get('linked:' + key) !== '0';
    // Narrowed to a step, a phase, or both. A remembered one that is not here narrows nothing.
    const offered = stepsAndPhases(rows);
    const only = Object.fromEntries(['step', 'phase'].map((k) => { const v = store.get(`${k}:${key}`); return [k, offered?.[k].includes(v) ? v : '']; }));
    const narrowed = () => rows.filter((r) => { const s = stateOf(r); return (!only.step || s?.step === only.step) && (!only.phase || s?.phase === only.phase); });
    function narrowBy(k, label) {
      const id = uid();
      return [h('label', { for: id }, label), h('select', { class: 'field sel', id, onchange: (e) => { only[k] = e.target.value; store.set(`${k}:${key}`, only[k]); draw(); } },
        h('option', { value: '' }, 'All'), offered[k].map((v) => h('option', { value: v, selected: v === only[k] || null }, k === 'phase' ? humanize(v) : v)))];
    }
    const open = (r) => (host && host.navigate ? host.navigate('item:' + r.id) : openItem(r.id, root));
    const body = h('div', { class: 'coll-body' });
    const bar = h('div', { class: 'toolbar wrap viewbar' });
    function drawBar() {
      const selId = uid(), chkId = uid();
      bar.replaceChildren(...[
        // An action that adds to this collection, such as New… where items are captured.
        action ? [h('button', { class: 'tbtn new', type: 'button', title: action.title || null, onclick: (e) => action.run(e.currentTarget) }, icon(action.icon || 'note'), ' ' + action.label), h('span', { class: 'tsep' })] : null,
        h('span', { class: 'seg', role: 'group', 'aria-label': 'View' }, VIEWS.map(([v, label, ic]) =>
          h('button', { class: 'tbtn', type: 'button', 'aria-pressed': String(view === v), title: `${label} view`, onclick: () => { view = v; store.set('view:' + key, v); draw(); } }, icon(ic), ' ' + label))),
        view === 'board' ? [h('label', { for: selId }, 'Group by'), h('select', { class: 'field sel', id: selId, onchange: (e) => { group = e.target.value; store.set('group:' + key, group); draw(); } },
          options.map(([g, label]) => h('option', { value: g, selected: g === group || null }, label)))] : null,
        view === 'graph' ? h('label', { class: 'row', for: chkId, title: 'Also draw the items outside this folder that these items link to' },
          h('input', { type: 'checkbox', id: chkId, checked: linked || null, onchange: (e) => { linked = e.target.checked; store.set('linked:' + key, linked ? '1' : '0'); draw(); } }), 'Include linked items') : null,
        offered ? [...narrowBy('step', 'Step'), ...narrowBy('phase', 'Phase')] : null,
        h('span', { class: 'grow' }),
        h('span', { class: 'muted' }, only.step || only.phase ? `${narrowed().length} of ${counted(rows.length, 'item')}` : counted(rows.length, 'item'))].flat(2).filter((x) => x != null));
    }
    function draw() {
      drawBar();
      const shown = narrowed();
      if (noMatch && !rows.length) body.replaceChildren(noMatch);
      else if (view === 'board') body.replaceChildren(boardView(shown, { group, key, open, hideClosed: host?.hideClosed, step: only.step }));
      else if (view === 'graph') body.replaceChildren(setGraph(shown, { linked, open, hideClosed: host?.hideClosed }));
      else body.replaceChildren(listView({ columns: columns || mixedColumns(), rows: shown, onOpen: open, sortKey: key, empty: shown.length < rows.length ? 'Nothing here at this step and phase.' : host?.hideClosed ? 'Nothing here that is still open.' : 'This folder is empty.' }));
    }
    root.append(bar, body);
    draw();
    return root;
  }

  function itemCard(r, { pos, open }) {
    const t = typeOf(r);
    const kids = childrenOf(r.id);
    const el = h('article', { class: 'card', tabindex: '0', 'data-k': normId(r.id), style: { '--stripe': hashColor(t.prefix) }, title: 'Double-click to open' },
      h('div', { class: 'card-top' }, icon(typeIcon(t)), h('b', null, r.id), h('span', { class: 'grow' }), r.status ? h('span', { class: 'pill' + (isClosed(r) ? ' done' : ''), title: storedAs(statusLabel(r), r.status) }, statusLabel(r)) : null, pos ? h('span', { class: 'pos' }, '#' + pos) : null),
      h('div', { class: 'card-title' }, plain(r.title)),
      h('div', { class: 'card-meta' },
        r.progress ? miniProgress(r.progress) : null,
        kids.length ? h('span', { class: 'cell' }, statusBar(kids, { compact: true }), `${kids.length} children`) : null,
        r.parent ? h('span', { class: 'muted ellip' }, '↳ ', entLink(r.parent)) : null));
    el.addEventListener('dblclick', () => open(r));
    el.addEventListener('keydown', (e) => { if (e.key === 'Enter') open(r); });
    return el;
  }
  // What is in a column, under a heading per phase where its step has phases.
  function columnItems(c, items, draw) {
    if (!items.length) return h('p', { class: 'muted' }, 'Nothing here.');
    if (!c.phases?.length) return items.map(draw);
    const groups = [];
    for (const phase of [null, ...c.phases]) for (const r of items) {
      const s = stateOf(r), label = s.phase && s.label;
      if (s.phase !== phase) continue;
      let g = groups.find((x) => x.phase === phase && x.label === label);
      if (!g) groups.push(g = { phase, label, items: [] });
      g.items.push(r);
    }
    return groups.map((g) => h('section', { class: 'bphase' },
      g.label ? h('h3', null, h('span', { class: 'ellip' }, g.label), h('span', { class: 'count' }, String(g.items.length))) : null, g.items.map(draw)));
  }
  function boardView(rows, { group, key, open, hideClosed = false, step = '' }) {
    const spec = groupSpec(rows, group);
    const canvas = h('div', { class: 'board' });
    const colsEl = h('div', { class: 'bcols' });
    const collapsedKey = (c) => `bcol:${key}:${group}:${c.key}`;
    for (const c of spec.cols) {
      if (step && group === 'status' && c.key !== step) continue;
      let items = rows.filter((r) => spec.of(r).includes(c.key));
      if (spec.position) items.sort((a, b) => spec.position(a) - spec.position(b));
      else items.sort((a, b) => a.type.localeCompare(b.type) || (+a.id.split('-')[1] - +b.id.split('-')[1]));
      if (!items.length && (c.key.startsWith('\u0000') || (hideClosed && c.terminal))) continue;
      const saved = store.get(collapsedKey(c));
      const collapsed = saved == null ? !!c.collapsed : saved === '1';
      const colEl = h('section', { class: 'bcol' + (collapsed ? ' collapsed' : '') + (c.terminal ? ' terminal' : '') + (items.length ? '' : ' empty') },
        h('header', null,
          h('button', { class: 'bcol-toggle', type: 'button', 'aria-expanded': String(!collapsed), title: collapsed ? 'Expand this column' : 'Collapse this column',
            onclick: () => { store.set(collapsedKey(c), collapsed ? '0' : '1'); canvas.replaceWith(boardView(rows, { group, key, open, hideClosed, step })); } }, collapsed ? '▸' : '▾'),
          c.icon ? icon(c.icon) : null, h('b', { class: 'ellip' }, c.label), h('span', { class: 'count' }, String(items.length))),
        collapsed ? null : h('div', { class: 'bcol-body' }, columnItems(c, items, (r) => itemCard(r, { pos: spec.position && r.placement ? r.placement.position : null, open }))));
      colsEl.append(colEl);
    }
    if (!colsEl.children.length) colsEl.append(h('p', { class: 'muted pad' }, 'Nothing to show.'));
    const overlay = svg('<svg class="deps" xmlns="http://www.w3.org/2000/svg" aria-hidden="true"></svg>');
    canvas.append(colsEl, overlay);
    // Dependency arrows between visible cards, from prerequisite to dependent.
    const dep = S.schema.dependency_relation;
    const mid = uid();
    function drawDeps() {
      if (!canvas.isConnected) return;
      const base = canvas.getBoundingClientRect();
      overlay.setAttribute('width', canvas.scrollWidth); overlay.setAttribute('height', canvas.scrollHeight);
      const rect = (k) => { const c = canvas.querySelector(`.card[data-k="${CSS.escape(k)}"]`); if (!c) return null; const r = c.getBoundingClientRect(); return { x: r.left - base.left + canvas.scrollLeft, y: r.top - base.top + canvas.scrollTop, w: r.width, h: r.height }; };
      const out = [`<defs><marker id="${mid}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" class="arrowhead"/></marker></defs>`];
      for (const r of rows) for (const [kind, tgt] of r.relations || []) {
        if (kind !== dep) continue;
        const a = normId(tgt), b = normId(r.id);
        const A = rect(a), B = rect(b);
        if (!A || !B) continue;
        let d;
        if (A.x + A.w <= B.x) d = `M${A.x + A.w},${A.y + A.h / 2} C${A.x + A.w + 40},${A.y + A.h / 2} ${B.x - 40},${B.y + B.h / 2} ${B.x - 2},${B.y + B.h / 2}`;
        else if (B.x + B.w <= A.x) d = `M${A.x},${A.y + A.h / 2} C${A.x - 40},${A.y + A.h / 2} ${B.x + B.w + 40},${B.y + B.h / 2} ${B.x + B.w + 2},${B.y + B.h / 2}`;
        else { const x = Math.max(A.x + A.w, B.x + B.w); d = `M${x},${A.y + A.h / 2} C${x + 30},${A.y + A.h / 2} ${x + 30},${B.y + B.h / 2} ${x + 2},${B.y + B.h / 2}`; }
        out.push(`<path class="dep" data-a="${esc(a)}" data-b="${esc(b)}" data-kind="${esc(dep)}" d="${d}" marker-end="url(#${mid})"><title>${esc(r.id)} ${esc(humanize(dep))} ${esc(tgt)}</title></path>`);
      }
      overlay.innerHTML = out.join('');
    }
    new ResizeObserver(drawDeps).observe(canvas);
    canvas.addEventListener('scroll', drawDeps, { passive: true });
    canvas.addEventListener('click', (e) => {
      const card = e.target.closest('.card');
      const was = card && card.classList.contains('sel');
      canvas.querySelectorAll('.card.sel').forEach((c) => c.classList.remove('sel'));
      canvas.querySelectorAll('.dep.hl').forEach((p) => p.classList.remove('hl'));
      if (card && !was) { card.classList.add('sel'); const k = CSS.escape(card.dataset.k); canvas.querySelectorAll(`.dep[data-a="${k}"], .dep[data-b="${k}"]`).forEach((p) => p.classList.add('hl')); }
    });
    return canvas;
  }

  // A graph of a whole set: columns by longest path along authored edges, so
  // what writes a relation sits left of what it names; one barycentre sweep
  // each way keeps crossings down.
  function setGraph(rows, { linked, open, hideClosed }) {
    const inSet = new Set(rows.map((r) => normId(r.id)));
    const keys = new Set(inSet);
    const edges = [];
    for (const r of rows) for (const [kind, tgt] of r.relations || []) {
      const b = S.byKey.has(normId(tgt)) ? normId(tgt) : String(tgt);
      if (!inSet.has(b) && !linked) continue;
      const br = S.byKey.get(b);
      if (br && hideClosed && isClosed(br) && !inSet.has(b)) continue;
      keys.add(b); edges.push({ a: normId(r.id), b, kind });
    }
    if (linked) for (const r of rows) for (const [kind, src] of S.incoming.get(normId(r.id)) || []) {
      const a = normId(src);
      if (inSet.has(a)) continue;
      const ar = S.byKey.get(a);
      if (ar && hideClosed && isClosed(ar)) continue;
      keys.add(a); edges.push({ a, b: normId(r.id), kind });
    }
    if (!keys.size) return h('p', { class: 'muted pad' }, 'Nothing to draw.');
    const preds = new Map([...keys].map((k) => [k, []]));
    edges.forEach((e) => preds.get(e.b).push(e.a));
    const level = new Map();
    const lv = (k, stack) => {
      if (level.has(k)) return level.get(k);
      if (stack.has(k)) return 0;
      stack.add(k);
      let m = 0;
      for (const p of preds.get(k)) m = Math.max(m, lv(p, stack) + 1);
      stack.delete(k); level.set(k, m);
      return m;
    };
    keys.forEach((k) => lv(k, new Set()));
    const byCol = new Map();
    for (const [k, c] of level) { if (!byCol.has(c)) byCol.set(c, []); byCol.get(c).push(k); }
    const cols = [...byCol.keys()].sort((a, b) => a - b);
    const order = new Map();
    cols.forEach((c) => byCol.get(c).sort((x, y) => x.localeCompare(y, undefined, { numeric: true })).forEach((k, i) => order.set(k, i)));
    const nbrs = (k, dir) => edges.filter((e) => (dir < 0 ? e.b === k : e.a === k)).map((e) => (dir < 0 ? e.a : e.b));
    for (const dir of [-1, 1]) {
      const seq = dir < 0 ? cols.slice(1) : cols.slice(0, -1).reverse();
      for (const c of seq) {
        const ks = byCol.get(c);
        const bary = (k) => { const ns = nbrs(k, dir).filter((n) => order.has(n)); return ns.length ? ns.reduce((s, n) => s + order.get(n), 0) / ns.length : order.get(k); };
        ks.sort((x, y) => bary(x) - bary(y)).forEach((k, i) => order.set(k, i));
      }
    }
    const outside = new Set([...keys].filter((k) => !inSet.has(k)));
    const box = h('div', { class: 'graph' });
    box.append(graphSvg({ col: level, edges }, null, (k) => open(S.byKey.get(k)), { order, outside }));
    return h('div', { class: 'panel-fill' },
      h('p', { class: 'muted', style: { margin: 0 } }, `${counted(inSet.size, 'item')}${outside.size ? `, plus ${counted(outside.size, 'linked item')} outside this folder (dashed)` : ''}. Arrows run from where a relation is written to what it names; click a node to open it.`),
      box);
  }

  // ------------------------------------------------------- settings & about
  const THEMES = [['system', 'Follow my system'], ['light', 'Standard (light)'], ['dark', 'Storm (dark)']];
  function applyTheme(v) { if (v === 'light' || v === 'dark') document.documentElement.dataset.theme = v; else delete document.documentElement.dataset.theme; }
  function openDisplay() {
    const w = openWindow({ title: 'Display Properties', dialog: true, width: 340 });
    const cur = store.get('theme') || 'system';
    w.body.append(h('fieldset', null, h('legend', null, 'Scheme'), THEMES.map(([v, label]) => h('label', { class: 'row', style: { padding: '2px 0' } },
      h('input', { type: 'radio', name: 'szv-theme', id: 'szv-theme-' + v, value: v, checked: v === cur || null, onchange: () => { store.set('theme', v); applyTheme(v); } }), label))),
    h('div', { class: 'row end' }, h('button', { class: 'btn default', type: 'button', onclick: () => w.close() }, 'OK')));
  }
  // Every project asset root szsdlc recorded, with the one named first (WI-0073); older payloads carry one.
  function assetRootsOf(p) {
    return p.asset_roots || (p.asset_root ? [{ path: p.asset_root, exists: true }] : []);
  }
  function openAbout() {
    const p = S.project;
    messageBox({ title: 'About szsdlc Viewer', kind: 'info', text: [
      h('p', null, h('b', null, 'szsdlc-ui-win95'), ` ${META.version || ''}`, h('span', { class: 'muted' }, canWrite() ? ' — editing through szsdlc' : ' — read-only')),
      h('dl', { class: 'kv', style: { margin: '8px 0' } },
        h('dt', null, 'Project:'), h('dd', null, `${p.name} (${S.pid}), one of ${PROJECTS.length} open`),
        h('dt', null, 'SDLC root:'), h('dd', null, p.sdlc_root),
        p.sdlc_store_dir && p.sdlc_store_dir !== p.sdlc_root ? [h('dt', null, 'SDLC store dir:'), h('dd', null, p.sdlc_store_dir)] : null,
        h('dt', null, assetRootsOf(p).length > 1 ? 'Asset roots:' : 'Asset root:'),
        h('dd', null, assetRootsOf(p).length ? assetRootsOf(p).map((a) => h('div', null, a.path, a.exists ? null : h('span', { class: 'muted' }, ' (missing)'))) : '(none)'),
        h('dt', null, 'Backend:'), h('dd', null, `${p.backend.kind} (${p.backend.source})`),
        h('dt', null, 'Schema:'), h('dd', null, schemaFromConfig() ? `read by szsdlc ${S.schema.szsdlc_version || ''}` : 'inferred from the project’s files'),
        p.format ? [h('dt', null, 'Format:'), h('dd', null, String(p.format))] : null,
        h('dt', null, 'Items:'), h('dd', null, `${S.rows.length} across ${S.schema.types.length} types`),
        SNAP ? [h('dt', null, 'Snapshot:'), h('dd', null, SNAP.generated_at)] : null),
      h('p', { class: 'muted' }, canWrite() ? 'Every edit is one of szsdlc’s own operations, so every gate and validation still applies. Edits stay on this computer until File → Send changes.'
        : SNAP ? 'A snapshot is read-only.' : 'This viewer was started with --read-only.'),
    ] });
  }
  function openWelcome() {
    const w = openWindow({ title: 'Welcome', dialog: true, width: 470 });
    const again = h('input', { type: 'checkbox', id: 'szv-welcome-again', checked: true });
    w.body.append(
      h('div', { class: 'dialog-body' }, icon('logo', 32), h('div', { class: 'grow' },
        h('p', null, h('b', { style: { fontSize: '14px' } }, `Welcome to ${S.project.name}`)),
        h('p', null, `${S.rows.length} items across ${S.schema.types.length} types${SNAP ? `, as of ${SNAP.generated_at}` : ''}.`),
        h('div', { class: 'tip' }, h('b', null, 'Did you know…'), h('p', { style: { margin: '4px 0 0' } },
          'Every window here is assembled from what a type can do: its flags, fields, workflow and relations. Nothing is hard-wired to “work item” or “epic”, so a project that renames or replaces all of its types still gets a full viewer.'),
          PROJECTS.length > 1 ? h('p', { style: { margin: '6px 0 0' } }, `This viewer has ${PROJECTS.length} projects open. Switch between them from the project button on the taskbar.`) : null))),
      h('div', { class: 'row' }, h('label', { class: 'row grow' }, again, 'Show this Welcome screen next time'),
        h('button', { class: 'btn default', type: 'button', onclick: () => { w.close(); openExplorer('project'); } }, 'Explore'),
        h('button', { class: 'btn', type: 'button', onclick: () => w.close() }, 'Close')));
    again.addEventListener('change', () => store.set('welcome', again.checked ? '1' : '0'));
  }

  // --------------------------------------------------------- desktop & start
  function buildDesktop() {
    const desk = document.getElementById('desktop');
    const items = [
      { label: 'My Projects', icon: 'network', open: openProjects },
      { label: S.project.name, icon: 'computer', node: 'project' },
      { label: 'Roadmap', icon: 'calendar', node: 'roadmap' },
      S.tags.size ? { label: 'Tags', icon: 'tag', node: 'tags' } : null,
      S.schema.types.some((t) => t.flags.intake) ? { label: 'Inbox', icon: 'inbox', node: 'inbox' } : null,
      { label: 'Views', icon: 'views', node: 'docs' },
      ...S.schema.types.map((t) => ({ label: t.plural, icon: typeIcon(t), node: 'type:' + t.prefix })),
    ].filter(Boolean).map((it) => (it.node ? { ...it, open: () => openExplorer(it.node) } : it));
    desk.replaceChildren(...items.map((it) => {
      const b = h('button', { class: 'desk-icon', type: 'button', 'data-node': it.node || null, ondblclick: it.open, onkeydown: (e) => { if (e.key === 'Enter') it.open(); } }, icon(it.icon, 32), h('span', null, it.label));
      b.addEventListener('click', () => { desk.querySelectorAll('.sel').forEach((x) => x.classList.remove('sel')); b.classList.add('sel'); if (matchMedia('(pointer: coarse)').matches) it.open(); });
      return b;
    }));
  }
  function buildStart() {
    const start = document.getElementById('start');
    start.prepend(icon('logo'), ' ');
    start.addEventListener('click', (e) => {
      e.stopPropagation();
      if (openMenuEl?.anchor === start) return closeMenus();
      popMenu(start, [
        { label: 'Projects…', icon: 'network', action: openProjects },
        canCapture() ? { label: `Capture ${captureNoun()}…`, icon: 'note', title: 'Alt+I', action: () => captureIdea(null) } : null,
        '-',
        ...S.schema.types.map((t) => ({ label: t.plural, icon: typeIcon(t), action: () => openExplorer('type:' + t.prefix) })),
        '-',
        { label: 'Roadmap', icon: 'calendar', action: () => openExplorer('roadmap') },
        S.tags.size ? { label: 'Tags', icon: 'tag', action: () => openExplorer('tags') } : null,
        S.schema.types.some((t) => t.flags.intake) ? { label: 'Inbox', icon: 'inbox', action: () => openExplorer('inbox') } : null,
        { label: 'Views & documents', icon: 'views', action: () => openExplorer('docs') },
        '-',
        { label: 'Display settings…', icon: 'gear', action: openDisplay },
        { label: 'About szsdlc Viewer…', icon: 'help', action: openAbout },
        { label: 'Welcome…', icon: 'logo', action: openWelcome },
        '-',
        { label: 'Shut down…', icon: 'power', action: shutDown },
      ].filter(Boolean), { big: true, above: true, banner: h('div', { class: 'banner' }, h('b', null, 'szsdlc ', h('em', null, 'Viewer'))) });
    });
  }
  function shutDown() {
    const unsent = PROJECTS.filter((p) => UNSENT.get(p.id)?.unsent).map((p) => p.name);
    const open = draftsIn();
    if (unsent.length || open.length) {
      return messageBox({ title: 'Shut Down', kind: 'warn', text: [
        open.length ? `${countDrafts(open.length)} not saved yet. Closing this tab loses ${open.length === 1 ? 'it' : 'them'}:` : null,
        open.length ? h('ul', { class: 'draft-list' }, open.map((d) => h('li', null, `${d.name} (${projectName(d.pid)})`))) : null,
        unsent.length ? `Unsent changes in ${unsent.join(', ')}. They are kept here either way; send them to share them.` : null].filter(Boolean),
      buttons: [open.length ? { label: open.length === 1 ? 'Show draft' : 'Show first draft', default: true, action: () => showDraft(open[0]) } : null,
        unsent.length ? { label: 'Send changes', default: !open.length, action: sendChanges } : null, { label: 'Not now' }].filter(Boolean) });
    }
    messageBox({ title: 'Shut Down', kind: 'info', text: [canWrite() ? 'Nothing unsent: every change has been sent.' : 'Nothing to save: this viewer is read-only.',
      SNAP ? 'You can close this tab.' : 'You can close this tab. Stop the local server with Ctrl+C.'] });
  }
  function clock() {
    const el = document.getElementById('clock');
    const tick = () => { el.textContent = new Date().toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' }); };
    tick(); setInterval(tick, 30000);
  }
  function updateTray() {
    const tray = document.getElementById('tray-schema');
    tray.replaceChildren(icon(schemaFromConfig() ? 'gear' : 'warn'));
    tray.title = schemaFromConfig() ? 'Schema read from szsdlc config' : 'Schema inferred from the store’s files (szsdlc not importable)';
    // Unsent changes and drafts: an icon, and * in the page's title, while there are any.
    const c = UNSENT.get(S.pid) || NOTHING_UNSENT;
    const unsent = document.getElementById('tray-unsent');
    const open = draftsIn(S.pid).length;
    unsent.hidden = !c.unsent && !open;
    const n = c.edits.length;
    const changes = !c.unsent ? '' : n ? `${n} unsent change${n === 1 ? '' : 's'}${c.outside ? ', and others' : ''}. Click to list or send them.` : 'Unsent changes, made outside this viewer. Click to send them.';
    unsent.title = [open ? `${countDrafts(open)} not saved yet.${changes ? '' : ' Click to list.'}` : '', changes].filter(Boolean).join(' ');
    unsent.setAttribute('aria-label', unsent.title || 'No unsent changes');
    unsent.replaceChildren(icon('unsent'));
    document.title = `${c.unsent || open ? '* ' : ''}${S.project.name} - szsdlc Viewer`;
    // szsdlc validate's counts, as it would show them.
    const f = S.findings;
    const found = document.getElementById('tray-findings');
    found.hidden = !f || !(f.errors || f.warnings);
    if (f) {
      found.title = `szsdlc validate: ${counted(f.errors, 'error')}, ${counted(f.warnings, 'warning')}. Click for the findings.`;
      found.setAttribute('aria-label', found.title);
      found.replaceChildren(icon(f.errors ? 'error' : 'warn'), h('span', null, String(f.errors || f.warnings)));
    }
  }
  function buildTray() {
    if (!canWrite()) return;
    const unsent = document.getElementById('tray-unsent');
    unsent.addEventListener('click', (e) => { e.stopPropagation(); if (openMenuEl?.anchor === unsent) closeMenus(); else popMenu(unsent, unsentMenu(), { above: true }); });
    document.getElementById('tray-findings').addEventListener('click', (e) => { e.stopPropagation(); openFindings(); });
  }

  // -------------------------------------------------------------- projects
  function setHash(id) {
    try { history.replaceState(null, '', '#' + S.pid + (id ? '--' + id : '')); } catch { /* sandboxed */ }
  }
  function parseHash() {
    let hsh = location.hash.slice(1);
    try { hsh = decodeURIComponent(hsh); } catch { /* a stray %: taken as it is written */ }
    const m = /^([a-z0-9-]+?)(?:--(.+))?$/.exec(hsh);
    if (m && PROJECTS.some((p) => p.id === m[1])) return { pid: m[1], id: m[2] || null };
    // Without a project it means the current one, as in a bare `#inbox`. Any
    // other word that could be a project's id names one that is not open.
    if (m && (m[2] || !(normId(hsh) || FOLDERS.includes(hsh)))) return { pid: null, id: m[2] || null, gone: m[1] };
    return { pid: null, id: hsh || null };
  }
  const FOLDERS = ['project', 'roadmap', 'inbox', 'owner', 'docs', 'tags'];
  // What a link names after `#<project>--`: an item id, a folder node
  // (type:EPIC, tag:x, roadmap, inbox, owner, docs, tags, project) or doc:<root>:<path>.
  // False when that is not there, which the person has then been told.
  async function openTarget(target) {
    const k = normId(target);
    if (k && S.byKey.has(k)) { openItem(k); return true; }
    const m = /^doc:([^:]+):(.+)$/.exec(target);
    if (m) return !!(await openDoc(rootId(m[1]), m[2], { fallback: true }));
    const [kind, v] = splitNode(target);
    const here = { inbox: () => S.schema.types.some((t) => t.flags.intake), owner: () => S.schema.types.some(hasOwnerStep) };
    if ((kind === 'type' && S.types.has(v)) || (kind === 'tag' && S.tags.has(v))
      || (FOLDERS.includes(target) && (here[target]?.() ?? true))) { go(target); return true; }
    const why = 'The link may be mistyped, or older than a change to the project.';
    if (kind === 'tag') messageBox({ kind: 'warn', title: 'Tag not found', text: [`No item in ${S.project.name} has the tag “${v}”.`, why] });
    else if (kind === 'type' || FOLDERS.includes(target)) messageBox({ kind: 'warn', title: 'Folder not found', text: [`“${v || target}” does not name a folder in ${S.project.name}.`, why] });
    else missingItem(target, why);
    return false;
  }
  // A link into a project that this viewer does not have open.
  function projectNotOpen({ gone, id }) {
    messageBox({ kind: 'warn', title: 'Project not open', text: [`This viewer does not have the project “${gone}” open.`,
      `${id ? `The link names “${id}” in it. ` : ''}${SNAP ? 'This snapshot carries a fixed set of projects.' : 'Once it is open, follow the link again.'}`],
    buttons: [{ label: 'My Projects', default: true, action: openProjects }, { label: 'Close' }] });
  }
  async function loadProject(pid) {
    if (CTX.has(pid)) return CTX.get(pid);
    const api = apiFor(pid);
    const editing = canWrite();
    const [project, schema, rows, roadmaps, docs, changes, findings] = await Promise.all([api.project(), api.schema(), api.entities(), api.roadmaps(), api.docs(),
      editing ? api.changes().catch(() => NOTHING_UNSENT) : NOTHING_UNSENT, editing ? api.findings().catch(() => null) : null]);
    const ctx = { pid, api, project, schema, rows, roadmaps, docs, byKey: new Map(), byPath: new Map(), types: new Map(),
      findings, left: null, prefetched: new Map() };
    UNSENT.set(pid, changes);
    schema.types.forEach((t) => ctx.types.set(t.prefix, t));
    rows.forEach((r) => { ctx.byKey.set(normId(r.id), r); ctx.byPath.set(r.path, r); });
    // Indexes the tree, graph and roadmap read. Children follow the configured
    // parent relation only; inverses are derived here, never stored (REQ-0005).
    ctx.children = new Map(); ctx.incoming = new Map(); ctx.tags = new Map();
    for (const r of rows) {
      if (r.parent && normId(r.parent)) { const k = normId(r.parent); if (!ctx.children.has(k)) ctx.children.set(k, []); ctx.children.get(k).push(r); }
      for (const [kind, tgt] of r.relations || []) { const k = normId(tgt); if (!k) continue; if (!ctx.incoming.has(k)) ctx.incoming.set(k, []); ctx.incoming.get(k).push([kind, r.id]); }
      for (const tg of r.tags || []) { if (!ctx.tags.has(tg)) ctx.tags.set(tg, []); ctx.tags.get(tg).push(r); }
    }
    CTX.set(pid, ctx);
    return ctx;
  }
  // Switching swaps the whole desktop: the other project's windows are hidden,
  // not closed, and come back exactly as they were when you switch back.
  async function switchProject(pid, { quiet = false } = {}) {
    if (S && S.pid === pid) return S;
    const left = S?.pid;
    let ctx;
    try { ctx = await loadProject(pid); } catch (err) {
      messageBox({ kind: 'error', title: 'Cannot open project', text: [`The viewer could not read “${pid}”.`, String(err.message || err)] });
      return null;
    }
    closeMenus();
    S = ctx;
    for (const w of WM.list) {
      const away = w.pid !== null && w.pid !== pid;
      w.el.classList.toggle('elsewhere', away);
      if (w.taskBtn) w.taskBtn.hidden = away;
    }
    if (WM.active && WM.active.pid !== null && WM.active.pid !== pid) { WM.active.el.classList.remove('active'); WM.active = null; }
    paintSwitcher();
    buildDesktop(); updateTray();
    if (!WM.list.some((w) => w.pid === pid)) { if (innerWidth > 640 || !quiet) openExplorer('project'); } else focusTop();
    setHash(null);
    store.set('project', pid);
    refreshProjectsWindow();
    if (left) tellHidden(left);
    // Only the project on screen refreshes in the background, so one switched
    // to is brought up to date on arrival (the first one was, by opening it).
    if (booted) scheduler?.arrive();
    return S;
  }
  // The project on screen, with a pencil while another one holds a draft.
  function paintSwitcher() {
    const away = PROJECTS.filter((p) => p.id !== S.pid && draftsIn(p.id).length);
    const sw = document.getElementById('switcher');
    sw.replaceChildren(icon('computer'), h('span', null, S.project.name), away.length ? h('span', { class: 'drafts-away' }, icon('pencil')) : '',
      h('span', { class: 'caret', 'aria-hidden': 'true' }, '▾'));
    sw.title = [`Project: ${S.project.name} (${PROJECTS.length} open). Click to switch.`,
      ...away.map((p) => `${countDrafts(draftsIn(p.id).length)} in ${p.name}.`)].join(' ');
  }
  // Switching away hid `pid`'s windows: say so when one of them holds a draft.
  function tellHidden(pid) {
    const hidden = draftsIn(pid).filter((d) => (d.win?.el || d.el).closest('.elsewhere'));
    if (!hidden.length) return;
    const said = `${countDrafts(hidden.length)} in ${projectName(pid)} ${hidden.length === 1 ? 'is' : 'are'} hidden.`;
    const front = explorerFor(null);
    if (front) front.setStatus([h('span', null, `${said} `, h('button', { class: 'link', type: 'button', onclick: () => showDraft(hidden[0]) }, 'Show'))]);
    else messageBox({ title: 'Switch project', text: said, buttons: [{ label: 'Show', action: () => showDraft(hidden[0]) }, { label: 'OK', default: true }] });
  }
  const draftNote = (pid) => { const n = draftsIn(pid).length; return n ? ` (${countDrafts(n)})` : ''; };
  function projectMenuItems() {
    return [
      ...PROJECTS.map((p) => ({ label: `${p.id === S?.pid ? '● ' : ' '}${p.name}${draftNote(p.id)}`, icon: 'computer', title: p.sdlc_root, action: () => switchProject(p.id) })),
      SNAP ? null : { label: 'Open project…', icon: ['folder'], action: openProjectDialog },
      SNAP || !S ? null : { label: `Refresh ${S.project.name} (F5)`, action: () => refreshProject() },
      canCapture() ? { label: `Capture ${captureNoun()}… (Alt+I)`, icon: 'note', action: () => captureIdea(null) } : null,
    ].filter(Boolean);
  }

  // Refresh: take the sdlc backend's latest, then redraw every
  // open window of it in place. Nothing is sent. When to refresh, and how a
  // person's Refresh and the background one take turns, is refresh.js's job
  // (the scheduler); this is what one refresh does.
  //
  // Replacing unsent changes is asked first, and only ever for a refresh a
  // person asked for: a background refresh skips that project and says so in
  // the status bar.
  const AUTO_REFRESH = [[0, 'Off'], [30000, 'Every 30 seconds'], [60000, 'Every minute'], [300000, 'Every 5 minutes']];
  function autoRefreshMs() {
    const v = Number(store.get('autoRefresh'));
    return AUTO_REFRESH.some(([ms]) => ms === v) && store.get('autoRefresh') !== null ? v : 60000;
  }
  // Set from the ▾ beside Refresh, the one place to set it. Per browser, and
  // the same in every Explorer: choosing in one repaints them all.
  const SHORT = { 30000: '30s', 60000: '1m', 300000: '5m' };
  function intervalMenu() {
    const cur = autoRefreshMs();
    return [{ head: 'Refresh automatically' },
      ...AUTO_REFRESH.map(([ms, label]) => ({ label: (ms === cur ? '● ' : '\u2003') + label, action: () => setAutoRefresh(ms) }))];
  }
  function paintInterval(btn) {
    const ms = autoRefreshMs();
    const what = ms ? AUTO_REFRESH.find(([v]) => v === ms)[1].toLowerCase() : 'off';
    btn.title = `Refresh automatically: ${what}`;
    btn.setAttribute('aria-label', btn.title);
    btn.replaceChildren(...(ms ? [h('span', { class: 'ival' }, SHORT[ms])] : []), h('span', { class: 'caret', 'aria-hidden': 'true' }, '▾'));
  }
  function setAutoRefresh(ms) {
    store.set('autoRefresh', String(ms));
    scheduler?.setInterval(ms);
    for (const w of WM.list) if (w.intervalBtn) paintInterval(w.intervalBtn);
  }
  function quietStatus(text) { const front = explorerFor(null); if (front) front.setStatus([text]); }

  // A redraw waits while someone is in the middle of something: a menu open,
  // typing in the find field, a drag, or a date or an accented letter only half
  // typed, which no page can give back. It is applied as soon as that ends.
  let dragging = false;
  // The input a character is being composed in. Its end is never told when the
  // input is taken off the page first, so it counts only while it has the focus.
  let composing = null;
  document.addEventListener('compositionstart', (e) => { composing = e.target; });
  document.addEventListener('compositionend', () => { composing = null; });
  let pendingApply = null;
  function busy() {
    const at = document.activeElement;
    return !!openMenuEl || dragging || (!!composing && composing === at) || !!at?.validity?.badInput || !!at?.matches?.('.toolbar input[type="search"]');
  }
  function whenIdle(fn) { if (busy()) pendingApply = fn; else { pendingApply = null; fn(); } }
  function flushPending() { if (pendingApply && !busy()) { const fn = pendingApply; pendingApply = null; fn(); } }
  for (const ev of ['pointerup', 'focusout', 'keyup']) document.addEventListener(ev, () => setTimeout(flushPending, 0));

  function applyRefresh(pid, ctx, message) {
    if (!S || S.pid !== pid) return;  // switched away meanwhile: the new data is cached for later
    pendingApply = null;  // one still waiting was read before this, and would bring the older data back
    S = ctx;
    buildDesktop(); updateTray();
    for (const w of WM.list) if (w.pid === pid && w.redraw) w.redraw();
    if (message) quietStatus(message);
    refreshProjectsWindow();
  }

  async function runRefresh(kind, { replace = false } = {}) {
    const pid = S?.pid;
    if (!pid) return { ok: true };
    const manual = kind === 'manual';
    let result;
    try { result = await hub.refresh(pid, replace); } catch (err) {
      if (err.status === 409) {
        if (manual) {
          messageBox({ kind: 'warn', title: 'Refresh', text: [String(err.message), 'Refresh anyway to take the latest, or cancel and send them first (File → Send changes).'],
            buttons: [{ label: 'Refresh anyway', action: () => scheduler.manual({ replace: true }) }, { label: 'Cancel', default: true }] });
        } else {
          quietStatus('Not refreshed: this copy has unsent changes');
        }
        return { ok: true };  // reachable; nothing to back off from
      }
      if (manual) messageBox({ kind: 'error', title: 'Refresh', text: [String(err.message || err), err.fix ? `Fix: ${err.fix}` : null].filter(Boolean) });
      else quietStatus(`Not refreshed: ${err.message || err}`);
      return { ok: false };
    }
    PROJECTS = PROJECTS.map((p) => (p.id === pid ? result.project : p));
    // A background refresh redraws only when something arrived; a manual one always re-reads.
    if (manual || result.arrived) {
      CTX.delete(pid);
      const ctx = await loadProject(pid);
      const message = manual ? (result.arrived ? 'Refreshed: changes arrived' : 'Refreshed: nothing new') : 'Updated: changes arrived';
      if (manual) applyRefresh(pid, ctx, message); else whenIdle(() => applyRefresh(pid, ctx, message));
    }
    if (result.replaced) {
      messageBox({ kind: 'warn', title: 'Refresh', text: ['Changes in this copy that differed from the latest were replaced.', result.note ? `szsdlc ${result.note}.` : null].filter(Boolean) });
    }
    return { ok: true };
  }

  function paintRefreshButtons() {
    const off = scheduler ? scheduler.buttonDisabled() : false;
    for (const w of WM.list) if (w.refreshBtn) { w.refreshBtn.disabled = off; paintRefresh(w); }
  }
  // Its tooltip says when a refresh last reached where the project is kept; one
  // that failed leaves the time of the last that worked. Another day's says which.
  function paintRefresh(w) {
    const at = PROJECTS.find((p) => p.id === w.pid)?.last_refreshed;
    const when = at && new Date(at);
    const day = when && when.toDateString() !== new Date().toDateString() ? { day: 'numeric', month: 'short' } : {};
    w.refreshBtn.title = 'Refresh (F5)' + (when ? `. Last refreshed ${when.toLocaleString([], { ...day, hour: 'numeric', minute: '2-digit' })}` : '');
  }
  const scheduler = SNAP ? null : window.SzRefresh.createScheduler({
    run: runRefresh, interval: 0, onChange: paintRefreshButtons, onStatus: quietStatus,
  });
  // A person asked: the toolbar button, the menu or F5.
  function refreshProject() { scheduler?.manual(); }
  document.addEventListener('keydown', (e) => {
    if (e.key === 'F5' && !SNAP && S) { e.preventDefault(); refreshProject(); }
  });
  if (scheduler) document.addEventListener('visibilitychange', () => scheduler.setVisible(!document.hidden));
  function buildSwitcher() {
    const sw = document.getElementById('switcher');
    sw.addEventListener('click', (e) => {
      e.stopPropagation();
      if (openMenuEl?.anchor === sw) return closeMenus();
      popMenu(sw, [{ head: 'Switch project' }, ...projectMenuItems(), '-',
        ...(SKIPPED.length ? [{ label: `${notOpened()}…`, icon: 'network', action: openProjects }] : []), { label: 'Projects…', icon: 'network', action: openProjects }], { above: true });
    });
  }
  let projectsWin = null;
  function openProjects() {
    const w = openWindow({ key: 'projects', global: true, title: 'My Projects', icon: 'network', width: 720, height: 340, x: 160, y: 60, status: true,
      onclose: () => { projectsWin = null; } });
    if (w.reused) return w;
    projectsWin = w;
    refreshProjectsWindow();
    return w;
  }
  function refreshProjectsWindow() {
    const w = projectsWin;
    if (!w) return;
    const bar = h('div', { class: 'row' },
      SNAP ? h('span', { class: 'muted' }, 'This snapshot carries a fixed set of projects.') : h('button', { class: 'btn', type: 'button', onclick: openProjectDialog }, 'Open project…'),
      h('span', { class: 'grow' }),
      h('span', { class: 'muted' }, 'Double-click a project to switch to it.'));
    w.body.replaceChildren(bar, listView({
      sortKey: 'projects', rows: PROJECTS, empty: 'No projects yet. Use Open project… to add one.',
      columns: [
        { key: 'name', label: 'Project', render: (p) => cell(['computer', p.id === S?.pid ? '#00a000' : null], p.id === S?.pid ? h('b', null, p.name) : p.name) },
        { key: 'entity_count', label: 'Items' }, { key: 'type_count', label: 'Types' },
        { key: 'backend', label: 'Backend', get: (p) => p.backend.kind },
        { key: 'schema_source', label: 'Schema', get: (p) => p.schema_source === 'inferred' ? 'inferred' : 'szsdlc config' },
        { key: 'location', label: 'Location', get: (p) => p.location || p.sdlc_root }, { key: 'asset_root', label: 'Asset roots', get: (p) => assetRootsOf(p).map((a) => a.exists ? a.path : `${a.path} (missing)`).join(', ') },
      ],
      onOpen: (p) => switchProject(p.id),
    }), ...(SKIPPED.length ? [skippedPanel()] : []));
    w.setStatus([`${counted(PROJECTS.length, 'project')} in this viewer`, ...(SKIPPED.length ? [notOpened()] : []), S ? `Current: ${S.project.name}` : 'No project open']);
  }
  const notOpened = () => `${SKIPPED.length} project${SKIPPED.length === 1 ? '' : 's'} could not be opened`;
  // What a launch skipped, and why: without this the project just seems to have vanished.
  function skippedPanel() {
    return h('section', { class: 'skipped', 'aria-label': 'Projects that could not be opened' },
      h('h3', null, notOpened()),
      SKIPPED.map((p) => h('div', { class: 'skipped-item' },
        h('b', null, p.name), p.location !== p.name ? h('div', { class: 'muted' }, p.location) : null,
        h('div', { class: 'bad' }, p.problem), p.unfinished && canWrite() ? finishButton(p) : p.fix ? h('div', null, `Fix: ${p.fix}`) : null)));
  }
  // One whose migration was cut short opens once that is finished.
  function finishButton(p) {
    return h('button', { class: 'btn', type: 'button', onclick: async (e) => {
      const b = e.currentTarget;
      b.disabled = true;
      let opened;
      try { opened = await hub.open(p.location, null, true); } catch (err) { b.disabled = false; refusalBox(err); return; }
      [PROJECTS, SKIPPED] = await Promise.all([hub.projects(), hub.skipped()]);
      await switchProject(opened.id);
    } }, 'Finish migrating and open');
  }
  function openProjectDialog() {
    const w = openWindow({ title: 'Open Project', dialog: true, width: 440 });
    const store = h('input', { class: 'field grow', id: 'szv-open-store', type: 'text', placeholder: 'C:\\code\\project, or https://host/org/repo.git', autocomplete: 'off', spellcheck: 'false' });
    const code = h('input', { class: 'field grow', id: 'szv-open-code', type: 'text', placeholder: 'optional: the repo it describes', autocomplete: 'off' });
    const err = h('p', { class: 'bad', hidden: true });
    const busy = h('p', { class: 'muted', hidden: true }, 'Opening… a project in a repository is cloned the first time, which can take a moment.');
    const finish = h('button', { class: 'btn', type: 'button', hidden: true, onclick: () => go(true) }, 'Finish migrating and open');
    let working = false;
    async function go(finishing = false) {
      if (working) return;
      working = true;
      err.hidden = finish.hidden = true; busy.hidden = false;
      w.body.querySelectorAll('button, input').forEach((x) => { x.disabled = true; });
      try {
        const p = await hub.open(store.value.trim(), code.value.trim(), finishing);
        [PROJECTS, SKIPPED] = await Promise.all([hub.projects(), hub.skipped()]);
        w.close();
        await switchProject(p.id);
      } catch (e) {
        err.textContent = e.message + (e.fix ? ` ${e.fix}` : '');
        err.hidden = false;
        finish.hidden = e.refusal?.class !== 'migration_unfinished' || !canWrite();
      } finally {
        working = false; busy.hidden = true;
        w.body.querySelectorAll('button, input').forEach((x) => { x.disabled = false; });
      }
    }
    w.body.append(
      h('div', { class: 'dialog-body' }, icon(['folder'], 32), h('div', { class: 'grow', style: { display: 'grid', gap: '6px' } },
        h('p', null, 'Type where the project is: a folder on this computer (any folder inside a project works), or a repository URL.'),
        h('label', { class: 'row', for: 'szv-open-store' }, h('span', { style: { width: '74px' } }, 'Location:'), store),
        h('label', { class: 'row', for: 'szv-open-code' }, h('span', { style: { width: '74px' } }, 'Asset root:'), code),
        busy, err)),
      h('div', { class: 'row end' }, finish, h('button', { class: 'btn default', type: 'button', onclick: () => go() }, 'Open'), h('button', { class: 'btn', type: 'button', onclick: () => w.close() }, 'Cancel')));
    store.addEventListener('keydown', (e) => { if (e.key === 'Enter') go(); });
    store.focus();
  }

  // -------------------------------------------------------------------- boot
  let booted = false;
  async function boot() {
    applyTheme(store.get('theme') || 'system');
    buildStart(); buildSwitcher(); clock();
    try { [META, PROJECTS, SKIPPED] = await Promise.all([hub.meta().catch(() => ({})), hub.projects(), hub.skipped().catch(() => [])]); } catch (err) {
      messageBox({ kind: 'error', title: 'szsdlc Viewer', text: ['The viewer could not reach its local service.', String(err.message || err)] });
      return;
    }
    buildTray();
    if (!PROJECTS.length) { openProjects(); return; }
    const want = parseHash();
    const remembered = store.get('project');
    const pid = want.pid || (PROJECTS.some((p) => p.id === remembered) ? remembered : PROJECTS[0].id);
    if (!(await switchProject(pid, { quiet: !!want.id }))) return;
    store.set('project', pid);
    booted = true;
    if (scheduler) { scheduler.setVisible(!document.hidden); scheduler.setInterval(autoRefreshMs()); }
    addEventListener('hashchange', async (e) => {
      const t = parseHash(), from = S.pid;
      if (t.gone) projectNotOpen(t);
      else {
        if (t.pid && t.pid !== S.pid && !(await switchProject(t.pid, { quiet: !!t.id }))) t.failed = true;
        if (!t.failed && (!t.id || await openTarget(t.id))) return;
      }
      // Nothing opened, so the address says again what it said before. After a
      // switch, or if something else was opened meanwhile, it is right already.
      if (S.pid === from && location.href === e.newURL) try { history.replaceState(null, '', e.oldURL); } catch { /* sandboxed */ }
    });
    if (want.gone) projectNotOpen(want);
    else if (want.id) await openTarget(want.id);
    else if (store.get('welcome') !== '0' && innerWidth > 640) openWelcome();
  }
  boot();
})();
