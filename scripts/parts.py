"""The parts of a proof and the argument map between them, from a proof description.

A part is a group of files, chosen in the description (descriptions/<id>.json) with selectors:

  "New.Main"                    exactly this file
  "Lib.Adelic.*"                every file below Lib.Adelic
  "New.* topic:Lower bounds"    files below New whose topic (from CONTENTS.md) is "Lower bounds"

A file selected exactly belongs to that part; otherwise to the first part whose selectors match.

X -> Y on the argument map if a declaration of X uses one of Y, directly or through declarations
that belong to no part (exact edges, from the compiled proof). Parts that use each other both
ways keep only the direction with more uses, so that the map has no cycles.
"""

import collections
import gzip
import json
import sys

# The groups of the argument map. The viewer maps the keys to colors (not the data).
GROUPS = {
    'main': {'label': 'the theorems'},
    'last': {'label': 'the last step (key theorems)'},
    'step': {'label': 'steps of the argument'},
    'known': {'label': 'known results'},
    'topic': {'label': 'topic of the argument (group of files)'},
    'theory': {'label': 'background theory (group of files)'},
}

EXACT_NOTE = ('Edges are exact uses from the compiled proofs ({source}): X → Y means a '
              'declaration of X uses one of Y, directly or through declarations that are not shown. '
              'Solid: a statement of X mentions something from Y. Dashed: only proofs use it.')


def parse_selector(text):
    """'New.* topic:X' -> (pattern, topic)."""
    pattern, _, topic = text.partition(' topic:')
    return pattern.strip(), topic.strip() or None


def matches(pattern, topic, mid, module):
    if topic is not None and module.get('topic') != topic:
        return False
    if pattern.endswith('.*'):
        return mid.startswith(pattern[:-1])
    return mid == pattern


def owners(modules, parts):
    """Module id -> id of the part it belongs to (modules of no part are left out)."""
    owner = {}
    exact = {}
    for part in parts:
        for sel in part['files']:
            pattern, topic = parse_selector(sel)
            if not pattern.endswith('.*') and topic is None:
                exact[pattern] = part['id']
    for mid, m in modules.items():
        if mid in exact:
            owner[mid] = exact[mid]
            continue
        for part in parts:
            if any(matches(*parse_selector(sel), mid, m) for sel in part['files']):
                owner[mid] = part['id']
                break
    missing = [p['id'] for p in parts if p['id'] not in set(owner.values())]
    if missing:
        sys.exit(f'parts without files: {missing}')
    return owner


def module_link(module, modules_file):
    return {'label': 'Open in the module graph', 'href': f'#data={modules_file}&start={module}'}


def load_exact(path):
    """Declaration graph from Extract.lean: (module of each declaration, successors with type, source)."""
    with gzip.open(path, 'rt', encoding='utf-8') as f:
        ex = json.load(f)
    module = {n['id']: n['module'] for n in ex['nodes']}
    succ = collections.defaultdict(dict)
    for e in ex['edges']:
        succ[e['source']][e['target']] = e['type']
    source = f'Lean {ex["meta"]["leanVersion"]}, {ex["meta"]["generatedAt"][:10]}'
    return module, succ, source


def exact_contract(module, succ, owner):
    """Uses between groups of declarations. `owner[m]` is the node that module m belongs to
    (or None). X -> Y if a declaration of X uses one of Y, directly or through declarations
    of modules without a node. Returns (weight, type): weight[(X, Y)] counts the uses, type
    is 'statement' if some statement of X directly mentions a declaration of Y."""
    node_of = {d: owner.get(m) for d, m in module.items()}
    reach = {}  # declaration without node -> nodes reached through declarations without node

    def reached(start):
        # iterative post-order DFS over declarations without a node (the graph is acyclic)
        stack = [(start, False)]
        while stack:
            x, done = stack.pop()
            if x in reach:
                continue
            if done:
                r = set()
                for t in succ.get(x, ()):
                    r |= {node_of[t]} if node_of.get(t) else reach.get(t, set())
                reach[x] = r
                continue
            stack.append((x, True))
            for t in succ.get(x, ()):
                if not node_of.get(t) and t not in reach:
                    stack.append((t, False))
        return reach[start]

    weight, etype = collections.Counter(), {}
    for s, targets in succ.items():
        a = node_of.get(s)
        if not a:
            continue
        for t, ty in targets.items():
            b = node_of.get(t)
            for c in ({b} if b else reached(t)):
                if c and c != a:
                    weight[(a, c)] += 1
                    if b and ty == 'statement':
                        etype[(a, c)] = 'statement'
    return weight, {k: etype.get(k, 'proof') for k in weight}


def acyclic(weight):
    """Edges by decreasing weight, leaving out any edge that would close a cycle.
    Returns (kept edges, dropped (a, b, weight) list)."""
    succ = collections.defaultdict(set)
    kept = set()

    def reaches(a, b):
        seen, queue = {a}, [a]
        while queue:
            x = queue.pop()
            if x == b:
                return True
            for y in succ[x] - seen:
                seen.add(y)
                queue.append(y)
        return False

    dropped = []
    for (a, b), w in sorted(weight.items(), key=lambda kv: (-kv[1], kv[0])):
        if reaches(b, a):
            dropped.append((a, b, w))
        else:
            kept.add((a, b))
            succ[a].add(b)
    return kept, dropped


def contract(imports, sources, stop):
    """For each node, the nodes reached through imports without passing another node.
    `sources[n]` are the modules node n starts from; `stop[m]` the nodes that own module m."""
    edges = set()
    for n, starts in sources.items():
        seen, queue = set(starts), list(starts)
        while queue:
            m = queue.pop()
            for t in imports.get(m, ()):
                if t in seen:
                    continue
                seen.add(t)
                found = stop.get(t, set()) - {n}
                if found:
                    for o in found:
                        edges.add((n, o))
                else:
                    queue.append(t)
    return edges


def argument_nodes(modules, parts, owner, modules_file):
    """The nodes of the argument map, one per part."""
    members = collections.defaultdict(list)
    for mid, g in owner.items():
        members[g].append(mid)
    nodes = []
    for part in parts:
        gid, mids = part['id'], sorted(members[part['id']])
        # A part of exactly one file, named by it; a folder with one file is still a group.
        single = mids == [gid] and part['files'] == [gid]
        if single:
            module = modules[gid]
            doc = part.get('doc') or module.get('doc', '')
            node = {
                'id': gid, 'kind': 'module', 'module': gid,
                'namespace': gid.rsplit('.', 1)[0] if '.' in gid else '',
                'label': part.get('label') or module.get('title') or gid,
                'title': module.get('title') or part.get('label', ''),
                'group': part.get('group', 'step'), 'path': module.get('path'), 'lines': module.get('lines'),
                'doc': doc, 'links': [module_link(gid, modules_file)],
            }
        else:
            name = part.get('name') or part.get('label') or gid
            lines_total = sum(modules[m].get('lines') or 0 for m in mids)
            sections = collections.Counter(modules[m].get('section') or '' for m in mids)
            listing = '\n'.join(f'* `{m}` — {modules[m].get("title", "")}' for m in mids)
            doc = ((part['doc'] + '\n\n') if part.get('doc') else '') + (
                f'# {name}\n\n{len(mids)} files, {lines_total:,} lines.\n\n' +
                ('Sections: ' + '; '.join(s for s in sections if s) + '\n\n' if any(sections) else '') +
                f'## Files\n\n{listing}')
            # module: the files' root folder, so the viewer does not treat the group as external
            root = parse_selector(part['files'][0])[0].split('.')[0]
            node = {
                'id': gid, 'kind': 'module', 'module': root, 'namespace': '',
                'label': part.get('label') or name,
                'title': f'{name} — {len(mids)} files', 'group': part.get('group', 'topic'),
                'lines': lines_total, 'doc': doc,
                'links': [module_link(sorted(mids, key=lambda m: -(modules[m].get('lines') or 0))[0], modules_file)],
            }
            nodes.append(node)
            continue
        nodes.append({k: v for k, v in node.items() if v not in (None, '')})
    return nodes


def argument_graph(modules, parts, owner, exact_path, meta, modules_file):
    """The argument map as a page (dict), with exact edges between the parts."""
    nodes = argument_nodes(modules, parts, owner, modules_file)
    e_module, e_succ, e_source = load_exact(exact_path)
    weight, etype = exact_contract(e_module, e_succ, owner)
    kept, dropped = acyclic(weight)
    print(f'argument map: {len(weight)} exact uses between parts, kept {len(kept)}, '
          f'left out {len(dropped)} against the dominant direction', file=sys.stderr)
    note = EXACT_NOTE.format(source=e_source) + (
        f' {len(dropped)} connections are left out because their two parts use each other both '
        'ways: only the direction with more uses is shown, so that no cycle arises.' if dropped else '')
    edges = [{'source': s, 'target': t, 'type': etype[(s, t)]} for s, t in sorted(kept)]
    return {'version': 1, 'meta': {**meta, 'groups': GROUPS, 'note': note}, 'nodes': nodes, 'edges': edges}
