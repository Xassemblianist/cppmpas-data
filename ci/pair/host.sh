#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Runner side of the workflow pair (ci/pair/README.md), everything under .ci-work:
#   host.sh build     CPPMPAS's commit (CPPMPAS_COMMIT, BUNDLE, BUNDLE_SHA256) as the build for pending comparisons -> .ci-work/cppmpas.tar.gz
#   host.sh run       MPAS and CPPMPAS for CASE_LIST in FLAVOUR on CPU_VENDOR, with .ci-work/cppmpas.tar.gz -> result/, failed.tar.zst, archive/
#   host.sh archive   publishes archive/ as releases, as ci/host.sh does (pair.py decides which; ARCHIVE_NUMBER: 001, 002, ...)
#                     and writes tag and sum into each case's result.json
# Exit status 3 of run: a runner of the other CPU vendor or too small a disk, nothing was run.
set -euo pipefail
shopt -s inherit_errexit
cd "$(dirname "$0")/../.."
repo=$PWD work=$PWD/.ci-work mode=${1:?build, run or archive} slug=${GITHUB_REPOSITORY:?} started=$(date +%s)
minutes=${JOB_MINUTES:-180}
mkdir -p "$work"

if [[ "$mode" == build ]]; then
    bash ci/large/source.sh "$work/src" "${CPPMPAS_COMMIT:?}" "${BUNDLE:+$work/$BUNDLE}" "${BUNDLE_SHA256:-}"
    mkdir -p "$work/kit/rrtmg" "$work/kit/double" "$work/kit/single" "$work/b"
    # the RRTMG tables, pinned in the commit's ci/data.tsv
    while IFS=$'\t' read -r _ file sha _ source; do
        [[ "$file" == rrtmg_* ]] || continue
        curl -fsSL --retry 5 -o "$work/kit/rrtmg/$file" "${source#url:}"
        echo "$sha  $work/kit/rrtmg/$file" | sha256sum --strict -c -
    done < "$work/src/ci/data.tsv"
    [[ $(find "$work/kit/rrtmg" -type f | wc -l) == 4 ]]
    docker build --platform linux/amd64 --iidfile "$work/image" --file ci/large/Dockerfile .  # the image of the runs, with cmake
    docker run --rm --network none -v "$work:/w" "$(< "$work/image")" bash -euo pipefail -c '
        cmake -S /w/src -B /w/b -DCMAKE_BUILD_TYPE=Release -DCPPMPAS_MPI=ON -DCPPMPAS_FP32=ON -DCPPMPAS_PENDING_RUNS=ON > /w/cmake.log || { tail -40 /w/cmake.log; exit 1; }
        cmake --build /w/b -j "$(nproc)" --target cppmpas_cli cppmpas_fp32_cli cppmpas_mpi cppmpas_fp32_mpi > /w/make.log 2>&1 || { tail -40 /w/make.log; exit 1; }
        cp /w/b/cppmpas /w/b/cppmpas_mpi /w/kit/double/
        cp /w/b/cppmpas_fp32 /w/kit/single/cppmpas
        cp /w/b/cppmpas_fp32_mpi /w/kit/single/cppmpas_mpi'
    echo "$CPPMPAS_COMMIT" > "$work/kit/COMMIT"
    (cd "$work/kit" && find . -type f ! -name SHA256SUMS -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS && cat SHA256SUMS)
    tar -C "$work" -czf "$work/cppmpas.tar.gz" kit
    exit 0
fi

if [[ "$mode" == archive ]]; then
    [[ "${ARCHIVE_NUMBER:?}" =~ ^[0-9]{3}$ ]]
    cd "$work"
    [[ -d archive ]] || { echo "No case of this job needs an archive"; exit 0; }
    for dir in archive/*/; do
        [[ -f "$dir/SHA256SUMS" ]] || { echo "No archive was made" >&2; exit 1; }
        case=$(basename "$dir")
        tag=$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["tag"])' "$dir/provenance.json")
        if gh release view "$tag" --repo "$slug" > /dev/null 2>&1; then echo "$tag exists" >&2; exit 2; fi
        sudo tar --sort=name --mtime=@1788553670 --owner=0 --group=0 --numeric-owner -C "$dir" -cf - . | zstd -q -T2 -10 -o "$tag.tar.zst"
        sudo rm -rf "$dir"
        split -b 1900M -d -a 2 "$tag.tar.zst" "$tag.tar.zst.part"
        sha256sum "$tag.tar.zst" "$tag.tar.zst".part* > "$tag.sha256"
        cat "$tag.sha256"
        sum=$(sha256sum "$tag.tar.zst" | cut -d' ' -f1)
        rm "$tag.tar.zst"
        note=""
        if [[ -n "$(python3 "$repo/ci/cases.py" one-trial "$case")" ]]; then
            note="PROVISIONAL: one trial, compared with nothing. No reference before a second release from the other CPU vendor and an acceptance record (ci/acceptance.py). "
        fi
        gh release create "$tag" "$tag.tar.zst".part* "$tag.sha256" --repo "$slug" --target "$GITHUB_SHA" --title "$tag" \
            --notes "${note}MPAS-Atmosphere 8.4.2 $FLAVOUR-precision references for $case (workflow run $GITHUB_RUN_ID, workflow pair). See README.md to fetch and check them."
        gh release view "$tag" --repo "$slug" --json assets --jq '.assets[].name' | grep -qx "$tag.sha256"
        rm "$tag".*
        python3 - "result/$case/result.json" "$tag" "$sum" <<'PY'
import json, sys
path, tag, value = sys.argv[1:]
result = json.load(open(path))
result["archive"] = {"tag": tag, "sha256": value}
json.dump(result, open(path, "w"), indent=1, sort_keys=True)
PY
    done
    exit 0
fi

[[ "$mode" == run ]] || { echo "Unknown mode $mode" >&2; exit 2; }
[[ "${FLAVOUR:?}" == double || "$FLAVOUR" == single ]] || { echo "Unknown flavour $FLAVOUR" >&2; exit 2; }
[[ "${CPU_VENDOR:?}" == GenuineIntel || "$CPU_VENDOR" == AuthenticAMD ]] || { echo "Unknown vendor $CPU_VENDOR" >&2; exit 2; }
[[ "${ARCHIVE_NUMBER:-}" =~ ^[0-9]{3}$ ]] || { echo "ARCHIVE_NUMBER is missing: any case can need an archive" >&2; exit 2; }
python3 - "$work/cpu.json" "$CPU_VENDOR" <<'PY'
import json
from pathlib import Path
import sys

blocks = [dict((x.strip() for x in line.partition(":")[::2]) for line in b.splitlines()) for b in Path("/proc/cpuinfo").read_text().split("\n\n") if b.strip()]
cpu = {k: blocks[0].get(k, "") for k in ("vendor_id", "cpu family", "model", "model name", "stepping", "microcode")}
flags = set.intersection(*(set(b["flags"].split()) for b in blocks))
memory = dict(line.split(":", 1) for line in Path("/proc/meminfo").read_text().splitlines() if ":" in line)
cpu.update(logical_cpus=len(blocks), mem_total=memory["MemTotal"].strip(), swap_total=memory["SwapTotal"].strip(), flags_on_all_cpus=" ".join(sorted(flags)))
Path(sys.argv[1]).write_text(json.dumps(cpu, sort_keys=True, indent=1) + "\n")
print(cpu["model name"], cpu["logical_cpus"], "CPUs,", cpu["mem_total"])
if missing := {"avx2", "fma", "sse4_1"} - flags:  # ci/host.sh
    sys.exit(f"The runner CPU lacks {sorted(missing)}, so glibc would select other libm variants")
if cpu["vendor_id"] != sys.argv[2]:
    print(f"WRONG_VENDOR {cpu['vendor_id']}, not {sys.argv[2]}; nothing was run", file=sys.stderr)
    sys.exit(3)
PY
selected=$(python3 ci/cases.py list "${CASE_LIST:?}")
read -ra case_ids <<< "$selected"
sudo rm -rf /usr/share/dotnet /usr/local/lib/android /opt/ghc /usr/local/.ghcup /opt/hostedtoolcache /usr/share/swift /usr/local/share/boost \
    /usr/local/share/powershell /usr/share/miniconda /opt/microsoft /opt/google
swap_gib=$(python3 ci/cases.py swap "$CASE_LIST") disk_gib=$(python3 ci/cases.py disk "$CASE_LIST")
free_gib=$(( $(df --output=avail -B1 "$work" | tail -1) / 1024 ** 3 ))
need=$(( swap_gib + disk_gib * 2 ))  # MPAS's files and CPPMPAS's
echo "Disk: $free_gib GiB free, $need needed"
if (( free_gib < need )); then echo "Not enough disk; nothing was run" >&2; exit 3; fi
cap=()
if (( swap_gib > 0 )); then  # as ci/host.sh
    sudo fallocate -l "${swap_gib}G" /swapfile.pair
    sudo chmod 600 /swapfile.pair
    sudo mkswap /swapfile.pair > /dev/null
    sudo swapon /swapfile.pair
    cap=(--memory "$(( $(awk '/^MemTotal:/ {print $2}' /proc/meminfo) - 3 * 1024 * 1024 ))k" --memory-swap -1)
fi
mkdir "$work/downloads" "$work/kit.d"
tar -xzf "$work/cppmpas.tar.gz" -C "$work/kit.d"
(cd "$work/kit.d/kit" && sha256sum --quiet --strict -c SHA256SUMS)
[[ "$(< "$work/kit.d/kit/COMMIT")" == "${CPPMPAS_COMMIT:?}" ]] || { echo "The build is of another commit" >&2; exit 1; }
bash ci/inputs.sh cases "$work/downloads" "${case_ids[@]}"
recipe=$({
    sha256sum .dockerignore ci/Dockerfile ci/debian-packages.txt ci/build.sh
    grep -E '  (mpas-v8|mmm-physics|ugwp-|mpas-data-)[^ ]*\.tar\.gz$' ci/upstream.sha256
} | sha256sum | cut -d' ' -f1)  # as ci/host.sh
asset=mpas-8.4.2-$FLAVOUR-$recipe.tar.zst
gh release download mpas-build --repo "$slug" --pattern "$asset" --dir "$work"
BUILD_SHA256=$(sha256sum "$work/$asset" | cut -d' ' -f1)
zstd -q -dc "$work/$asset" | tar -xf - -C "$work"
(cd "$work/build" && sha256sum --quiet -c SHA256SUMS)
docker build --platform linux/amd64 --iidfile "$work/image-id" --file ci/Dockerfile .
IMAGE_ID=$(< "$work/image-id")
BASE_IMAGE=$(awk '/^FROM / {print $2}' ci/Dockerfile)
DOCKER_SERVER=$(docker version --format '{{.Server.Version}}')
# 15 minutes for what follows the models: comparisons, packing, uploads
export BUILD_ASSET=$asset BUILD_SHA256 RECIPE_SHA256=$recipe IMAGE_ID BASE_IMAGE DOCKER_SERVER MODEL_DEADLINE=$(( started + (minutes - 15) * 60 ))
# CPPMPAS runs in containers of its own that hold its inputs only (box.py); neither container has the token or a network
mkdir -p "$work/box"
python3 ci/pair/box.py serve "$work" "$work/kit.d/kit" "$IMAGE_ID" "${cap[@]}" > "$work/box.log" 2>&1 & box=$!
status=0
docker run --rm --network none --platform linux/amd64 --shm-size 1g "${cap[@]}" -v "$repo:/repo:ro" -v "$work:/work" -v "$work/kit.d/kit:/cppmpas:ro" \
    -e EXPECT -e FLAVOUR -e CASE_LIST -e BUILD_ASSET -e BUILD_SHA256 -e RECIPE_SHA256 -e BASE_IMAGE -e IMAGE_ID -e MODEL_DEADLINE -e DOCKER_SERVER \
    -e CPPMPAS_COMMIT -e PLANT -e SPOIL -e ARCHIVE_CASES -e ARCHIVE_NUMBER -e RUNNER_ENVIRONMENT -e RUNNER_OS -e RUNNER_ARCH -e ImageOS -e ImageVersion \
    -e GITHUB_REPOSITORY -e GITHUB_SHA -e GITHUB_RUN_ID -e GITHUB_RUN_ATTEMPT "$IMAGE_ID" bash -euo pipefail -c '
        cmp /opt/mpas-packages.tsv /work/build/metadata/packages.tsv  # the packages MPAS was built against
        python3 /repo/ci/pair/pair.py run
    ' || status=$?
touch "$work/box/stop"
wait "$box" || { cat "$work/box.log" >&2; [[ "$status" != 0 ]] || status=1; }
if (( swap_gib > 0 )); then
    sudo swapoff /swapfile.pair
    sudo rm -f /swapfile.pair
fi
sudo chown -R "$(id -u):$(id -g)" "$work/result" "$work/archive" "$work/failed" 2> /dev/null || true
# before the packing, which can fail or be cancelled
[[ -s "$work/result/summary.json" ]] || { echo "INCOMPLETE: no summary" >&2; status=1; }
python3 ci/pair/history.py record "$work" || { echo "The receipt of a difference is missing" >&2; status=1; }
if [[ -d "$work/failed" ]]; then
    tar -C "$work" -cf - failed | zstd -q -T0 -3 -o "$work/failed.tar.zst"
    rm -rf "$work/failed"
    ls -l "$work/failed.tar.zst"
fi
exit "$status"
