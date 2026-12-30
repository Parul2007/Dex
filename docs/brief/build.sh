#!/bin/bash
# Build docs/dex-brief.pdf. Needs a LaTeX install with TikZ and pgfplots.
set -e
cd "$(dirname "$0")"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cp ./*.tex "$work"; cp -r ../assets "$work/assets"
cd "$work"
for _ in 1 2; do pdflatex -interaction=nonstopmode -halt-on-error dex-brief.tex > build.txt || { grep -A5 '^!' build.txt; exit 1; }; done
grep -E 'Overfull|undefined' build.txt || true
cp dex-brief.pdf "$OLDPWD/../dex-brief.pdf"
