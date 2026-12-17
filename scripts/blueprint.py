"""Reads a leanblueprint (https://github.com/PatrickMassot/leanblueprint): its chapters and numbered
items (definitions, lemmas, theorems...), what each item uses, and which Lean declarations
formalize it.

    \\begin{lemma}[Title]\\label{key}\\lean{Some.decl, Other.decl}\\leanok
      statement, may contain \\uses{a, b}
    \\end{lemma}
    \\begin{proof}\\uses{c, d}\\leanok ... \\end{proof}

\\uses in the statement are statement dependencies, \\uses in the proof proof dependencies.
\\leanok in the statement: the statement is formalized; in the proof: the proof is.
"""

import collections
import os
import re

ITEM_ENVS = ('definition', 'lemma', 'theorem', 'proposition', 'corollary')
INPUT = re.compile(r'\\(?:input|include)\{([^}]+)\}')  # applied after comments are stripped
CHAPTER = re.compile(r'\\chapter\*?\{((?:[^{}]|\{[^{}]*\})*)\}')
BEGIN = re.compile(r'\\begin\{(' + '|'.join(ITEM_ENVS) + r'|proof)\}')
LABEL = re.compile(r'\\label\{([^}]+)\}')
LEAN = re.compile(r'\\lean\{([^}]+)\}')
USES = re.compile(r'\\uses\{([^}]*)\}')
LEANOK = re.compile(r'\\leanok\b')
MATHLIBOK = re.compile(r'\\mathlibok\b')


def strip_comments(tex):
    return re.sub(r'(?<!\\)%.*', '', tex)


def read_tree(path, seen=None):
    """The text of `path` with every \\input / \\include expanded, in order."""
    seen = seen if seen is not None else set()
    if path in seen or not os.path.exists(path):
        return ''
    seen.add(path)
    text = strip_comments(open(path, encoding='utf-8').read())
    base = os.path.dirname(path)

    def expand(m):
        name = m.group(1).strip()
        child = os.path.join(base, name if name.endswith('.tex') else name + '.tex')
        if not os.path.exists(child):  # inputs are often relative to the main file's folder
            child = os.path.join(os.path.dirname(base), name if name.endswith('.tex') else name + '.tex')
        return read_tree(child, seen)

    return INPUT.sub(expand, text)


def env_body(tex, start, env):
    """The body of the environment whose \\begin ends at `start`, and where its \\end ends."""
    end_tag = f'\\end{{{env}}}'
    depth, i = 1, start
    begin_tag = f'\\begin{{{env}}}'
    while depth:
        nb, ne = tex.find(begin_tag, i), tex.find(end_tag, i)
        if ne < 0:
            return tex[start:], len(tex)
        if 0 <= nb < ne:
            depth, i = depth + 1, nb + len(begin_tag)
        else:
            depth, i = depth - 1, ne + len(end_tag)
    return tex[start:i - len(end_tag)], i


def optional_title(body):
    """'[Title] rest' -> ('Title', 'rest'), with nested brackets and braces."""
    s = body.lstrip()
    if not s.startswith('['):
        return '', body
    depth = 0
    for i, ch in enumerate(s):
        if ch in '[{':
            depth += 1
        elif ch in ']}':
            depth -= 1
            if depth == 0:
                return s[1:i].strip(), s[i + 1:]
    return '', body


def names(m_list):
    return [n.strip() for m in m_list for n in m.split(',') if n.strip()]


def clean_statement(body):
    """The statement's text, without the blueprint's own macros."""
    for rx in (LABEL, LEAN, USES):
        body = rx.sub('', body)
    body = LEANOK.sub('', MATHLIBOK.sub('', body))
    body = re.sub(r'\\(?:begin|end)\{(?:equation|align|split|aligned)\*?\}', '$$', body)
    return re.sub(r'[ \t]*\n[ \t]*', '\n', body).strip()


def read(main_tex):
    """{'chapters': [{id, title, items: [key...]}], 'items': {key: item}} in the blueprint's order.
    An item: key, env, title, chapter, lean (names), statementOk, proofOk, mathlibOk,
    uses: {key: 'statement' | 'proof'}, text (the statement, LaTeX)."""
    tex = read_tree(main_tex)
    chapters, items = [], {}
    marks = [(m.start(), 'chapter', m) for m in CHAPTER.finditer(tex)]
    marks += [(m.start(), 'env', m) for m in BEGIN.finditer(tex)]
    last = None
    for _, what, m in sorted(marks, key=lambda x: x[0]):
        if what == 'chapter':
            title = re.sub(r'\\texorpdfstring\{([^{}]*)\}\{([^{}]*)\}', r'\2', m.group(1))
            title = title.replace('\\%', '%')
            title = re.sub(r'\\[a-zA-Z]+\s*', '', title).replace('{', '').replace('}', '').strip()
            chapters.append({'id': f'ch{len(chapters) + 1}', 'title': title, 'items': []})
            last = None
            continue
        env = m.group(1)
        body, _ = env_body(tex, m.end(), env)
        if env == 'proof':
            if last is not None:  # a proof belongs to the item right before it
                item = items[last]
                for k in names(USES.findall(body)):
                    item['uses'].setdefault(k, 'proof')
                item['proofOk'] = bool(LEANOK.search(body))
                last = None
            continue
        if not chapters:
            chapters.append({'id': 'ch0', 'title': 'Preliminaries', 'items': []})
        title, rest = optional_title(body)
        labels = LABEL.findall(rest)
        if not labels:
            last = None
            continue
        key = labels[0]
        items[key] = {
            'key': key, 'env': env, 'title': title, 'chapter': chapters[-1]['id'],
            'lean': names(LEAN.findall(rest)),
            'statementOk': bool(LEANOK.search(rest)),
            'proofOk': env == 'definition' and bool(LEANOK.search(rest)),
            'mathlibOk': bool(MATHLIBOK.search(rest)),
            'uses': {k: 'statement' for k in names(USES.findall(rest))},
            'text': clean_statement(rest),
        }
        chapters[-1]['items'].append(key)
        last = key
    for item in items.values():
        item['uses'] = {k: t for k, t in item['uses'].items() if k in items and k != item['key']}
    return {'chapters': [c for c in chapters if c['items']], 'items': items}


if __name__ == '__main__':
    import json
    import sys
    bp = read(sys.argv[1])
    print(json.dumps({'chapters': [(c['id'], c['title'], len(c['items'])) for c in bp['chapters']],
                      'items': len(bp['items'])}, ensure_ascii=False, indent=1))


# ---- LaTeX to readable text ------------------------------------------------------------------

BB = {'C': 'ℂ', 'Z': 'ℤ', 'E': '𝔼', 'F': '𝔽', 'H': 'ℍ', 'P': 'ℙ', 'I': '𝕀', 'N': 'ℕ', 'Q': 'ℚ', 'R': 'ℝ', 'T': '𝕋'}
SYMBOLS = {
    'leq': '≤', 'le': '≤', 'geq': '≥', 'ge': '≥', 'neq': '≠', 'ne': '≠', 'subset': '⊂', 'subseteq': '⊆',
    'supset': '⊃', 'in': '∈', 'notin': '∉', 'cap': '∩', 'cup': '∪', 'bigcup': '⋃', 'bigcap': '⋂',
    'times': '×', 'cdot': '·', 'to': '→', 'mapsto': '↦', 'rightarrow': '→', 'Rightarrow': '⇒',
    'implies': '⇒', 'iff': '⇔', 'infty': '∞', 'approx': '≈', 'sim': '∼', 'equiv': '≡', 'll': '≪',
    'gg': '≫', 'pm': '±', 'circ': '∘', 'ldots': '…', 'dots': '…', 'cdots': '⋯', 'forall': '∀',
    'exists': '∃', 'ell': 'ℓ', 'sum': 'Σ', 'prod': 'Π', 'emptyset': '∅', 'setminus': '∖', 'mid': '|',
    'lvert': '|', 'rvert': '|', 'vert': '|', 'Vert': '‖', 'lVert': '‖', 'rVert': '‖', 'langle': '⟨',
    'rangle': '⟩', 'partial': '∂', 'nabla': '∇', 'oplus': '⊕', 'otimes': '⊗', 'wedge': '∧', 'vee': '∨',
    'neg': '¬', 'prime': '′', 'quad': ' ', 'qquad': ' ', 'colon': ':', 'log': 'log', 'exp': 'exp',
    'max': 'max', 'min': 'min', 'sup': 'sup', 'inf': 'inf', 'dim': 'dim', 'dist': 'dist', 'lim': 'lim',
    'alpha': 'α', 'beta': 'β', 'gamma': 'γ', 'delta': 'δ', 'epsilon': 'ε', 'varepsilon': 'ε',
    'zeta': 'ζ', 'eta': 'η', 'theta': 'θ', 'iota': 'ι', 'kappa': 'κ', 'lambda': 'λ', 'mu': 'μ',
    'nu': 'ν', 'xi': 'ξ', 'pi': 'π', 'rho': 'ρ', 'sigma': 'σ', 'tau': 'τ', 'phi': 'φ', 'varphi': 'φ',
    'chi': 'χ', 'psi': 'ψ', 'omega': 'ω', 'Gamma': 'Γ', 'Delta': 'Δ', 'Theta': 'Θ', 'Lambda': 'Λ',
    'Xi': 'Ξ', 'Pi': 'Π', 'Sigma': 'Σ', 'Phi': 'Φ', 'Psi': 'Ψ', 'Omega': 'Ω',
}
ACCENT = {'tilde': '\u0303', 'bar': '\u0304', 'hat': '\u0302'}
SUP = str.maketrans('0123456789+-=()nikmd', '⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿⁱᵏᵐᵈ')
SUB = str.maketrans('0123456789+-=()aeijkmnoprstx', '₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎ₐₑᵢⱼₖₘₙₒₚᵣₛₜₓ')
ARG = r'\{((?:[^{}]|\{(?:[^{}]|\{[^{}]*\})*\})*)\}'  # a braced argument, nested up to two levels


def script(text, table, mark):
    """x^{12} -> x¹², or x^(…) when some character has no superscript form."""
    t = text.strip()
    return t.translate(table) if all(c in table_chars(table) for c in t) else f'{mark}({t})' if len(t) > 1 else f'{mark}{t}'


def table_chars(table):
    return {chr(k) for k in table}


def tex_to_text(tex, ref=lambda key: key):
    """LaTeX source of a statement -> readable text with Unicode math. `ref(key)` names an item."""
    s = re.sub(r'\\\[|\\\]', '\n\n', tex)  # display math on a line of its own
    s = re.sub(r'\\(?:C|c)ref\{([^}]*)\}|\\ref\{([^}]*)\}',
               lambda m: ', '.join(ref(k.strip()) for k in (m.group(1) or m.group(2)).split(',')), s)
    s = re.sub(r'\\eqref\{[^}]*\}', '(above)', s)
    s = re.sub(r'\\(?:cite|footnote|index|nonumber|notag|label)\b(\[[^\]]*\])?(\{[^}]*\})?', '', s)
    s = re.sub(r'\\(?:bb|mathbb\{?)\s*([A-Za-z])\}?', lambda m: BB.get(m.group(1).upper(), m.group(1)), s)
    s = re.sub(r'\\bf\s*([A-Za-z])', lambda m: BB.get(m.group(1), m.group(1)), s)
    s = re.sub(r'\\([CZEFNR])(?![A-Za-z])', lambda m: BB[m.group(1)], s)
    for _ in range(3):  # nested fractions and roots
        s = re.sub(r'\\[td]?frac' + ARG + ARG, lambda m: f'{wrap(m.group(1))}/{wrap(m.group(2))}', s)
        s = re.sub(r'\\sqrt' + ARG, lambda m: f'√{wrap(m.group(1))}', s)
        s = re.sub(r'\\(?:tilde|widetilde)' + ARG, lambda m: m.group(1) + '\u0303', s)
        s = re.sub(r'\\(?:bar|overline)' + ARG, lambda m: m.group(1) + '\u0304', s)
        s = re.sub(r'\\(?:hat|widehat)' + ARG, lambda m: m.group(1) + '\u0302', s)
        s = re.sub(r'\\(?:mathrm|mathbf|mathcal|mathit|mathsf|text|textrm|textit|emph|textbf|operatorname|mathop|ind|lo)' + ARG,
                   r'\1', s)
    s = re.sub(r'\\(tilde|bar|hat)\s*([A-Za-z])', lambda m: m.group(2) + ACCENT[m.group(1)], s)
    s = re.sub(r'\\(?:left|right|big|Big|bigg|Bigg)[lr]?(?![a-zA-Z])', '', s)
    s = re.sub(r'\\([a-zA-Z]+)', lambda m: SYMBOLS.get(m.group(1), m.group(1)), s)
    s = re.sub(r'\\([{}%&#_$|])', r'\1', s)
    s = re.sub(r'\\[,;:! ]|~', ' ', s).replace('\\\\', '\n')
    for _ in range(2):
        s = re.sub(r'\s*\^\s*' + ARG, lambda m: script(m.group(1), SUP, '^'), s)
        s = re.sub(r'_\s*' + ARG, lambda m: script(m.group(1), SUB, '_'), s)
    s = re.sub(r'\^([0-9a-z])', lambda m: m.group(1).translate(SUP), s)
    s = re.sub(r'_([0-9aeijkmnoprstx])(?![A-Za-z0-9])', lambda m: m.group(1).translate(SUB), s)
    s = s.replace('$$', '\n').replace('$', '').replace('{', '').replace('}', '')
    s = re.sub(r'\n\s*\n+', '\x00', s)  # paragraphs
    s = re.sub(r'\s+', ' ', s).replace(' \x00', '\x00').replace('\x00 ', '\x00')
    return s.replace('\x00', '\n\n').strip()


def wrap(t):
    t = t.strip()
    return t if re.fullmatch(r'[\w\\]+', t) else f'({t})'


# ---- pages for the viewer ----------------------------------------------------------------------

ROOT = 'main-results'  # the node above the chapters on the argument map
ENV_NAMES = {'definition': 'Definition', 'lemma': 'Lemma', 'theorem': 'Theorem',
             'proposition': 'Proposition', 'corollary': 'Corollary'}
CHAPTER_GROUPS = {
    'main': {'label': 'chapter with a main result'},
    'step': {'label': 'chapter of the argument'},
    'theory': {'label': 'background chapter (used, uses no other)'},
}
ITEM_GROUPS = {
    'part': {'label': 'the chapter (start)'},
    'key': {'label': 'used by other chapters'},
    'inner': {'label': 'used only inside this chapter'},
}


def slug(text):
    return re.sub(r'[^a-z0-9]+', '-', text.lower()).strip('-')


def lean_uses(items, decls, succ):
    """{item: items whose declarations its own declarations use}, directly or through declarations
    that no item names. Also returns owner: declaration -> the first item that names it."""
    owner = {}
    for key, item in items.items():
        for name in item['lean']:
            if name in decls:
                owner.setdefault(name, key)
    memo = {}

    def through(d, stack):
        """Items reached from declaration d (without an item) through declarations without one."""
        if d in memo:
            return memo[d]
        out = set()
        stack.add(d)
        for t in succ.get(d, ()):
            if t in owner:
                out.add(owner[t])
            elif t not in stack:
                out |= through(t, stack)
        stack.discard(d)
        memo[d] = out
        return out

    uses = collections.defaultdict(set)
    for d, key in owner.items():
        for t in succ.get(d, ()):
            reached = {owner[t]} if t in owner else through(t, set())
            uses[key] |= reached - {key}
    return uses, owner


def pages(bp, decls, succ, main_theorems, lean_source, blueprint_url=None, decls_file='declarations.json.gz'):
    """The argument map (one node per chapter) and one page per chapter, from a blueprint.
    `decls`: the project's declarations; `succ`: their exact dependencies.
    Returns (argument graph, {file: chapter page}, {declaration: chapter id}, stats)."""
    items, chapters = bp['items'], bp['chapters']
    chapter_of = {k: it['chapter'] for k, it in items.items()}
    number = {}
    for ci, ch in enumerate(chapters, 1):
        for ii, key in enumerate(ch['items'], 1):
            number[key] = f'{ci}.{ii}'
    ch_by_id = {ch['id']: ch for ch in chapters}
    ch_node = {ch['id']: slug(ch['title']) or ch['id'] for ch in chapters}

    def name(key):
        it = items[key]
        return f'{ENV_NAMES[it["env"]]} {number[key]}' + (f' ({it["title"]})' if it['title'] else '')

    def ref(key):
        return name(key) if key in items else key

    luses, owner = lean_uses(items, decls, succ)
    formalized_in_project = {k for k, it in items.items() if any(owner.get(n) == k for n in it['lean'])}
    reach_memo = {}

    def lean_reach(key):
        """Items whose declarations the Lean code of `key` uses, directly or through any other
        declarations (also those of other items)."""
        if key not in reach_memo:
            seen = set()
            todo = [n for n in items[key]['lean'] if owner.get(n) == key]
            while todo:
                for t in succ.get(todo.pop(), ()):
                    if t not in seen:
                        seen.add(t)
                        todo.append(t)
            reach_memo[key] = {owner[d] for d in seen if d in owner} - {key}
        return reach_memo[key]

    # Chapters: arrows from blueprint \uses, a statement arrow if some statement use crosses.
    weight, etype = collections.Counter(), {}
    for k, it in items.items():
        for u, t in it['uses'].items():
            a, b = ch_node[chapter_of[k]], ch_node[chapter_of[u]]
            if a != b:
                weight[(a, b)] += 1
                if t == 'statement' or etype.get((a, b)) == 'statement':
                    etype[(a, b)] = 'statement'
                else:
                    etype[(a, b)] = 'proof'
    kept, dropped = parts_acyclic(weight)
    main_items = {k for k, it in items.items() if set(it['lean']) & set(main_theorems)}
    main_chapters = {ch_node[chapter_of[k]] for k in main_items}
    used = {b for _, b in kept}
    using = {a for a, _ in kept}
    group = {}
    for ch in chapters:
        n = ch_node[ch['id']]
        group[n] = 'main' if n in main_chapters else 'theory' if n in used and n not in using else 'step'

    used_elsewhere = {u for k, it in items.items() for u in it['uses'] if chapter_of[u] != chapter_of[k]}
    files, arg_nodes = {}, []
    lean_link = lambda n: {'label': f'Lean: {n}', 'href': f'#data={decls_file}&start={n}'}

    def item_doc(key):
        it = items[key]
        lines = [f'# {name(key)}', '', tex_to_text(it['text'], ref), '']
        status = ('formalized' if it['statementOk'] and it['proofOk'] else
                  'statement formalized, proof not yet' if it['statementOk'] else 'not formalized yet')
        if it['lean']:
            where = [f'`{n}`' + ('' if n in decls else ' (in Mathlib or another package)') for n in it['lean']]
            lines.append(f'**Lean:** {status}: ' + ', '.join(where) + '.')
        else:
            lines.append(f'**Lean:** {status}; the blueprint names no declaration.')
        if key in formalized_in_project:
            claimed = {u for u in it['uses'] if u in formalized_in_project}
            actual = luses.get(key, set())
            both, only_bp, only_lean = claimed & actual, claimed - actual, actual - claimed
            via = {u for u in only_bp if u in lean_reach(key)}
            only_bp -= via
            parts = [f'of the {len(claimed)} uses the blueprint lists (and Lean has), the Lean proof '
                     f'confirms {len(both) + len(via)}' + (f', {len(via)} of them through other items' if via else '')
                     + '.' if claimed else 'the blueprint lists no uses that Lean has.']
            if via:
                parts.append('Used through other items: ' + ', '.join(sorted(map(name, via))) + '.')
            if only_bp:
                parts.append('Listed, but not used by the Lean code: ' + ', '.join(sorted(map(name, only_bp))) + '.')
            if only_lean:
                parts.append(f'The Lean code also uses {len(only_lean)} item(s) the blueprint does not list: '
                             + ', '.join(sorted(map(name, only_lean))[:8]) + (' …' if len(only_lean) > 8 else '') + '.')
            lines += ['', '**Blueprint and Lean compared:** ' + ' '.join(parts)]
        return '\n'.join(lines).strip()

    def item_node(key, external):
        it = items[key]
        node = {
            'id': f'bp:{key}', 'kind': 'def' if it['env'] == 'definition' else 'theorem',
            'module': f'blueprint.{ch_node[chapter_of[key]]}', 'namespace': '',
            'label': it['title'] or f'{ENV_NAMES[it["env"]]} {number[key]}',
            'title': name(key), 'doc': item_doc(key),
            'links': [lean_link(n) for n in it['lean'] if n in decls],
        }
        own_decl = next((n for n in it['lean'] if owner.get(n) == key), None)
        if own_decl:
            node['decl'] = own_decl  # marks of understanding belong to the declaration
        if not external:
            node['group'] = 'key' if key in used_elsewhere else 'inner'
        else:
            node['links'].insert(0, {'label': f'Its chapter: {ch_by_id[chapter_of[key]]["title"]}',
                                     'href': f'#data=drill/{ch_node[chapter_of[key]]}-results.json'})
        return node

    for ci, ch in enumerate(chapters, 1):
        n = ch_node[ch['id']]
        own = ch['items']
        inner_used = {u for k in own for u in items[k]['uses'] if chapter_of[u] == ch['id']}
        tops = [k for k in own if k not in inner_used]
        doc_items = '\n'.join(f'- **{name(k)}**' for k in own)
        start = {
            'id': n, 'kind': 'module', 'module': f'blueprint.{n}', 'namespace': '', 'group': 'part',
            'label': ch['title'], 'title': f'Chapter {ci}: {ch["title"]}',
            'doc': f'# Chapter {ci}: {ch["title"]}\n\n{len(own)} items. The arrows are the blueprint\'s '
                   f'`\\uses`: solid if a statement uses the item, dashed if only a proof does. White '
                   f'nodes belong to other chapters.\n\n{doc_items}',
            'links': [{'label': '↑ The argument', 'href': f'#data=argument.json&select={n}'}],
        }
        nodes = {start['id']: start}
        edges = [{'source': n, 'target': f'bp:{k}', 'type': 'statement', 'order': i} for i, k in enumerate(tops)]
        for k in own:
            nodes[f'bp:{k}'] = item_node(k, False)
            for i, (u, t) in enumerate(items[k]['uses'].items()):
                if f'bp:{u}' not in nodes:
                    nodes[f'bp:{u}'] = item_node(u, chapter_of[u] != ch['id'])
                edges.append({'source': f'bp:{k}', 'target': f'bp:{u}', 'type': t, 'order': i})
        file = f'drill/{n}-results.json'
        files[file] = {'version': 1, 'meta': {
            'title': f'{ch["title"]} — blueprint', 'roots': [f'blueprint.{n}'], 'start': n, 'tree': True,
            'groups': ITEM_GROUPS, 'source': lean_source,
            'parent': {'label': 'The argument', 'href': f'#data=argument.json&select={n}'},
            'intro': f'The items of the blueprint chapter “{ch["title"]}” and what each uses, as the '
                     f'blueprint states it. Click an item for its statement, its Lean declarations, and '
                     f'how the blueprint compares with the Lean code.',
            'note': 'Arrows are the blueprint\'s `\\uses`, written by its authors. The comparison with '
                    f'Lean uses the exact dependencies of the compiled proof ({lean_source}).',
        }, 'nodes': list(nodes.values()), 'edges': edges}
        links = [{'label': 'The chapter\'s items', 'href': f'#data={file}'}]
        if blueprint_url:
            links.append({'label': 'The blueprint (web)', 'href': blueprint_url})
        arg_nodes.append({
            'id': n, 'kind': 'module', 'module': f'blueprint.{n}', 'namespace': '', 'group': group[n],
            'label': ch['title'], 'title': f'Chapter {ci}: {ch["title"]}',
            'doc': f'# Chapter {ci}: {ch["title"]}\n\n{len(own)} items of the blueprint:\n\n{doc_items}',
            'links': links,
        })

    arg_edges = [{'source': a, 'target': b, 'type': etype[(a, b)]} for a, b in sorted(kept)]
    # A root above the chapters that no other chapter uses, so that the whole map hangs below it.
    tops = [x['id'] for x in arg_nodes if x['id'] not in used]
    tops.sort(key=lambda c: (group[c] != 'main', [x['id'] for x in arg_nodes].index(c)))
    names_main = ', '.join(f'`{m}`' for m in main_theorems)
    arg_nodes.insert(0, {
        'id': ROOT, 'kind': 'module', 'module': f'blueprint.{ROOT}', 'namespace': '', 'group': 'main',
        'label': 'The main results', 'title': 'The main results',
        'doc': f'# The main results\n\nThe chapters of the blueprint that no other chapter uses: the end '
               f'points of the argument. The main theorems in Lean: {names_main}.',
    })
    arg_edges = [{'source': ROOT, 'target': c, 'type': 'statement', 'order': i} for i, c in enumerate(tops)] + arg_edges
    claimed = sum(1 for k in formalized_in_project for u in items[k]['uses'] if u in formalized_in_project)
    confirmed = sum(1 for k in formalized_in_project for u in items[k]['uses']
                    if u in formalized_in_project and u in luses.get(k, set()))
    indirect = sum(1 for k in formalized_in_project for u in items[k]['uses']
                   if u in formalized_in_project and u not in luses.get(k, set()) and u in lean_reach(k))
    note = (f'From the blueprint: {len(items)} items in {len(chapters)} chapters. X → Y means an item of '
            f'X uses one of Y, by the blueprint\'s `\\uses`. Solid: a statement uses it; dashed: only '
            f'proofs do. The Lean code confirms {confirmed + indirect} of the {claimed} uses between formalized items'
            + (f', {indirect} of them through other items.' if indirect else '.'))
    if dropped:
        note += (f' {len(dropped)} arrows are left out because their two chapters use each other both ways: '
                 'only the direction with more uses is shown.')
    start = ROOT
    argument = {'version': 1, 'meta': {
        'title': 'The argument', 'start': start, 'expandAll': True, 'groups': CHAPTER_GROUPS,
        'roots': ['blueprint'], 'source': lean_source, 'note': note,
        'tour': [{'id': x['id'], 'note': x['title']} for x in arg_nodes],
    }, 'nodes': arg_nodes, 'edges': arg_edges}
    part_of_decl = {d: ch_node[chapter_of[k]] for d, k in owner.items()}
    stats = {'items': len(items), 'chapters': len(chapters), 'uses': sum(len(i['uses']) for i in items.values()),
             'claimed': claimed, 'confirmed': confirmed, 'indirect': indirect}
    return argument, files, part_of_decl, stats


def parts_acyclic(weight):
    import parts as parts_py
    return parts_py.acyclic(weight)


def math_in_markdown(md):
    """Markdown with $…$ / $$…$$ math (as in Lean docstrings) -> the math in Unicode text. Code
    (``` blocks and `spans`) is left as it is; text without $ is returned unchanged."""
    if '$' not in md:
        return md
    out = []
    for i, part in enumerate(re.split(r'(```.*?```|`[^`\n]*`)', md, flags=re.S)):
        if i % 2:  # code
            out.append(part)
            continue
        part = re.sub(r'\$\$(.+?)\$\$', lambda m: '\n\n' + tex_to_text(m.group(1)) + '\n\n', part, flags=re.S)
        if len(re.findall(r'(?<!\\)\$', part)) % 2:  # unpaired: a typo in the source; leave it as written
            out.append(part)
            continue
        part = re.sub(r'(?<!\\)\$((?:[^$\n]|\n(?!\s*\n))+?)\$', lambda m: tex_to_text(m.group(1)), part)
        out.append(part)
    return ''.join(out)
