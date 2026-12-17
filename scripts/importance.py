"""Importance of declarations and clusters of strongly connected results, computed from the
dependency graph (see docs/schema.md, "Importance and clusters").

- restsOn: how many declarations of the project a declaration rests on (directly or not)
- usedBy:  how many declarations of the project use it (directly or not)
- share:   the fraction of the proof of the main theorems that is reached only through it:
           X dominates Y if every chain of dependencies from the main theorems to Y passes
           through X; share = (declarations X dominates) / (declarations the main theorems use)
- role:    'pivotal' (share >= PIVOTAL), 'tool' (restsOn and usedBy both >= TOOL of the
           project), 'routine' (a short proof that rests on little, see ROUTINE_*)
- cluster: Louvain communities of the dependency graph, taken as undirected (needs networkx)
"""

import collections

PIVOTAL = 0.01          # share of the main proof
TOOL = 0.03             # fraction of the project, for both restsOn and usedBy
ROUTINE_LINES = 10      # at most this many lines of source (statement and proof)
ROUTINE_RESTS_ON = 20   # resting on at most this many declarations of the project
VIRTUAL_ROOT = '⊤'  # stands for all main theorems at once

SMALL_CLUSTER = 20       # clusters with fewer declarations share the key `small`


def postorder(nodes, succ, roots=None):
    """Depth-first postorder (iterative), from `roots` or from every node."""
    order, seen = [], set()
    for r in (roots if roots is not None else nodes):
        if r in seen:
            continue
        seen.add(r)
        stack = [(r, iter(succ.get(r, ())))]
        while stack:
            v, it = stack[-1]
            for w in it:
                if w not in seen:
                    seen.add(w)
                    stack.append((w, iter(succ.get(w, ()))))
                    break
            else:
                order.append(v)
                stack.pop()
    return order


def closure_sizes(nodes, succ, pred):
    """({id: restsOn}, {id: usedBy}), with bit sets over a postorder."""
    order = postorder(nodes, succ)
    bit = {v: 1 << i for i, v in enumerate(order)}
    below, above = {}, {}
    for v in order:  # successors come first (dependencies are acyclic)
        b = 0
        for w in succ.get(v, ()):
            b |= below.get(w, 0) | bit[w]
        below[v] = b
    for v in reversed(order):
        b = 0
        for p in pred.get(v, ()):
            b |= above.get(p, 0) | bit[p]
        above[v] = b
    return ({v: bin(b).count('1') for v, b in below.items()},
            {v: bin(b).count('1') for v, b in above.items()})


def dominators(root, succ, pred):
    """Immediate dominators of the nodes reachable from `root` (Cooper, Harvey, Kennedy)."""
    rpo = postorder(None, succ, [root])[::-1]
    index = {v: i for i, v in enumerate(rpo)}
    idom = {root: root}

    def intersect(a, b):
        while a != b:
            while index[a] > index[b]:
                a = idom[a]
            while index[b] > index[a]:
                b = idom[b]
        return a

    changed = True
    while changed:
        changed = False
        for v in rpo[1:]:
            ps = [p for p in pred.get(v, ()) if p in idom and p in index]
            new = ps[0]
            for p in ps[1:]:
                new = intersect(p, new)
            if idom.get(v) != new:
                idom[v] = new
                changed = True
    return idom, rpo


def analyse(kinds, lines, edges, main_theorems):
    """kinds: {id: kind}; lines: {id: source lines} (missing: generated, no source);
    edges: iterable of (source, target); main_theorems: the roots of the proof.
    Returns ({id: info}, idom, main_size), where info has restsOn, usedBy, share, role."""
    succ, pred = collections.defaultdict(set), collections.defaultdict(set)
    for s, t in edges:
        if s != t and s in kinds and t in kinds:
            succ[s].add(t)
            pred[t].add(s)
    rests_on, used_by = closure_sizes(list(kinds), succ, pred)

    succ[VIRTUAL_ROOT] = set(main_theorems)
    for m in main_theorems:
        pred[m].add(VIRTUAL_ROOT)
    idom, rpo = dominators(VIRTUAL_ROOT, succ, pred)
    for m in main_theorems:
        pred[m].discard(VIRTUAL_ROOT)
    del succ[VIRTUAL_ROOT]
    dominated = collections.Counter()
    for v in reversed(rpo):
        if v != VIRTUAL_ROOT:
            dominated[v] += 1
            dominated[idom[v]] += dominated[v]
    main_size = len(rpo) - 1

    n = len(kinds)
    info = {}
    for v, kind in kinds.items():
        i = {'restsOn': rests_on.get(v, 0), 'usedBy': used_by.get(v, 0)}
        if v in idom and v != VIRTUAL_ROOT:
            i['share'] = round(dominated[v] / main_size, 4)
        if kind == 'theorem':
            if i.get('share', 0) >= PIVOTAL:
                i['role'] = 'pivotal'
            elif i['restsOn'] >= TOOL * n and i['usedBy'] >= TOOL * n:
                i['role'] = 'tool'
            elif lines.get(v, 0) <= ROUTINE_LINES and i['restsOn'] <= ROUTINE_RESTS_ON:
                i['role'] = 'routine'
        info[v] = i
    return info, idom, main_size


def spine(info, idom, succ_edges, main_theorems):
    """The main line: the main theorems and the pivotal theorems.

    Returns (ids, tree, uses): `tree` maps (X, Y) to the type of the direct edge X -> Y (None
    if X uses Y only indirectly) for the dominator tree restricted to these theorems: Y's
    parent is the nearest of them that dominates Y; a theorem dominated by none (the root of
    the main line) hangs below every main theorem that uses it. `uses` maps (X, Y) likewise
    for every X that reaches Y without passing another of them, tree edges included."""
    keep = set(main_theorems) | {v for v, i in info.items() if i.get('role') == 'pivotal'}
    succ = collections.defaultdict(dict)
    for s, t, k in succ_edges:
        succ[s][t] = k
    uses = {}
    for x in keep:
        seen, stack = {x}, [x]
        while stack:
            v = stack.pop()
            for w in succ.get(v, ()):
                if w in seen:
                    continue
                seen.add(w)
                if w in keep:
                    uses[(x, w)] = succ[x].get(w)
                else:
                    stack.append(w)
    tree = {}
    for y in keep - set(main_theorems):
        x = idom.get(y)
        while x is not None and x != VIRTUAL_ROOT and x not in keep:
            x = idom.get(x)
        if x is not None and x != VIRTUAL_ROOT:
            tree[(x, y)] = uses.get((x, y), succ[x].get(y))
        else:
            for m in main_theorems:
                if (m, y) in uses:
                    tree[(m, y)] = uses[(m, y)]
    return keep, tree, uses


def clusters(kinds, edges, resolution=1.0, seed=1):
    """{id: cluster number}, clusters numbered by size (0 = largest). Louvain on the
    undirected dependency graph; declarations without edges get no cluster."""
    import networkx as nx  # only needed here: pip install networkx
    g = nx.Graph()
    for s, t in edges:
        if s != t and s in kinds and t in kinds:
            if g.has_edge(s, t):
                g[s][t]['weight'] += 1
            else:
                g.add_edge(s, t, weight=1)
    communities = nx.community.louvain_communities(g, weight='weight', resolution=resolution, seed=seed)
    communities.sort(key=lambda c: (-len(c), min(c)))
    return {v: i for i, c in enumerate(communities) for v in c}
