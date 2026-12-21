#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Branch for one measurement, not for main: which outputs depend on velCellp at the top level, which MPAS's
# calc_gradxu_cell never sets (mpas_pv_diagnostics.F:1032). ci/build_pvtop.sh builds MPAS with ci/pvtop_patch.py.
# Runner side of the mpasdebug workflow: one run of a published reference's phase with an extra output stream,
# for locating the first difference of a port (nothing is published; the outputs are a workflow artifact).
# Environment: FLAVOUR (double | single), SOURCE_TAG (a published reference release), CASE_ID (its case directory,
# e.g. RG), PHASE (steps | forecast: the run directory whose namelist, streams and stream lists are taken),
# RUN_DURATION (config_run_duration of the run), DEBUG_INTERVAL (output_interval of the stream 'debug', e.g.
# 0_00:10:00), DEBUG_FIELDS (comma-separated Registry fields of that stream; 'scalars' adds the scalars var_array),
# NML_SET (optional ';'-separated key=value pairs replacing namelist values, e.g. config_convection_scheme='off').
# The run is the reference's: the same build asset, image, tables, one MPI rank and the libmvec preload of
# ci/ref.py. Every output of the run is written under .ci-work/debug.
set -euo pipefail
shopt -s inherit_errexit
cd "$(dirname "$0")/.."
repo=$PWD
work=$repo/.ci-work
flavour=${FLAVOUR:?missing FLAVOUR}
slug=${GITHUB_REPOSITORY:?}
tag=${SOURCE_TAG:?}
case_id=${CASE_ID:?}
phase=${PHASE:?}
[[ "$flavour" == double || "$flavour" == single ]] || { echo "Unknown flavour $flavour" >&2; exit 2; }
[[ "$phase" == steps || "$phase" == forecast ]] || { echo "Unknown phase $phase" >&2; exit 2; }
[[ "$case_id" =~ ^[A-Z0-9]+$ ]] || { echo "Invalid case $case_id" >&2; exit 2; }
mkdir -p "$work/downloads" "$work/source" "$work/debug"

recipe=$({
    sha256sum .dockerignore ci/Dockerfile ci/debian-packages.txt ci/build.sh
    grep -E '  (mpas-v8|mmm-physics|ugwp-|mpas-data-)[^ ]*\.tar\.gz$' ci/upstream.sha256
} | sha256sum | cut -d' ' -f1)
asset=mpas-8.4.2-$flavour-$recipe.tar.zst
echo "Build asset: $asset"

gh release download "$tag" --repo "$slug" --dir "$work/downloads"
(
    cd "$work/downloads"
    sha256sum -c --ignore-missing "$tag.sha256"
    whole=$(cat "$tag".tar.zst.part* | sha256sum | cut -d' ' -f1)
    grep -q -x "$whole  $tag.tar.zst" "$tag.sha256" || { echo "$tag.tar.zst: SHA-256 mismatch" >&2; exit 1; }
    members=("./$case_id/init" "./$case_id/$phase" "./$case_id/package")
    # a convection_permitting case's Thompson tables (MP_THOMPSON_*_DATA.DBL of its tables phase, ci/rgcp/README.md):
    # every model run of the case reads them from its run directory
    if cat "$tag".tar.zst.part* | zstd -q -dc | tar -tf - | grep "^\./$case_id/tables/MP_THOMPSON_" > /dev/null; then
        members+=("./$case_id/tables")
    fi
    cat "$tag".tar.zst.part* | zstd -q -dc | tar -xf - -C "$work/source" "${members[@]}"
)
rm -r "$work/downloads"
gh release download mpas-build --repo "$slug" --pattern "$asset" --dir "$work"
zstd -q -dc "$work/$asset" | tar -xf - -C "$work"
(cd "$work/build" && sha256sum --quiet -c SHA256SUMS)
docker build --platform linux/amd64 --progress plain --iidfile "$work/image-id" --file ci/Dockerfile .
IMAGE_ID=$(< "$work/image-id")

bash ci/inputs.sh build "$work/inputs"
mkdir -p "$work/pv/downloads" && mv "$work"/inputs/* "$work/pv/downloads/"
docker run --rm --network none --platform linux/amd64 -v "$repo:/repo:ro" -v "$work/pv:/work" \
    "$IMAGE_ID" bash /repo/ci/build_pvtop.sh "$flavour" pvtop.tar.zst
test -x "$work/pv/build/bin/atmosphere_model"
python3 - "$work/source/$case_id" "$phase" "$work/debug" <<'PY'
import os
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

src, phase, run = Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3])
nml = (src / phase / "namelist.atmosphere").read_text()


def set_value(text, key, value):
    matches = list(re.finditer(rf"(?im)^([ \t]*{key}[ \t]*=[ \t]*)([^!,\r\n]+)", text))
    if len(matches) != 1:
        sys.exit(f"{key}: {len(matches)} assignments in namelist.atmosphere (expected 1)")
    return text[:matches[0].start(2)] + value + text[matches[0].end(2):]


nml = set_value(nml, "config_run_duration", f"'{os.environ['RUN_DURATION']}'")
for pair in filter(None, (p.strip() for p in os.environ.get("NML_SET", "").split(";"))):
    key, _, value = pair.partition("=")
    if not re.fullmatch(r"config_[A-Za-z0-9_]+", key.strip()) or not value.strip():
        sys.exit(f"Invalid NML_SET entry {pair!r}")
    nml = set_value(nml, key.strip(), value.strip())
(run / "namelist.atmosphere").write_text(nml)
root = ET.parse(src / phase / "streams.atmosphere").getroot()
debug = ET.SubElement(root, "stream", {"name": "debug", "type": "output", "filename_template":
                                       "debug.$Y-$M-$D_$h.$m.$s.nc", "output_interval": os.environ["DEBUG_INTERVAL"]})
for field in filter(None, (f.strip() for f in os.environ["DEBUG_FIELDS"].split(","))):
    if not re.fullmatch(r"[A-Za-z0-9_]+", field):
        sys.exit(f"Invalid field {field!r}")
    ET.SubElement(debug, "var_array" if field == "scalars" else "var", {"name": field})
ET.ElementTree(root).write(run / "streams.atmosphere")
for path in sorted((src / phase).iterdir()):
    if path.name.startswith("stream_list."):
        (run / path.name).write_text(path.read_text())
for path in sorted((src / "init").glob("*.nc")):
    (run / path.name).symlink_to(Path("../source") / src.name / "init" / path.name)
for path in sorted((src / "package").glob("*.graph.info*")):
    (run / path.name).symlink_to(Path("../source") / src.name / "package" / path.name)
print((run / "namelist.atmosphere").read_text())
print((run / "streams.atmosphere").read_text())
PY
for table in "$work"/build/tables/*; do ln -s "../build/tables/$(basename "$table")" "$work/debug/"; done
if [[ -d "$work/source/$case_id/tables" ]]; then
    for table in "$work/source/$case_id/tables"/MP_THOMPSON_*_DATA.DBL; do
        ln -s "../source/$case_id/tables/$(basename "$table")" "$work/debug/"
    done
fi

mvec=ci/mvec_intel; [[ "$flavour" == single ]] && mvec=ci/mvec_intel_r4
docker run --rm --platform linux/amd64 --shm-size 1g -v "$repo:/repo:ro" -v "$work:/work" -e MVEC="$mvec" \
    "$IMAGE_ID" bash -euo pipefail -c '
        (cd "/repo/$MVEC" && sha256sum --quiet -c SHA256SUMS)
        g++ -std=c++20 -O2 -ffp-contract=off -fPIC -shared -I "/repo/$MVEC" "/repo/$MVEC/tests/phys/libmvec_intel.cpp" \
            -o /work/libmvec_intel.so
        ulimit -s "$(ulimit -H -s)"
        cd /work/debug
        run() {  # name, binary, PVTOP
            PVTOP=$3 OMPI_MCA_pml=ob1 OMPI_MCA_btl=self LD_PRELOAD=/work/libmvec_intel.so \
                mpiexec --allow-run-as-root -n 1 "$2" > mpiexec.log 2>&1 || { tail -80 mpiexec.log log.*.out log.*.err; exit 1; }
            if ls log.*.err > /dev/null 2>&1; then tail -80 log.*.err; exit 1; fi
            mkdir "$1"; mv debug.*.nc history.*.nc "$1/"; mv log.atmosphere.0000.out "$1/"; rm -f diag.*.nc restart.*.nc restart_timestamp
            (cd "$1" && sha256sum *.nc)
        }
        ref=/work/build/bin/atmosphere_model; pv=/work/pv/build/bin/atmosphere_model
        run ref1 $ref ""; run ref2 $ref ""; run zero $pv 0; run ten $pv 10; run fix $pv fix
        rm -f */history.*.nc
    '
find "$work/debug" -type l -delete
ls -lR "$work/debug"
