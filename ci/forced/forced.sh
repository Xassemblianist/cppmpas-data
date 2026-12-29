#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Runner side of the forced workflow (ci/forced/README.md): forced.sh build | GROUP. Environment: FLAVOUR (double | single);
# for build also CPPMPAS_COMMIT and, for a commit that is not on CPPMPAS's main, BUNDLE (an asset of the `jobs` release) and BUNDLE_SHA256.
# build leaves the drivers in .ci-work/drivers, a GROUP of run.py needs them there; the groups init-* and atm-* need none. Nothing is published.
set -euo pipefail
shopt -s inherit_errexit
cd "$(dirname "$0")/../.."
repo=$PWD
work=$repo/.ci-work
group=${1:?build or a group}
flavour=${FLAVOUR:?}
slug=${GITHUB_REPOSITORY:?}
[[ "$flavour" == double || "$flavour" == single ]] || { echo "Unknown flavour $flavour" >&2; exit 2; }
mkdir -p "$work/result" "$work/downloads"
grep -m1 'model name' /proc/cpuinfo
df -h "$work"

docker build --platform linux/amd64 --quiet --iidfile "$work/image-id" --file ci/Dockerfile . > /dev/null
IMAGE_ID=$(< "$work/image-id")
inside() { docker run --rm --network none --platform linux/amd64 --shm-size 4g -v "$repo:/repo:ro" -v "$work:/work" "$@"; }

memory() {  # a swap file; the container's memory is capped below the runner's: its pages, not the runner agent's, go to swap (ci/host.sh)
    swap=/swapfile.forced
    sudo fallocate -l "${SWAP_GIB:-44}G" "$swap"
    sudo chmod 600 "$swap"
    sudo mkswap "$swap" > /dev/null
    sudo swapon "$swap"
    free -g
    local kib=$(( $(awk '/^MemTotal:/ {print $2}' /proc/meminfo) - 5 * 1024 * 1024 ))
    # two jobs that swapped for most of an hour lost their runner, and their logs with it: more memory and a larger share of the CPUs for its agent
    cap=(--memory "${kib}k" --memory-swap -1 --cpu-shares 128)
}

if [[ "$group" == build || "$group" == init-* || "$group" == atm-* || "$group" == clouds ]]; then
    recipe=$({
        sha256sum .dockerignore ci/Dockerfile ci/debian-packages.txt ci/build.sh
        grep -E '  (mpas-v8|mmm-physics|ugwp-|mpas-data-)[^ ]*\.tar\.gz$' ci/upstream.sha256
    } | sha256sum | cut -d' ' -f1)
    asset=mpas-8.4.2-$flavour-$recipe.tar.zst
    mkdir "$work/published"
    gh release download mpas-build --repo "$slug" --pattern "$asset" --dir "$work/published"
    zstd -q -dc "$work/published/$asset" | tar -xf - -C "$work/published"
    (cd "$work/published/build" && sha256sum --quiet -c SHA256SUMS)
fi

case "$group" in
build)
    commit=${CPPMPAS_COMMIT:?}
    [[ "$commit" =~ ^[0-9a-f]{40}$ ]] || { echo "CPPMPAS_COMMIT must be a full hash" >&2; exit 2; }
    if [[ -n "${BUNDLE:-}" ]]; then
        gh release download jobs --repo "$slug" --pattern "$BUNDLE" --dir "$work/downloads"
        mv "$work/downloads/$BUNDLE" "$work/cppmpas.bundle"
        bash ci/large/source.sh "$work/cppmpas" "$commit" "$work/cppmpas.bundle" "${BUNDLE_SHA256:?}"
    else
        bash ci/large/source.sh "$work/cppmpas" "$commit"
    fi
    for kind in core core_narrow; do
        mkdir -p "$work/drivers/$kind/core"
        narrow=(); [[ "$kind" == core ]] || narrow=(-DNARROW=ON)
        cmake -DIN="$work/cppmpas/src/core/field.hpp" -DOUT="$work/drivers/$kind/core/field.hpp" "${narrow[@]}" \
            -P "$work/cppmpas/tests/forced/sparse_field.cmake"
    done
    bash ci/inputs.sh build "$work/downloads"
    inside "$IMAGE_ID" bash /repo/ci/build.sh "$flavour" rebuilt.tar.zst
    # the objects are those of the published executables only if the executables are the same
    for name in init_atmosphere_model atmosphere_model build_tables; do
        cmp "$work/build/bin/$name" "$work/published/build/bin/$name"
        echo "$name: identical to the published one"
    done
    inside "$IMAGE_ID" bash /repo/ci/forced/drivers.sh /work/source /work/drivers /work/cppmpas "$flavour"
    printf 'CPPMPAS %s\ncppmpas-data %s\n' "$commit" "${GITHUB_SHA:-}" > "$work/result/versions.txt"
    rm -rf "$work/cppmpas/.git"
    tar -C "$work" -czf "$work/drivers.tar.gz" drivers cppmpas  # clouds builds CPPMPAS itself
    ;;
init-*)
    read -ra cases <<< "$(tr - ' ' <<< "${group#init-}")"
    mv "$work/published/build" "$work/build"
    bash ci/inputs.sh cases "$work/downloads" "${cases[@]}"
    memory
    inside "${cap[@]}" -e FLAVOUR="$flavour" -e PYTHONPATH=/repo/ci "$IMAGE_ID" python3 /repo/ci/forced/init.py "${cases[@]}" 2>&1 | tee "$work/result/log.txt"
    ;;
atm-*)
    mv "$work/published/build" "$work/build"
    bash ci/inputs.sh cases "$work/downloads" RG
    memory
    inside "${cap[@]}" -e FLAVOUR="$flavour" -e PYTHONPATH=/repo/ci "$IMAGE_ID" python3 -u /repo/ci/forced/atm.py "${group#atm-}" 2>&1 | tee "$work/result/log.txt"
    ;;
clouds)
    mv "$work/published/build" "$work/build"
    tar -C "$work" -xzf "$work/drivers.tar.gz" cppmpas
    bash ci/inputs.sh cases "$work/downloads" RGR24 RGCPR
    bash "$work/cppmpas/ci/data.sh" fetch common "$work/common" > /dev/null
    docker build --quiet --platform linux/amd64 --iidfile "$work/image-cmake" --file ci/large/Dockerfile .  # ci/Dockerfile's packages and cmake
    IMAGE_ID=$(< "$work/image-cmake")
    target=cppmpas; [[ "$flavour" == double ]] || target=cppmpas_fp32
    inside "$IMAGE_ID" bash -euo pipefail -c "cmake -S /work/cppmpas -B /work/b -DCMAKE_BUILD_TYPE=Release \
            -DCPPMPAS_FP32=ON -DCPPMPAS_PENDING_RUNS=ON > /work/result/cmake.log
        cmake --build /work/b -j \$(nproc) --target ${target}_cli > /work/result/make.log 2>&1 || { tail -40 /work/result/make.log; exit 1; }"
    inside -e FLAVOUR="$flavour" -e PYTHONPATH=/repo/ci "$IMAGE_ID" python3 -u /repo/ci/forced/clouds.py "/work/b/$target" /work/common 2>&1 \
        | tee "$work/result/log.txt"
    ;;
*)
    tar -C "$work" -xzf "$work/drivers.tar.gz"
    memory
    mkdir "$work/run"
    if [[ "$group" == decomp ]]; then  # the connectivity of the real meshes of 240, 60 and 15 km
        mkdir "$work/run/meshes"
        for archive in x1.10242 x1.163842 x1.2621442; do
            gh release download inputs --repo "$slug" --pattern "${archive}_static.tar.gz" --dir "$work/downloads"
            (cd "$work/downloads" && grep "  ${archive}_static.tar.gz\$" "$repo/ci/upstream.sha256" | sha256sum --strict -c -)
            tar -xzf "$work/downloads/${archive}_static.tar.gz" -C "$work/run/meshes" --wildcards --no-anchored --transform 's|.*/||' "$archive.static.nc"
            rm "$work/downloads/${archive}_static.tar.gz"
        done
    fi
    status=0
    inside "${cap[@]}" -e FLAVOUR="$flavour" "$IMAGE_ID" \
        python3 -u /repo/ci/forced/run.py "$group" /work/drivers /work/run 2>&1 | tee "$work/result/log.txt" || status=$?
    cp "$work/run/result.tsv" "$work/result/" || true
    exit "$status"
    ;;
esac
