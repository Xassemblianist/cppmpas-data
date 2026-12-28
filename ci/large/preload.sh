#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# ci/large/preload.sh CI KIT   The libraries that MPAS and CPPMPAS are started with (LD_PRELOAD), one for each precision, from the sources and with the
# command of ci/ref.py (MVEC_SOURCES, build_preload): the functions of libmvec whose results the CPU defines, as on Intel. FP32 needs more of them.
set -euo pipefail
ci=${1:?directory ci} kit=${2:?kit}
for pair in double:mvec_intel single:mvec_intel_r4; do
    src=$ci/${pair#*:}
    (cd "$src" && sha256sum --quiet -c SHA256SUMS)
    g++ -std=c++20 -O2 -ffp-contract=off -fPIC -shared -I "$src" "$src/tests/phys/libmvec_intel.cpp" -o "$kit/libmvec_${pair%%:*}.so"
done
