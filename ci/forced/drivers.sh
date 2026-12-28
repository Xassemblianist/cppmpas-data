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
mpif90 -D_MPI -DMPAS_SMIOL_SUPPORT -O2 -ffree-line-length-none "${macro[@]}" "${reals[@]}" -I"$S/src/framework" -I"$smiol" -c "$here/bigio.F90"
mpif90 -o bigio bigio.o pattern.o "${io[@]}"
# the mutant: SMIOL does not move on in the caller's buffer from one piece of INT_MAX bytes to the next
sed 's/buf_offset += (size_t)/buf_offset += 0 * (size_t)/' "$smiol/smiol.c" > smiol_mutant.c
[[ $(diff "$smiol/smiol.c" smiol_mutant.c | grep -c '^>') == 2 ]] || { echo "smiol.c no longer has its two lines" >&2; exit 1; }
mpicc -DSMIOL_PNETCDF -O2 -I"$smiol" ${PNETCDF_INC:+-I"$PNETCDF_INC"} -c smiol_mutant.c
mpif90 -o bigio_mutant bigio.o pattern.o smiol_mutant.o "${io[@]}"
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
printf '%s\n' "${io_sources[@]}" | xargs -P 4 -I{} bash -euc 'compile "$@"' _ {} g++ "${cxx[@]}"
mpicxx "${cxx[@]}" -I"$C/tests/forced" -I"$P" -o test_forced_io "$C/tests/forced/test_forced_io.cpp" "$C/tools/par_mpi.cpp" port/*.o "${extra[@]}" -lnetcdf
for kind in core core_narrow; do
    out=test_forced_advance; [[ "$kind" == core ]] || out=test_forced_advance_narrow
    g++ "${cxx[@]}" -I"$OUT/$kind" -I"$C/tests/forced" -I"$P" -o "$out" "$C/tests/forced/test_forced_advance.cpp" \
        "$P"/core/{halo,backend,par,mesh,decomp}.cpp &
done
wait -n; wait -n
rm -r -- port ./*.o smiol_mutant.c
ls -l
