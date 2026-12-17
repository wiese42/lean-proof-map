# Lean Proof Map: extractor

Makes an interactive map of a Lean 4 proof: which theorem uses which, the main line of the
proof, and, if the project has a [blueprint](https://github.com/PatrickMassot/leanblueprint),
the argument chapter by chapter. The map is shown by the viewer at
**https://lean-proof-map.web.app**.

This repository holds the part that reads a Lean project and writes a **proof bundle**: a folder
of JSON files. The viewer can show a bundle from any website, or from a folder on your computer.

- Live example: the sample proof "1/n tends to 0" in [examples/one-over-n](examples/one-over-n),
  rebuilt by this repository's own workflow:
  https://lean-proof-map.web.app/?source=https://wiese42.github.io/lean-proof-map-extractor/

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
