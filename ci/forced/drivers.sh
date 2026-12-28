#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Container side: drivers.sh SOURCE OUT CPPMPAS FLAVOUR (double | single)
# MPAS's side from the objects of SOURCE (ci/build.sh's tree after the atmosphere core), the port's side from the tree CPPMPAS, all into OUT.
# OUT/core and OUT/core_narrow must hold the field.hpp that CPPMPAS's tests/forced/sparse_field.cmake makes (forced.sh does it).
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
S=$(realpath "$1") OUT=$(realpath "$2") C=$(realpath "$3") flavour=$4
case "$flavour" in
    double) reals=(-fdefault-real-8 -fdefault-double-8) macro=() type=double port=() ;;
    single) reals=() macro=(-DSINGLE_PRECISION) type=float port=(-DCPPMPAS_SINGLE_PRECISION) ;;
    *) exit 2 ;;
esac
jobs=${JOBS:-4}  # compilers at a time
read -ra extra <<< "${EXTRA_LDFLAGS:-}"
# the two sides must share the generated values and cases
cmp "$here/pattern.h" "$C/tests/forced/pattern.h"
cmp "$here/advance_case.h" "$C/tests/forced/advance_case.h"
cd "$OUT"
smiol=$S/src/external/SMIOL
io=(-L"$S/src/framework" -lframework -L"$smiol" -lsmiolf -lsmiol "$S/src/external/ezxml/ezxml.o" "$S/src/external/esmf_time_f90/libesmf_time.a"
    "${extra[@]}" -lpnetcdf)
gcc -O2 -Wall -Wextra -c "$here/pattern.c"
gcc -O2 -Wall -Wextra -o verify "$here/verify.c" -lnetcdf
gcc -O2 -Wall -Wextra -o pattern_test "$here/pattern_test.c"
mpif90 -D_MPI -DMPAS_SMIOL_SUPPORT -O2 -ffree-line-length-none "${macro[@]}" "${reals[@]}" -I"$S/src/framework" -I"$smiol" -c "$here/bigio.F90"
mpif90 -o bigio bigio.o pattern.o "${io[@]}"
mpif90 -D_MPI -DMPAS_SMIOL_SUPPORT -O2 -ffree-line-length-none "${macro[@]}" "${reals[@]}" -I"$S/src/framework" -I"$smiol" -c "$here/decomp.F90"
mpif90 -o decomp decomp.o pattern.o "${io[@]}"
# P1 and P2 call two private routines: their names made global in a copy of the published object, the code untouched
ar x "$S/src/core_atmosphere/libdycore.a" mpas_isobaric_diagnostics.o
objcopy --globalize-symbol=__mpas_isobaric_diagnostics_MOD_interp_tofixed_pressure \
    --globalize-symbol=__mpas_isobaric_diagnostics_MOD_compute_slp mpas_isobaric_diagnostics.o isobaric_global.o
mpif90 -D_MPI -DMPAS_SMIOL_SUPPORT -O2 -ffree-line-length-none "${macro[@]}" "${reals[@]}" -I"$S/src/framework" -I"$smiol" \
    -I"$S/src/core_atmosphere/physics/physics_wrf" -c "$here/levels.F90"
mpif90 -o levels levels.o isobaric_global.o -L"$S/src" -ldycore -lops "${io[@]}" -lnetcdff -lnetcdf
# the mutant: SMIOL does not move on in the caller's buffer from one piece of INT_MAX bytes to the next
sed 's/buf_offset += (size_t)/buf_offset += 0 * (size_t)/' "$smiol/smiol.c" > smiol_mutant.c
[[ $(diff "$smiol/smiol.c" smiol_mutant.c | grep -c '^>') == 2 ]] || { echo "smiol.c no longer has its two lines" >&2; exit 1; }
mpicc -DSMIOL_PNETCDF -O2 -I"$smiol" ${PNETCDF_INC:+-I"$PNETCDF_INC"} -c smiol_mutant.c
mpif90 -o bigio_mutant bigio.o pattern.o smiol_mutant.o "${io[@]}"
# the correction of transfer_field for messages of more than INT_MAX bytes
patch -s -o smiol_fixed.c "$smiol/smiol_utils.c" "$here/smiol_fix.patch"
mpicc -DSMIOL_PNETCDF -O2 -I"$smiol" ${PNETCDF_INC:+-I"$PNETCDF_INC"} -c smiol_fixed.c
mpif90 -o bigio_fixed bigio.o pattern.o smiol_fixed.o "${io[@]}"
gcc -O2 -Wall -Wextra -DREAL="$type" -c "$here/advance.c"
mpif90 -O2 -ffree-line-length-none "${reals[@]}" -I"$S/src/framework" -I"$S/src/core_atmosphere/dynamics" -I"$S/src/core_atmosphere" \
    -c "$here/advance.F90" -o advance_f.o
mpif90 -o advance advance.o advance_f.o -L"$S/src" -ldycore -lops "${io[@]}" -lnetcdff -lnetcdf

cxx=(-std=c++20 -O3 -DNDEBUG -ffp-contract=off "${port[@]}" -Wall -Wextra)
P=$C/src
io_sources=(core/{backend,decomp,halo,mesh,par}.cpp io/{netcdf_file,registry,registry_pools,mpas_reader,mpas_writer,mpas_streams}.cpp)
for name in mpas_atm_diagnostics_manager mpas_convective_diagnostics mpas_isobaric_diagnostics mpas_soundings mpas_timekeeping namelist; do
    found=$(find "$P" -name "$name.cpp")
    io_sources+=("${found#"$P"/}")
done
mkdir -p port
export OUT P
compile() {  # an empty object name means a header-only source
    local f=$1; shift
    "$@" -I"$P" -c "$P/$f" -o "$OUT/port/$(basename "$f" .cpp).o"
}
export -f compile
printf '%s\n' "${io_sources[@]}" | xargs -P "$jobs" -I{} bash -euc 'compile "$@"' _ {} g++ "${cxx[@]}"
mpicxx "${cxx[@]}" -I"$C/tests/forced" -I"$P" -o test_forced_io "$C/tests/forced/test_forced_io.cpp" "$C/tools/par_mpi.cpp" port/*.o "${extra[@]}" -lnetcdf
# the mutant: a halo layer in the order in which its cells are found, without mpas_block_creator.F:604's sort
sed 's/^ *std::sort(halo\.begin(), halo\.end());.*$//' "$P/core/decomp.cpp" > decomp_mutant.cpp
[[ $(diff "$P/core/decomp.cpp" decomp_mutant.cpp | grep -c '^>') == 1 ]] || { echo "decomp.cpp no longer has its sort" >&2; exit 1; }
for kind in decomp decomp_mutant; do
    source=$P/core/decomp.cpp; [[ "$kind" == decomp ]] || source=decomp_mutant.cpp
    g++ "${cxx[@]}" -I"$P" -o "test_forced_$kind" "$C/tests/forced/test_forced_decomp.cpp" "$source" "$P/io/netcdf_file.cpp" -lnetcdf
done
# D3; its mutant sends the elements of a layer in the opposite order
sed 's/plan\.send\[e\]\[L - 1\]\[q\]\.push_back(\(.*\));$/plan.send[e][L - 1][q].insert(plan.send[e][L - 1][q].begin(), \1);/' "$P/core/halo.cpp" > halo_mutant.cpp
[[ $(diff "$P/core/halo.cpp" halo_mutant.cpp | grep -c '^>') == 1 ]] || { echo "halo.cpp no longer has its line" >&2; exit 1; }
for kind in halo halo_mutant; do
    source=$P/core/halo.cpp; [[ "$kind" == halo ]] || source=halo_mutant.cpp
    mpicxx "${cxx[@]}" -I"$C/tests/forced" -I"$P" -o "test_forced_$kind" "$C/tests/forced/test_forced_halo.cpp" "$C/tools/par_mpi.cpp" "$source" \
        "$P"/core/{backend,decomp,mesh,par}.cpp "$P/io/netcdf_file.cpp" "${extra[@]}" -lnetcdf
done
# D1's mutant: a cell belongs to the block when any cell of the block has its bucket in MPAS's hash table (mpas_hash_types.inc:1)
sed -E 's/h\.insert\(cellIDList\[i - 1\]\);/h.insert(cellIDList[i - 1] % 27183);/; s/if \(h\.count\((cellsOnEdge\[at2\(j, i, maxCells\)\])\)\)/if (h.count(\1 % 27183))/' \
    "$P/core/decomp.cpp" > decomp_bucket.cpp
[[ $(diff "$P/core/decomp.cpp" decomp_bucket.cpp | grep -c '^>') == 2 ]] || { echo "decomp.cpp no longer has its two lines" >&2; exit 1; }
g++ "${cxx[@]}" -I"$P" -o test_forced_decomp_bucket "$C/tests/forced/test_forced_decomp.cpp" decomp_bucket.cpp "$P/io/netcdf_file.cpp" -lnetcdf
# the mutants: no early end when every column has met its level (P1), a bad column alone without a pressure (P2), an exact match missed (P3)
ar rc libport.a port/*.o
isobaric=core_atmosphere/diagnostics/mpas_isobaric_diagnostics.cpp ozone=physics/module_ra_rrtmg.hpp
mutate() {  # NAME FILE SED: a copy of FILE below NAME, one line changed
    mkdir -p "$1/$(dirname "$2")"
    sed "$3" "$P/$2" > "$1/$2"
    [[ $(diff "$P/$2" "$1/$2" | grep -c '^>') == 1 ]] || { echo "$1: $2 no longer has its line" >&2; exit 1; }
}
mutate levels_mutant_count "$isobaric" 's/if (kount == ncol) {/if (false) {/'
mutate levels_mutant_slp "$isobaric" 's/if (nfail\[0\] > 0) {/if (fail[icol] > 0) {/'
mutate levels_mutant_ozone "$ozone" 's/if (PIN(kk) < P(k) \&\& P(k) <= PIN(kk + 1)) {/if (PIN(kk) < P(k) \&\& P(k) < PIN(kk + 1)) {/'
pids=()  # each compiler is waited for by its number: a bare `wait -n` may return for one that ended before
for kind in levels levels_mutant_count levels_mutant_slp levels_mutant_ozone; do
    first=(); [[ "$kind" == levels ]] || first=(-I"$kind")
    g++ "${cxx[@]}" "${first[@]}" -I"$P" -o "test_forced_$kind" "$C/tests/forced/test_forced_levels.cpp" libport.a -lnetcdf &
    pids+=($!)
    (( ${#pids[@]} < jobs )) || { wait "${pids[0]}"; pids=("${pids[@]:1}"); }
done
for pid in "${pids[@]}"; do wait "$pid"; done
pids=()
rm -r levels_mutant_*/ libport.a
for kind in core core_narrow; do
    out=test_forced_advance; [[ "$kind" == core ]] || out=test_forced_advance_narrow
    g++ "${cxx[@]}" -I"$OUT/$kind" -I"$C/tests/forced" -I"$P" -o "$out" "$C/tests/forced/test_forced_advance.cpp" \
        "$P"/core/{halo,backend,par,mesh,decomp}.cpp &
    pids+=($!)
done
for pid in "${pids[@]}"; do wait "$pid"; done
rm -r -- port ./*.o smiol_mutant.c smiol_fixed.c decomp_mutant.cpp decomp_bucket.cpp halo_mutant.cpp
ls -l
