#!/bin/bash
# Reads the declarations of a built Lean project and which uses which, into a .json.gz file.
#
#   scripts/extract.sh <project dir> <roots> <out.json.gz> [<source dir>]
#
#   <project dir>  a Lean project that is already built (`lake build` ran there)
#   <roots>        its top-level modules, comma-separated, e.g. `PFR` or `Lib,New,Main`:
#                  a folder of .lean files, a file <root>.lean, or both
#   <out.json.gz>  the file to write
#   <source dir>   the folder of its Lean files, relative to the project (lakefile's srcDir;
#                  default: the project folder itself)
#
# It builds the extractor (../extractor) with the project's Lean version, in
# <project dir>/.lake/proof-map-extractor, and runs it. It writes only that folder and the
# output file; it deletes nothing else.

set -euo pipefail

[[ $# -ge 3 ]] || { sed -n '2,15p' "$0" | sed 's/^# \{0,1\}//'; exit 2; }
PROJECT="$(cd "$1" && pwd)"
ROOTS="$2"
OUT="$3"
SRC_DIR="${4:-.}"
HERE="$(cd "$(dirname "$0")/.." && pwd)"
EX="$PROJECT/.lake/proof-map-extractor"

command -v lake >/dev/null || export PATH="$HOME/.elan/bin:$PATH"
command -v lake >/dev/null || { echo "Lean (lake) is not installed: see https://lean-lang.org/install" >&2; exit 1; }
[[ -f "$PROJECT/lean-toolchain" ]] || { echo "no lean-toolchain in $PROJECT: not a Lean project?" >&2; exit 1; }

echo "== Building the extractor for $(cat "$PROJECT/lean-toolchain")"
mkdir -p "$EX"
cp "$HERE/extractor/Extract.lean" "$HERE/extractor/lakefile.toml" "$EX/"
cp "$PROJECT/lean-toolchain" "$EX/lean-toolchain"   # must match the project's Lean version
(cd "$EX" && lake build 2>&1 | tail -n 3)
[[ -x "$EX/.lake/build/bin/extract" ]] || { echo "the extractor did not build" >&2; exit 1; }

# Every module below the roots.
MODULES=$(cd "$PROJECT/$SRC_DIR" && for r in ${ROOTS//,/ }; do
  if [[ -d "$r" ]]; then find "$r" -name '*.lean' | sed 's/\.lean$//; s#/#.#g' | sort; fi
  if [[ -f "$r.lean" ]]; then echo "$r"; fi
done)
[[ -n "$MODULES" ]] || { echo "no Lean files for the roots $ROOTS in $PROJECT/$SRC_DIR" >&2; exit 1; }
echo "== Extracting $(echo "$MODULES" | wc -l | tr -d ' ') modules"

JSON="${OUT%.gz}"
[[ "$JSON" != "$OUT" ]] || { echo "the output file must end in .json.gz" >&2; exit 1; }
mkdir -p "$(dirname "$OUT")"
cd "$PROJECT"
# shellcheck disable=SC2086
if ! lake env "$EX/.lake/build/bin/extract" --internal --roots="$ROOTS" "$JSON" $MODULES; then
  echo "Extraction failed; trying again without loading environment extensions (--no-exts)"
  # shellcheck disable=SC2086
  lake env "$EX/.lake/build/bin/extract" --internal --no-exts --roots="$ROOTS" "$JSON" $MODULES
fi
gzip -f "$JSON"
echo "== Wrote $OUT ($(du -h "$OUT" | cut -f1))"
