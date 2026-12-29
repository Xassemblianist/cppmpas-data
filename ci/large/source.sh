#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# ci/large/source.sh DIR COMMIT [BUNDLE SHA256]
# CPPMPAS's COMMIT in the new directory DIR: a clone of GitHub's main and, for a commit that is not on main, a git bundle of the commits main lacks
# (submit.sh makes it, as CPPMPAS's tools/ci/ci_submit.sh does). Only main is ever on GitHub. CPPMPAS_URL: another repository, for the tests.
set -euo pipefail
dir=${1:?new directory} commit=${2:?CPPMPAS commit} bundle=${3:-} sha=${4:-}
[[ "$commit" =~ ^[0-9a-f]{40}$ ]] || { echo "Give the whole commit" >&2; exit 2; }
if [[ -n "$bundle" ]]; then
    [[ "$sha" =~ ^[0-9a-f]{64}$ ]] || { echo "A bundle needs its SHA-256" >&2; exit 2; }
    bundle=$(realpath "$bundle")
    echo "$sha  $bundle" | sha256sum --strict -c -
fi
git clone --quiet --single-branch --branch main "${CPPMPAS_URL:-https://github.com/Xassemblianist/CPPMPAS.git}" "$dir"
if [[ -n "$bundle" ]]; then
    git -C "$dir" bundle verify "$bundle"
    git -C "$dir" fetch --quiet "$bundle" refs/heads/ci:refs/heads/from-bundle
    held=$(git -C "$dir" rev-parse refs/heads/from-bundle)
    [[ "$held" == "$commit" ]] || { echo "The bundle holds $held, not $commit" >&2; exit 1; }
elif ! git -C "$dir" merge-base --is-ancestor "$commit" HEAD 2> /dev/null; then
    echo "$commit is not on CPPMPAS's main: give its bundle (ci/large/submit.sh)" >&2
    exit 1
fi
git -C "$dir" checkout --quiet --detach "$commit"
[[ "$(git -C "$dir" rev-parse HEAD)" == "$commit" ]]
echo "Checked out CPPMPAS $commit"
