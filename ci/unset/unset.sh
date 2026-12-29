#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Runner side of the unset workflow (ci/unset/README.md). Environment: MODE (malloc | dirty | memcheck | set | heap), FLAVOUR (double | single).
# Nothing is published, and the build with -g does not go to mpas-build.
set -euo pipefail
shopt -s inherit_errexit
cd "$(dirname "$0")/../.."
repo=$PWD
work=$repo/.ci-work
mode=${MODE:?}
flavour=${FLAVOUR:?}
slug=${GITHUB_REPOSITORY:?}
case "$flavour" in double) short=dbl ;; single) short=sgl ;; *) echo "Unknown flavour $flavour" >&2; exit 2 ;; esac
case "$mode" in
    malloc | dirty) sources=(RG480:002 RGCP480:002 RG252:001 RGCP252:001) ;;
    memcheck | set) sources=(RG252:001 RGCP252:001) ;;
    heap) sources=(RGCP480:002 RGCP252:001) ;;
    *) echo "Unknown mode $mode" >&2; exit 2 ;;
esac
mkdir "$work" "$work/source" "$work/result"
grep -m1 'model name' /proc/cpuinfo

recipe=$({
    sha256sum .dockerignore ci/Dockerfile ci/debian-packages.txt ci/build.sh
    grep -E '  (mpas-v8|mmm-physics|ugwp-|mpas-data-)[^ ]*\.tar\.gz$' ci/upstream.sha256
} | sha256sum | cut -d' ' -f1)
asset=mpas-8.4.2-$flavour-$recipe.tar.zst
gh release download mpas-build --repo "$slug" --pattern "$asset" --dir "$work"
zstd -q -dc "$work/$asset" | tar -xf - -C "$work"
(cd "$work/build" && sha256sum --quiet -c SHA256SUMS)

cases=()
for entry in "${sources[@]}"; do
    case_id=${entry%:*}
    tag=mpas842-$short-${case_id,,}-${entry#*:}
    mkdir "$work/downloads"
    gh release download "$tag" --repo "$slug" --dir "$work/downloads"
    (
        cd "$work/downloads"
        sha256sum -c --ignore-missing "$tag.sha256"
        whole=$(cat "$tag".tar.zst.part* | sha256sum | cut -d' ' -f1)
        grep -q -x "$whole  $tag.tar.zst" "$tag.sha256" || { echo "$tag.tar.zst: SHA-256 mismatch" >&2; exit 1; }
        # without the package, whose first guess alone has 0.8 GB
        cat "$tag".tar.zst.part* | zstd -q -dc | tar -xf - -C "$work/source" --exclude="./$case_id/package" --wildcards "./$case_id/*"
        cat "$tag".tar.zst.part* | zstd -q -dc | tar -xOf - ./provenance.json > "$work/provenance.json"
    )
    rm -r "$work/downloads"
    # the reference must come from the executable that runs here
    python3 - "$work/provenance.json" "$work/build/bin/atmosphere_model" <<'PY'
import hashlib, json, sys
made = json.load(open(sys.argv[1]))["build"]["executables_sha256"]["atmosphere"]
here = hashlib.sha256(open(sys.argv[2], "rb").read()).hexdigest()
sys.exit(None if made == here else f"the reference was made by atmosphere_model {made}, not {here}")
PY
    cases+=("$case_id")
done

docker build --platform linux/amd64 --progress plain --iidfile "$work/image-id" --file ci/Dockerfile .
IMAGE_ID=$(< "$work/image-id")
if [[ "$mode" == memcheck || "$mode" == set || "$mode" == heap ]]; then
    # ci/build.sh with -g, for the atmosphere core alone. The file itself stays as it is: its hash names the build asset.
    mkdir -p "$work/debug/downloads"
    python3 - ci/build.sh "$work/debug/build-g.sh" <<'PY'
import sys
from pathlib import Path

text = Path(sys.argv[1]).read_text()
for old, new in (
        ('test -s "$physics/physics_mmm/Makefile.mpas"\n',
         "sed -i '/^gfortran:/,/^$/s/-O3/-O3 -g/' \"$source/Makefile\"\ngrep -c -e '-O3 -g' \"$source/Makefile\"\n"
         'test -s "$physics/physics_mmm/Makefile.mpas"\n'),
        ("for core in init_atmosphere atmosphere; do\n", "for core in atmosphere; do\n"),
        ("make -j1 gfortran", "make -j4 gfortran")):
    if text.count(old) != 1:
        sys.exit(f"ci/build.sh no longer has once: {old}")
    text = text.replace(old, new)
Path(sys.argv[2]).write_text(text)
PY
    if [[ "$mode" == set || "$mode" == heap ]]; then
        # the one unset element that the first memcheck run named (qco above the cloud top in the shallow scheme), set to 0
        python3 - "$work/debug/build-g.sh" <<'PY'
import sys
from pathlib import Path

path = Path(sys.argv[1])
text = path.read_text()
old = 'test -s "$physics/physics_mmm/Makefile.mpas"\n'
if text.count(old) != 1:
    sys.exit("the build script no longer has the place for the change")
path.write_text(text.replace(old, """gf="$physics/physics_wrf/module_cu_gf.mpas.F"
sed -i '/^   SUBROUTINE CUP_gf_sh(/,$s/^      tun_lim=7$/      tun_lim=7; qco=0./' "$gf"
[[ $(grep -c 'tun_lim=7; qco=0[.]' "$gf") == 1 ]]
""" + old))
PY
    fi
    bash ci/inputs.sh build "$work/debug/downloads"
    docker run --rm --network none --platform linux/amd64 -v "$repo:/repo:ro" -v "$work/debug:/work" \
        "$IMAGE_ID" bash /work/build-g.sh "$flavour" "debug-$flavour.tar.zst"
    # the lines valgrind names are the published executable's only if the machine code is the same
    docker run --rm --network none --platform linux/amd64 -v "$work:/work" -e MODE="$mode" "$IMAGE_ID" bash -euo pipefail -c '
        for side in build debug/build; do
            objcopy -O binary --only-section=.text /work/$side/bin/atmosphere_model /tmp/text
            sha256sum < /tmp/text; stat -c %s /tmp/text
        done | tee /work/result/text.txt
        [[ $(head -2 /work/result/text.txt) == "$(tail -2 /work/result/text.txt)" || $MODE != memcheck ]] || { echo ".text differs from the published executable"; exit 1; }
        find /work/debug/source \( -name "*.F" -o -name "*.F90" -o -name "*.f90" -o -name "*.c" -o -name "*.inc" \) -printf "%f\n" \
            | sort -u > /work/source-names.txt'
    docker tag "$IMAGE_ID" unset-base:local
    docker build --platform linux/amd64 --progress plain --build-arg BASE=unset-base:local --iidfile "$work/image-id" - < ci/unset/Dockerfile
    IMAGE_ID=$(< "$work/image-id")
fi
docker run --rm --network none --platform linux/amd64 --shm-size 1g -v "$repo:/repo:ro" -v "$work:/work" -e FLAVOUR="$flavour" \
    -e PYTHONPATH=/repo/ci "$IMAGE_ID" bash -euo pipefail -c '
        cmp /opt/mpas-packages.tsv /work/build/metadata/packages.tsv
        python3 /repo/ci/unset/run.py "$@"
    ' run "$mode" "${cases[@]}" | tee "$work/result/result.txt"
