#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# ci/large/submit.sh SESSION CPPMPAS_REPOSITORY COMMIT
# Starts the workflow largekit for a commit of the local repository, on GitHub's main or not. What main lacks travels as a git bundle with its SHA-256,
# uploaded to the release `jobs` of cppmpas-data as CPPMPAS's tools/ci/ci_submit.sh does; it is deleted again as soon as the run has
# fetched it, and on an error or Ctrl-C. Looks at the run every 5 minutes. The workflow must be on cppmpas-data's main.
# BUNDLE_ONLY=FILE: only write the bundle to FILE and print its SHA-256.
set -euo pipefail
exec < /dev/null
session=${1:?session of large.py} source=${2:?CPPMPAS repository} commit=${3:?commit}
data=Xassemblianist/cppmpas-data
commit=$(git -C "$source" rev-parse --verify "$commit^{commit}")
git -C "$source" fetch --quiet origin main
base=$(git -C "$source" rev-parse origin/main)
name='' sha='' work=$(mktemp -d)
finish() {
    rm -rf "$work"
    [[ -z "$name" ]] || gh release delete-asset jobs "$name" --repo "$data" --yes || echo "Delete it by hand: gh release delete-asset jobs $name -R $data -y" >&2
    name=''
}
trap finish EXIT
trap 'exit 130' INT TERM
if ! git -C "$source" merge-base --is-ancestor "$commit" "$base"; then
    # git's bundle format without touching a ref: the commits on main it builds on, the commit as refs/heads/ci, a thin pack
    file=$work/large-$session-$(date +%Y%m%d-%H%M%S)-${commit:0:8}.bundle
    {
        echo "# v2 git bundle"
        git -C "$source" rev-list --boundary "$commit" "^$base" | sed -n 's/^-\(.*\)/-\1/p'
        echo "$commit refs/heads/ci"
        echo
        printf '%s\n^%s\n' "$commit" "$base" | git -C "$source" pack-objects --revs --thin --stdout --delta-base-offset -q
    } > "$file"
    git -C "$source" bundle verify --quiet "$file"
    sha=$(sha256sum "$file" | cut -d' ' -f1)
    echo "$(basename "$file"): $(stat -c %s "$file") bytes, SHA-256 $sha, on main $base"
fi
if [[ -n "${BUNDLE_ONLY:-}" ]]; then
    [[ -n "$sha" ]] || { echo "$commit is on main: no bundle needed"; exit 0; }
    mv "$file" "$BUNDLE_ONLY"
    exit 0
fi
revision=$(git -C "$(dirname "$0")" rev-parse HEAD)
echo "cppmpas-data $revision"
if [[ -n "$sha" ]]; then
    name=$(basename "$file")
    gh release upload jobs "$file" --repo "$data"
fi
started=$(date -u +%FT%TZ)
gh workflow run largekit.yml --repo "$data" --ref main -f data_commit="$revision" -f session="$session" -f commit="$commit" -f bundle="$name" -f bundle_sha256="$sha"
run=''
for _ in $(seq 30); do
    sleep 5
    run=$(gh run list --repo "$data" --workflow largekit.yml --limit 20 --json databaseId,displayTitle,createdAt,headSha \
        --jq "[.[] | select(.headSha == \"$revision\" and .displayTitle == \"$session $commit\" and .createdAt >= \"$started\")][0].databaseId // empty")
    [[ -z "$run" ]] || break
done
[[ -n "$run" ]] || { echo "The run did not appear" >&2; exit 1; }
echo "https://github.com/$data/actions/runs/$run"
[[ -n "$name" ]] || exit 0
while :; do  # until the step that fetches the bundle has ended
    state=$(gh run view "$run" --repo "$data" --json status,jobs \
        --jq '([.jobs[].steps[]? | select(.name == "CPPMPAS bundle")][0]) as $s | if ($s.status // "") == "completed" then $s.conclusion
              elif .status == "completed" then "failure" else "waiting" end' || echo waiting)
    [[ "$state" == waiting ]] || break
    sleep 300
done
echo "The bundle was fetched: $state"
[[ "$state" == success ]]
