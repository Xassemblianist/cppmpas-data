#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# ci/pair/submit.sh NAME CPPMPAS_REPOSITORY COMMIT OUT [plan.py options] CASE...
# Starts the workflow pair for a commit of the local repository, on GitHub's main or not, waits for it and puts its results into the new directory OUT
# (one directory for each job, as the artifacts pair-*). What main lacks travels as a git bundle in the release `jobs`, deleted again as soon as the run has
# fetched it. Jobs that met a runner of the other vendor ran nothing: `plan.py --done OUT ...` plans what is left, for the next call.
# ARCHIVE="CASE ...", PLANT=CASE:PHASE/FILE:VARIABLE:RECORD, MAX_PARALLEL (6). DRY=1: only print the jobs. Looks at the run every 5 minutes.
set -euo pipefail
exec < /dev/null
name=${1:?name of the batch} source=${2:?CPPMPAS repository} commit=${3:?commit} out=${4:?new directory}
shift 4
[[ "$name" =~ ^[A-Za-z0-9._-]{1,40}$ && ! -e "$out" ]] || { echo "Bad name, or $out exists" >&2; exit 2; }
here=$(cd "$(dirname "$0")" && pwd) data=Xassemblianist/cppmpas-data
commit=$(git -C "$source" rev-parse --verify "$commit^{commit}")
jobs=$(python3 "$here/plan.py" "$@")
python3 -c 'import json, sys; [print(j["id"], j["minutes"], "min:", j["cases"]) for j in json.loads(sys.argv[1])]' "$jobs"
[[ "$jobs" != "[]" ]] || { echo "Nothing is left to run"; exit 0; }
[[ -z "${DRY:-}" ]] || exit 0
work=$(mktemp -d) bundle='' sha=''
finish() {
    rm -rf "$work"
    [[ -z "$bundle" ]] || gh release delete-asset jobs "$bundle" --repo "$data" --yes || echo "Delete it by hand: gh release delete-asset jobs $bundle -R $data -y" >&2
    bundle=''
}
trap finish EXIT
trap 'exit 130' INT TERM
file=$work/pair-$name-$(date +%Y%m%d-%H%M%S)-${commit:0:8}.bundle
BUNDLE_ONLY=$file bash "$here/../large/submit.sh" "$name" "$source" "$commit"
if [[ -s "$file" ]]; then
    sha=$(sha256sum "$file" | cut -d' ' -f1)
    gh release upload jobs "$file" --repo "$data"
    bundle=$(basename "$file")
fi
started=$(date -u +%FT%TZ)
gh workflow run pair.yml --repo "$data" -f name="$name" -f cppmpas_commit="$commit" -f bundle="$bundle" -f bundle_sha256="$sha" -f jobs="$jobs" \
    -f archive_cases="${ARCHIVE:-}" -f plant="${PLANT:-}" -f max_parallel="${MAX_PARALLEL:-6}"
run=''
for _ in $(seq 30); do
    sleep 5
    run=$(gh run list --repo "$data" --workflow pair.yml --limit 20 --json databaseId,displayTitle,createdAt \
        --jq "[.[] | select(.displayTitle == \"pair $name $commit\" and .createdAt >= \"$started\")][0].databaseId // empty")
    [[ -z "$run" ]] || break
done
[[ -n "$run" ]] || { echo "The run did not appear" >&2; exit 1; }
echo "https://github.com/$data/actions/runs/$run"
while :; do
    state=$(gh run view "$run" --repo "$data" --json status,conclusion,jobs --jq '(.status + " " + (.conclusion // "")) + " " +
        (([.jobs[].steps[]? | select(.name == "CPPMPAS bundle")][0].status) // "waiting")' || echo "unknown  waiting")
    if [[ -n "$bundle" && "${state##* }" == completed ]]; then
        gh release delete-asset jobs "$bundle" --repo "$data" --yes && bundle=''
    fi
    [[ "$state" != completed* ]] || break
    sleep 300
done
mkdir -p "$out"
gh run download "$run" --repo "$data" --pattern 'pair-*' --dir "$out" || true
find "$out" -name summary.json -exec python3 -c '
import json, sys
for path in sys.argv[1:]:
    for r in json.load(open(path)):
        print(path.split("/")[-2], r["case"], r["verdict"], r["wall_seconds"], "s", r.get("reason", "")[:200])' {} +
[[ "$state" == "completed success"* ]]
