#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Runner side of both workflows: ci/host.sh build|refs, configured by the workflow environment
# (FLAVOUR; for build optionally VERIFY=true, which rebuilds the published asset and compares it; for refs also
# REF_TAG and CASE_LIST; for compare LEFT_TAG and RIGHT_TAG). Everything is written under .ci-work.
set -euo pipefail
shopt -s inherit_errexit
cd "$(dirname "$0")/.."
repo=$PWD
work=$repo/.ci-work
mode=${1:?use build, refs or compare}
job_started=$(date +%s)
flavour=${FLAVOUR:?missing FLAVOUR}
slug=${GITHUB_REPOSITORY:?}
[[ "$mode" == build || "$mode" == refs || "$mode" == compare ]] || { echo "Unknown mode $mode" >&2; exit 2; }
[[ "$flavour" == double || "$flavour" == single ]] || { echo "Unknown flavour $flavour" >&2; exit 2; }
mkdir "$work" "$work/downloads" "$work/logs"

# The build asset is addressed by everything that determines it: image recipe, build script and the
# four source tarballs. Reference-only files (host.sh, ref.py, cases.py, ...) are not part of it.
recipe=$({
    sha256sum .dockerignore ci/Dockerfile ci/debian-packages.txt ci/build.sh
    grep -E '  (mpas-v8|mmm-physics|ugwp-|mpas-data-)[^ ]*\.tar\.gz$' ci/upstream.sha256
} | sha256sum | cut -d' ' -f1)
asset=mpas-8.4.2-$flavour-$recipe.tar.zst
echo "Build asset: $asset"

build_image() {
    docker build --platform linux/amd64 --progress plain --iidfile "$work/image-id" --file ci/Dockerfile .
    IMAGE_ID=$(< "$work/image-id")
}

if [[ "$mode" == build ]]; then
    if ! assets=$(gh release view mpas-build --repo "$slug" --json assets --jq '.assets[].name'); then
        echo "Create the mpas-build release first (see README.md)" >&2
        exit 1
    fi
    published=false
    if grep -Fxq "$asset" <<< "$assets"; then
        published=true
        if [[ "${VERIFY:-false}" != true ]]; then
            echo "mpas-build already has $asset"
            exit 0
        fi
    elif [[ "${VERIFY:-false}" == true ]]; then
        echo "VERIFY rebuilds a published asset, and mpas-build has no $asset" >&2
        exit 1
    fi
    bash ci/inputs.sh build "$work/downloads"
    build_image
    docker run --rm --network none --platform linux/amd64 -v "$repo:/repo:ro" -v "$work:/work" \
        "$IMAGE_ID" bash /repo/ci/build.sh "$flavour" "$asset"
    sha256sum "$work/$asset"
    if [[ "$published" == false ]]; then
        gh release upload mpas-build "$work/$asset" --repo "$slug"
        exit 0
    fi
    # VERIFY: a second, independent build must give the published executables, tables and licenses bit for bit.
    mkdir "$work/published" "$work/rebuilt"
    gh release download mpas-build --repo "$slug" --pattern "$asset" --dir "$work/published"
    sha256sum "$work/published/$asset"
    zstd -q -dc "$work/published/$asset" | tar -xf - -C "$work/published"
    zstd -q -dc "$work/$asset" | tar -xf - -C "$work/rebuilt"
    grep -E '  \./(bin|tables|licenses)/' "$work/published/build/SHA256SUMS" > "$work/published.sums"
    grep -E '  \./(bin|tables|licenses)/' "$work/rebuilt/build/SHA256SUMS" > "$work/rebuilt.sums"
    cat "$work/rebuilt.sums"
    (cd "$work/published/build" && sha256sum --quiet -c SHA256SUMS)
    if ! diff "$work/published.sums" "$work/rebuilt.sums"; then
        echo "The rebuild differs from the published $asset" >&2
        exit 1
    fi
    echo "Rebuild identical to the published $asset in bin/, tables/ and licenses/" \
        "($(wc -l < "$work/rebuilt.sums") files)"
    if cmp -s "$work/published/$asset" "$work/$asset"; then
        echo "The rebuilt archive is byte-identical to the published one"
    else
        echo "Metadata files that differ (not part of the comparison):"
        diff <(grep -v -E '  \./(bin|tables|licenses)/' "$work/published/build/SHA256SUMS") \
            <(grep -v -E '  \./(bin|tables|licenses)/' "$work/rebuilt/build/SHA256SUMS") || true
    fi
    exit 0
fi

if [[ "$mode" == compare ]]; then
    # Two published references, fetched and checked as README.md describes, compared file by file by ci/compare.py.
    for side in left right; do
        if [[ "$side" == left ]]; then tag=${LEFT_TAG:?}; else tag=${RIGHT_TAG:?}; fi
        mkdir "$work/$side.download" "$work/$side"
        gh release download "$tag" --repo "$slug" --dir "$work/$side.download"
        (
            cd "$work/$side.download"
            # Each part, then the whole archive as one stream, then the archive unpacked from the parts: no
            # joined copy on the disk (a 163842-cell reference is about 20 GB compressed).
            sha256sum -c --ignore-missing "$tag.sha256"
            whole=$(cat "$tag".tar.zst.part* | sha256sum | cut -d' ' -f1)
            echo "$whole" > "$work/$side.sha256"
            grep -q -x "$whole  $tag.tar.zst" "$tag.sha256" || { echo "$tag.tar.zst: SHA-256 mismatch" >&2; exit 1; }
            echo "$tag.tar.zst: OK"
            cat "$tag".tar.zst.part* | zstd -q -dc | tar -xf - -C "$work/$side"
        )
        rm -r "$work/$side.download"
        (cd "$work/$side" && sha256sum --quiet -c SHA256SUMS)
        df -h "$work"
    done
    build_image
    # Without a map the comparison also writes the acceptance record (ci/acceptance.py), if the two releases allow one.
    mkdir "$work/record"
    if [[ -n "${CASE_MAP:-}" ]]; then
        options=(--map "$CASE_MAP")
    else
        options=(--record /record/acceptance.json --sha256 "$(< "$work/left.sha256")" "$(< "$work/right.sha256")")
    fi
    docker run --rm --network none --platform linux/amd64 -v "$repo:/repo:ro" -v "$work:/work:ro" -v "$work/record:/record" \
        -e GITHUB_REPOSITORY -e GITHUB_RUN_ID -e GITHUB_RUN_ATTEMPT -e GITHUB_SHA \
        "$IMAGE_ID" python3 /repo/ci/compare.py /work/left /work/right "${options[@]}"
    exit 0
fi

tag=${REF_TAG:?}
if [[ ! "$tag" =~ ^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$ || "$tag" == mpas-build || "$tag" == inputs ]]; then
    echo "Invalid reference tag $tag" >&2
    exit 2
fi
git check-ref-format "refs/tags/$tag"
if gh release view "$tag" --repo "$slug" > /dev/null 2>&1 || git ls-remote --exit-code --tags origin "refs/tags/$tag" > /dev/null; then
    echo "Tag or release $tag already exists. Choose a new tag." >&2
    exit 2
fi
selected=$(python3 ci/cases.py list "${CASE_LIST:?}")
read -ra case_ids <<< "$selected"
one_trial=$(python3 ci/cases.py one-trial "$CASE_LIST")
if [[ -n "$one_trial" && -z "${REQUIRE_CPU_VENDOR:-}" ]]; then
    echo "$one_trial: one trial a job and no cpu_vendor given: this runner's processor is in the release; a second release needs the other vendor"
fi

python3 - "$work/cpu.json" <<'PY'
import json
from pathlib import Path
import sys

blocks = [b for b in Path("/proc/cpuinfo").read_text().split("\n\n") if b.strip()]
wanted = {"vendor_id", "cpu family", "model", "model name", "stepping", "microcode"}
cpu, flags = {}, None
for block in blocks:
    for line in block.splitlines():
        key, _, value = (part.strip() for part in line.partition(":"))
        if key in wanted:
            cpu.setdefault(key, value)
        elif key == "flags":
            flags = set(value.split()) if flags is None else flags & set(value.split())
cpu["logical_cpus"] = len(blocks)
meminfo = dict(line.split(":", 1) for line in Path("/proc/meminfo").read_text().splitlines() if ":" in line)
cpu["mem_total"] = meminfo["MemTotal"].strip()
cpu["swap_total"] = meminfo["SwapTotal"].strip()
cpu["flags_on_all_cpus"] = " ".join(sorted(flags or ()))
Path(sys.argv[1]).write_text(json.dumps(cpu, sort_keys=True, indent=1) + "\n")
print(cpu.get("model name", "unknown CPU"), cpu["logical_cpus"], "CPUs, MemTotal", cpu["mem_total"], "SwapTotal", cpu["swap_total"])
# glibc's libm ifuncs select the FMA variants with AVX2+FMA; libmvec and the rounding functions use SSE4.1.
missing = {"avx2", "fma", "sse4_1"} - (flags or set())
if missing:
    sys.exit(f"The runner CPU lacks {sorted(missing)}, so glibc would select other libm variants")
PY

# REQUIRE_CPU_VENDOR (e.g. AuthenticAMD): stop before any work on a runner of another vendor, so that a case can
# be made on both vendors and compared.
vendor=$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["vendor_id"])' "$work/cpu.json")
if [[ -n "${REQUIRE_CPU_VENDOR:-}" && "$vendor" != "$REQUIRE_CPU_VENDOR" ]]; then
    echo "The runner CPU vendor is $vendor, not $REQUIRE_CPU_VENDOR; nothing was run" >&2
    exit 3
fi
# Memory: a swap file for the cases that need more than the runner's memory (ci/cases.py SWAP_GIB), and a sampler
# that records used memory and swap every 10 s; its peak is printed when the job ends, also on failure.
swap_gib=$(python3 ci/cases.py swap "$CASE_LIST")
# The disk must hold the swap file and the case's files (ci/cases.py DISK_GIB) before anything is made.
disk_gib=$(python3 ci/cases.py disk "$CASE_LIST")
free_gib=$(( $(df --output=avail -B1 "$work" | tail -1) / 1024 ** 3 ))
echo "Disk: $free_gib GiB free; the job needs $swap_gib GiB of swap and $disk_gib GiB of files (0: not known)"
if (( disk_gib > 0 && free_gib < swap_gib + disk_gib )); then
    echo "Not enough disk for ${case_ids[*]}; nothing was run" >&2
    exit 3
fi
if (( swap_gib > 0 )); then
    sudo fallocate -l "${swap_gib}G" /swapfile.mpasref
    sudo chmod 600 /swapfile.mpasref
    sudo mkswap /swapfile.mpasref > /dev/null
    sudo swapon /swapfile.mpasref
fi
free -k
(while sleep 10; do
    awk -v t="$(date -u +%FT%TZ)" '/^MemTotal:/ {mt=$2} /^MemAvailable:/ {ma=$2} /^SwapTotal:/ {st=$2}
        /^SwapFree:/ {sf=$2} END {print t, mt - ma, st - sf}' /proc/meminfo
done) > "$work/memory.log" &
sampler=$!
memory_peak() {
    kill "$sampler" 2> /dev/null || true
    awk '{u = $2 + $3; if (u > m) {m = u; line = $0}} END {print "Peak used memory + swap:", m, "KiB (time, used KiB, swap KiB:", line ")"}' \
        "$work/memory.log" || true
}
trap memory_peak EXIT
bash ci/inputs.sh cases "$work/downloads" "${case_ids[@]}"
gh release download mpas-build --repo "$slug" --pattern "$asset" --dir "$work"
BUILD_SHA256=$(sha256sum "$work/$asset" | cut -d' ' -f1)
zstd -q -dc "$work/$asset" | tar -xf - -C "$work"
(cd "$work/build" && sha256sum --quiet -c SHA256SUMS)
build_image

BASE_IMAGE=$(awk '/^FROM / {print $2}' ci/Dockerfile)
DOCKER_SERVER=$(docker version --format '{{.Server.Version}}')
export REF_TAG=$tag BUILD_ASSET=$asset BUILD_SHA256 RECIPE_SHA256=$recipe IMAGE_ID BASE_IMAGE DOCKER_SERVER
# The model runs must leave time for the archive and the upload before the job's 355 minutes end: 45 minutes with a one-trial case
# (15 to 25 GB of NetCDF files), 10 for the others. ci/ref.py stops a run that cannot end by then.
reserve=600
if [[ -n "$one_trial" ]]; then reserve=2700; fi
export MODEL_DEADLINE=$(( job_started + 355 * 60 - 120 - reserve ))
# With a swap file, the container's memory is capped below the runner's, so that the model's pages, not the runner
# agent's, go to swap (an uncapped run starved the runner, which lost contact with GitHub: run 46070002759).
memory_cap=()
if (( swap_gib > 0 )); then
    memory_cap=(--memory "$(( $(awk '/^MemTotal:/ {print $2}' /proc/meminfo) - 3 * 1024 * 1024 ))k" --memory-swap -1)
fi
docker run --rm --platform linux/amd64 --shm-size 1g "${memory_cap[@]}" -v "$repo:/repo:ro" -v "$work:/work" \
    -e FLAVOUR -e CASE_LIST -e REF_TAG -e BUILD_ASSET -e BUILD_SHA256 -e RECIPE_SHA256 -e BASE_IMAGE -e IMAGE_ID \
    -e MODEL_DEADLINE -e DOCKER_SERVER -e RUNNER_ENVIRONMENT -e RUNNER_OS -e RUNNER_ARCH -e ImageOS -e ImageVersion \
    -e GITHUB_REPOSITORY -e GITHUB_SHA -e GITHUB_RUN_ID -e GITHUB_RUN_ATTEMPT \
    "$IMAGE_ID" bash -euo pipefail -c '
        # The image must hold exactly the packages the executables were built against.
        cmp /opt/mpas-packages.tsv /work/build/metadata/packages.tsv
        python3 /repo/ci/ref.py
    '

# The model runs are over: free the swap file before the archive is written (run 46076631636, RG60: "No space left on
# device" with the 40 GiB swap file still on the disk; the 76 GiB of the largest cases leave no room for the archive).
if (( swap_gib > 0 )); then
    sudo swapoff /swapfile.mpasref
    sudo rm -f /swapfile.mpasref
fi
docker run --rm --network none --platform linux/amd64 -v "$work:/work" -e REF_TAG "$IMAGE_ID" bash -euo pipefail -c '
        tar --sort=name --mtime=@1788553670 --owner=0 --group=0 --numeric-owner -C /work/reference -cf - . \
            | zstd -q -T2 -10 -o "/work/$REF_TAG.tar.zst"
    '

# The NetCDF files are in the archive (trials and reference; their logs and receipts stay for the diagnostics): free them, so
# that the parts fit beside it.
sudo find "$work/trials" "$work/reference" -name '*.nc' -type f -delete
df -h "$work"

# A release asset must be smaller than 2 GiB, so the archive is published in parts of 1900 MiB.
cd "$work"
archive=$tag.tar.zst
split -b 1900M -d -a 2 "$archive" "$archive.part"
sha256sum "$archive" "$archive".part* > "$tag.sha256"
cat "$tag.sha256"
rm "$archive"
provisional=""
if [[ -n "$one_trial" ]]; then
    provisional="PROVISIONAL: one trial, compared with nothing. No reference before a second release from the other CPU vendor and an acceptance record (ci/acceptance.py). "
fi
gh release create "$tag" "$archive".part* "$tag.sha256" --repo "$slug" --target "$GITHUB_SHA" --title "$tag" \
    --notes "${provisional}MPAS-Atmosphere 8.4.2 $flavour-precision references for ${case_ids[*]} (workflow run $GITHUB_RUN_ID). See README.md to fetch and check them."
