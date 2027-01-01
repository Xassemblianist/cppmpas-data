#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# ci/large/kit.sh SESSION CPPMPAS_COMMIT OUT [BUNDLE SHA256]   (a machine with docker, gh, zstd and network; not the rented one)
# Makes everything a session of large.py needs, so that the rented machine builds and downloads nothing but these files:
#   large-SESSION.tar.zst.part* the image (docker save), MPAS and CPPMPAS in both precisions, the inputs, the partition file, ci/
#   docker-static.tgz           Docker's static programs, for a machine without Docker
#   cppmpas.bundle              the source of a CPPMPAS commit that is not on GitHub: a git bundle of what main lacks (source.sh reads it)
#   SOURCE                      the commit, and where its source is, with the bundle's SHA-256
#   SHA256SUMS                  of all, checked by run.sh
# MPAS: the published build assets (ci/build.sh from the pinned tarballs). CPPMPAS: built here from the commit, which must hold the gather
# in pieces (README.md) for the runs on several ranks at 15 km. A commit that is not on CPPMPAS's main comes as a git bundle (source.sh).
set -euo pipefail
exec < /dev/null
session=${1:?session of large.py} commit=${2:?CPPMPAS commit} out=${3:?output directory} bundle=${4:-} bundle_sha=${5:-}
[[ "$commit" =~ ^[0-9a-f]{40}$ ]] || { echo "Give the whole commit" >&2; exit 2; }
root=$(cd "$(dirname "$0")/../.." && pwd)
data=Xassemblianist/cppmpas-data
case $session in
    x480*) meshes=x1.2562 ranks=4 ;;
    x30|x30i) meshes=x1.655362 ranks=48 ;;
    x15) meshes=x1.2621442 ranks=48 ;;
    x442) meshes="x1.2621442 x1.655362" ranks=48 ;;  # the sessions x442a and x442b
    *) echo "Unknown session $session" >&2; exit 2 ;;
esac
mkdir -p "$out"; out=$(cd "$out" && pwd)
kit=$out/kit
work=$out/kit-work
mkdir "$kit" "$kit"/{inputs,rrtmg,mpas,cppmpas,repo} "$work"  # both must be new
git -C "$root" archive HEAD ci | tar -xf - -C "$kit/repo"
git -C "$root" rev-parse HEAD > "$kit/repo/COMMIT"
echo "$commit" > "$kit/cppmpas/COMMIT"
bash "$root/ci/large/source.sh" "$work/src" "$commit" "$bundle" "$bundle_sha" 2>&1 | tee "$work/bundle.log"
[[ -z "$bundle" ]] || cp "$bundle" "$out/cppmpas.bundle"

# inputs: pinned in ci/upstream.sha256; a mesh that the `inputs` release does not have yet comes from its source in ci/upstream.tsv
for file in $(printf '%s_static.tar.gz ' $meshes) rg-gfs-20261012T00.wps; do
    gh release download inputs --repo "$data" --pattern "$file" --dir "$work" || {
        url=$(awk -F'\t' -v f="$file" '$2 == f {print $3; exit}' "$root/ci/upstream.tsv")
        curl -fL --retry 20 --retry-all-errors -C - --speed-limit 20000 --speed-time 30 -o "$work/$file" "$url"
    }
    (cd "$work" && grep "  $file\$" "$root/ci/upstream.sha256" | sha256sum --strict -c -)
done
for mesh in $meshes; do tar -xzf "$work/${mesh}_static.tar.gz" -C "$kit/inputs"; rm "$work/${mesh}_static.tar.gz"; done
mv "$work/rg-gfs-20261012T00.wps" "$kit/inputs/"

(cd "$root" && docker build --platform linux/amd64 --iidfile "$work/image" --tag cppmpas-large --file ci/large/Dockerfile .)
in_image() { docker run --rm --network none -v "$kit:/kit" -v "$work:/build" cppmpas-large "$@"; }
recipe=$(cd "$root" && {
    sha256sum .dockerignore ci/Dockerfile ci/debian-packages.txt ci/build.sh
    grep -E '  (mpas-v8|mmm-physics|ugwp-|mpas-data-)[^ ]*\.tar\.gz$' ci/upstream.sha256
} | sha256sum | cut -d' ' -f1)  # as ci/host.sh
for flavour in double single; do
    echo "MPAS mpas-8.4.2-$flavour-$recipe.tar.zst"
    gh release download mpas-build --repo "$data" --pattern "mpas-8.4.2-$flavour-$recipe.tar.zst" --dir "$work"
    zstd -q -dc "$work/mpas-8.4.2-$flavour-$recipe.tar.zst" | tar -xf - -C "$work"
    mv "$work/build" "$kit/mpas/$flavour"
    (cd "$kit/mpas/$flavour" && sha256sum --quiet -c SHA256SUMS)
    echo "MPAS $flavour verified"
done

bash "$work/src/ci/data.sh" fetch common "$work/common" > /dev/null
cp "$work"/common/rrtmg_{lw,sw}_tables{,_r4}.bin "$kit/rrtmg/"
in_image bash -euo pipefail -c '
    bash /kit/repo/ci/large/preload.sh /kit/repo/ci /kit
    cmake -S /build/src -B /build/b -DCMAKE_BUILD_TYPE=Release -DCPPMPAS_MPI=ON -DCPPMPAS_FP32=ON -DCPPMPAS_PENDING_RUNS=ON > /build/cmake.log
    cmake --build /build/b -j "$(nproc)" --target cppmpas_cli cppmpas_fp32_cli cppmpas_mpi cppmpas_fp32_mpi > /build/make.log 2>&1 \
        || { tail -40 /build/make.log; exit 1; }
    mkdir /kit/cppmpas/double /kit/cppmpas/single
    cp /build/b/cppmpas /build/b/cppmpas_mpi /kit/cppmpas/double/
    cp /build/b/cppmpas_fp32 /kit/cppmpas/single/cppmpas
    cp /build/b/cppmpas_fp32_mpi /kit/cppmpas/single/cppmpas_mpi
    python3 /kit/repo/ci/large/large.py preload /kit | tee /build/preload.log'
for mesh in $meshes; do
    in_image python3 /kit/repo/ci/large/large.py partition "/kit/inputs/$mesh.static.nc" "$ranks" "/kit/inputs/$mesh.graph.info.part.$ranks"
done
case $session in
    x442|x480p)  # convection_permitting: the tables of the Thompson scheme, made as ci/ref.py makes them; they must be the published references'
        in_image bash -euo pipefail -c '
            ulimit -s unlimited
            declare -A pids
            for flavour in double single; do
                mkdir -p "/kit/thompson/$flavour" "/build/thompson/$flavour"
                (cd "/build/thompson/$flavour" && LD_PRELOAD=/kit/libmvec_$flavour.so "/kit/mpas/$flavour/bin/build_tables" > build_tables.log 2>&1) &
                pids[$flavour]=$!
            done
            failed=0
            for flavour in double single; do
                code=0
                wait "${pids[$flavour]}" || code=$?
                echo "$flavour exit $code" | tee -a /build/producers.log
                if [ "$code" != 0 ]; then failed=1; fi
            done
            [ "$failed" = 0 ]
            for flavour in double single; do mv "/build/thompson/$flavour"/MP_THOMPSON_*.DBL "/kit/thompson/$flavour/"; done
            cd /kit/thompson && sha256sum --strict -c /kit/repo/ci/large/thompson.sha256 | tee /build/thompson.log' ;;
esac
(cd "$kit" && sha256sum libmvec_*.so) > "$out/LIBRARIES"
docker save cppmpas-large > "$kit/image.tar"
cp "$root/ci/large/run.sh" "$root/ci/large/snapshot.sh" "$out/"
in_image chown -R "$(id -u):$(id -g)" /kit /build  # the container wrote as root
(cd "$kit" && find . -type f ! -name SHA256SUMS -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS)
# in parts, each smaller than 2 GiB
tar -C "$out" -cf - kit | zstd -q -T0 -10 | split -b 1900M -d -a 2 - "$out/large-$session.tar.zst.part"
# Docker publishes no checksum beside it: pinned to the file its server gave on 1 January 2027 (78,603,326 bytes, unchanged since 19 March 2025 by its date)
curl -fsSL --retry 5 -o "$out/docker-static.tgz" https://download.docker.com/linux/static/stable/x86_64/docker-28.0.1.tgz
echo "5ed6d86b5d78199eac0dbcd4d81e6de6545bc8c8a575b6efc1d4a4b292824746  $out/docker-static.tgz" | sha256sum --strict -c -
cd "$out"
sources=()
if [[ -n "$bundle" ]]; then
    sources=(cppmpas.bundle)
    printf 'CPPMPAS %s\ncppmpas.bundle, SHA-256 %s, on main of https://github.com/Xassemblianist/CPPMPAS\n' "$commit" "$bundle_sha" > SOURCE
else
    printf 'CPPMPAS %s\non main of https://github.com/Xassemblianist/CPPMPAS\n' "$commit" > SOURCE
fi
printf 'cppmpas-data %s\n' "$(cat "$kit/repo/COMMIT")" >> SOURCE
sha256sum "large-$session.tar.zst.part"* docker-static.tgz run.sh snapshot.sh SOURCE LIBRARIES "${sources[@]}" > SHA256SUMS
ls -l
cat SHA256SUMS
echo "The kit is every file of $out. The directories $kit and $work can be deleted."
