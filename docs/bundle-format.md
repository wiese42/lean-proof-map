# The proof bundle

Lean Proof Map (https://lean-proof-map.web.app) shows one proof at a time. Everything it knows
about that proof comes from a **proof bundle**: a folder of files at some web address, or on the
reader's disk. This repository makes such bundles; this page describes what is in one.

## 1. What a bundle contains

```
<bundle>/
  proof.json              the manifest: what this proof is, its pages, its texts
  argument.json           pages, see schema.md, names free
  mainline.json
  declarations.json.gz
  modules.json
  deps.json.gz            the dependencies, for the understanding marks
  drill/…                 the pages of the parts
```

The page files keep the format of [schema.md](schema.md). Links between pages
(`#data=drill/…`) are relative to the bundle.

**The site** lists the proofs it offers in `/proofs.json`, `[{ "id", "title", "path" }]`; `path` is
where the bundle lies. The viewer shows the proof given by `?proof=<id>`, or the first one listed.

## 2. The manifest `proof.json`

```jsonc
{
  "format": "lean-proof-map/1",            // the viewer refuses formats it doesn't know
  "id": "riemann-hypothesis",              // stable; keys the reader's marks and settings
  "title": "The Riemann Hypothesis",
  "shortTitle": "RH",                      // for tight places: tab title, feedback subject
  "tagline": "The structure of the Lean proof of the Riemann Hypothesis",

  "source": {
    "repo": "https://github.com/leanprover-community/riemann-hypothesis",
    "commit": "16997b9bcc8c6cfef3e131aa273cd7c20d8fe477",
    "date": "2026-12-14",                  // of the commit
    "leanVersion": "4.37.0-rc1",
    "extractedAt": "2026-12-15T17:23:01Z",
    "extractor": "lean-proof-map-extract 0.1"
  },
  "license": {                             // of the formalization, shown in the credits
    "name": "Apache License 2.0",
    "url": "https://github.com/…/LICENSE",
    "notice": "…the NOTICE text, Markdown…"
  },

  "mainTheorems": ["riemannHypothesis", "…"],   // where the main line starts
  "stats": { "declarations": 27149, "dependencies": 417145, "mainProof": 26118, "parts": 35 },

  "pages": [
    { "file": "argument.json", "role": "argument", "title": "The argument",
      "welcome": { "label": "Follow the argument",
                   "text": "The proof in 35 parts, from the main theorems down to the background theories." } },
    { "file": "mainline.json", "role": "mainline", "title": "The main line", "welcome": { … } },
    { "file": "declarations.json.gz", "role": "declarations", "title": "All results and definitions",
      "welcome": { … } },
    { "file": "modules.json", "role": "files", "title": "Files and imports",
      "menuGroup": "For Lean users: files" }
  ],
  "dependencies": "deps.json.gz",

  "moduleRoots": {                         // top-level folders: what they are, not their color
    "Main":       { "role": "main",    "label": "Main, Statements (the theorems)" },
    "Statements": { "role": "main" },
    "New":        { "role": "project", "label": "New (the new argument)" },
    "Lib":        { "role": "library", "label": "Lib (background results)" },
    "Mathlib":    { "role": "dependency", "label": "Mathlib" },
    "TauCeti":    { "role": "dependency", "label": "TauCeti" }
  },

  "texts": {                               // Markdown (a few formats: *italics*, **bold**, `code`, [links](https://…), lists)
    "welcome": "This map shows how the Lean formalization of the 2026 proofs of …",
    "trust":   "Not because of this map. The formalization states its five main theorems …",
    "parts":   "The page *The argument* groups the declarations into 35 parts, following …",
    "credits": "a rewriting of Levent Alpöge's Lean proof; …"
  }
}
```

**Roles instead of file names.** The viewer decides behavior by a page's role:

| role | behavior |
|---|---|
| `argument` | drawn top to bottom; nodes are parts ("I follow this") |
| `part-results`, `part-files` | the pages of one part (set in their `meta`) |
| `mainline` | chains drawn as chains |
| `declarations` | the target of "show in all results" links |
| `files` | the module graph |

Only `declarations` is required. A proof without a description of its parts has no `argument` page,
and the viewer then starts at the main line.

## 3. Showing a bundle

`https://lean-proof-map.web.app/?source=<address of the bundle's folder>` shows a bundle that lies anywhere on the
web, e.g. `?source=https://someone.github.io/my-proof-map/`. The address may also end in `proof.json`.

**From a folder on this computer:** `https://lean-proof-map.web.app/?local` asks for a folder and shows the bundle in
it. Nothing is uploaded; the browser reads the files in place while the page is open (after a
reload, choose the folder again). For authors checking their map before publishing it.

**Hosting a bundle.** Any static web host works if it lets other sites load its files, that is, if
it sends `Access-Control-Allow-Origin: *`. GitHub Pages and files in a GitHub repository
(raw.githubusercontent.com) do; GitHub release downloads do not. Only https addresses are accepted
(and http on `localhost`, for testing).

**What the viewer guarantees** for data from elsewhere:

- No HTML from the data reaches the page: all text is escaped; bundle texts allow only the few
  Markdown formats above.
- Links are followed only within the map (`#…`) or to https addresses; anything else is dropped.
- Colors are always the viewer's own; the data only names groups and clusters.
- Page and dependency files must be relative paths inside the bundle (no `..`, no other site).
- The header marks such data as *external data*, and the proof's card says where it was loaded
  from and that this site cannot vouch for it.
- The reader's marks and settings for it are kept apart by its address.

## 4. Making a bundle by hand

```sh
scripts/extract.sh <project checkout> <roots> decls.json.gz [<source dir>]
python3 scripts/make_bundle.py <description.json> <project checkout> decls.json.gz <out dir>
```

- `<project checkout>`: the project at the commit that was built; the commit and its date come
  from git there.
- `<decls.json.gz>`: the declarations and their exact dependencies, written by `Extract.lean` on
  the built project by `scripts/extract.sh`.
- `make_bundle.py` needs Python 3.11+ and networkx (`pip install networkx`), for the clusters. For RH it
  takes about 30 seconds. The same inputs always give the same bundle.

**The proof description** holds what no script can know. Everything but `id`, `title`, `repo`,
`mainTheorems` and `pages` is optional.

| key | what |
|---|---|
| `id`, `title`, `shortTitle`, `tagline` | names, as in the manifest |
| `repo` | the project's repository; links to the source go there |
| `sourceDir` | the folder of the Lean files in the checkout (default `src`) |
| `roots` | the project's top-level folders; default: all folders that hold its files |
| `mainTheorems` | where the main line starts, the main result first |
| `license`, `texts`, `aliases`, `moduleRoots` | copied into the manifest (see 2.) |
| `pages` | the pages to make, as in the manifest; a page may add `intro` (its ⓘ text) and `start` (the node it opens at), which go into the page file |
| `parts` | the argument map (see below); without parts or a blueprint, no argument page |
| `blueprint` | `{"main": "blueprint/src/web.tex", "url": "…"}`: take the argument map from the project's [leanblueprint](https://github.com/PatrickMassot/leanblueprint) instead of `parts` (see below) |
| `tour` | the reading path: module names, in order (those not in a part are dropped on the argument map) |
| `groupLabels` | legend labels for groups, where the defaults don't fit, e.g. `{"theory": "background theory in Lib"}` |

**Parts:** `{"id", "label", "group", "files", "doc"?, "name"?}`. `group` is one of `main`, `last`,
`step`, `known`, `topic`, `theory` (the viewer colors them); `doc` is shown in the details panel
(Markdown; for a part of one file, the file's own docstring is used if `doc` is missing).
`files` are selectors:

- `"New.Main"`: exactly this file;
- `"Lib.Adelic.*"`: every file below `Lib.Adelic`;
- `"New.* topic:Lower bounds"`: files below `New` whose topic (from a `CONTENTS.md` table in the
  checkout, if there is one) is "Lower bounds".

A file selected exactly belongs to that part; otherwise to the first part whose selectors match.
Files in no part appear only on the pages that show everything.

**From a blueprint** (`scripts/blueprint.py`): one part per chapter, under a node "The main
results" that points to the chapters no other chapter uses. X → Y if an item of X `\uses` an item
of Y (solid if a statement uses it, dashed if only a proof). Each chapter has a page of its items
(`drill/<chapter>-results.json`): the statement (LaTeX turned into Unicode text), whether it is
formalized, its Lean declarations, and a comparison with the Lean code: which listed uses the
compiled proof confirms, which it doesn't, and which other items it also uses. Declarations named
by an item link back to its chapter. For PFR: 219 items in 13 chapters; the Lean code confirms
403 of the 458 uses between formalized items.

