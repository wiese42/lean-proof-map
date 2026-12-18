# Lean Proof Map

**Lean Proof Map** visualizes a formalized Lean 4 proof as an interactive dependency graph:
which theorem uses which, the main line of the proof, the files and imports, and, if the
project has a [blueprint](https://github.com/PatrickMassot/leanblueprint), the argument
chapter by chapter, compared with what the Lean code actually uses.

It lets you explore a Lean proof intuitively: start at the main theorem and expand step by
step what it depends on. It is made for mathematicians who want to find their way through a
large formalization without reading Lean code, and for authors who want to see how their
blueprint and their Lean proof relate. It works for any Lean 4 project, with or without Mathlib.

**Open it: https://lean-proof-map.web.app**, no installation needed.

[![The argument of the Polynomial Freiman–Ruzsa conjecture, built from its blueprint](docs/images/2-pfr-argument.png)](https://lean-proof-map.web.app/?proof=pfr#data=argument.json)

## Try it

| proof | proof map | the Lean project |
|---|---|---|
| The Riemann Hypothesis | [open the map](https://lean-proof-map.web.app/?proof=riemann-hypothesis) | [leanprover-community/riemann-hypothesis](https://github.com/leanprover-community/riemann-hypothesis) |
| The Polynomial Freiman–Ruzsa conjecture | [open the map](https://lean-proof-map.web.app/?proof=pfr) | [teorth/pfr](https://github.com/teorth/pfr) |
| 1/n tends to 0 (a small sample) | [open the map](https://lean-proof-map.web.app/?proof=one-over-n) | [examples/one-over-n](examples/one-over-n) |

A proof map can also come from any other website. The sample, served by GitHub Pages from a
separate repository:
https://lean-proof-map.web.app/?source=https://wiese42.github.io/one-over-n-map/

## What you see

Click a picture to open that view in the live map.

**The argument.** One node per part of the proof, arrows for "uses". For PFR the parts are the
blueprint's chapters (above); for the Riemann Hypothesis they come from the project's own notes:

[![The argument of the Riemann Hypothesis proof, "The main inequality" selected](docs/images/1-rh-argument.png)](https://lean-proof-map.web.app/?proof=riemann-hypothesis#data=argument.json)

**Blueprint and Lean compared.** Open a chapter to see its items and what they use. For each
item the panel says which of the blueprint's uses the Lean proof confirms, and what Lean uses
that the blueprint doesn't list:

[![A PFR blueprint lemma with its uses expanded, and the comparison with the Lean code](docs/images/3-pfr-item.png)](https://lean-proof-map.web.app/?proof=pfr#data=drill/entropic-ruzsa-calculus-results.json&start=bp:ruzsa-diff)

**The main line.** The chain of results that most of the proof passes through, computed from
the compiled proof. Each result shows how much of the proof depends on it:

[![The main line of the Riemann Hypothesis proof, star_inequality selected](docs/images/4-rh-mainline.png)](https://lean-proof-map.web.app/?proof=riemann-hypothesis#data=mainline.json)

**Files and imports.** How the project's files depend on each other, grouped by folder:

[![The files and imports of the Riemann Hypothesis project](docs/images/5-rh-files.png)](https://lean-proof-map.web.app/?proof=riemann-hypothesis#data=modules.json)

Also: every result and definition with its statement and documentation, search, "what uses
this", reading paths, and marking what you have understood (kept in your browser).

The map is a reading aid. It shows what the compiled proof uses, not whether it is correct:
that is what Lean checks.

## Make a proof map of your project

The map is drawn from **map data**: a folder of JSON files made by the scripts in this
repository (the technical docs call this folder a *bundle*). You host the map data yourself,
for example with GitHub Pages, and the link to your map is

`https://lean-proof-map.web.app/?source=<where your map data is>`

### With GitHub, automatically

Your project needs to build with `lake build`. Nothing needs to be installed on your computer.

1. Copy [templates/proof-map.yml](templates/proof-map.yml) into your repository as
   `.github/workflows/proof-map.yml`, and fill in the four lines marked "your project".
2. Write a proof description `proof-map.json` (see below).
3. In the repository's **Settings → Pages**, set **Source** to **GitHub Actions**.
4. Push. Under **Actions** you can watch the run. After it, your map is at

   `https://lean-proof-map.web.app/?source=https://<owner>.github.io/<repository>/`

From then on, the map data is rebuilt with every push to `main`. The workflow runs on a
temporary GitHub machine; it changes nothing in your repository and publishes only the map data.

### By hand

Make the map data on your computer (see "On your own computer" below), upload the folder's
contents to a public GitHub repository, and turn on GitHub Pages for it (Settings → Pages →
Branch `main`, `/ (root)`). That is how the `one-over-n-map` sample above was made; the
step-by-step version is in [examples/one-over-n](examples/one-over-n/README.md). The map then
doesn't update by itself when the proof changes.

### The proof description

The one file a person writes: what no script can know. A minimal one:

```json
{
  "id": "my-proof",
  "title": "My theorem",
  "repo": "https://github.com/<owner>/<repository>",
  "sourceDir": ".",
  "roots": ["MyProject"],
  "mainTheorems": ["MyProject.main_theorem"],
  "pages": [
    { "file": "mainline.json", "role": "mainline", "title": "The main line" },
    { "file": "declarations.json.gz", "role": "declarations", "title": "All results and definitions" },
    { "file": "modules.json", "role": "files", "title": "Files and imports" }
  ]
}
```

With a blueprint, add `"blueprint": {"main": "blueprint/src/web.tex"}` and an `argument` page,
and the map gets one node per chapter. Full examples are in [descriptions/](descriptions/):
the sample, [pfr.json](descriptions/pfr.json) (argument from the blueprint) and
[riemann-hypothesis.json](descriptions/riemann-hypothesis.json) (35 parts and a reading path,
written from the project's notes). All keys: [docs/bundle-format.md](docs/bundle-format.md),
section 4.

### On your own computer

You need Lean ([install](https://lean-lang.org/install)), Python 3.11+ with networkx
(`pip install networkx`), and the project built with `lake build`.

```sh
scripts/extract.sh <project folder> <roots> decls.json.gz [<source dir>]
python3 scripts/make_bundle.py <description.json> <project folder> decls.json.gz <out folder>
```

Then open https://lean-proof-map.web.app/?local and choose `<out folder>`. Nothing is uploaded.

What the scripts write: `extract.sh` builds the extractor into
`<project folder>/.lake/proof-map-extractor` and writes the `.json.gz` file. `make_bundle.py`
writes `<out folder>`; if that folder exists, it is replaced only if it holds earlier map data,
and refused otherwise. Nothing else is changed or deleted.

## Contents

| | |
|---|---|
| `extractor/` | `Extract.lean`: reads the compiled project, writes declarations and dependencies |
| `scripts/` | `extract.sh`, and `make_bundle.py` with its parts (files and imports, main line, blueprint) |
| `.github/workflows/proof-map.yml` | the reusable GitHub workflow |
| `templates/` | the workflow file to copy into a project |
| `descriptions/` | example proof descriptions |
| `examples/one-over-n/` | a sample Lean project with a two-chapter blueprint, and its map data |
| `docs/` | the map data format, the graph schema, and the screenshots |

## Related tools

Lean Proof Map works alongside [LeanBlueprint](https://github.com/PatrickMassot/leanblueprint),
which writes a proof's informal outline and its dependency graph from LaTeX, and
[doc-gen4](https://github.com/leanprover/doc-gen4), which makes reference documentation for
Lean projects. Lean Proof Map reads the compiled proof itself, so its map shows what the Lean
code really uses, and it can compare that with the blueprint.

## About

This repository holds everything needed to make map data; it is Apache 2.0 licensed. The
viewer at lean-proof-map.web.app is free to use; its source is not published, because it is
built on a commercial graph-drawing library.
