# Graph JSON schema

Every page of a proof bundle (see [docs/bundle-format.md](../docs/bundle-format.md)) is a graph in
this format; the viewer reads it.

## Colors

The data carries no colors, only what a node is: its `kind`, its `group` (a key of
`meta.groups`, e.g. `main`, `step`, `key`) or its `cluster`. The viewer maps these to colors
itself: groups and kinds by key, clusters by rank (the largest cluster first,
in the order of `meta.clusters`; `small` is grey).

## Top level

```ts
interface Graph {
  version: 1;               // schema version, bump on breaking changes
  meta: {
    leanVersion: string;    // e.g. "4.36.0"
    roots: string[];        // modules that were extracted, e.g. ["MyProject"]
    generatedAt: string;    // ISO 8601 timestamp
    title?: string;         // display name of the dataset
    start?: string;         // Node.id the viewer starts from
    source?: string;        // e.g. git commit of the extracted project
    groups?: Record<string, { label: string }>;  // the groups of Node.group, by key
    tour?: { id: string; note?: string }[];  // a reading path
    note?: string;          // remark shown in the details panel, e.g. "edges are approximate"
    expandAll?: boolean;    // open the start node fully expanded
    tree?: boolean;         // offer the tree view with references (↪) and open in it
    clusters?: Record<string, { label: string; size?: number;
                                parts?: { id: string; share: number }[] }>;  // for Node.cluster
  };
  nodes: Node[];
  edges: Edge[];
}
```

## Nodes

```ts
interface Node {
  id: string;               // fully qualified Lean name, unique, e.g. "Nat.add_comm"
  kind: Kind;
  module: string;           // defining module, e.g. "Mathlib.Algebra.Group.Basic"
  namespace: string;        // id without the last component, "" for root, e.g. "Nat"
}

type Kind =
  | "theorem" | "def" | "abbrev" | "opaque" | "axiom"
  | "structure" | "class" | "inductive" | "constructor"
  | "instance"
  | "module";               // module-level graphs, see below

// Optional, shown in the viewer's details panel when present:
interface Node {
  title?: string;           // one-line human title
  doc?: string;             // Markdown: module doc (`/-! -/`) or doc comment (`/-- -/`)
  path?: string;            // source file, relative to the project root
  lines?: number;           // code lines
  declarations?: number;    // number of declarations in a module
  topic?: string;           // e.g. a part of the argument, from the project's CONTENTS.md
  section?: string;         // subdivision of the topic
  label?: string;           // display label (default: id)
  group?: string;           // key into meta.groups
  links?: { label: string; href: string }[];  // e.g. to another level: "#data=…&start=…"
  decl?: string;            // a node that stands for a declaration (a blueprint item): its id;
                            // marks of understanding go to that declaration
  role?: "pivotal" | "tool" | "routine";        // see "Importance and clusters"
  importance?: { share?: number; restsOn: number; usedBy: number };
  cluster?: string;         // key into meta.clusters
}
```

- `id` is the full name. The viewer shows the last component as the label.
- `namespace` comes from the name, and `module` comes from the file. They can
  differ, so the viewer can group by either one.

## Edges

```ts
interface Edge {
  source: string;           // Node.id of the dependent declaration
  target: string;           // Node.id of the declaration it uses
  type: "statement" | "proof" | "import";
  order?: number;           // position of target among source's dependencies: the order in
                            // which source mentions them in its source text (statement, then
                            // proof); missing for dependencies it never names (e.g. via simp)
}
```

`"import"` is used only in module-level graphs: `source` imports `target`.

The direction is **source depends on target**.

- `"statement"`: `target` appears in the **type** of `source` (a theorem's
  statement, or a definition's signature).
- `"proof"`: `target` appears only in the **value** of `source` (a theorem's
  proof, or a definition's body), not in its type.
- There is at most one edge per (source, target) pair. If a target appears in
  both the type and the value, the edge is `"statement"`.
- There are no self-loops, and both ends of every edge must be in `nodes`.

## Auxiliary declarations

The extractor leaves out these declarations: projections, recursors and
`casesOn`/`rec`/`below`-style helpers, `_proof_N`, `match_N`, `_eq_N`/`_unfold`
equation lemmas, and other internal names.

A dependency that goes through one of them is reattached to the visible
declarations it reaches. If `foo` uses `foo._proof_1`, and `foo._proof_1` uses
`bar`, the file gets `foo → bar`, keeping the edge type that `foo._proof_1` had
in `foo`.

Instances are kept as `kind: "instance"`, so the viewer can hide them with a
toggle. Constructors are kept so that inductive types are complete.

## Module-level graphs

`scripts/modules.py` writes a graph of a project's modules from its source files, without
building it: nodes of kind `"module"` (`id` = module name, `module` = itself) with `title`,
`doc`, `path`, `lines`, `declarations`, `topic`, `section`, and `"import"` edges. Imports of
other packages are grouped into one external node per two-component prefix, e.g.
`Mathlib.NumberTheory`, whose `doc` lists the imported modules.

## The argument map

`scripts/parts.py` writes the argument map (`argument.json`) from the parts in the proof
description (see `docs/bundle-format.md`, 5.): one node per part (`group` = `main`, `last`,
`step`, `known`, `topic` or `theory`). X → Y means a declaration of X uses one of Y, directly or
through declarations that belong to no part; the edge is `"statement"` if a statement of X
mentions a declaration of Y, else `"proof"`. Parts that use each other both ways keep only the
direction with more uses.

## Drill-down graphs

`scripts/drilldown.py` writes two graphs per part of the argument map into the bundle's `drill/`
and adds links to them to `argument.json`:

- `<slug>-files.json`: the node's files and their imports, plus the other parts of the argument
  they import (external).
- `<slug>-results.json`: the node's declarations, read from the source text (`doc` holds the
  docstring and the statement as a code block; `links` point to the line on GitHub). The start
  node links to the **key results**, the declarations other parts use (at most 40, the most used
  first). Declarations of other parts that it uses are external nodes, with a link to their own
  part. Edges come from the compiled project (see below).

These files are not pages of the manifest; the viewer adds them to the dropdown when a link opens
them. All of a bundle is written in one go by `scripts/make_bundle.py` (see
`bundle-format.md`, 4.), from the proof description and `<decls.json.gz>`, the output of
`Extract.lean --internal` on the built project (`scripts/extract.sh`). It also writes
`declarations.json.gz` (every declaration of the project, gzipped because it is 70 MB as plain
JSON for RH; the viewer unpacks it) and `mainline.json` (the main line, see below), and adds the
importance and clusters below to the declarations and to `argument.json`.

## Dependencies for tracking understanding

The bundle also holds `deps.json.gz`: the dependencies alone, compact
(about 750 KB), so the viewer can work out a reader's understanding on every page without
loading `declarations.json.gz`:

```ts
interface DepsIndex {
  version: 1
  source: string            // the proof's repository and commit
  kinds: string[]           // kind names, indexed by `kind`
  parts: string[]           // ids of the parts of the argument map
  partDeps: number[][]      // per part: the parts it uses (indices into `parts`)
  ids: string[]             // every declaration of the project, sorted
  kind: number[]            // per declaration: index into `kinds`
  part: number[]            // per declaration: index into `parts`, -1 if none
  fp: string[]              // per declaration: fingerprint of its statement text, "" if none
  deps: number[][]          // per declaration: what it uses directly (indices into `ids`)
}
```

A reader marks a theorem or definition as understood *assuming what it uses*, and a part of the
argument as followed *assuming the parts it uses*. The viewer
derives the rest: understood completely (marked, and everything below as well), ready to study
(everything it uses is understood completely) and the share understood below. Abbreviations,
instances and constructors are see-through. A mark stores the statement's fingerprint; when the
statement changes in a later version of the proof, the mark no longer counts until the reader
confirms it. The marks are stored in the browser (`localStorage`) and can be exported to a file
and imported again.

## Importance and clusters

`scripts/importance.py` computes from the exact dependencies:

- `importance.restsOn` / `importance.usedBy`: how many declarations of the project a
  declaration rests on / is used by, directly or not.
- `importance.share`: the fraction of the proof of the main theorems (`mainTheorems` in the proof description)
  that is reached only through it: X dominates Y if every chain of dependencies from the main
  theorems to Y passes through X.
- `role` (theorems only): `pivotal` if `share` ≥ 1% (on the main line), `tool` if `restsOn` and
  `usedBy` are both ≥ 3% of the project (a key tool), `routine` for a proof of at most 10 lines
  that rests on at most 20 declarations of the project. The viewer marks pivotal theorems with
  ★ and key tools with ◆, and can hide routine lemmas.
- `cluster`: the Louvain community (networkx, resolution 1, seed 1) of the dependency graph
  taken as undirected. Clusters of at least 20 declarations get a name after the
  parts of the argument map they mostly consist of; the rest share the key `small`. A part of
  the argument map gets the cluster most of its declarations belong to (if it has at least 20),
  and its `doc` lists how its declarations split over the clusters.

`mainline.json` shows the main theorems and the pivotal theorems as a tree: each pivotal
theorem hangs below the nearest of them that dominates it; the root of the main line (dominated
by none of them) hangs below every main theorem that uses it.

## Pages

The manifest `proof.json` of a bundle lists the pages the viewer offers, each with its role
(see [docs/bundle-format.md](../docs/bundle-format.md), 2.).

## Example

```json
{
  "version": 1,
  "meta": {
    "leanVersion": "4.36.0",
    "roots": ["Demo"],
    "generatedAt": "2026-12-01T14:30:00Z"
  },
  "nodes": [
    { "id": "Demo.Tree",              "kind": "inductive",   "module": "Demo.Basic",  "namespace": "Demo" },
    { "id": "Demo.Tree.leaf",         "kind": "constructor", "module": "Demo.Basic",  "namespace": "Demo.Tree" },
    { "id": "Demo.Tree.node",         "kind": "constructor", "module": "Demo.Basic",  "namespace": "Demo.Tree" },
    { "id": "Demo.Tree.size",         "kind": "def",         "module": "Demo.Basic",  "namespace": "Demo.Tree" },
    { "id": "Demo.Tree.mirror",       "kind": "def",         "module": "Demo.Basic",  "namespace": "Demo.Tree" },
    { "id": "Demo.Tree.size_mirror",  "kind": "theorem",     "module": "Demo.Lemmas", "namespace": "Demo.Tree" },
    { "id": "Nat.add_comm",           "kind": "theorem",     "module": "Init.Core",   "namespace": "Nat" }
  ],
  "edges": [
    { "source": "Demo.Tree.leaf",        "target": "Demo.Tree",        "type": "statement" },
    { "source": "Demo.Tree.node",        "target": "Demo.Tree",        "type": "statement" },
    { "source": "Demo.Tree.size",        "target": "Demo.Tree",        "type": "statement" },
    { "source": "Demo.Tree.mirror",      "target": "Demo.Tree",        "type": "statement" },
    { "source": "Demo.Tree.mirror",      "target": "Demo.Tree.node",   "type": "proof" },
    { "source": "Demo.Tree.size_mirror", "target": "Demo.Tree.size",   "type": "statement" },
    { "source": "Demo.Tree.size_mirror", "target": "Demo.Tree.mirror", "type": "statement" },
    { "source": "Demo.Tree.size_mirror", "target": "Nat.add_comm",     "type": "proof" }
  ]
}
```

`size_mirror : ∀ t, (mirror t).size = t.size` mentions `size` and `mirror` in
its statement. Its proof uses `Nat.add_comm`. The example is shortened: a real
extraction would also have edges such as `size → Tree.leaf`, and edges to
`Nat`, `HAdd.hAdd` and so on.

## Proof bundles

The viewer reads a proof bundle: see [bundle-format.md](bundle-format.md).
