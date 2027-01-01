# RGL: a limited-area forecast with lateral boundary conditions

RGL runs MPAS-Atmosphere 8.4.2 on a regional mesh, the way the MPAS user's guide makes a limited-area run: a region
cut from a global static file with MPAS-Limited-Area, initial conditions from `init_atmosphere` case 7, lateral
boundary conditions from case 9, and the forecast with `config_apply_lbcs = true` and the `lbc_in` stream.

## The regional mesh

`rgl_static.tar.gz` (in the `inputs` release) holds `rgl.static.nc`, `rgl.graph.info` and `rgl.circle.pts`. They
were made by MPAS-Limited-Area v2.2 (commit 657d8970f67b612b5085fce19380fadb1d3f3693) from NCAR's
`x1.40962.static.nc` (`x1.40962_static.tar.gz`, the file RG120 and RGDEF read). The tool's repository names no licence,
so the jobs fetch its archive (`mpas-limited-area-657d897.tar.gz`) from there and check its SHA-256:

    create_region rgl.circle.pts x1.40962.static.nc

with the points file

    Name: rgl
    Type: circle
    Point: 40.0, 20.0
    radius: 3000000.0

The tool ran with Python 3.13.5, NumPy 2.2.4 and netCDF4 1.7.2 (netCDF-C 4.9.3) on Debian 13, and a second run from
the archive gave the same bytes (`rgl.static.nc` SHA-256 `1596da47…`, `rgl.graph.info` `2fbc2a77…`). The archive is
`tar --sort=name --owner=0 --group=0 --numeric-owner --mtime=@0` and `gzip -n -9`.

The region is a circle of 3000 km around 40° N, 20° E: the Mediterranean, southern and central Europe, North Africa
and the Black Sea, with 1130 water and 2491 land cells (`landmask`). It has 3621 cells, 11067 edges and 7447 vertices.
The tool marks the seven outermost rows: `bdyMaskCell` 1 to 5 (relaxation zone, 172 to 192 cells per row) and 6, 7
(specified zone, 197 and 202 cells); 2312 cells are interior. A missing neighbour is 0 in the connectivity
(cellsOnCell, cellsOnEdge, cellsOnVertex, edgesOnEdge, edgesOnVertex), which MPAS turns into the garbage element
n+1 when it reads the file. The tool copies only the `on_a_sphere` and `sphere_radius` global attributes; the mesh
variables, including `nominalMinDc` (120000 m) and the static fields, are those of x1.40962.

## RGL90: a region of a 90-km mesh

NCAR has no 90-km mesh, so the job makes one: the icosahedron's edges in 85 parts (72,252 cells, `ci/rg12/icosahedron.py`), MPAS's operators on it, the surface of x1.10242's nearest cells. Before the init phase
the same region tool cuts a circle of 6421 km around 40 N, 20 E out of it (`cut_made`): 20,018 cells, which leave 2 when divided by 4. The plan has 20,002; around this centre the number goes from 20,000 to 20,003.
12 steps of 540 s, `config_len_disp` 90 km, RGL's options, boundaries at 00 and 06 UTC. The two sums are printed, not pinned; the number of cells is checked. **Not run yet.**

## The runs

The namelists and streams are RGDEF's (MPAS's own generated defaults, `ci/rgdef/README.md`) with these changes:

- every `x1.40962` file name is `rgl` (static, init, surface, AmB, ugwp, and `config_block_decomp_file_prefix`);
- `namelist.atmosphere`: `config_apply_lbcs = true` (generated: false);
- `streams.atmosphere`: the `lbc_in` stream reads every 6 h, `input_interval="6:00:00"` (generated: 3 h);
- `namelist.init_atmosphere.lbc`, `streams.init_atmosphere.lbc` (the lbc phase): the init files with
  `config_init_case = 9`, `config_stop_time = '2026-10-13_00:00:00'`, `config_fg_interval = 21600`, the input
  stream reading `rgl.init.nc`, the `lbc` stream writing every 6 h (`output_interval="6:00:00"`), and the `output`
  stream renamed `rgl.init.unused.nc`: case 9 does not write it (its package `initial_conds` is off), but MPAS's
  stream parser refuses an output stream with the input's file name.

The boundaries are every 6 h because the GFS files at hand are the 6-hourly output of the 2026-10-12 00 UTC cycle
(f000 is RG's analysis; f006, f012, f018 and f024 are `rg-gfs-20261012T06.wps` ... `rg-gfs-20261013T00.wps`, from
the same WPS 4.6.0 ungrib run with `Vtable.GFS`). MPAS requires the case-9 interval to equal the `lbc` stream's
output interval (`mpas_init_atm_cases.F:303-316`) and the forecast reads one file per `lbc_in` interval.

Phases of a trial (`ci/cases.py`): `init` (case 7, writes `rgl.init.nc`), `lbc` (case 9, writes
`lbc.2026-10-12_00.00.00.nc` ... `lbc.2026-10-13_00.00.00.nc`), `steps` (10 steps of 720 s with the bisection and
initdump streams, reading the first two lbc files) and `forecast` (24 h with the generated streams: history every
6 h, diagnostics every 3 h, the restart at the end). Both model runs link the lbc phase's files. The first-guess
files are not copied into the published package (their SHA-256 are in `provenance.json`, `lbc_first_guess_sha256`).

## RGL60: a larger region

RGL60 is RGL's recipe on a region of 74554 cells (224402 edges, 149849 vertices), cut by the same tool out of NCAR's 60-km
`x1.163842.static.nc` (RG60's archive): a circle of 9000 km around 40 N, 20 E. Each trial cuts it and checks the SHA-256 of both
files the tool writes (`REGION_CASES` in `ci/cases.py`). Changes from RGL: `config_dt = 360`, as RG60's, the boundaries at 00 and
06 UTC, no steps phase, and a 3 h forecast as RG60L's: history at 00:00 and 03:00, diagnostics at the same times, one restart at 01:36.
It shows the port on a limited area of many more cells than RGL's 3621.

RGCPL60 (not run yet) is RGL60 with `convection_permitting`: the same region, step, boundaries and lengths, and the phase `tables`. The largest
limited area that suite has run is RGCPVL's 5743 cells.
