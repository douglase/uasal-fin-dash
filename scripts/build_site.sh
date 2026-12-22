#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: 2026 E Douglas, University of Arizona and contributors
# Assemble the published documentation site into OUTDIR:
#   docs/            the docsify shell, hand-written pages and vendored assets
#   api/             regenerated from the numpydoc docstrings
#   example/         the compiled Carruthers example: the report, checks, WBS dictionary,
#                    report tables, and (when pdmbomgen is installed) its BOM page and dashboard
# Never copies out/fact_cost.csv (person-keyed; local only).
# Usage: scripts/build_site.sh OUTDIR
set -euo pipefail
outdir=${1:?"usage: build_site.sh OUTDIR"}
here=$(cd "$(dirname "$0")/.." && pwd)
ex="$here/examples/carruthers"

rm -rf "$outdir"
mkdir -p "$outdir/example/budget"
outdir=$(cd "$outdir" && pwd)
cp -r "$here/docs/." "$outdir/"
python3 "$here/tools/build_api_docs.py" "$outdir/api"
cp "$here/CHANGES.md" "$here/LICENSE" "$outdir/"

finrep build -c "$ex/finrep.toml" --quiet
finrep report -c "$ex/finrep.toml"
finrep wbs-doc -c "$ex/finrep.toml"
cp "$ex/out/ledger_cost_report.html" "$ex/out/ledger_budget_report.html" "$ex/out/ledger_expense_summary.html" "$ex/out/ledger_risk_report.html" \
   "$ex/out/checks.md" "$ex/out/WBS_DICTIONARY.md" "$ex/out/meta.json" "$outdir/example/"
cp -r "$ex/out/tables" "$outdir/example/tables"

if command -v bomgen >/dev/null 2>&1; then
  mkdir -p "$ex/out/budget"
  ( cd "$ex/budget" && bomgen fuvc_pdmout.csv -c bomgen.toml --both --budget --dashboard -o "$ex/out/budget" \
      --repo douglase/uasal-fin-dash --source-path examples/carruthers/budget/fuvc_pdmout.csv 2>&1 | tee "$ex/out/budget/bomgen_build.log" )
  cp "$ex/out/budget/fuvc_pdmout_BOM.html" "$ex/out/budget/index.html"          # [nav] links in finrep.toml point here
  cp "$ex/out/budget/fuvc_pdmout_Dashboard.html" "$ex/out/budget/dashboard.html"
  cp -r "$ex/out/budget/." "$outdir/example/budget/"
else
  echo "pdmbomgen not installed: skipping the example BOM page and dashboard" >&2
  printf '<!doctype html><title>pdmbomgen pages not built</title><p>Install pdmbomgen and rebuild the site.</p>' \
    > "$outdir/example/budget/index.html"
  cp "$outdir/example/budget/index.html" "$outdir/example/budget/dashboard.html"
fi
test ! -e "$outdir/example/fact_cost.csv"
echo "site assembled in $outdir/"
