#!/usr/bin/env python3
"""Makes a proof bundle (docs/bundle-format.md) for the generic viewer.

    python3 scripts/make_bundle.py <description.json> <project root> <decls.json.gz> <out dir>

<description.json>  what only a person can say about the proof: title, texts, main theorems,
                    and optionally its parts and a reading path (descriptions/<id>.json)
<project root>      a checkout of the project at the commit that was built
<decls.json.gz>     the declarations and their exact dependencies, from Extract.lean on the
                    built project (see scripts/extract.sh)
<out dir>           the bundle; an earlier bundle there is replaced, any other non-empty
                    folder is refused

Without parts in the description, the bundle has no argument map: it starts at the main line.
"""

import datetime
import gzip
import json
import os
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import drilldown  # noqa: E402
import modules as modules_py  # noqa: E402
import parts as parts_py  # noqa: E402

FORMAT = 'lean-proof-map/1'
PAGE_FILES = {
    'argument': drilldown.ARGUMENT_FILE,
    'mainline': drilldown.SPINE_FILE,
    'declarations': drilldown.ALL_FILE,
    'files': drilldown.MODULES_FILE,
}
MODULES_INTRO = ('Files and imports: how the code is organized, not how the argument runs. An import says '
                 'that a file uses something from another, not what.')


def now():
    return datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def git(root, *args):
    try:
        return subprocess.run(['git', '-C', root, *args], capture_output=True, text=True, check=True).stdout.strip()
    except Exception:
        return ''


def write_json(path, data, indent=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=indent, separators=None if indent else (',', ':'))
        f.write('\n')


def page_title(page):
    """'1. The argument' -> 'The argument'."""
    title = page['title']
    head, _, rest = title.partition('. ')
    return rest if head.isdigit() and rest else title


def add_blueprint(desc, root, bp_path, decls_path, out_dir, arg_page, exact_meta):
    """The argument map from the project's blueprint: one part per chapter, a page per chapter
    with its items, and links from the declarations to them. Returns the number of chapters."""
    import blueprint
    bp = blueprint.read(os.path.join(root, bp_path))
    with gzip.open(decls_path, 'rt', encoding='utf-8') as f:
        ex = json.load(f)
    decls = {n['id'] for n in ex['nodes']}
    succ = {}
    for e in ex['edges']:
        succ.setdefault(e['source'], {})[e['target']] = e['type']
    source = f'Lean {exact_meta["leanVersion"]}, {exact_meta["generatedAt"][:10]}'
    ag, files, part_of_decl, st = blueprint.pages(bp, decls, succ, desc['mainTheorems'], source,
                                                  desc['blueprint'].get('url'), drilldown.ALL_FILE)
    ag['meta']['title'] = page_title(arg_page) if arg_page else 'The argument'
    if arg_page.get('intro'):
        ag['meta']['intro'] = arg_page['intro']
    write_json(os.path.join(out_dir, drilldown.ARGUMENT_FILE), ag, indent=1)
    for file, page in files.items():
        write_json(os.path.join(out_dir, file), page)

    # The dependencies: each declaration named by an item belongs to that item's chapter.
    deps_file = os.path.join(out_dir, drilldown.DEPS_FILE)
    with gzip.open(deps_file, 'rt', encoding='utf-8') as f:
        deps = json.load(f)
    part_ids = [n['id'] for n in ag['nodes']]
    index = {g: i for i, g in enumerate(part_ids)}
    deps['parts'] = part_ids
    deps['partDeps'] = [sorted({index[e['target']] for e in ag['edges'] if e['source'] == g}) for g in part_ids]
    deps['part'] = [index.get(part_of_decl.get(d), -1) for d in deps['ids']]
    with gzip.open(deps_file, 'wt', encoding='utf-8') as f:
        json.dump(deps, f, ensure_ascii=False, separators=(',', ':'))

    # From a declaration to the blueprint chapter that states it.
    all_file = os.path.join(out_dir, drilldown.ALL_FILE)
    with gzip.open(all_file, 'rt', encoding='utf-8') as f:
        all_decls = json.load(f)
    title = {n['id']: n['label'] for n in ag['nodes']}
    for n in all_decls['nodes']:
        ch = part_of_decl.get(n['id'])
        if ch:
            n.setdefault('links', []).insert(0, {'label': f'Blueprint: {title[ch]}',
                                                 'href': f'#data=drill/{ch}-results.json'})
    with gzip.open(all_file, 'wt', encoding='utf-8') as f:
        json.dump(all_decls, f, ensure_ascii=False, separators=(',', ':'))
    print(f'blueprint: {st["items"]} items in {st["chapters"]} chapters, {st["uses"]} uses; '
          f'Lean confirms {st["confirmed"] + st["indirect"]} of {st["claimed"]} between formalized items ({st["indirect"]} through other items)', file=sys.stderr)
    return st['chapters']


def main():
    if len(sys.argv) != 5:
        sys.exit(__doc__)
    desc_path, root, decls_path, out_dir = sys.argv[1:]
    desc = json.load(open(desc_path, encoding='utf-8'))
    pages = {p['role']: p for p in desc['pages']}
    for p in desc['pages']:
        if p['file'] != PAGE_FILES.get(p['role']):
            sys.exit(f'page {p["file"]}: a page with role {p["role"]} is written as {PAGE_FILES.get(p["role"])}')
    parts = desc.get('parts') or []
    bp_path = desc.get('blueprint', {}).get('main') if desc.get('blueprint') else None
    if 'argument' in pages and not parts and not bp_path:
        sys.exit('the description lists an argument page but neither parts nor a blueprint')

    with gzip.open(decls_path, 'rt', encoding='utf-8') as f:
        exact_meta = json.load(f)['meta']
    if os.path.isdir(out_dir) and os.listdir(out_dir):
        # Only ever replace an earlier bundle, never a folder that holds something else.
        if not os.path.isfile(os.path.join(out_dir, 'proof.json')):
            sys.exit(f'{out_dir} is not empty and holds no bundle (proof.json): choose another folder')
        shutil.rmtree(out_dir)
    os.makedirs(out_dir, exist_ok=True)

    # Labels of the groups in the legends, where the description words them its own way.
    for key, label in (desc.get('groupLabels') or {}).items():
        for groups in (parts_py.GROUPS, drilldown.DRILL_GROUPS):
            groups[key] = {'label': label}

    # -- files and imports ------------------------------------------------------------------
    files_page = pages.get('files', {})
    mg = modules_py.build(root, desc.get('sourceDir', 'src'), page_title(files_page) if files_page else '',
                          files_page.get('start', 'Main'), files_page.get('intro', MODULES_INTRO),
                          roots=desc.get('roots'))
    modules = {n['id']: n for n in mg['nodes'] if 'path' in n}
    tour = desc.get('tour') or []
    if tour:
        mg['meta']['tour'] = [t for t in tour if t['id'] in modules]
    roots = desc.get('roots') or mg['meta']['roots']

    # -- the parts and the argument map -----------------------------------------------------
    owner = parts_py.owners(modules, parts) if parts else {}
    arg_page = pages.get('argument', {})
    ag = parts_py.argument_graph(modules, parts, owner, decls_path, {
        'leanVersion': exact_meta['leanVersion'], 'roots': mg['meta']['roots'], 'source': mg['meta']['source'],
        'generatedAt': now(), 'title': page_title(arg_page) if arg_page else 'The argument',
        'start': arg_page.get('start', parts[0]['id']), 'expandAll': True,
        'tour': [t for t in tour if t['id'] in owner.values()],
    }, drilldown.MODULES_FILE) if parts else {'meta': {}, 'nodes': [], 'edges': []}

    # -- part pages, all declarations, the main line, the dependencies ------------------------
    stats = drilldown.build(root, mg, ag, owner, out_dir, decls_path, desc.get('repo', ''), roots,
                            desc['mainTheorems'], arg_page.get('intro'))
    if parts:
        write_json(os.path.join(out_dir, drilldown.ARGUMENT_FILE), ag, indent=1)
    elif bp_path and 'argument' in pages:
        stats['parts'] = add_blueprint(desc, root, bp_path, decls_path, out_dir, arg_page, exact_meta)
    if 'files' in pages:
        write_json(os.path.join(out_dir, drilldown.MODULES_FILE), mg, indent=1)
    for role, file in PAGE_FILES.items():
        if role not in pages and os.path.exists(os.path.join(out_dir, file)):
            os.remove(os.path.join(out_dir, file))

    # -- the manifest ---------------------------------------------------------------------------
    commit = stats['commit']
    manifest = {
        'format': FORMAT,
        'id': desc['id'],
        'title': desc['title'],
        'shortTitle': desc.get('shortTitle', desc['title']),
        'tagline': desc.get('tagline', ''),
        'source': {
            'repo': desc.get('repo', ''),
            'commit': commit if commit != 'main' else '',
            'date': git(root, 'log', '-1', '--format=%cs'),
            'leanVersion': exact_meta['leanVersion'],
            'extractedAt': exact_meta['generatedAt'],
        },
        'license': desc.get('license'),
        'mainTheorems': desc['mainTheorems'],
        'stats': {
            'declarations': stats['declarations'],
            'dependencies': stats['dependencies'],
            'mainProof': stats['mainProof'],
            **({'parts': len(parts)} if parts else {'parts': stats['parts']} if 'parts' in stats else {}),
        },
        # What the viewer needs of a page; its intro and start live in the page file itself.
        'pages': [{k: v for k, v in p.items() if k not in ('intro', 'start')} for p in desc['pages']],
        'dependencies': drilldown.DEPS_FILE,
        'aliases': desc.get('aliases', {}),
        'moduleRoots': desc.get('moduleRoots', {}),
        'texts': desc.get('texts', {}),
    }
    write_json(os.path.join(out_dir, 'proof.json'), {k: v for k, v in manifest.items() if v is not None}, indent=2)
    print(f'{out_dir}: {len(desc["pages"])} pages,', json.dumps(manifest['stats']), file=sys.stderr)


if __name__ == '__main__':
    main()
