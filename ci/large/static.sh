#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# ci/large/static.sh FILE BYTES DIR   (the workflow static) FILE from its address in ci/upstream.tsv to the release `inputs`; prints the line for
# ci/upstream.sha256. DIR: a new directory.
set -euo pipefail
exec < /dev/null
file=${1:?file of ci/upstream.tsv} bytes=${2:?its size} dir=${3:?new directory}
root=$(cd "$(dirname "$0")/../.." && pwd)
data=Xassemblianist/cppmpas-data
url=$(awk -F'\t' -v f="$file" '$2 == f {print $3; exit}' "$root/ci/upstream.tsv")
[[ "$url" == https://* ]] || { echo "No address for $file in ci/upstream.tsv" >&2; exit 2; }
held=$(gh release view inputs --repo "$data" --json assets --jq '.assets[].name')
if grep -qxF "$file" <<< "$held"; then echo "The release inputs already has $file" >&2; exit 1; fi
mkdir "$dir"
cd "$dir"
curl -fsSL --retry 20 --retry-all-errors -C - --speed-limit 20000 --speed-time 60 -o "$file" "$url"
[[ "$(stat -c %s "$file")" == "$bytes" ]] || { echo "$(stat -c %s "$file") bytes, not $bytes" >&2; exit 1; }
gzip -t "$file"
sha256sum "$file"
gh release upload inputs "$file" --repo "$data"
