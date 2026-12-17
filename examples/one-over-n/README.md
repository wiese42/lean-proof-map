# Sample proof bundle: 1/n tends to 0

A tiny Lean proof, made into a proof bundle for Lean Proof Map. Use it to check that hosting a
bundle works before putting up a real one.

- `OneOverN/`: the proof, in four files: the sequence aₙ = 1/n, that its terms are non-negative
  and decreasing, Archimedes (some aₙ is below any ε > 0), the tail, and the main theorem
  `OneOverN.tendsto_zero : Tendsto a atTop (𝓝 0)`.
- `blueprint/src/web.tex`: a two-chapter blueprint in the format of leanblueprint, so the bundle
  also has an argument map.
- `bundle/`: the proof bundle (40 KB). This is the folder to publish.
- Its proof description is `descriptions/one-over-n.json` at the repository's root.

## Try it

The folder `bundle/` is all the viewer needs. There are two ways to show it.

### A. From your computer (2 minutes)

1. Open https://lean-proof-map.web.app/?local in your browser.
2. Click **Choose folder…** and pick the folder `bundle` (inside `examples/one-over-n`;
   download this repository first, with the green **Code** button → **Download ZIP**).
   The browser may ask whether to "upload" the files: say yes. That only lets the page read
   them.
3. The map "1/n tends to 0" appears. Nothing is uploaded: the files stay on your computer.

### B. From a website (10 minutes, needs a GitHub account)

This is how a project would publish its own map.

1. On github.com, click **New repository**. Name it e.g. `one-over-n-map`, make it
   **Public**, and click **Create repository**.
2. On the new repository's page, click **uploading an existing file**. Open the folder
   `bundle` on your computer, select everything inside it (the files and the folder
   `drill`), and drag it onto the page. Click **Commit changes**.
3. Go to **Settings → Pages**. Under "Branch" choose `main` and `/ (root)`, click **Save**.
   After a minute or two the page shows the address, e.g.
   `https://<your-name>.github.io/one-over-n-map/`.
4. Open the viewer with that address after `?source=`:

   https://lean-proof-map.web.app/?source=https://<your-name>.github.io/one-over-n-map/

   The map appears, marked "external data", because it comes from another website.

If the map doesn't appear: check that the address ends with `/`, and that
`https://<your-name>.github.io/one-over-n-map/proof.json` opens in the browser.

## Rebuild it

The project uses Lean 4.37.0-rc2 and the Mathlib version in `lakefile.toml`. From the
repository's root:

```sh
(cd examples/one-over-n && lake exe cache get && lake build)
scripts/extract.sh examples/one-over-n OneOverN one-over-n-decls.json.gz
python3 scripts/make_bundle.py descriptions/one-over-n.json examples/one-over-n \
    one-over-n-decls.json.gz examples/one-over-n/bundle
```

This repository's GitHub workflow `sample.yml` does the same on every push and publishes the
bundle on the repository's GitHub Pages.
