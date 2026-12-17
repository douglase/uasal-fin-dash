#!/usr/bin/env bash
# Build this project's monthly reports with finrep. Called by .gitlab-ci.yml; also runs on a laptop.
#
# Usage: scripts/build_reports.sh [finrep.toml] [OUTDIR]
#
# Env (set in CI/CD variables, or exported locally):
#   FINREP_SALT        required: keys people in the outputs (README.md, step 2)
#   BUDGET_REPO_URL    optional: the pdmbomgen budget repository (costs.csv, specs.csv, bomgen.toml).
#                      Cloned into budget/ before the build, the way a pdmbomgen budget repository
#                      clones its vault repository, so the hardware budget is never copied by hand.
#                      For a private repository on the same GitLab instance:
#                      https://gitlab-ci-token:${CI_JOB_TOKEN}@<host>/<group>/<budget-repo>.git
#   BUDGET_PATH        optional: folder inside that repository holding the tables (default: its root)
#   VAULT_REPO_URL     optional: the pdmbomgen vault repository, with VAULT_BOM_PATH the BOM export
#   VAULT_BOM_PATH     inside it. With both, check R6 reconciles against pdmbomgen's own total.
# Without BUDGET_REPO_URL, a committed budget/ folder (or no [budget] table) is used as it is.
set -euo pipefail

config=${1:-finrep.toml}
outdir=${2:-out}
FINREP=${FINREP:-finrep}   # console script installed from requirements.txt

test -n "${FINREP_SALT:-}" || { echo "set the FINREP_SALT variable first (README.md, step 2)"; exit 1; }

# Say up front which finrep builds this: the version moves only at releases; the commit is what
# pip resolved from requirements.txt's @main line, and it is what changes run to run.
echo "compiler: $($FINREP --version)"

if [ -n "${BUDGET_REPO_URL:-}" ]; then
    rm -rf budget-src vault-src
    git clone --quiet --depth 1 "$BUDGET_REPO_URL" budget-src
    src="budget-src/${BUDGET_PATH:-.}"
    test -f "$src/costs.csv" || { echo "no costs.csv in $src: fix BUDGET_PATH"; exit 1; }
    mkdir -p budget
    cp "$src"/costs.csv budget/
    for f in specs.csv bomgen.toml; do [ -f "$src/$f" ] && cp "$src/$f" budget/; done
    echo "hardware budget: $(git -C budget-src log -1 --format='%h (%ad)' --date=short)"
    if [ -n "${VAULT_REPO_URL:-}" ]; then
        git clone --quiet --depth 1 "$VAULT_REPO_URL" vault-src
        test -f "vault-src/${VAULT_BOM_PATH:?set VAULT_BOM_PATH (the BOM export inside the vault repo)}" \
            || { echo "no $VAULT_BOM_PATH in the vault repo: fix VAULT_BOM_PATH"; exit 1; }
        cp "vault-src/$VAULT_BOM_PATH" "budget/$(basename "$VAULT_BOM_PATH")"
        echo "BOM export: $(git -C vault-src log -1 --format='%h (%ad)' --date=short -- "$VAULT_BOM_PATH")"
    fi
fi

$FINREP build -c "$config"      # exit 2 on a non-waivable failure: $outdir/checks.md says which
$FINREP report -c "$config"
echo "reports built in $outdir/:"
ls -l "$outdir"/*.html "$outdir"/checks.md
