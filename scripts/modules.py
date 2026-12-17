#!/usr/bin/env python3
"""Module-level graph of a Lean project, read from source files (no build needed).

Usage: python3 scripts/modules.py <project-root> <out.json> [--src src] [--start Main]

Nodes are the project's modules (kind "module") with their module doc (`/-! ... -/`),
size, and, if the project has a CONTENTS.md in the format
"- `Path/To/File` (lines): Title" under "## Part" / "### Topic" / "**Section**" headings,
their title, topic and section. Imports of other packages are grouped into one external
node per two-component prefix (e.g. `Mathlib.NumberTheory`). Edges are "import" edges:
source imports target. See docs/schema.md.
"""

import argparse
import datetime
import json
import os
import re
import subprocess
import sys

IMPORT_RE = re.compile(r'^(?:(?:public|private|meta)\s+)*import\s+([\w.À-￿]+)', re.M)
MODULE_DOC_RE = re.compile(r'/-!(.*?)-/', re.S)
DECL_DOC_RE = re.compile(
    r'/--(.*?)-/\s*(?:@\[[^\]]*\]\s*)?(?:(?:private|protected|noncomputable)\s+)*'
    r'(?:theorem|lemma|def|abbrev|structure|class|instance|inductive)\s+([^\s:({\[]+)', re.S)
CONTENTS_ENTRY_RE =re.compile(r'^- `([^`]+)` \((\d+)\): (.*)$')


def read_contents(path):
    """Map module path (with /) -> (lines, title, topic, section) from CONTENTS.md."""
    info = {}
    if not os.path.exists(path):
        return info
    part = topic = section = ''
    with open(path, encoding='utf-8') as f:
        for line in f:
            line = line.rstrip('\n')
            if line.startswith('## '):
                part, topic, section = line[3:].strip(), '', ''
            elif line.startswith('### '):
                topic, section = line[4:].strip(), ''
            elif line.startswith('**') and line.endswith('**'):
                section = line.strip('*').strip()
            else:
                m = CONTENTS_ENTRY_RE.match(line)
                if m:
                    info[m.group(1)] = (int(m.group(2)), m.group(3).strip(), topic or part, section)
    return info


def clean_doc(doc):
    lines = doc.strip('\n').split('\n')
    # remove common indentation
    indents = [len(l) - len(l.lstrip()) for l in lines if l.strip()]
    cut = min(indents) if indents else 0
    return '\n'.join(l[cut:] for l in lines).strip()


def doc_title(doc):
    for line in doc.split('\n'):
        if line.startswith('# '):
            return line[2:].strip()
    return ''


def git_commit(root):
    try:
        out = subprocess.run(['git', '-C', root, 'log', '-1', '--format=%h %ad', '--date=short'],
                             capture_output=True, text=True, check=True)
        return out.stdout.strip()
    except Exception:
        return ''


def build(root, src_dir='src', page_title='', start='Main', intro=None, roots=None):
    """The module graph of the project at `root`, with its Lean files in `root/src_dir`. With
    `roots` (top-level module names), only the files below them count as the project's own."""
    src = os.path.join(root, src_dir)
    contents = read_contents(os.path.join(root, 'CONTENTS.md'))

    modules = {}
    for dirpath, dirs, files in os.walk(src):
        dirs[:] = [d for d in dirs if not d.startswith('.')]  # .lake holds the dependencies' sources
        for name in files:
            if not name.endswith('.lean'):
                continue
            full = os.path.join(dirpath, name)
            rel = os.path.relpath(full, src)[:-5]
            with open(full, encoding='utf-8') as f:
                text = f.read()
            mod = rel.replace(os.sep, '.')
            if roots and mod.split('.')[0] not in roots:
                continue
            modules[mod] = (rel.replace(os.sep, '/'), text)

    own = set(modules)
    roots = sorted({m.split('.')[0] for m in own})
    nodes, edges, external = [], set(), {}

    for mod, (rel, text) in sorted(modules.items()):
        docs = MODULE_DOC_RE.findall(text)
        doc = clean_doc(docs[0]) if docs else ''
        if not doc:
            # No module doc: list the documented declarations instead.
            decl_docs = DECL_DOC_RE.findall(text)
            if decl_docs:
                doc = f'# {rel}\n\n' + '\n\n'.join(
                    f'**`{name}`**: {" ".join(d.split())}' for d, name in decl_docs)
        lines, title, topic, section = contents.get(
            rel, (sum(1 for l in text.split('\n') if l.strip()), '', '', ''))
        node = {
            'id': mod,
            'kind': 'module',
            'module': mod,
            'namespace': mod.rsplit('.', 1)[0] if '.' in mod else '',
            'title': title or doc_title(doc),
            'path': f'{src_dir}/{rel}.lean',
            'lines': lines,
            'declarations': len(re.findall(
                r'^(?:@\[[^\]]*\]\s*)?(?:(?:private|protected|noncomputable|nonrec)\s+)*'
                r'(?:theorem|lemma|def|abbrev|structure|class|instance|inductive)\b', text, re.M)),
        }
        if topic:
            node['topic'] = topic
        if section:
            node['section'] = section
        if doc:
            node['doc'] = doc
        nodes.append(node)

        for imp in IMPORT_RE.findall(text):
            if imp in own:
                target = imp
            else:
                parts = imp.split('.')
                target = '.'.join(parts[:2])
                external.setdefault(target, set()).add(imp)
            if target != mod:
                edges.add((mod, target))

    for ext, imported in sorted(external.items()):
        listing = '\n'.join(f'* `{m}`' for m in sorted(imported))
        nodes.append({
            'id': ext,
            'kind': 'module',
            'module': ext,
            'namespace': ext.rsplit('.', 1)[0] if '.' in ext else '',
            'title': f'{len(imported)} module(s) of {ext}',
            'doc': f'# {ext}\n\nExternal package modules imported by the project, grouped by prefix:\n\n{listing}',
        })

    commit = git_commit(root)
    graph = {
        'version': 1,
        'meta': {
            'title': page_title or os.path.basename(os.path.abspath(root)),
            'leanVersion': open(os.path.join(root, 'lean-toolchain')).read().strip().split(':v')[-1]
            if os.path.exists(os.path.join(root, 'lean-toolchain')) else '',
            'roots': roots,
            'start': start,
            **({'intro': intro} if intro else {}),
            'source': commit,
            'generatedAt': datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
        },
        'nodes': nodes,
        'edges': [{'source': s, 'target': t, 'type': 'import'} for s, t in sorted(edges)],
    }
    print(f'modules: {len(nodes)} nodes ({len(nodes) - len(external)} own, {len(external)} external groups), '
          f'{len(edges)} edges', file=sys.stderr)
    return graph


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('root')
    ap.add_argument('out')
    ap.add_argument('--src', default='src')
    ap.add_argument('--start', default='Main')
    ap.add_argument('--intro', help='text for the page\'s “About this page”')
    ap.add_argument('--title', default='')
    args = ap.parse_args()
    graph = build(args.root, args.src, args.title, args.start, args.intro)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, 'w', encoding='utf-8') as f:
        json.dump(graph, f, ensure_ascii=False, indent=1)
        f.write('\n')


if __name__ == '__main__':
    main()
