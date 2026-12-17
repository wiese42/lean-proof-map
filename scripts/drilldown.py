#!/usr/bin/env python3
"""Drill-down graphs for the parts of a proof's argument map, and the pages computed from all
declarations. Called by make_bundle.py, which passes the proof's settings (see `build`).

For every part of the argument map writes
  <out-dir>/drill/<slug>-files.json    its files and their imports, plus the other parts
                                       of the argument they import
  <out-dir>/drill/<slug>-results.json  its declarations: the key results (those used by
                                       other parts) first, their dependencies on click, and
                                       the declarations of other parts they use
and adds links to both to the part's node on the argument map.

With exact edges it also writes
  <out-dir>/declarations.json.gz       all declarations of the project
  <out-dir>/mainline.json              the main line: the theorems the proof passes through
  <out-dir>/deps.json.gz               the dependencies alone, compact, for tracking which
                                       results a reader has understood (see understanding.ts)
and adds importance scores, roles and dependency clusters to the declarations (see
importance.py) and the clusters to the argument map. The clusters need networkx
(`pip install networkx`).

Declarations (names, statements, docstrings, lines) are read from the source text.

With exact edges (the output of Extract.lean on the built project, see scripts/extract.sh), the
dependencies and kinds come from the compiled proofs and are exact. Without it they are
APPROXIMATE: Y counts as used by X if a name in X's text resolves to Y. That misses lemmas
found by tactics (`simp`, `linarith`, ...) and instances, and may misresolve dot notation.
"""

import collections
import datetime
import gzip
import hashlib
import json
import os
import re
import sys
from urllib.parse import quote

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from parts import GROUPS, contract  # noqa: E402
import importance  # noqa: E402
import blueprint  # noqa: E402

MAX_KEY = 40  # key results shown at the start

DECL_NOTE = ('Declarations, statements and docstrings are read from the source text. Edges are '
             'approximate: X → Y means a name in X resolves to Y. Lemmas that tactics such as '
             '`simp` find on their own are missing; dot notation (`D.foo`) is resolved by name '
             'only. A build of the project makes the edges exact.')
EXACT_NOTE = ('Statements and docstrings are read from the source text. Edges are exact: they '
              'come from the compiled proofs ({source}), including lemmas that tactics such as '
              '`simp` use. Only dependencies inside the project are shown, not those on Mathlib.')
FILES_NOTE = ('Edges are imports between files. A file imports another to use something from it, '
              'but an import does not say what is used.')

# The bundle's page files (docs/bundle-format.md).
ARGUMENT_FILE = 'argument.json'
MODULES_FILE = 'modules.json'
ALL_FILE = 'declarations.json.gz'  # 70 MB as plain JSON for RH
SPINE_FILE = 'mainline.json'
DEPS_FILE = 'deps.json.gz'
SPINE_START = 'The main theorems'
SPINE_DOC = ('# The main line of the proof\n\n'
             'The theorems that every chain of dependencies from the main theorems passes through, '
             'in the order of the argument: a theorem is shown if at least {pivotal} of the formal '
             'proof ({main} declarations) is reached only through it. An edge X → Y means that X '
             'uses Y, directly or through declarations that are not shown here. Where a theorem has '
             'several large strands below it, the proof splits into independent parts; the largest '
             'strand comes first.')
SPINE_NOTE = ('Computed from the compiled proofs ({source}). Shares count declarations, so long '
              'technical stretches weigh more than short ideas: they show where to look, not what '
              'matters most.')
CLUSTER_MARK = '\n\n**Dependency clusters:**'

# Page titles and the introductions shown above a page's details (meta.intro).
ARGUMENT = 'The argument'
ALL_TITLE = 'All results and definitions'
ARGUMENT_INTRO = ('The proof in its parts: the main theorems at the top, the steps of the argument '
                  'below them, and the background theories at the bottom. An arrow A → B means '
                  'that A uses results of B. Click a part to read what it proves; its links lead to its '
                  'key results and its files. The reading path (▶) walks through the argument.')
SPINE_INTRO = ('The theorems that the whole proof passes through, from the main theorems down: a '
               'theorem is shown if at least 1% of the proof is reached only through it. Where a '
               'theorem has several branches below it, the proof splits into independent strands. '
               'Click a theorem to read its statement.')
ALL_INTRO = ('Every result and definition of the formal proof. Start at any of them with the search '
             'field above, double-click to see what it uses, or show what uses it instead. ★ marks '
             'theorems on the main line, ◆ key tools; routine lemmas are hidden (see Filters).')
RESULTS_INTRO = ('The key results of “{part}”: the theorems that other parts of the argument use. '
                 'Double-click a result to see what it uses; white nodes belong to other parts and '
                 'link to them.')
FILES_INTRO = ('The files of “{part}” and what they import. An import says that a file uses something '
               'from another, not what.')

KIND = {'theorem': 'theorem', 'lemma': 'theorem', 'def': 'def', 'abbrev': 'abbrev',
        'structure': 'structure', 'class': 'class', 'inductive': 'inductive',
        'instance': 'instance', 'opaque': 'opaque', 'axiom': 'axiom'}

# The viewer maps the keys to colors (not the data).
DRILL_GROUPS = {
    **GROUPS,
    'part': {'label': 'the part of the argument (start)'},
    'key': {'label': 'key result: used by other parts'},
    'inner': {'label': 'used only inside this part'},
    'file': {'label': 'file of this part'},
}

# ---- reading Lean source ----------------------------------------------------------------


def strip_comments(src):
    """Returns (code, docs): `code` has comments and strings replaced by spaces (newlines
    kept, so offsets and line numbers stay valid); `docs` lists (start, end, text) of `/-- -/`
    doc comments."""
    out, docs = list(src), []
    i, n = 0, len(src)

    def blank(a, b):
        for k in range(a, b):
            if out[k] != '\n':
                out[k] = ' '

    while i < n:
        c = src[i]
        if src.startswith('--', i):
            j = src.find('\n', i)
            j = n if j < 0 else j
            blank(i, j)
            i = j
        elif src.startswith('/-', i):
            depth, j = 1, i + 2
            while j < n and depth:
                if src.startswith('/-', j):
                    depth, j = depth + 1, j + 2
                elif src.startswith('-/', j):
                    depth, j = depth - 1, j + 2
                else:
                    j += 1
            if src.startswith('/--', i) and not src.startswith('/---', i):
                docs.append((i, j, src[i + 3:j - 2].strip()))
            blank(i, j)
            i = j
        elif c == '"':
            j = i + 1
            while j < n and src[j] != '"':
                j += 2 if src[j] == '\\' else 1
            blank(i, j + 1)
            i = j + 1
        else:
            i += 1
    return ''.join(out), docs


IDENT = r"[^\W\d][\w'!?₀-₉ₐ-ₜ]*"
NAME = rf"(?:_root_\.)?{IDENT}(?:\.{IDENT})*"
MODIFIERS = r'(?:(?:private|protected|public|noncomputable|partial|unsafe|nonrec|meta)\s+)*'
HEADER = re.compile(
    rf"^[ \t]*(?:@\[[^\]]*\]\s*)*{MODIFIERS}"
    r'(theorem|lemma|def|abbrev|structure|class(?:\s+inductive)?|inductive|instance|opaque|axiom)\b'
    r'(?:\s*\([^)]*\))?'                     # instance (priority := ...)
    rf'\s*({NAME})?', re.M)
COMMAND = re.compile(rf'^(namespace|section|end|open|noncomputable section|public section|'
                     rf'@\[expose\] public section|variable|include|omit)\b([^\n]*)', re.M)
MAX_SCOPE_TEXT = 400  # characters of one `variable` command shown in the details
TOKEN = re.compile(rf"(?<![\w'.]){NAME}")
# Names bound locally: binders `(x y : T)`, `fun x`, `have x`, `obtain ⟨x, y⟩`, ...
BINDER = re.compile(rf"[({{⦃\[⟨,]\s*((?:{IDENT}\s+)*{IDENT})\s*:(?!=)")
INTRO = re.compile(rf"(?:\bfun|λ|\blet|\bhave|\bset|\bintro|\bintros|\brintro|\bobtain|\brcases|\bcases|"
                   rf"\binduction|∀|∃|∑|∏|⋃|⋂|⨆|⨅|\bgeneralizing|\bwith|\|)\s+([^:=,\n]*)")
FIELD = re.compile(rf'^\s+({IDENT})\s*:', re.M)
# A top-level line that continues the previous declaration.
CONTINUATION = re.compile(r'^(?:\||\)|\}|\]|⟩|:=|where\b|deriving\b|termination_by\b|decreasing_by\b|with\b)')


def statement_end(code, start, end):
    """Offset of the end of the statement: the first `:=`, `where` or `|` alternative at
    bracket depth 0 after `start`."""
    depth, i = 0, start
    while i < end:
        c = code[i]
        if c in '([{⟨⦃':
            depth += 1
        elif c in ')]}⟩⦄':
            depth -= 1
        elif depth <= 0:
            if code.startswith(':=', i):
                return i
            if code.startswith('where', i) and not (code[i - 1].isalnum() or code[i - 1] == '_') \
                    and not (i + 5 < len(code) and (code[i + 5].isalnum() or code[i + 5] == '_')):
                return i
            if c == '|' and not code[code.rfind('\n', 0, i) + 1:i].strip():
                return i  # pattern-matching alternative at the start of a line
        i += 1
    return end


def parse_file(path, module):
    src = open(path, encoding='utf-8').read()
    code, docs = strip_comments(src)
    doc_by_end = {}
    for a, b, text in docs:
        doc_by_end[b] = text
    line_starts = [0] + [m.end() for m in re.finditer('\n', code)]

    def line_of(off):
        lo, hi = 0, len(line_starts)
        while hi - lo > 1:
            mid = (lo + hi) // 2
            if line_starts[mid] <= off:
                lo = mid
            else:
                hi = mid
        return lo + 1

    events = [(m.start(), 'cmd', m) for m in COMMAND.finditer(code)]
    events += [(m.start(), 'decl', m) for m in HEADER.finditer(code)]
    events.sort(key=lambda e: e[0])

    # End of each declaration: the next non-blank line at column 0 that does not continue it.
    tops = [m.start() for m in re.finditer(r'^\S', code, re.M)
            if not CONTINUATION.match(code, m.start())]

    # `variable`, `include` and `omit` commands per open scope (the file itself, then each
    # namespace or section); `pending`: a command ending in `in`, which applies to the next
    # declaration only.
    stack, opens, decls = [], {}, []  # opens: a dict as an ordered set, for a stable result
    scoped, pending = [[]], []
    for pos, what, m in events:
        if what == 'cmd':
            word, rest = m.group(1), m.group(2).strip()
            if word in ('variable', 'include', 'omit'):
                end = next((t for t in tops if t > m.start()), len(code))
                text = ' '.join(code[m.start():end].split())  # without comments, on one line
                if len(text) > MAX_SCOPE_TEXT:
                    text = text[:MAX_SCOPE_TEXT - 1] + '…'
                (pending if re.search(r'\bin$', ' '.join(code[m.start():end].split())) else scoped[-1]).append(text)
                continue
            if word == 'namespace':
                stack.append(rest.split('.'))
                scoped.append([])
            elif word in ('section', 'noncomputable section', 'public section',
                          '@[expose] public section'):
                stack.append([])
                scoped.append([])
            elif word == 'end':
                if stack:
                    stack.pop()
                if len(scoped) > 1:
                    scoped.pop()
            elif word == 'open':
                rest = re.sub(r'\([^)]*\)', ' ', rest)
                rest = re.sub(r'\b(in|scoped|hiding|renaming)\b.*$' if ' hiding ' in rest or ' renaming ' in rest
                              else r'\b(in|scoped)\b', ' ', rest)
                ns = [c for s in stack for c in s]
                for o in re.findall(NAME, rest):
                    opens.update(dict.fromkeys('.'.join(ns[:i] + [o]) for i in range(len(ns), -1, -1)))
            continue
        kw = 'class' if m.group(1).startswith('class') else m.group(1)
        raw = m.group(2)
        in_scope = [c for frame in scoped for c in frame] + pending
        pending = []
        if not raw:
            continue  # anonymous instance
        ns = [c for s in stack for c in s]
        name = raw[len('_root_.'):] if raw.startswith('_root_.') else '.'.join(ns + [raw])
        kw_start = m.start(1)
        end = next((t for t in tops if t > kw_start), len(code))
        stmt_end = statement_end(code, m.end(), end)
        # doc comment right before the header (only whitespace and attributes in between)
        doc = ''
        head = src[:m.start()].rstrip()  # the original text, where the doc comment is kept
        doc = doc_by_end.get(len(head), '')
        fields = []
        if kw in ('structure', 'class'):
            fields = [f.group(1) for f in FIELD.finditer(code, stmt_end, end)]
        decls.append({
            'id': name, 'kind': KIND[kw], 'module': module,
            'line': line_of(kw_start),
            'lines': sum(1 for row in code[kw_start:end].split('\n') if row.strip()),
            'statement': src[kw_start:stmt_end].rstrip(),
            'doc': doc,
            'scopes': name.split('.')[:-1],  # Lean opens the declaration's namespaces
            'ns': ns,
            'opens': list(opens),  # in source order, the innermost namespace first
            'stmt_code': code[m.end():stmt_end],
            'body_code': code[stmt_end:end],
            'fields': fields,
            'variables': in_scope,
        })
    return decls


# ---- resolving names --------------------------------------------------------------------


class Resolver:
    def __init__(self, decls):
        self.index = {}       # full name -> declaration id
        self.short = collections.defaultdict(set)
        for d in decls:
            self.index[d['id']] = d['id']
            for f in d['fields']:
                self.index.setdefault(f'{d["id"]}.{f}', d['id'])  # fields stand for the structure
        for full, target in self.index.items():
            self.short[full.rsplit('.', 1)[-1]].add(target)

    def lookup(self, d, t):
        if t.startswith('_root_.'):
            return self.index.get(t[7:])
        scopes = d['scopes']
        for i in range(len(scopes), -1, -1):
            hit = self.index.get('.'.join(scopes[:i] + [t]))
            if hit:
                return hit
        for o in d['opens']:
            hit = self.index.get(f'{o}.{t}')
            if hit:
                return hit
        return None

    def resolve(self, d, t):
        hit = self.lookup(d, t)
        if hit:
            return hit
        parts = t.split('.')
        # `foo.le`: a field of a theorem's result
        for k in range(len(parts) - 1, 0, -1):
            hit = self.lookup(d, '.'.join(parts[:k]))
            if hit:
                return hit
        # `D.foo` with `D` a variable: dot notation, resolved by a unique last component
        if len(parts) > 1:
            cands = self.short.get(parts[-1], ())
            if len(cands) == 1:
                return next(iter(cands))
        return None

    def deps(self, d):
        """{target: 'statement' | 'proof'}"""
        text = d['stmt_code'] + d['body_code']
        local = set()
        for m in BINDER.finditer(text):
            local.update(m.group(1).split())
        for m in INTRO.finditer(text):
            local.update(re.findall(IDENT, m.group(1)))
        out = {}
        for part, kind in ((d['stmt_code'], 'statement'), (d['body_code'], 'proof')):
            for t in set(TOKEN.findall(part)):
                if t.split('.')[0] in local and t.split('.')[0] not in self.index:
                    if '.' not in t:
                        continue
                    t = '_.' + t.split('.', 1)[1]  # `x.foo` with a local `x`: dot notation
                hit = self.resolve(d, t)
                if hit and hit != d['id'] and hit not in out:
                    out[hit] = kind
        return out


# ---- graphs -----------------------------------------------------------------------------


def proof_order(resolver, d, targets):
    """{target: n}: the order in which `d` mentions its dependencies in its source text (the
    statement first, then the proof). Dependencies it never names (used by tactics such as
    `simp`, through notation or instances) are left out."""
    if not d.get('stmt_code') and not d.get('body_code'):
        return {}
    text = d['stmt_code'] + d['body_code']
    local = set()  # bound variables, which shadow declarations of the same name
    for m in BINDER.finditer(text):
        local.update(m.group(1).split())
    for m in INTRO.finditer(text):
        local.update(re.findall(IDENT, m.group(1)))
    first = {}
    for m in TOKEN.finditer(text):
        if len(first) == len(targets):
            break
        t = m.group(0)
        head = t.split('.')[0]
        if head in local and head not in resolver.index:
            if '.' not in t:
                continue
            t = '_.' + t.split('.', 1)[1]  # `x.foo` with a local `x`: dot notation
        hit = resolver.resolve(d, t)
        if hit in targets and hit not in first:
            first[hit] = m.start()
    return {t: i for i, t in enumerate(sorted(first, key=first.get))}


def slug(gid):
    return re.sub(r'[^a-z0-9]+', '-', gid.lower()).strip('-')


def drill_links(gid):
    s = slug(gid)
    return {'files': f'drill/{s}-files.json', 'results': f'drill/{s}-results.json'}


def first_sentence(doc):
    text = re.sub(r'\s+', ' ', re.sub(r'[*`]', '', doc)).strip()
    m = re.match(r'(.{20,}?[.:])(\s|$)', text)
    text = m.group(1) if m else text
    return text if len(text) <= 120 else text[:117] + '…'


def clean(node):
    return {k: v for k, v in node.items() if v not in (None, '', [])}


def part_name(parts, gid):
    """Short name of a part of the argument map: `Lib.Weil (background)` -> `Weil`. Without
    parts, `gid` is a folder and is its own name."""
    label = parts[gid].get('label', gid) if gid in parts else gid
    return re.sub(r'^[A-Z]\w*\.|\s*\(background\)$', '', label) if gid in parts else label


def cluster_groups(cluster_of, part_of, parts):
    """meta.clusters: a name for every cluster of at least SMALL_CLUSTER
    declarations, named after the parts of the argument map it mostly consists of; `parts`
    lists every part with at least 5% of the cluster. The rest share the key `small`."""
    members = collections.defaultdict(list)
    for v, c in cluster_of.items():
        members[c].append(v)
    meta, names = {}, collections.Counter()
    for c in sorted(members, key=lambda c: (-len(members[c]), c)):
        ids = members[c]
        if len(ids) < importance.SMALL_CLUSTER:
            continue
        comp = collections.Counter(part_of[v] for v in ids if part_of.get(v))
        total = sum(comp.values()) or 1
        major = [g for g, n in comp.most_common(3) if n / total >= 0.2] or [comp.most_common(1)[0][0]]
        label = ' · '.join(part_name(parts, g) for g in major)
        names[label] += 1
        if names[label] > 1:
            label += f' ({names[label]})'
        meta[f'c{c}'] = {
            'label': label, 'size': len(ids),
            'parts': [{'id': g, 'share': round(n / total, 2)} for g, n in comp.most_common()
                      if n / total >= 0.05]}
    meta['small'] = {'label': f'small clusters (< {importance.SMALL_CLUSTER})'}
    return meta


def write(path, meta, nodes, edges, order=None):
    """`order`: optional {(source, target): n}, the position of the target among the
    source's dependencies (see `proof_order`)."""
    order = order or {}

    def edge(s, t, k):
        e = {'source': s, 'target': t, 'type': k}
        if (s, t) in order:
            e['order'] = order[(s, t)]
        return e
    graph = {'version': 1, 'meta': meta, 'nodes': nodes,
             'edges': [edge(s, t, k) for (s, t), k in sorted(edges.items())]}
    os.makedirs(os.path.dirname(path), exist_ok=True)
    opener = gzip.open if path.endswith('.gz') else open  # the viewer unpacks .json.gz itself
    with opener(path, 'wt', encoding='utf-8') as f:
        json.dump(graph, f, ensure_ascii=False, separators=(',', ':'))
        f.write('\n')
    return len(nodes), len(edges)


def git_commit(root):
    """The full commit of the project's checkout, or 'main'."""
    try:
        commit = open(os.path.join(root, '.git', 'HEAD')).read().strip()
        if commit.startswith('ref:'):
            commit = open(os.path.join(root, '.git', commit[5:])).read().strip()
        return commit
    except OSError:
        return 'main'


def build(root, mg, ag, owner, out_dir, exact_path, repo, roots, main_theorems, argument_intro=None):
    """Writes the part pages and (with `exact_path`) the pages of all declarations into
    `out_dir`, and adds links, clusters and texts to the argument map `ag` (changed in place).

    `owner`: module -> part id; `repo`: the project's web address (for links to the source);
    `roots`: the project's top-level folders; `main_theorems`: where the main line starts.
    """
    modules = {n['id']: n for n in mg['nodes'] if 'path' in n}
    commit = git_commit(root)
    parts = {n['id']: n for n in ag['nodes']}
    members = collections.defaultdict(list)
    for mid, g in owner.items():
        members[g].append(mid)

    # Declarations of all files.
    decls = []
    for mid, m in modules.items():
        decls += parse_file(os.path.join(root, m['path']), mid)
    seen, unique = set(), []
    for d in decls:  # private names can repeat across files; keep the first
        if d['id'] not in seen:
            seen.add(d['id'])
            unique.append(d)
    decls = unique
    for d in decls:  # $…$ math in docstrings (Mathlib's convention), as readable text
        d['doc'] = blueprint.math_in_markdown(d['doc'])
    by_id = {d['id']: d for d in decls}
    resolver = Resolver(decls)  # before the generated declarations are added: they have no source
    if exact_path:
        opener = gzip.open if exact_path.endswith('.gz') else open
        with opener(exact_path, 'rt', encoding='utf-8') as f:
            exact = json.load(f)
        for n in exact['nodes']:
            if n['module'] not in modules:
                continue
            d = by_id.get(n['id'])
            if d:
                d['kind'] = n['kind']  # the compiled kind (instances, classes, ...) is exact
            else:  # generated declarations without source text: constructors, instances, ...
                d = {'id': n['id'], 'kind': n['kind'], 'module': n['module'], 'line': None,
                     'statement': '', 'doc': '', 'fields': []}
                decls.append(d)
                by_id[d['id']] = d
        deps = {d['id']: {} for d in decls}
        for e in exact['edges']:
            if e['source'] in by_id and e['target'] in by_id:
                deps[e['source']][e['target']] = e['type']
        exact_source = f'Lean {exact["meta"]["leanVersion"]}, {exact["meta"]["generatedAt"][:10]}'
        kind_of_edges = 'exact'
    else:
        deps = {d['id']: resolver.deps(d) for d in decls}
        kind_of_edges = 'name-resolved'
    n_edges = sum(len(v) for v in deps.values())
    print(f'{len(decls)} declarations, {n_edges} {kind_of_edges} dependencies', file=sys.stderr)

    part_of = {d['id']: owner.get(d['module']) for d in decls}
    orders = {d['id']: proof_order(resolver, d, deps[d['id']]) for d in decls}

    # Importance and clusters (only with exact edges; clusters need networkx).
    scores, idom, cluster_meta, cluster_key = {}, {}, {}, {}
    kinds = {d['id']: d['kind'] for d in decls}
    missing = [m for m in main_theorems if m not in kinds]
    if missing:
        sys.exit(f'main theorems not among the declarations: {missing}')
    main_theorems = list(main_theorems)
    if exact_path:
        pairs = [(s, t) for s, ts in deps.items() for t in ts]
        lines = {d['id']: d['lines'] for d in decls if d.get('lines')}
        scores, idom, main_size = importance.analyse(kinds, lines, pairs, main_theorems)
        roles = collections.Counter(s.get('role') for s in scores.values() if s.get('role'))
        print(f'importance: main proof {main_size} declarations; roles {dict(roles)}', file=sys.stderr)
        cluster_of = importance.clusters(kinds, pairs)
        # Clusters are named after the parts they mostly consist of; without parts, after folders.
        named_by = part_of if parts else {d['id']: '.'.join(d['module'].split('.')[:2]) for d in decls}
        cluster_meta = cluster_groups(cluster_of, named_by, parts)
        cluster_key = {v: f'c{c}' if f'c{c}' in cluster_meta else 'small' for v, c in cluster_of.items()}
        print(f'clusters: {len(cluster_meta) - 1} of at least {importance.SMALL_CLUSTER} declarations',
              file=sys.stderr)
        # Clusters on the argument map, before the parts' pages copy the part nodes.
        ag['meta']['clusters'] = cluster_meta
        ag['meta']['title'] = ARGUMENT
        ag['meta']['intro'] = argument_intro or ARGUMENT_INTRO
        for gid, part in parts.items():
            comp = collections.Counter(cluster_key[d['id']] for d in decls
                                       if part_of[d['id']] == gid and d['id'] in cluster_key)
            doc = part.get('doc', '').split(CLUSTER_MARK)[0]
            part.pop('cluster', None)
            if sum(comp.values()) >= importance.SMALL_CLUSTER:  # too few declarations to tell
                total = sum(comp.values())
                part['cluster'] = comp.most_common(1)[0][0]
                shares = [f'{n / total:.0%} {cluster_meta[c]["label"]}' for c, n in comp.most_common()
                          if n / total >= 0.05]
                doc += (f'{CLUSTER_MARK} its {total} declarations fall into ' + '; '.join(shares) +
                        '. A cluster is a group of declarations that use each other much more than '
                        'they use the rest; it is computed from the dependencies alone.')
            part['doc'] = doc

    used_by_other = collections.defaultdict(set)   # decl -> parts that use it
    used_inside = set()
    for s, ts in deps.items():
        for t in ts:
            if part_of[s] != part_of[t]:
                used_by_other[t].add(part_of[s])
            else:
                used_inside.add(t)

    imports = collections.defaultdict(list)
    for e in mg['edges']:
        if e['target'] in modules:
            imports[e['source']].append(e['target'])

    def up_href(gid):
        return f'#data={ARGUMENT_FILE}&select={quote(gid)}'

    def part_node(gid, start):
        n = parts[gid]
        links = [{'label': '↑ The argument', 'href': up_href(gid)}] if start else []
        own_links = [l for l in n.get('links', []) if not l['href'].startswith('#data=drill/')]
        # module = the part itself: in the roots for the start, external for the others
        return clean({**n, 'group': 'part' if start else n.get('group'), 'module': gid,
                      'links': links + own_links})

    def decl_node(d, group, external, all_link=True):
        g = part_of[d['id']]
        s = scores.get(d['id'], {})
        text = f'{d["doc"]}\n\n' if d['doc'] else ''
        path = modules[d['module']]['path']
        if d['statement']:
            text += f'```\n{d["statement"][:2000]}\n```'
            if d.get('variables'):
                text += ('\n\n**Declared earlier in this file.** For a theorem, Lean adds to the statement '
                         'the variables it mentions and those named with `include`; see “Reading Lean”.\n'
                         '```\n' + '\n'.join(d['variables']) + '\n```')
            links = [{'label': f'Source: {path}, line {d["line"]}',
                      'href': f'{repo}/blob/{commit}/{path}#L{d["line"]}'}] if repo else []
        else:
            text += ('*Generated by Lean* (e.g. a constructor or an instance without a name), '
                     'so it has no source text of its own.')
            links = [{'label': f'Source file: {path}', 'href': f'{repo}/blob/{commit}/{path}'}] if repo else []
        if external and g:
            links.insert(0, {'label': f'Open in its part: {parts[g].get("label", g)}',
                             'href': f'#data={drill_links(g)["results"]}&start={quote(d["id"])}'})
        if all_link and scores:
            links.insert(0, {'label': 'Open in all declarations',
                             'href': f'#data={ALL_FILE}&start={quote(d["id"])}'})
        return clean({
            'id': d['id'], 'kind': d['kind'], 'module': d['module'],
            'namespace': d['id'].rsplit('.', 1)[0] if '.' in d['id'] else '',
            'title': first_sentence(d['doc']) if d['doc'] else '',
            'doc': text, 'path': modules[d['module']]['path'], 'group': None if external else group,
            'topic': parts[g].get('label', g) if g and external else None,
            'links': links,
            'role': s.get('role'),
            'importance': {k: s[k] for k in ('share', 'restsOn', 'usedBy') if k in s} or None,
            'cluster': cluster_key.get(d['id']),
        })

    def spine_text(v, share, below, also):
        """What the main-line page says about theorem `v`."""
        g = part_of[v]
        text = (f'**On the main line:** {share[v]:.0%} of the formal proof of the main theorems '
                'is reached only through this result.')
        strands = sorted((y for y in below if share[y] >= importance.PIVOTAL), key=lambda y: -share[y])
        if len(strands) > 1:
            text += (f' Below it the proof splits into {len(strands)} strands: ' +
                     ', '.join(f'`{y.rsplit(".", 1)[-1]}` ({share[y]:.0%})' for y in strands) + '.')
        if also:
            text += (' Also used by ' + ', '.join(f'`{x.rsplit(".", 1)[-1]}`' for x in sorted(also)) +
                     ' on the main line.')
        if g:
            text += f' Part of the argument: {parts[g].get("label", g)}.'
        return text

    now = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    base_meta = {'leanVersion': mg['meta'].get('leanVersion', ''), 'generatedAt': now,
                 'source': f'{repo} @ {commit[:7]}' if repo else commit[:7], 'groups': DRILL_GROUPS}
    summary = []

    for gid, part in parts.items():
        mids = sorted(members.get(gid, []))
        links = drill_links(gid)
        label = part.get('label', gid)

        # -- files ---------------------------------------------------------------------
        nodes = [part_node(gid, True)]
        nodes[0]['links'].insert(1, {'label': 'Key results of this part', 'href': f'#data={links["results"]}'})
        edges = {}
        mset = set(mids)
        imported = {t for m in mids for t in imports.get(m, ()) if t in mset}

        # A part that is a single file has that file's name as its id: the file node then gets
        # its own id, so that the two do not merge into one node with an edge to itself.
        def fid(m):
            return f'{m} (file)' if m == gid else m

        for m in mids:
            mod = modules[m]
            node = {**{k: mod.get(k) for k in ('id', 'kind', 'module', 'namespace', 'title', 'doc',
                                                 'path', 'lines', 'declarations', 'topic', 'section')},
                    'group': 'file',
                    'links': [{'label': 'Open in the module graph', 'href': f'#data={MODULES_FILE}&start={m}'}]}
            if m == gid:
                node['id'], node['label'] = fid(m), m
            nodes.append(clean(node))
            if m not in imported:
                edges[(gid, fid(m))] = 'import'
            for t in imports.get(m, ()):
                if t in mset:
                    edges[(fid(m), fid(t))] = 'import'
        # other parts reached through imports (through files that belong to no part)
        stop = collections.defaultdict(set)
        for m, g in owner.items():
            if g != gid:
                stop[m].add(g)
        others = set()
        for m in mids:
            for _, g in contract(imports, {m: {m}}, stop):
                edges[(fid(m), g)] = 'import'
                others.add(g)
        for g in sorted(others):
            n = part_node(g, False)
            n['links'] = [{'label': 'Open its files', 'href': f'#data={drill_links(g)["files"]}'}] + n['links']
            nodes.append(n)
        nf = write(os.path.join(out_dir, links['files']),
                   {**base_meta, 'title': f'{label} — files', 'roots': [gid] + mids, 'start': gid,
                    'expandAll': len(mids) <= 120, 'note': FILES_NOTE,
                    'parent': {'label': ARGUMENT, 'href': up_href(gid)},
                    'intro': FILES_INTRO.format(part=label)}, nodes, edges)

        # -- key results ---------------------------------------------------------------
        own = [d for d in decls if part_of[d['id']] == gid]
        own_ids = {d['id'] for d in own}
        # Key results are theorems: what this part proves for the others. Definitions are
        # reached through the statements of the theorems that mention them.
        used = [d for d in own if used_by_other.get(d['id'])]
        key = [d for d in used if d['kind'] == 'theorem']
        how = 'the theorems that other parts of the argument use'
        theorems = [d for d in own if d['kind'] == 'theorem']
        if not key and len(theorems) <= 10:  # a small part at the top: all its theorems
            key, how = theorems, 'its theorems'
        if not key:  # the top of the argument: theorems that nothing in the part uses
            key = [d for d in theorems if d['id'] not in used_inside]
            how = 'the theorems that nothing else in this part uses'
        if not key:  # a part that only provides definitions
            key, how = used, 'the declarations that other parts of the argument use'
        all_key = len(key)
        users_outside = collections.Counter()
        for s_, ts in deps.items():
            for t in ts:
                if part_of[t] == gid and part_of[s_] != gid:
                    users_outside[t] += 1
        key.sort(key=lambda d: (-users_outside[d['id']], d['id']))
        key = key[:MAX_KEY]
        key_ids = {d['id'] for d in key}
        start = part_node(gid, True)
        start['links'].insert(1, {'label': 'Files of this part', 'href': f'#data={links["files"]}'})
        n_defs = sum(1 for d in used if d['kind'] != 'theorem')
        start['doc'] = (f'# {label}\n\n**{len(key)} key results** of {len(own)} declarations: {how}'
                        + (f', the {len(key)} most used of {all_key}' if all_key > len(key) else '')
                        + '. '
                        + (f'Other parts also use {n_defs} definitions of this part; they appear below '
                           'the theorems whose statements mention them (solid edges). '
                           if n_defs and key is not used else '')
                        + 'Double-click a result to see what it uses; white nodes belong to '
                          'other parts.\n\n' + part.get('doc', ''))
        nodes = [start] + [decl_node(d, 'key' if d['id'] in key_ids else 'inner', False) for d in own]
        edges = {(gid, d['id']): 'statement' for d in key}
        order = {(gid, d['id']): i for i, d in enumerate(key)}  # most used first
        ext = set()
        for d in own:
            for t, k in deps[d['id']].items():
                edges[(d['id'], t)] = k
                if t not in own_ids:
                    ext.add(t)
            for t, i in orders[d['id']].items():
                order[(d['id'], t)] = i
        for t in sorted(ext):
            nodes.append(decl_node(by_id[t], None, True))
        for n in nodes[1:]:
            users = used_by_other.get(n['id'])
            if users and n['id'] in own_ids:
                n['doc'] += '\n\nUsed by other parts: ' + '; '.join(
                    parts[u].get('label', u) for u in sorted(u for u in users if u)) + '.'
        nr = write(os.path.join(out_dir, links['results']),
                   {**base_meta, 'title': f'{label} — key results' +
                                          ('' if exact_path else ' (approximate edges)'),
                    'roots': [gid] + mids, 'start': gid,
                    'note': EXACT_NOTE.format(source=exact_source) if exact_path else DECL_NOTE,
                    'parent': {'label': ARGUMENT, 'href': up_href(gid)}, 'tree': True,
                    'intro': RESULTS_INTRO.format(part=label),
                    **({'clusters': cluster_meta} if cluster_meta else {})},
                   nodes, edges, order)
        summary.append((gid, len(mids), len(own), len(key), nf, nr))

        part['links'] = [l for l in part.get('links', []) if not l['href'].startswith('#data=drill/')]
        part['links'][:0] = [{'label': 'Drill down: key results', 'href': f'#data={links["results"]}'},
                             {'label': 'Drill down: files', 'href': f'#data={links["files"]}'}]

    if scores:
        project_meta = {**base_meta, 'roots': list(roots), 'tree': True,
                        'note': EXACT_NOTE.format(source=exact_source), 'clusters': cluster_meta}

        # -- all declarations ------------------------------------------------------------
        edges = {(s, t): k for s, ts in deps.items() for t, k in ts.items()}
        order = {(s, t): i for s, o in orders.items() for t, i in o.items()}
        n_all = write(os.path.join(out_dir, ALL_FILE),
                      {**project_meta, 'title': ALL_TITLE, 'start': main_theorems[0], 'intro': ALL_INTRO},
                      [decl_node(d, None, True, all_link=False) for d in decls], edges, order)
        print(f'{ALL_FILE}: {n_all[0]} nodes, {n_all[1]} edges', file=sys.stderr)

        # -- dependencies alone, for understanding progress -------------------------------
        # Declarations by index; `deps[i]` lists the indices that declaration i uses directly.
        # `fp`: a fingerprint of the statement text, so a mark made on an older version of the
        # proof can be recognized as possibly out of date when the statement changes.
        ids = sorted(d['id'] for d in decls)
        index = {v: i for i, v in enumerate(ids)}
        part_ids = list(parts)
        part_index = {g: i for i, g in enumerate(part_ids)}
        kind_names = sorted({kinds[v] for v in ids})

        def fingerprint(d):
            text = ' '.join((d.get('statement') or '').split())
            return hashlib.sha1(text.encode()).hexdigest()[:8] if text else ''

        compact = {
            'version': 1, 'source': base_meta['source'], 'generatedAt': now,
            'kinds': kind_names,
            'parts': part_ids,
            'partDeps': [sorted({part_index[e['target']] for e in ag['edges']
                                 if e['source'] == g and e['target'] in part_index}) for g in part_ids],
            'ids': ids,
            'kind': [kind_names.index(kinds[v]) for v in ids],
            'part': [part_index.get(part_of[v], -1) for v in ids],
            'fp': [fingerprint(by_id[v]) for v in ids],
            'deps': [sorted(index[t] for t in deps[v]) for v in ids],
        }
        with gzip.open(os.path.join(out_dir, DEPS_FILE), 'wt', encoding='utf-8') as f:
            json.dump(compact, f, ensure_ascii=False, separators=(',', ':'))
        print(f'{DEPS_FILE}: {len(ids)} declarations, {len(part_ids)} parts', file=sys.stderr)

        # -- the main line ---------------------------------------------------------------
        typed = [(s, t, k) for s, ts in deps.items() for t, k in ts.items()]
        keep, spine_edges, spine_uses = importance.spine(scores, idom, typed, main_theorems)
        share = {v: scores[v].get('share', 0) for v in keep}
        children, users = collections.defaultdict(list), collections.defaultdict(list)
        for (x, y) in spine_edges:
            children[x].append(y)
        for (x, y) in spine_uses:
            if (x, y) not in spine_edges:
                users[y].append(x)
        # In the order the description gives (the main result first).
        nodes = [{'id': SPINE_START, 'kind': 'module', 'module': by_id[main_theorems[0]]['module'], 'namespace': '',
                  'label': 'The main theorems', 'group': 'main', 'doc': SPINE_DOC.format(
                      pivotal=f'{importance.PIVOTAL:.0%}', main=main_size),
                  'links': [{'label': '↑ The argument', 'href': f'#data={ARGUMENT_FILE}'}] if parts else []}]
        for v in sorted(keep):
            n = decl_node(by_id[v], None, True)
            g = part_of[v]
            n['group'] = parts[g].get('group') if g else None
            n['label'] = v.rsplit('.', 1)[-1]  # the full name is in the details
            n['doc'] = spine_text(v, share, children[v], users[v]) + '\n\n' + n['doc']
            nodes.append(n)
        edges = {(SPINE_START, m): 'statement' for m in main_theorems}
        order = {(SPINE_START, m): i for i, m in enumerate(main_theorems)}
        for (x, y), k in spine_edges.items():
            edges[(x, y)] = k or 'proof'
        for x, ys in children.items():  # the largest strand first
            for i, y in enumerate(sorted(ys, key=lambda y: (-share[y], y))):
                order[(x, y)] = i
        n_spine = write(os.path.join(out_dir, SPINE_FILE),
                        {**project_meta, 'title': 'The main line', 'start': SPINE_START, 'intro': SPINE_INTRO,
                         'expandAll': True, 'groups': GROUPS,
                         'note': SPINE_NOTE.format(source=exact_source)},
                        nodes, edges, order)
        print(f'{SPINE_FILE}: {n_spine[0]} nodes, {n_spine[1]} edges', file=sys.stderr)

    for gid, nm, nd, nk, nf, nr in summary:
        print(f'{gid[:42]:42} files {nm:3}  decls {nd:5}  key {nk:4}  '
              f'files-graph {nf[0]}/{nf[1]}  results-graph {nr[0]}/{nr[1]}', file=sys.stderr)
    return {'commit': commit, 'declarations': len(decls), 'dependencies': n_edges,
            'mainProof': main_size if scores else None}
