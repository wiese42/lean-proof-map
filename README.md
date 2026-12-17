# Lean Proof Map: extractor

Makes an interactive map of a Lean 4 proof: which theorem uses which, the main line of the
proof, and, if the project has a [blueprint](https://github.com/PatrickMassot/leanblueprint),
the argument chapter by chapter. The map is shown by the viewer at
**https://lean-proof-map.web.app**.

This repository holds the part that reads a Lean project and writes a **proof bundle**: a folder
of JSON files. The viewer can show a bundle from any website, or from a folder on your computer.

## Try it

**A bundle from another website**, right now: the sample proof "1/n tends to 0"
([examples/one-over-n](examples/one-over-n)), its bundle uploaded to a separate GitHub
repository and served by GitHub Pages:

https://lean-proof-map.web.app/?source=https://wiese42.github.io/one-over-n-map/

**Maps of real proofs**, made with this repository:

| proof | map | its description | the Lean project |
|---|---|---|---|
| The Riemann Hypothesis | [open the map](https://lean-proof-map.web.app/?proof=riemann-hypothesis) | [riemann-hypothesis.json](descriptions/riemann-hypothesis.json): 35 parts and a reading path, taken from the project's own notes | [leanprover-community/riemann-hypothesis](https://github.com/leanprover-community/riemann-hypothesis) |
| The Polynomial Freiman–Ruzsa conjecture | [open the map](https://lean-proof-map.web.app/?proof=pfr) | [pfr.json](descriptions/pfr.json): the argument map comes from the project's blueprint | [teorth/pfr](https://github.com/teorth/pfr) |
| 1/n tends to 0 (the sample) | [open the map](https://lean-proof-map.web.app/?proof=one-over-n) | [one-over-n.json](descriptions/one-over-n.json): a two-chapter blueprint | [examples/one-over-n](examples/one-over-n) |

Compare a description with its map to see which setting does what.

## Publish a map of your project (GitHub)

Your project needs to build with `lake build`. Nothing needs to be installed on your computer.

1. Copy [templates/proof-map.yml](templates/proof-map.yml) into your repository as
   `.github/workflows/proof-map.yml`, and fill in the four lines marked "your project".
2. Write a proof description `proof-map.json` (see below).
3. In the repository's **Settings → Pages**, set **Source** to **GitHub Actions**.
4. Push. Under **Actions** you can watch the run. After it, the map is at

   `https://lean-proof-map.web.app/?source=https://<owner>.github.io/<repository>/`

From then on, the map is rebuilt with every push to `main`. The workflow runs on a temporary
GitHub machine; it changes nothing in your repository and publishes only the bundle.

### Or by hand

Without a workflow: make the bundle on your computer (see "On your own computer" below), upload
the bundle folder's contents to a public GitHub repository, and turn on GitHub Pages for it
(Settings → Pages → Branch `main`, `/ (root)`). That is how the `one-over-n-map` example above
was made. The step-by-step version is in [examples/one-over-n](examples/one-over-n/README.md).
The map then doesn't update by itself when the proof changes.

## The proof description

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
and the map gets one node per chapter. Full examples: [descriptions/](descriptions/) (the sample,
the Polynomial Freiman–Ruzsa conjecture, and the Riemann Hypothesis). All keys:
[docs/bundle-format.md](docs/bundle-format.md), section 4.

## On your own computer

You need Lean ([install](https://lean-lang.org/install)), Python 3.11+ with networkx
(`pip install networkx`), and the project built with `lake build`.

```sh
scripts/extract.sh <project folder> <roots> decls.json.gz [<source dir>]
python3 scripts/make_bundle.py <description.json> <project folder> decls.json.gz <out folder>
```

Then open https://lean-proof-map.web.app/?local and choose `<out folder>`. Nothing is uploaded.

What the scripts write: `extract.sh` builds the extractor into
`<project folder>/.lake/proof-map-extractor` and writes the `.json.gz` file. `make_bundle.py`
writes `<out folder>`; if that folder exists, it is replaced only if it holds an earlier bundle,
and refused otherwise. Nothing else is changed or deleted.

## Contents

| | |
|---|---|
| `extractor/` | `Extract.lean`: reads the compiled project, writes declarations and dependencies |
| `scripts/` | `extract.sh`, and `make_bundle.py` with its parts (files and imports, main line, blueprint) |
| `.github/workflows/proof-map.yml` | the reusable GitHub workflow |
| `templates/` | the workflow file to copy into a project |
| `descriptions/` | example proof descriptions |
| `examples/one-over-n/` | a sample Lean project with a two-chapter blueprint, and its bundle |
| `docs/` | the bundle format and the graph schema |

The map is a reading aid. It shows what the compiled proof uses, not whether it is correct: that
is what Lean checks.
