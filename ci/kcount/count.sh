#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Runner side of the kcount workflow (ci/kcount/README.md): builds MPAS with a counting patch, runs one published Kessler or DT130
# case with it as ci/ref.py does, compares every NetCDF file with the published reference and prints the counts.
# Environment: FLAVOUR (double | single), CASE_ID (e.g. SCSED63), SOURCE_TAG (the case's published reference).
# Nothing is published, and the build does not go to mpas-build.
set -euo pipefail
shopt -s inherit_errexit
cd "$(dirname "$0")/../.."
repo=$PWD
work=$repo/.ci-work
flavour=${FLAVOUR:?}
slug=${GITHUB_REPOSITORY:?}
tag=${SOURCE_TAG:?}
case_id=${CASE_ID:?}
[[ "$flavour" == double || "$flavour" == single ]] || { echo "Unknown flavour $flavour" >&2; exit 2; }
case "$case_id" in
    SC*) scheme=kessler ;;
    DT121|DT121A|DT130|DT130A|DT134|DT134A) scheme=thompson ;;
    *) echo "No counting patch for $case_id" >&2; exit 2 ;;
esac
mkdir "$work" "$work/downloads" "$work/logs" "$work/published"

# ci/build.sh with one more step, after the tarballs are unpacked. The file itself stays as it is: its hash names the build asset.
cp "ci/kcount/${scheme}_count.patch" "$work/count.patch"
python3 - ci/build.sh "$work/build-count.sh" <<'PY'
import sys
from pathlib import Path

text = Path(sys.argv[1]).read_text()
mark = "test -s \"$physics/physics_mmm/Makefile.mpas\"\n"
if text.count(mark) != 1:
    sys.exit("ci/build.sh no longer has the line the patch step goes before")
Path(sys.argv[2]).write_text(text.replace(mark, "patch -d \"$source\" -p1 --fuzz=0 < /work/count.patch\n" + mark))
PY
bash ci/inputs.sh build "$work/downloads"
docker build --platform linux/amd64 --progress plain --iidfile "$work/image-id" --file ci/Dockerfile .
IMAGE_ID=$(< "$work/image-id")
asset=kcount-$flavour.tar.zst
docker run --rm --network none --platform linux/amd64 -v "$repo:/repo:ro" -v "$work:/work" \
    "$IMAGE_ID" bash /work/build-count.sh "$flavour" "$asset"

bash ci/inputs.sh cases "$work/downloads" "$case_id"
echo '{}' > "$work/cpu.json"
grep -m1 'model name' /proc/cpuinfo
BUILD_SHA256=$(sha256sum "$work/$asset" | cut -d' ' -f1)
docker run --rm --platform linux/amd64 --shm-size 1g -v "$repo:/repo:ro" -v "$work:/work" \
    -e FLAVOUR="$flavour" -e CASE_LIST="$case_id" -e REF_TAG="kcount-$tag" -e BUILD_ASSET="$asset" -e BUILD_SHA256="$BUILD_SHA256" \
    -e RECIPE_SHA256=kcount -e BASE_IMAGE=kcount -e IMAGE_ID="$IMAGE_ID" -e DOCKER_SERVER=kcount \
    -e GITHUB_REPOSITORY -e GITHUB_SHA -e GITHUB_RUN_ID -e GITHUB_RUN_ATTEMPT \
    "$IMAGE_ID" python3 /repo/ci/ref.py
if [[ "$scheme" == kessler ]]; then
# the published case has no restart phase: the same build from the forecast's checkpoint to the forecast's end
docker run --rm --network none --platform linux/amd64 --shm-size 1g -v "$repo:/repo:ro" -v "$work:/work" -e FLAVOUR="$flavour" \
    "$IMAGE_ID" python3 /repo/ci/kcount/restart.py "/work/reference/$case_id" /work/restart
fi

mkdir "$work/parts"
gh release download "$tag" --repo "$slug" --dir "$work/parts"
(
    cd "$work/parts"
    sha256sum -c --ignore-missing "$tag.sha256"
    whole=$(cat "$tag".tar.zst.part* | sha256sum | cut -d' ' -f1)
    grep -q -x "$whole  $tag.tar.zst" "$tag.sha256" || { echo "$tag.tar.zst: SHA-256 mismatch" >&2; exit 1; }
    cat "$tag".tar.zst.part* | zstd -q -dc | tar -xf - -C "$work/published"
)
counter=(count.py "/work/reference/$case_id" "/work/published/$case_id" /work/restart)
if [[ "$scheme" == thompson ]]; then counter=(warm.py "/work/reference/$case_id" "/work/published/$case_id"); fi
docker run --rm --network none --platform linux/amd64 -v "$repo:/repo:ro" -v "$work:/work:ro" "$IMAGE_ID" \
    python3 "/repo/ci/kcount/${counter[0]}" "${counter[@]:1}" | tee "$work/kcount.txt"
