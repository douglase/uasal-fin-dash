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
#   HISTORY_PUSH_TOKEN optional: a project access token (scope write_repository, allowed to push to
#                      the default branch). With it, a build of the default branch commits the
#                      month's snapshot in history/ back to this repository, so next month's report
#                      can show how the estimate moved. Without it, download out/history/ from the
#                      job's artifacts and commit the file yourself (README.md, step 6).
#   HISTORY_PUSH_URL   optional: where to push instead of this project on its GitLab host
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

# The report history ([paths] history in finrep.toml): the build wrote this month's snapshot into
# history/. Keep a copy with the artifacts, and from the default branch commit it back, so the
# next report can compare itself with this one. Only history/ is ever committed.
history=${HISTORY_DIR:-history}
if [ -d "$history" ]; then
    rm -rf "$outdir/history" && cp -r "$history" "$outdir/history"
    changed=$(git status --porcelain -- "$history" 2>/dev/null || true)
    if [ -z "$changed" ]; then
        echo "report history: $history/ is as committed"
    elif [ -n "${HISTORY_PUSH_TOKEN:-}${HISTORY_PUSH_URL:-}" ] \
        && [ -n "${CI_COMMIT_BRANCH:-}" ] && [ "${CI_COMMIT_BRANCH:-}" = "${CI_DEFAULT_BRANCH:-}" ]; then
        url=${HISTORY_PUSH_URL:-"https://finrep:${HISTORY_PUSH_TOKEN}@${CI_SERVER_HOST}/${CI_PROJECT_PATH}.git"}
        git add -- "$history"
        git -c user.name="finrep" -c user.email="finrep@${CI_SERVER_HOST:-localhost}" \
            commit --quiet -m "Report history: this month's snapshot [skip ci]" -- "$history"
        if git push --quiet "$url" "HEAD:refs/heads/$CI_COMMIT_BRANCH"; then
            echo "report history: committed $history/ to $CI_COMMIT_BRANCH"
        else    # the branch moved on, or the token may not push: the reports are built all the same
            echo "report history: could NOT push $history/ to $CI_COMMIT_BRANCH (see $outdir/history/)"
        fi
    else
        echo "report history: $history/ changed and was NOT committed (see $outdir/history/)."
        echo "  Set HISTORY_PUSH_TOKEN, or commit the month's file from the job artifacts."
    fi
fi
