#!/usr/bin/env bash
# Refresh this data repository's machinery from the latest finrep template.
#
#   bash scripts/update_from_template.sh
#
# Overwrites MACHINERY only:
#   scripts/build_reports.sh, scripts/update_from_template.sh (self),
#   .gitlab-ci.yml, requirements.txt, .gitignore
# Never touches PAYLOAD:
#   finrep.toml, the tables (*.csv), ua/ (the downloads), README.md
# Preserves your BUDGET_REPO_URL / BUDGET_PATH / VAULT_* values in .gitlab-ci.yml.
#
# Options (env vars):
#   FINREP_REPO  clone source (default https://github.com/douglase/uasal-fin-dash;
#                use an SSH URL or a local path if https auth fails)
#   FINREP_REF   branch/tag to pull the template from (default main)
#
# Portable: BSD (macOS) and GNU userlands; in-place edits use perl, never `sed -i`.
# Nothing is committed; review `git diff --cached` afterwards.
set -euo pipefail
tmp=""
trap '[ -z "$tmp" ] || rm -rf "$tmp"' EXIT
main() {
    local src=${FINREP_REPO:-https://github.com/douglase/uasal-fin-dash}
    local ref=${FINREP_REF:-main}
    local root
    root=$(git rev-parse --show-toplevel 2>/dev/null) \
        || die "not inside a git repository; cd into your data repository first"
    cd "$root"

    tmp=$(mktemp -d)
    echo "fetching template from $src @ $ref ..."
    git clone --quiet --depth 1 --branch "$ref" "$src" "$tmp/finrep" \
        || die "clone failed; if the repository is private, retry with:
  FINREP_REPO=git@github.com:douglase/uasal-fin-dash bash scripts/update_from_template.sh"
    local T="$tmp/finrep/template-data-repo"
    [ -d "$T" ] || die "no template-data-repo/ found in the clone (ref '$ref' predates it?)"

    local k_budget k_path k_vault k_bom
    k_budget=$(setting "BUDGET_REPO_URL:" .gitlab-ci.yml)
    k_path=$(setting "BUDGET_PATH:" .gitlab-ci.yml)
    k_vault=$(setting "VAULT_REPO_URL:" .gitlab-ci.yml)
    k_bom=$(setting "VAULT_BOM_PATH:" .gitlab-ci.yml)

    put "$T/scripts/build_reports.sh"         scripts/build_reports.sh
    put "$T/scripts/update_from_template.sh"  scripts/update_from_template.sh
    put "$T/.gitlab-ci.yml"                   .gitlab-ci.yml
    put "$T/requirements.txt"                 requirements.txt
    put "$T/.gitignore"                       .gitignore

    restore BUDGET_REPO_URL "$k_budget" .gitlab-ci.yml
    restore BUDGET_PATH "$k_path" .gitlab-ci.yml
    restore VAULT_REPO_URL "$k_vault" .gitlab-ci.yml
    restore VAULT_BOM_PATH "$k_bom" .gitlab-ci.yml

    git add -A
    echo ""
    echo "updated files:"
    git diff --cached --stat
    echo ""
    echo "review:  git diff --cached"
    echo "commit:  git commit -m 'Refresh template machinery from finrep' && git push"
    echo "undo:    git reset --hard HEAD"
}

die() { echo "error: $*" >&2; exit 1; }

# first value of "KEY: value" in a file ("" if file/key missing)
setting() {
    [ -f "$2" ] || { echo ""; return; }
    grep -m1 "$1" "$2" 2>/dev/null | sed 's/.*: *//' || true
}

# copy template file over local one; quietly skip files the template lacks
put() {
    [ -f "$1" ] || { echo "  (template has no $(basename "$2"); skipped)"; return; }
    mkdir -p "$(dirname "$2")"
    cp "$1" "$2"
    echo "  updated $2"
}

# rewrite "KEY: ..." line with the preserved value, keeping indentation
restore() {
    local key=$1 val=$2 file=$3
    [ -n "$val" ] || return 0
    [ -f "$file" ] || return 0
    KEY="$key" VAL="$val" perl -pi -e \
        's/^(\s*)\Q$ENV{KEY}\E:.*/$1$ENV{KEY}: $ENV{VAL}/' "$file"
    echo "  restored $key in $file -> $val"
}

# Everything runs from main() so bash parses this whole file before executing:
# the script overwrites ITSELF during the update.
main "$@"
