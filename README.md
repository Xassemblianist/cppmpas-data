# CPPMPAS reference data

Recipes and release assets for the MPAS-Atmosphere 8.4.2 references that define "correct" for CPPMPAS.
The source is MPAS-Model commit `f34984b2c89353cf31c235b08d3b4acd96b37bb3`
([v8.4.2](https://github.com/MPAS-Dev/MPAS-Model/releases/tag/v8.4.2)), built with GNU Fortran 14.2,
glibc 2.41, Open MPI 5.0.7, netCDF and PnetCDF from a dated Debian 13 snapshot, with MPAS's bundled SMIOL
for I/O (every file is CDF-5).

| ID | Case | Package |
| --- | --- | --- |
| JW | Jablonowski–Williamson baroclinic wave, `config_init_case = 2` | x1.40962 mesh (about 120 km), 26 levels |
| SC | Supercell with Kessler microphysics, `config_init_case = 5` | doubly periodic supercell mesh, 40 levels |
| MW | Mountain wave, `config_init_case = 6` | mountain-wave mesh, 70 levels |

The packages are the [NCAR idealized test cases](https://www2.mmm.ucar.edu/projects/mpas/site/downloads/idealized.html).

## What a reference is

Every model launch is `mpiexec -n 1` (no OpenMP, no OpenACC), in the same container image the executables
were built in. glibc selects its FMA/AVX2 libm variants; the workflow refuses a runner CPU without AVX2, FMA
and SSE4.1 and records the CPU. Each case runs as two independent trials (initialisation, short run, long
run), and the reference is published only when the two trials match.

Cases: JW (Jablonowski-Williamson baroclinic wave), SC (supercell, Kessler), MW (mountain wave) from NCAR's
idealized test-case packages, SCLES and SCTKE: SC with the LES models '3d_smagorinsky' and 'prognostic_1.5_order'
(the tke scalar, specified surface fluxes, scalar mixing; ci/scles/README.md), JWDT: JW with `config_dt = 720` (the package has 450 s; 720 s is six seconds per km of its 120-km mesh), and RG: a real-data forecast on the 240-km x1.10242 mesh with the mesoscale_reference
physics suite from one GFS analysis (inputs and changes in ci/rg/README.md), with RG24 its 24 h forecast, RGR its
restart run and RGR24 the restart of RG24 (below); and RGCP
and RGCP24: the same two runs with the convection_permitting suite (Thompson, Grell-Freitas, MYNN), whose Thompson
tables MPAS's build_tables writes in each trial (ci/rgcp/README.md); RG60 and RG60L: RG's recipe on NCAR's 60-km
quasi-uniform mesh x1.163842 (ci/rg60/README.md); RG120 and RG120L: on the 120-km x1.40962 (ci/rg120/README.md);
RGV48 and RGV48L: on NCAR's 240-48 km variable-resolution mesh x5.30210, whose static fields MPAS's init_atmosphere
computes in each trial from WPS geographic data (ci/rgv48/README.md). RGDEF: MPAS's own generated default namelist and streams on x1.40962
(dt 720 s, config_len_disp from the mesh, 6 h history, 3 h diagnostics, daily restart) for 24 h, changed only in the
start time (ci/rgdef/README.md); RGDT: the same with dt 480 s and a 09 UTC start, 6 h (ci/rgdt/README.md); RGL: a limited-area forecast with lateral boundary conditions (below, ci/rgl/README.md). RGSST: the SST and sea-ice update, the diurnal SST cycle and the deep-soil temperature update on x1.10242 for 48 h, with MPAS's generated default namelist and streams, init_atmosphere case 8's surface update file and a restart from 24:00 (ci/rgsst/README.md). RGOV and RGOFF: overrides of the mesoscale_reference suite on x1.10242 with RGSST's package for 24 h and a restart from 12:00: changed physics intervals and the accumulation buckets (ci/rgov/README.md); the convection, the GWDO and the cloud fraction off, the table albedo and the YSU top-down mixing (ci/rgoff/README.md). RGVR and RGVRL, the same on the 92-25 km
x4.163842, are defined but do not fit in a runner job (ci/rgvr/README.md). Every run preloads CPPWRF's Intel libmvec log/log10
(ci/mvec_intel, see ci/ref.py), because the physics' vectorised logs differ in the last bits between Intel and AMD
CPUs; with it the references are the same on any runner.

Multi-rank cases (ci/cases.py `PARALLEL_CASES`): MWP2, MWP4, JWP2, JWP4, SCP2, SCP4, RGP2 and RGP4 are MW, JW, SC and
RG with their `steps/` and `forecast/` runs on 2 or 4 MPI ranks (`mpiexec --oversubscribe -n N`, Open MPI's `sm`
transport); RGR24P2 and RGR24P4 are RGR24 (RG24's 24 h forecast and the restart from its 12:10 checkpoint) with the
`forecast/` and `restart/` runs on 2 or 4 ranks, the restart run reading the checkpoint the forecast wrote on as many
ranks; RGCPP4 is RGCP (`convection_permitting`, its tables phase on one rank) with the steps and forecast on 4 ranks; RGCPRP4 is RGCPR (RGCP24's 24 h forecast and the `convection_permitting` restart from its 12:10 checkpoint), RGLP4 and RGLRP4 are the limited-area RGL and RGLR (their lbc phase on one rank; the partition is `rg_partition`'s sectors of the regional mesh), and RGCAMP4, RGOMLP4, RGIAUP4 and RGSNDP4 are the single changes RGCAM, RGOML, RGIAU (its iau phase on one rank) and RGSND, each with every model run on 4 ranks. RGKFP4, RGNMPP4, RGCFTP4, RGSFCP4, RGTDKP4 and RGTHAP4 are the single scheme changes of `mesoscale_reference`; RGREP4, RGCPREP4 and RGCPRREP4 the effective radii in RRTMG (`config_microp_re`, RGCPRRE's restart from 12:10); RGSSTP4 (its sfc phase on one rank), RGOVP4, RGOFFP4, RGCPSSTP4, RGCPOVP4 and RGCPOFFP4 the override sets; RGCPSNDP4 is RGCPSND, RGSND with `convection_permitting` (`CP_NAMELIST`, the tables phase; RGSND's interval and stations). Each runs every model phase on 4 ranks. The init stays on one rank, so the initial file is the one-rank case's. MPAS reads the partition
`config_block_decomp_file_prefix` + N that the package namelist names: NCAR's own `graph.info.part.N` from the case
archive for MW, JW and SC; for the RG cases, whose static archive has none, longitude sectors of x1.10242 made by
`rg_partition` (cells sorted by `lonCell`, cut into 2 runs of 5121 or 4 runs of 2561, 2561, 2560, 2560). The file is kept in
`package/` and its SHA-256 in `provenance.json`. `refcompare` with `map` (e.g. `MWP2=MW`) compares such a reference
with the one-rank one case by case and lists every NetCDF file as VALUES-SAME or VALUES-DIFF (ci/compare.py).

Per case directory:

- `init/`: the initial conditions written by `init_atmosphere_model`, with its namelist, streams and logs.
- `steps/`: `step.*.nc`, the state after steps 0 to 10 in double precision (`u`, `w`, `rho_zz`, `theta_m`,
  the `scalars` array, and the diagnosed `rho`, `theta`, `pressure_p`), written by a 10-step run in which
  every other output stream is off. The same run writes `initdump.nc`: one record at the initial time with the
  fields `atm_mpas_init_block` computes before the first step and no package stream writes (mesh coefficients,
  `atm_init_coupled_diagnostics`, the initial solve diagnostics and reconstruction; list in `ci/cases.py`
  `INITDUMP_FIELDS`). It is an ordinary MPAS output stream (`output_interval="initial_only"`), so the
  executables are unchanged and the stream changes no computed value.
- `forecast/`: a run of two package history intervals (at least 11 steps) with the package history stream
  unchanged and one restart checkpoint, written one step after the midpoint, with its `restart_timestamp`.
- `static/` (RGV48, RGV48L, RGVR, RGVRL only): the mesh's `static.nc`, written by `init_atmosphere_model`'s static
  and GWDO stages from the grid file and the geographic data sets; the trial's `init/` reads it. RG60L, RGV48L and
  RGVRL have no `steps/`.
- `tables/` (RGCP, RGCP24 only): the four `MP_THOMPSON_*_DATA.DBL` tables that `build_tables` wrote in that trial,
  and its output (`build_tables.log`); both atmosphere runs read them.
- `package/`: the case's namelists, streams, stream lists, tables and README as published (without the mesh,
  whose SHA-256 is in `provenance.json`); `configuration.diff` shows every edit made for the runs.
- `plan.json`: timestep, history interval, run lengths and restart time; `determinism.txt`: the comparison.

The top level holds `provenance.json` (build asset and recipe hashes, make commands and options, link lines,
executable hashes, Debian snapshot and package versions, container base digest, runner CPU and image, MPI
settings, input and mesh hashes, timings), `build-metadata/` (toolchain versions, compressed build logs,
`ldd` output, package list, the build's own `SHA256SUMS`), `recipe/` (the `ci/` scripts and workflows of the
commit that made it) and `SHA256SUMS`.

Before publishing, every trial is checked: the expected step, history and restart times; every floating-point
variable is 8 bytes and finite; every model output descends from that trial's own initial file; no `log.*.err`
was written. The two trials must then have the same NetCDF files with the same format, dimensions, variables,
variable attributes, global attributes and raw value bytes, all in the same order, and the same text files.
The only exception is in two global attributes that MPAS fills with random characters from `rand()` seeded
by the wall clock: `file_id` (compared only as ten characters from `[0-9a-z]`) and the leading lines of
`parent_id` that have that form (the `file_id` of the run's input file, then that file's own `parent_id`: init's,
and in the static cases the static file's); the rest of `parent_id` is compared, and each trial's chain must name
its own files.

## Releases

- `inputs`: the pinned upstream tarballs and files, listed with their origin in [ci/upstream.tsv](ci/upstream.tsv)
  and checked against [ci/upstream.sha256](ci/upstream.sha256). The workflows download inputs only from here,
  because GitHub's generated source archives are not guaranteed to be byte-stable.
- `mpas-build`: `mpas-8.4.2-<flavour>-<recipe>.tar.zst`, where `<recipe>` is the SHA-256 of the image recipe,
  `ci/build.sh` and the four source tarball hashes. Each holds both executables, the physics tables, licenses
  and metadata.
- one release per reference tag: `<tag>.tar.zst.part00`, `.part01`, … (release assets must be under 2 GiB) and
  `<tag>.sha256` with the hashes of every part and of the joined archive.

Build assets from commit 8739add on also hold `bin/build_tables` (built by `make atmosphere` with the same compiler
and flags). `mpas-build` with `verify=true` builds the published asset of the current recipe a second time and
fails unless `bin/`, `tables/` and `licenses/` are bit-identical; `refcompare` fetches two reference releases,
checks their hashes and compares every case file (NetCDF as above, every other file byte for byte, MPAS's own
logs excepted), printing each side's runner CPU.

## Restart reference

RGR is RG's init and 2 h forecast (the same namelists and streams, so the same 01:10 checkpoint) followed by a fourth
phase, `restart/`: `atmosphere_model` with `config_do_restart = true` and `config_start_time = '2026-10-12_01:10:00'`,
reading the forecast's `restart.2026-10-12_01.10.00.nc`, for 1 h 40 min (to 02:50). RGR has no `steps/`.

MPAS starts every output alarm and the physics alarms (radiation, the physics diagnostics, ...) at the clock's start
time, which on a restart is the checkpoint (`xml_stream_parser.c` reference_time `initial_time`,
`mpas_atmphys_manager.F` physics_run_init), and it writes no history or diagnostics at that time
(`mpas_atm_core.F:669-673`). So the restart run's history and diagnostics streams write every 50 min (02:00 and
02:50): 02:00 is a history time of the forecast. Its own checkpoint is one step after the midpoint, as in the other
cases: `restart.2026-10-12_02.10.00.nc`, with `restart_timestamp`. Each trial's restart outputs must descend from
that trial's checkpoint and init file (`parent_id`).

`RGR/continuity.txt` records MPAS against itself: the restart run's history at 02:00 against the uninterrupted
forecast's, variable by variable (ci/cases.py `continuity`). A difference there is recorded, not an error.

RGR24 is the long restart: RG24's init and 24 h forecast (the same namelists and streams, so the same 12:10
checkpoint), then `restart/` from `restart.2026-10-12_12.10.00.nc` with `config_start_time = '2026-10-12_12:10:00'`
to 24:00 (11 h 50 min, 71 steps). Its history and diagnostics streams write every 3 h after the restart (15:10,
18:10, 21:10) and its checkpoint is written at the end, `restart.2026-10-13_00.00.00.nc`, so the final state is in
the reference. 71 is prime: no output interval longer than one step both divides the run and ends at 24:00, and no
restart-run output falls on a 3-hourly history time of the forecast. `RGR24/continuity.txt` therefore compares the
24:00 checkpoint with the forecast's 24:00 history in the variables both hold. RGR24 has no `steps/`.

| Tag | Case | Run | Runner CPU | Size | Archive SHA-256 |
| --- | --- | --- | --- | --- | --- |
| `mpas842-dbl-rgr-001` | RGR | 46131461178 | Intel Xeon 6975P-C | 1352722570 B (1 part) | `c4720917afbbfed2e2080187fb2378eb07196c1d42562ac2c426f342debc8264` |
| `mpas842-dbl-rgr-003` | RGR | 46135179230 | AMD EPYC 9V45 | 1352722492 B (1 part) | `e0f34e7519c1c63828aea8b48bed6d6754e310a0a22f88e0819e84e9a99a9eb7` |
| `mpas842-dbl-rgr24-001` | RGR24 | 46150240751 | Intel Xeon 6975P-C | 2040511681 B (2 parts) | `6025cb8ae7b3a1881ef01d05fc5bf9bff38a073ffd0519bca7ad2ec241a45d33` |
| `mpas842-dbl-rgr24-002` | RGR24 | 46150243641 | AMD EPYC 9V74 | 2040511671 B (2 parts) | `f32203c03189fb233c655ab4d106175da91c06155e856fe8a3ff0b869b7e7a1c` |

Both from build asset `mpas-8.4.2-double-7be24aab….tar.zst`; each run's two trials were identical, and rgr-001 =
rgr-003 (`refcompare` run 46135943408: 129 files, 11 NetCDF, 0 differences). (`mpas842-dbl-rgr-002` does not exist:
its dispatches with `cpu_vendor=AuthenticAMD` drew Intel runners and stopped before any work.) RGR's forecast
equals rg-004's in every variable. MPAS's restarted run does not continue its uninterrupted forecast bit for bit: at
02:00, 45 of the 99 history variables differ (`continuity.txt`), among them the state (u, w, theta, rho, the
moist species), the surface and soil fields and the accumulated rain; the alarms that start again at 01:10 are one
cause (radiation at 01:10 and 01:40 instead of 01:30).

rgr24-001 = rgr24-002 (`refcompare` run 46155516685: 145 files, 27 NetCDF, 0 differences); each run's two trials
were identical, and RGR24's 12:10 checkpoint equals rg24-001's in every variable (only parent_id, whose first line is
the random file_id of the trial's init file, differs). At 24:00 the restart run's checkpoint and the uninterrupted
forecast's history differ in 38 of the 90 variables both hold (`RGR24/continuity.txt`): the moist species, u, w, rho,
theta, surface pressure, the accumulated rain, the PBL and surface fields and the soil state.

## convection_permitting references

| Tag | Case | Run | Runner CPU | Size | Archive SHA-256 |
| --- | --- | --- | --- | --- | --- |
| `mpas842-dbl-rgcp-001` | RGCP | 46013527381 | Intel Xeon 6975P-C | 1873269384 B (1 part) | `3abb3d828df91f7e631a68279a3b0052d0254c1413afb0a4e4faa9e73275afbb` |
| `mpas842-dbl-rgcp24-001` | RGCP24 | 46032373796 | Intel Xeon 6975P-C | 2482191079 B (2 parts) | `e82ed02ee318c231f99a75d2d5e2dad26f6680d7a895893ffba4c3c1a9633e99` |
| `mpas842-dbl-rgcpr-001` | RGCPR | 46491680001 | AMD EPYC 9V74 | 2349520230 B (2 parts) | `4ca7124da116dca8771eb39fff3db68a33185f619a11c94063024e68e4f0b5d8` |
| `mpas842-dbl-rgcpr-002` | RGCPR | 46488760109 | Intel Xeon 6975P-C | 2349520302 B (2 parts) | `31d5f5a046b9bdb3c4ac8bcbb71706354c02cf038e9ea68708377b1ed3a0e333` |

Both come from build asset `mpas-8.4.2-double-7be24aab….tar.zst` (SHA-256 `40313ccf…66c4`), whose
`atmosphere_model` and `init_atmosphere_model` are bit-identical to those of the earlier asset that made the RG
references; a second build (mpas-build verify, run 46013523007) gave a byte-identical archive. Each run's two
trials were identical, tables included. Cross-checks, compared with `refcompare` (0 differences in every case file):

- rgcp-001 = rgcp-002 (Intel, run 46018881505); rgcp-003 (Intel) also passed its own two-trial check;
- rgcp-001 = rgcp-004 (AMD EPYC 9V74, run 46022359710);
- rgcp24-001 = rgcp24-003 (AMD EPYC 7763, run 46040434563).

So with the Intel log/log10 preload, Intel and AMD runners give the same convection_permitting references; no other
libmvec function needed replacing (ci/rgcp/README.md). The Thompson tables are also attached to
`mpas842-dbl-rgcp-001` as separate assets with `mpas842-dbl-rgcp-001.tables.sha256`.

RGCPR is RGCP24's restart (ci/rgcp/README.md), as RGR24 is RG24's: RGCP24's tables, init and 24 h forecast, then
`restart/` from the 12:10 checkpoint to 24:00, with history and diagnostics at 15:10, 18:10 and 21:10 and the
checkpoint at 24:00. rgcpr-001 = rgcpr-002 (`refcompare` run 46506449390: 280 files, 27 NetCDF, 0 differences); each
run's two trials were identical. MPAS's restarted run does not continue its uninterrupted forecast bit for bit: the
24:00 checkpoint and the forecast's 24:00 history differ in 40 of the 92 variables both hold (`RGCPR/continuity.txt`).

## Larger-mesh references

RG's recipe (one GFS analysis, 2026-10-12 00 UTC, mesoscale_reference suite) on larger NCAR meshes, every run on one
MPI rank of a standard ubuntu-24.04 runner (4 CPUs, 16 GB). Namelist changes, inputs and the measured times and
memory are in each case's README.

| Tag | Case | Run | Runner CPU | Size | Archive SHA-256 |
| --- | --- | --- | --- | --- | --- |
| `mpas842-dbl-rg60-001` | RG60 | 46098059159 | Intel Xeon 6975P-C | 21420550594 B (11 parts) | `d20f2e7f0009dfaf1837bdf60490b0a4364906da0950ee5b7d12b1fb6d2f1013` |
| `mpas842-dbl-rg60-002` | RG60 | 46097673427 | AMD EPYC 9V45 | 21420550645 B (11 parts) | `28cd16b173d2c6b976464d5e31a476c5ab51046c38490b7307729084ad2dd887` |
| `mpas842-dbl-rg60l-001` | RG60L (3 h) | 46097281302 | Intel Xeon 6975P-C | 8959612967 B (5 parts) | `78c9275d8dd352364e55b44a5da44d14b7facdd43754c9d273fb92a56035dd11` |
| `mpas842-dbl-rg120-001` | RG120 | 46076914266 | Intel Xeon 6975P-C | 5583976721 B (3 parts) | `057e2fe53c3acdeafb143b2b0338ea3452f6259dfee7f8ad4e8397fcbe4e316f` |
| `mpas842-dbl-rg120-002` | RG120 | 46100210828 | AMD EPYC 9V45 | 5583977854 B (3 parts) | `84eb6d294b9e738dedfb3250558d045da69620e946dd7cd87cd7877e0f5c3767` |
| `mpas842-dbl-rg120l-001` | RG120L (48 h) | 46076917966 | AMD EPYC 7763 | 10950679913 B (6 parts) | `22e68c364dc8e72a914ec75c1db4fff9576cdc1763c2bc7e864cb67fd56c2159` |
| `mpas842-dbl-rg120l-002` | RG120L (48 h) | 46106335744 | Intel Xeon 6975P-C | 10950681339 B (6 parts) | `22f5b4fac3fa608408710d5afc69f0a812eca24957e070705cfb3f7d64817a23` |
| `mpas842-dbl-rgv48-001` | RGV48 | 46097754964 | Intel Xeon Platinum 8573C | 4709097135 B (3 parts) | `9ebc35a80ef8a8f39faae7d524af6dcf75a68dbdfcbdf2d0de2f32091f068266` |
| `mpas842-dbl-rgv48-002` | RGV48 | 46097588796 | AMD EPYC 7763 | 4709097157 B (3 parts) | `6257415c757717915959a19ad7709691179d3be0120b694c0d5130a16e4488ab` |
| `mpas842-dbl-rgv48l-001` | RGV48L (12 h) | 46097228289 | Intel Xeon 6975P-C | 3561986876 B (2 parts) | `14d9f2e0071604ff273722488c9fd59b96e2b2dfa4d7c5ad737e31abc9ee5cfa` |
| `mpas842-dbl-rgv48l-002` | RGV48L (12 h) | 46097618523 | AMD EPYC 9V74 | 3561986895 B (2 parts) | `a79433c633a33bcfcdcf6a58c34fb169a4b346f59eed974322f51937e912f445` |

All come from build asset `mpas-8.4.2-double-7be24aab….tar.zst`; each run's two trials were identical. Intel and AMD,
compared with `refcompare` (0 differences in every case file):

- rg60-001 = rg60-002 (run 46120393807, 134 files);
- rg120-001 = rg120-002 (run 46102277946, 134 files);
- rgv48-001 = rgv48-002 (run 46111045041, 139 files);
- rgv48l-001 = rgv48l-002 (run 46114186647, 127 files);
- rg120l-001 = rg120l-002 (run 46128266028, 164 files).

MPAS's own default configuration on x1.40962 (ci/rgdef/README.md, ci/rgdt/README.md), same build asset and runners:

| Tag | Case | Run | Runner CPU | Size | Archive SHA-256 |
| --- | --- | --- | --- | --- | --- |
| `mpas842-dbl-rgdef-001` | RGDEF (24 h, generated defaults) | 46182813541 | AMD EPYC 9V74 | 6577032840 B (4 parts) | `8b2abfbd2d823c5f65bd93a8de6992a07e756f9b9183026a0ac8dc0e113aa534` |
| `mpas842-dbl-rgdef-002` | RGDEF | 46187040640 | Intel Xeon 6975P-C | 6577032855 B (4 parts) | `0a6a0616142a1e7c0c3dc97274adf7f4020bde87978d28f91fa5936cb385f76f` |
| `mpas842-dbl-rgdt-001` | RGDT (6 h, dt 480 s, 09 UTC) | 46184265406 | Intel Xeon 6975P-C | 5321963870 B (3 parts) | `61adf4dc3bca93540ab55dfdee53471e3ab1d3e36d38fc30935d4c6617c3066f` |
| `mpas842-dbl-rgdt-002` | RGDT | 46182562727 | AMD EPYC 7763 | 5321963676 B (3 parts) | `427c45023e1dec471df036f589e0fce0ddac9d0e8f6e342390e0758085155b06` |

- rgdef-001 = rgdef-002 (run 46199829997, 162 files, 28 NetCDF);
- rgdt-001 = rgdt-002 (run 46191451387, 153 files, 19 NetCDF).

The convection_permitting suite on x1.40962 (ci/rgcp/README.md, RGCP120), same build asset and runners:

| Tag | Case | Run | Runner CPU | Size | Archive SHA-256 |
| --- | --- | --- | --- | --- | --- |
| `mpas842-dbl-rgcp120-001` | RGCP120 (steps, 24 h, dt 720 s) | 46226461940 | Intel Xeon 6975P-C | 8332772535 B (5 parts) | `690c5dbdd23d4d7a1a1f4405d51cab09ce943b9e3762aea5f423ef47a2920f78` |
| `mpas842-dbl-rgcp120-002` | RGCP120 | 46226464070 | AMD EPYC 7763 | 8332772445 B (5 parts) | `7828e807b496412de6987e0b95b069889e543b99de643b818f2f902601c60943` |

- rgcp120-001 = rgcp120-002 (run 46244323648, 193 files, 32 NetCDF). The two runs took 3 h 06 min (Intel) and
  3 h 54 min (AMD) for both trials.

The 60-km mesh (163842 cells) needs more memory than the runner has: one-rank `atmosphere_model` is killed at
15.25 GB resident without swap, so RG60 and RG60L run with a 40 GiB swap file and a capped container
(`ci/host.sh`, ci/rg60/README.md), which makes a step take about 200 s. With that, NCAR's smallest
variable-resolution mesh, 92-25 km x4.163842 (163842 cells, a 150 s step), would need about 8.4 h for its two
trials, beyond the job limit (ci/rgvr/README.md), so the variable-resolution references use the 240-48 km
x5.30210 of the MPAS tutorial.

## Limited-area reference

RGL (ci/rgl/README.md): a limited-area forecast on a 3621-cell circle of 3000 km around 40 N, 20 E, cut from
x1.40962.static.nc by MPAS-Limited-Area v2.2 (`rgl_static.tar.gz` in `inputs`), with init_atmosphere case 7, a fifth
phase `lbc` (case 9 on the trial's init file and the 6-hourly GFS forecast of the 2026-10-12 00 UTC cycle, f000-f024,
writing `lbc/lbc.*.nc`), the 10-step phase and a 24 h forecast with MPAS's generated default namelist and streams,
`config_apply_lbcs = true` and the `lbc_in` stream every 6 h. The first-guess files are not in the package (SHA-256 in
`provenance.json`, `lbc_first_guess_sha256`). Same build asset:

| Tag | Case | Run | Runner CPU | Size | Archive SHA-256 |
| --- | --- | --- | --- | --- | --- |
| `mpas842-dbl-rgl-001` | RGL (24 h, LBCs every 6 h) | 46207096491 | AMD EPYC 9V74 | 651259483 B (1 part) | `267145029750e74abd053265300f87d99d1241bc45bb82116647ba18c3870125` |
| `mpas842-dbl-rgl-002` | RGL | 46210676042 | Intel Xeon 6975P-C | 651259560 B (1 part) | `53e74c3666521fe02c263946864155231d62d9f0db30788972d30588c433f063` |

- each run's two trials were identical (33 NetCDF files); rgl-001 = rgl-002 (`refcompare` run 46212228771, 181 files,
  33 NetCDF, 0 differences).

RGLR (ci/rglr/README.md) restarts RGL between two boundary records: RGL's package with the restart every 9 h, the
init, lbc and 24 h forecast phases (no steps phase), then a restart phase from the 09:00 checkpoint to 24:00 with
history and diagnostics every 3 h and the checkpoint at 24:00. Its `lbc_in` stream has `reference_time` at the
forecast's start (MPAS anchors the stream's alarm and file names there; by default it would be the restart time, for
which no lbc file exists), so the restart reads the 06:00 record at 09:00 and the 12:00 one at its first step:

| Tag | Case | Run | Runner CPU | Size | Archive SHA-256 |
| --- | --- | --- | --- | --- | --- |
| `mpas842-dbl-rglr-001` | RGLR (24 h, restart from 09:00) | 46695027044 | AMD EPYC 7763 | 784034296 B (1 part) | `1055126cbd1b9e32729e1e738f080162b2b8157944e2421dba68ded5461ef3dc` |
| `mpas842-dbl-rglr-002` | RGLR | 46689388880 | Intel Xeon 6975P-C | 784034106 B (1 part) | `c0897f8a1131267aa9c4a96c4f12bce29908786a485d6248cd86e17304e0679a` |

- each run's two trials were identical; rglr-001 = rglr-002 (`refcompare` run 46699968686, 324 files, 33 NetCDF,
  0 differences).
- `continuity.txt`: the restart run equals the uninterrupted forecast (0 of 99 history variables at 12:00, 18:00 and
  24:00; the 24:00 checkpoint's 90 common variables equal the history).

RGCPL and RGCPLR (ci/rgcpl/README.md) are RGL and RGLR with `config_physics_suite = 'convection_permitting'` and the
tables phase: the same init and lbc phases (case 9 writes lbc_qv, lbc_qc and lbc_qr whatever the model's suite; the
model warns about lbc_qi, lbc_qs, lbc_qg, lbc_ni and lbc_nr), RGCPL with steps 0-10 and the 24 h forecast, RGCPLR with
the forecast and the restart phase from 09:00 as RGLR's:

| Tag | Case | Run | Runner CPU | Size | Archive SHA-256 |
| --- | --- | --- | --- | --- | --- |
| `mpas842-dbl-rgcpl-001` | RGCPL (24 h, LBCs every 6 h) | 46726455936 | AMD EPYC 7763 | 893927573 B (1 part) | `58bae9db44a3acc9f908ab14038620c59a222a0bf355b4bcf1f2a45e9a790341` |
| `mpas842-dbl-rgcpl-002` | RGCPL | 46725776465 | Intel Xeon 6975P-C | 893927715 B (1 part) | `970a70d8edbd0e81412d041a9ecf2a3e9205ea9c4bef397a75322a2689a147aa` |
| `mpas842-dbl-rgcplr-001` | RGCPLR (24 h, restart from 09:00) | 46725787244 | AMD EPYC 7763 | 1046320283 B (1 part) | `d6df6dbc6017578eaedbf1648624b2df2bca6a5337fef27c8862307abe58d496` |
| `mpas842-dbl-rgcplr-002` | RGCPLR | 46726738545 | Intel Xeon 6975P-C | 1046320285 B (1 part) | `664d6fc90fcdc4105940f8e1197ce4e82dd3e67e255206100b9ae297021bbc18` |

- each run's two trials were identical; rgcpl-001 = rgcpl-002 (`refcompare` run 46733223484, 337 files, 33 NetCDF,
  0 differences); rgcplr-001 = rgcplr-002 (`refcompare` run 46733233762, 339 files, 33 NetCDF, 0 differences).
- `continuity.txt` (RGCPLR): the restart run equals the uninterrupted forecast (0 of 101 history variables at 12:00,
  18:00 and 24:00; the 24:00 checkpoint's 92 common variables equal the history).

## SST-update reference

RGSST (ci/rgsst/README.md) runs on x1.10242 with RG's init (case 7) and `config_sst_update`,
`config_sstdiurn_update` and `config_deepsoiltemp_update` set to true. It uses MPAS's generated default namelist and
streams (RGDEF's), with the `surface` stream read every 6 h.

Phases:

1. `sfc`: init_atmosphere case 8 on the static file and the GFS SKINTEMP, SEAICE and LANDSEA fields every 6 h from
   the 2026-10-12 00 UTC cycle, f000 to f048 (`rgsst-gfs-sfc-*.wps` in `inputs`). It writes
   `sfc/x1.10242.sfc_update.nc`, 9 records.
2. The 10-step phase.
3. A 48 h forecast, with restarts at 24:00 and 48:00.
4. A restart run from 24:00 to 48:00.

The surface files are not in the package; their SHA-256 are in `provenance.json` (`sfc_first_guess_sha256`). Same
build asset:

| Tag | Case | Run | Runner CPU | Size | Archive SHA-256 |
| --- | --- | --- | --- | --- | --- |
| `mpas842-dbl-rgsst-001` | RGSST (48 h, restart from 24:00) | 46219363044 | AMD EPYC 7763 | 3544103697 B (2 parts) | `b97e8bd3239e0d1b1b52f1141844ed622aa0156e34e89b88a9e81d89caa2e8a9` |
| `mpas842-dbl-rgsst-002` | RGSST | 46222323483 | Intel Xeon 6975P-C | 3544103684 B (2 parts) | `616390e843cff49d69262fcf1823e1f827e5d7551219adb67148b14fad38ab2c` |

- Each run's two trials were identical (59 NetCDF files).
- rgsst-001 = rgsst-002 (`refcompare` run 46230908934: 227 files, 59 NetCDF, 0 differences).
- `continuity.txt`: the restart run equals the uninterrupted forecast. That holds for its history at 30:00, 36:00,
  42:00 and 48:00 (0 of 99 variables differ) and for its 48:00 checkpoint (0 of 90 common variables).

## Physics-override references

RGOV (ci/rgov/README.md) and RGOFF (ci/rgoff/README.md) run on x1.10242 with RG's init (case 7) and RGSST's package
(MPAS's generated default namelist and streams) for 24 h, with the restart every 12 h:

- RGOV: `config_radtlw_interval = '01:00:00'`, `config_radtsw_interval = '00:20:00'`, `config_conv_interval =
  '00:30:00'`, `config_pbl_interval = '00:24:00'`, `config_bucket_update = '00:50:00'`, `config_bucket_rainc = 2.0`,
  `config_bucket_rainnc = 2.0`, `config_bucket_radt = 5.0e6`.
- RGOFF: `config_convection_scheme`, `config_gwdo_scheme` and `config_radt_cld_scheme` `'off'` (MPAS sets
  `cld_incidence`), `config_sfc_albedo = false`, `config_sfc_snowalbedo = false`, `config_ysu_pblmix = true`.

Phases: init, the 10-step phase, the 24 h forecast (history every 6 h, diagnostics every 3 h, restarts at 12:00 and
24:00) and a restart run from 12:00 to 24:00. Same build asset:

| Tag | Case | Run | Runner CPU | Size | Archive SHA-256 |
| --- | --- | --- | --- | --- | --- |
| `mpas842-dbl-rgov-001` | RGOV (24 h, restart from 12:00) | 46244195657 | AMD EPYC 9V45 | 2761150700 B (2 parts) | `e0c39aacfbd7dbaaa5d075359ef0eaa9d6ed662d106a8b86b761849102b72f2c` |
| `mpas842-dbl-rgov-002` | RGOV | 46244198330 | Intel Xeon 6975P-C | 2761154947 B (2 parts) | `026376e20fbffb2626367c9df6172827e7bf2aaa3ff3f2509fd2afec5b208113` |
| `mpas842-dbl-rgoff-001` | RGOFF (24 h, restart from 12:00) | 46244201122 | AMD EPYC 7763 | 2737410377 B (2 parts) | `ea4b898f38937a1cf004032de43b2b339ff5bbcf3ee9a0e913ff02d07d507171` |
| `mpas842-dbl-rgoff-002` | RGOFF | 46244701415 | Intel Xeon 6975P-C | 2737410537 B (2 parts) | `cd2320af86b834267fbfb7b28cd560506cdc8f5dd013f1a9a7e8775e0f9c8e8f` |

- Each run's two trials were identical (38 NetCDF files).
- rgov-001 = rgov-002 (`refcompare` run 46248616452) and rgoff-001 = rgoff-002 (run 46249118796): 220 files, 38
  NetCDF, 0 differences each.
- `continuity.txt`: RGOFF's restart run equals its uninterrupted forecast (0 of 96 variables at 18:00 and 24:00, 0 of
  87 common variables of the 24:00 checkpoint). RGOV's does not (47 of 99 variables differ at 18:00 and 24:00): on the
  restart MPAS starts the 50-min bucket alarm again at 12:00, which is not a ring time of the forecast's.

## Kain-Fritsch reference

RGKF (ci/rgkf/README.md) runs RGOV's set-up (x1.10242, RG's init, RGSST's package for 24 h, the restart every 12 h,
a restart run from 12:00 to 24:00) with only `config_convection_scheme = 'cu_kain_fritsch'` added; MPAS needs no other
change. Same build asset:

| Tag | Case | Run | Runner CPU | Size | Archive SHA-256 |
| --- | --- | --- | --- | --- | --- |
| `mpas842-dbl-rgkf-001` | RGKF (24 h, restart from 12:00) | 46250176525 | AMD EPYC 9V45 | 2744371091 B (2 parts) | `37f1ee5df169aafa2babb4a98795b66286cf4f1b555ac84eba2785ad4e1ba525` |
| `mpas842-dbl-rgkf-002` | RGKF | 46250280660 | Intel Xeon 6975P-C | 2744371144 B (2 parts) | `b51526eef0c6db4a743c186dd3f309e89fc8753ff836b141bf47ae4cae535183` |

- Each run's two trials were identical (38 NetCDF files).
- rgkf-001 = rgkf-002 (`refcompare` run 46255456973): 229 files, 38 NetCDF, 0 differences.
- `continuity.txt`: the restart run equals the uninterrupted forecast (0 of 99 history variables at 18:00 and 24:00;
  the 24:00 checkpoint's common variables equal the history).

## Noah-MP reference

RGNMP (ci/rgnmp/README.md) runs RGOV's set-up (x1.10242, RG's init, RGSST's package for 24 h, the restart every 12 h,
a restart run from 12:00 to 24:00) with only `config_lsm_scheme = 'sf_noahmp'` added, the generated
`&physics_lsm_noahmp` record keeping the Registry defaults of the 23 `config_noahmp_iopt_*` options; MPAS needs no other
change (RG's init already holds Noah-MP's static soil fields, the build stages `NoahmpTable.TBL`). Same build asset:

| Tag | Case | Run | Runner CPU | Size | Archive SHA-256 |
| --- | --- | --- | --- | --- | --- |
| `mpas842-dbl-rgnmp-001` | RGNMP (24 h, restart from 12:00) | 46256945476 | AMD EPYC 7763 | 2753244879 B (2 parts) | `baae9c0021abc22894b68718a27e2ac558721ef6124bae0ff2a7d745efde7842` |
| `mpas842-dbl-rgnmp-002` | RGNMP | 46256947853 | Intel Xeon 6975P-C | 2753244931 B (2 parts) | `909a1b39a2e16c488a8f7b78d9572a556dd4e8bfe6395dea6f2c820d6c82b5c3` |

- Each run's two trials were identical (38 NetCDF files).
- rgnmp-001 = rgnmp-002 (`refcompare` run 46262503875): 238 files, 38 NetCDF, 0 differences.
- `continuity.txt`: the restart run equals the uninterrupted forecast (0 of 99 history variables at 18:00 and 24:00;
  the 24:00 checkpoint's common variables equal the history).

## Dispatch

`mpas-build` must exist as a release before the first build. Dispatch the references from the same commit
as the build so that the recipe hash matches; one case per tag.

```bash
repo=Xassemblianist/cppmpas-data
gh workflow run mpas-build.yml -R "$repo" --ref main -f flavour=double
gh workflow run mpasref.yml -R "$repo" --ref main -f tag=mpas842-dbl-jw-001 -f flavour=double -f cases=JW
gh workflow run mpas-build.yml -R "$repo" --ref main -f flavour=double -f verify=true
gh workflow run refcompare.yml -R "$repo" --ref main -f left=mpas842-dbl-rgcp-001 -f right=mpas842-dbl-rgcp-002
```

`mpasdebug` (ci/debug.sh) publishes nothing: it runs one phase of a published reference again with the same build,
image, tables and preload, adds an output stream `debug` with the fields given, and keeps the run directory as the
workflow artifact `mpasdebug-<run id>` (7 days), for locating the first difference of a port:

```bash
gh workflow run mpasdebug.yml -R "$repo" --ref main -f flavour=single -f source=mpas842-sgl-rg-002 -f case=RG \
  -f phase=steps -f duration=0_00:20:00 -f interval=0_00:10:00 -f fields=rthblten,rthcuten,rthratenlw
```

## Fetch a reference

```bash
repo=Xassemblianist/cppmpas-data
tag=mpas842-dbl-jw-001
gh release download "$tag" -R "$repo" --dir "$tag.download"
cd "$tag.download"
sha256sum -c --ignore-missing "$tag.sha256"
cat "$tag".tar.zst.part* > "$tag.tar.zst"
sha256sum -c "$tag.sha256"
mkdir "../$tag"
zstd -dc "$tag.tar.zst" | tar -xf - -C "../$tag"
(cd "../$tag" && sha256sum -c SHA256SUMS)
```

To restart from the checkpoint, use the restart file and `restart_timestamp` from `forecast/`, the
case's `forecast/` namelist and streams, and the tables of the recorded build asset (case-local `.TBL`
files in the run directories take precedence).

Repository recipes are GPL-3.0-or-later. MPAS, its dependencies and the upstream datasets have their own terms.

## Thompson cloud fraction and MM5 surface-layer references

RGCFT (ci/rgcft/README.md) and RGSFC (ci/rgsfc/README.md) run RGOV's set-up (x1.10242, RG's init, RGSST's package for
24 h, the restart every 12 h, a restart run from 12:00 to 24:00) with only `config_radt_cld_scheme =
'cld_fraction_thompson'` (RGCFT) or `config_sfclayer_scheme = 'sf_monin_obukhov'` (RGSFC) added; MPAS needs no other
change. Same build asset:

| Tag | Case | Run | Runner CPU | Size | Archive SHA-256 |
| --- | --- | --- | --- | --- | --- |
| `mpas842-dbl-rgcft-001` | RGCFT (24 h, restart from 12:00) | 46307162004 | AMD EPYC 9V45 | 2756100167 B (2 parts) | `936db292a8219a7f8cfa80eb9d6be6c3f328e2bb0bfea2443acfc83d7493a100` |
| `mpas842-dbl-rgcft-002` | RGCFT | 46307679288 | Intel Xeon 6975P-C | 2756100194 B (2 parts) | `647eb85c2621606e450eeace46173c31818d5bd62f2a9a75627841e1a1df7690` |
| `mpas842-dbl-rgsfc-001` | RGSFC (24 h, restart from 12:00) | 46307670326 | AMD EPYC 9V74 | 2752123446 B (2 parts) | `b9ce3e256ca6eb085e5ed0cca13c8b9c3d974f5e043bcef06482ce70dab3fd9a` |
| `mpas842-dbl-rgsfc-002` | RGSFC | 46308185013 | Intel Xeon 6975P-C | 2752123562 B (2 parts) | `0e88c2d274de238cdf52fd8605dfafe4935402bcd72721c0905231e0fb9cecc5` |

- Each run's two trials were identical (38 NetCDF files).
- rgcft-001 = rgcft-002 (`refcompare` run 46313884822) and rgsfc-001 = rgsfc-002 (run 46313888865): 256 files each,
  38 NetCDF, 0 differences.
- `continuity.txt`: in both, the restart run equals the uninterrupted forecast (0 of 99 history variables at 18:00 and
  24:00; the 24:00 checkpoint's common variables equal the history).

## Original Tiedtke convection references

RGTDK (ci/rgtdk/README.md) runs RGOV's set-up (x1.10242, RG's init, RGSST's package for 24 h, the restart every 12 h,
a restart run from 12:00 to 24:00) with only `config_convection_scheme = 'cu_tiedtke'` added (the `cu_ntiedtke_in`
package; MPAS needs no other change). Same build asset:

| Tag | Case | Run | Runner CPU | Size | Archive SHA-256 |
| --- | --- | --- | --- | --- | --- |
| `mpas842-dbl-rgtdk-001` | RGTDK (24 h, restart from 12:00) | 46321749308 | AMD EPYC 9V74 | 2741397990 B (2 parts) | `4fe78f417349f7f5f988478f8aac71f37a6b8bdca8256a69151d475fb5dd16f5` |
| `mpas842-dbl-rgtdk-002` | RGTDK | 46325223212 | Intel Xeon 6975P-C | 2741398059 B (2 parts) | `034771b7524218d3ab24d52a66f7d9a5c5cc288a4c92e0d447e6a3c2c1d13344` |

- Each run's two trials were identical (38 NetCDF files).
- rgtdk-001 = rgtdk-002 (`refcompare` run 46333117132): 265 files, 38 NetCDF, 0 differences.
- `continuity.txt`: the restart run equals the uninterrupted forecast (0 of 99 history variables at 24:00; the 24:00
  checkpoint's common variables equal the history).

## Aerosol-aware Thompson microphysics references

RGTHA (ci/rgtha/README.md) runs RGOV's set-up (x1.10242, RG's init, RGSST's package for 24 h, the restart every 12 h,
a restart run from 12:00 to 24:00) with only `config_microp_scheme = 'mp_thompson_aerosols'` added (the
`mp_thompson_aers_in` package: the scalars `nc`, `nifa`, `nwfa`, MPAS's initial aerosol profiles, the RRTMG
shortwave aerosol optics), and the tables phase (build_tables' Thompson tables, in the archive's `RGTHA/tables`).
Same build asset:

| Tag | Case | Run | Runner CPU | Size | Archive SHA-256 |
| --- | --- | --- | --- | --- | --- |
| `mpas842-dbl-rgtha-001` | RGTHA (24 h, restart from 12:00) | 46402270244 | AMD EPYC 9V74 | 3171149348 B (2 parts) | `bcd9a85cfac468666a4c040ffb12da3b59b2ec5ecb2ec253b442b456dc125ecb` |
| `mpas842-dbl-rgtha-002` | RGTHA | 46402275103 | Intel Xeon 6975P-C | 3171149403 B (2 parts) | `97585e60b86087fd96c24f44f5c9d33f5f76d6a1adb2307a89e7cf80120ca7f6` |

- Each run's two trials were identical (38 NetCDF files).
- rgtha-001 = rgtha-002 (`refcompare` run 46414647579): 279 files, 38 NetCDF, 0 differences.
- RGTHAG (RGTHA with NCAR's GOCART climatology in the init, `ci/rgtha/README.md`; the archive leaves the 225 MB
  `QNWFA_QNIFA_SIGMA_MONTHLY.dat` out, `provenance.json` records its SHA-256):

| Tag | Case | Run | Runner CPU | Size | Archive SHA-256 |
| --- | --- | --- | --- | --- | --- |
| `mpas842-dbl-rgthag-001` | RGTHAG (24 h, restart from 12:00) | 46910690478 | AMD EPYC 7763 | 3215577067 B (2 parts) | `ea6de3366c77e3992c6177b6f5fef2ceac8f2f5dfea457a4c28301ae6ddccdc0` |
| `mpas842-dbl-rgthag-002` | RGTHAG | 46909272738 | Intel Xeon 6975P-C | 3215577016 B (2 parts) | `580f4d0310adc79dac86ded1e0543aa7a80ea64156f3bffb76f10bd758c04fb2` |

- Each run's two trials were identical (38 NetCDF files); both logs report the GOCART branch for nwfa and nifa
  (`validate`).
- rgthag-001 = rgthag-002 (`refcompare` run 46927412739): 368 files, 38 NetCDF, 0 differences.
- `continuity.txt`: the restart run equals the uninterrupted forecast (0 of 104 history variables at 18:00 and 24:00;
  0 of 95 common checkpoint variables).
- `continuity.txt`: the restart run equals the uninterrupted forecast (0 of 104 history variables at 24:00; the 24:00
  checkpoint's common variables equal the history).

## Effective-radii references (config_microp_re)

RGRE (ci/rgre/README.md) runs RGOV's set-up (x1.10242, RG's init, RGSST's package for 24 h, the restart every 12 h,
a restart run from 12:00 to 24:00) with only `config_microp_re = true` added (WSM6's effective radii in RRTMG LW and
SW). RGCPRE (ci/rgcpre/README.md) is RGCP24 (convection_permitting, the tables phase, steps 0-10, the 24 h forecast)
with the same one option (Thompson's radii); it has no restart phase. Same build asset:

| Tag | Case | Run | Runner CPU | Size | Archive SHA-256 |
| --- | --- | --- | --- | --- | --- |
| `mpas842-dbl-rgre-001` | RGRE (24 h, restart from 12:00) | 46482321982 | AMD EPYC 9V74 | 2753823206 B (2 parts) | `a80512300fcc068a5a25cd3c73c1ab81b3db1662fe06b2aa4d4ecd2e56a8a987` |
| `mpas842-dbl-rgre-002` | RGRE | 46480782006 | Intel (GenuineIntel) | 2753823295 B (2 parts) | `1d7dd78acd66a6677df08dda33cde3af07fc7d3213b3ff3b3b38885222ae74a6` |
| `mpas842-dbl-rgcpre-001` | RGCPRE (24 h) | 46480787991 | AMD EPYC 9V74 | 2483728819 B (2 parts) | `cbf8fd56aa7b433ff45b396a495a1a74a2761ad6a66feea59711b0ffbd707627` |
| `mpas842-dbl-rgcpre-002` | RGCPRE | 46484037991 | Intel (GenuineIntel) | 2483728966 B (2 parts) | `8a450266257562e2988992f674a906519b0f07bebd8ee00726c0ffdcac4adb06` |

- Each run's two trials were identical.
- rgre-001 = rgre-002 (`refcompare` run 46494662232): 292 files, 38 NetCDF, 0 differences.
- rgcpre-001 = rgcpre-002 (`refcompare` run 46494668957): 283 files, 32 NetCDF, 0 differences.
- RGRE's `continuity.txt`: the restart run equals the uninterrupted forecast (0 of 99 history variables at 24:00; the
  24:00 checkpoint's common variables equal the history).

RGCPRRE (ci/rgcpre/README.md) is RGCPRE's restart, as RGCPR is RGCP24's: RGCPRE's tables, init and 24 h forecast, then
`restart/` from the 12:10 checkpoint to 24:00 with `config_microp_re = true`, history and diagnostics at 15:10, 18:10
and 21:10 and the checkpoint at 24:00. Same build asset:

| Tag | Case | Run | Runner CPU | Size | Archive SHA-256 |
| --- | --- | --- | --- | --- | --- |
| `mpas842-dbl-rgcprre-001` | RGCPRRE | 46693922210 | AMD (AuthenticAMD) | 2352692123 B (2 parts) | `fd9d7aea3d83bff0667d91e51278902f5cbe3d764ddb0dad931a700362bc1de9` |
| `mpas842-dbl-rgcprre-002` | RGCPRRE | 46694505479 | Intel (GenuineIntel) | 2352692195 B (2 parts) | `d9a3ef174d6e2be859f390021f25e990cfecd2a2514470a07258e54a070226a9` |

- Each run's two trials were identical.
- rgcprre-001 = rgcprre-002 (`refcompare` run 46710393449): 320 files, 27 NetCDF, 0 differences.
- `continuity.txt`: as in RGCPR, the 24:00 checkpoint and the forecast's 24:00 history differ in 40 of the 92
  variables both hold.

RGCPTHA (ci/rgtha/README.md) is RGCP24 with `config_microp_scheme = 'mp_thompson_aerosols'`: the tables phase, steps
0-10, the 24 h forecast (history and diagnostics every 3 h, the restart at 12:10), then `restart/` from the 12:10
checkpoint to 24:00, history and diagnostics at 15:10, 18:10 and 21:10 and the checkpoint at 24:00. Same build asset:

| Tag | Case | Run | Runner CPU | Size | Archive SHA-256 |
| --- | --- | --- | --- | --- | --- |
| `mpas842-dbl-rgcptha-001` | RGCPTHA | 46836785485 | AMD EPYC 9V74 | 3248099537 B (2 parts) | `3dbc93c1b3a948f5c324d49aa6c999ee4657113314490cbb53bdda57e06c52ed` |
| `mpas842-dbl-rgcptha-002` | RGCPTHA | 46823729749 | Intel Xeon 6975P-C | 3248096293 B (2 parts) | `2365f38014137e3619dbf76082be336808ece85d34af10fd27b76d64ac56bd42` |

- Each run's two trials were identical.
- rgcptha-001 = rgcptha-002 in every output (`refcompare` run 46852886795): 360 files, 39 NetCDF; its 2 differences
  are recipe snapshot files only (`ci/rgkfsnd/README.md`, `ci/rgnm/README.md`), which main gained between the two
  dispatches (the first AMD dispatch, run 46823726167, got an Intel runner and ran nothing).
- `continuity.txt`: the 24:00 checkpoint and the forecast's 24:00 history differ in 43 of the 95 variables both hold.

RGCPKF, RGCPTDK, RGCPNTK, RGCPNMP, RGCPCFT and RGCPCAM (ci/rgcpsc/README.md) are RGCP24 with one scheme option each
(Kain-Fritsch, the original and the New Tiedtke convection, Noah-MP, the Thompson cloud fraction, the CAM radiation):
the tables phase, steps 0-10, the 24 h forecast (history and diagnostics every 3 h, the restart at 12:10; RGCPCAM at
12:00 and 24:00), then `restart/` from that checkpoint to 24:00. Same build asset:

| Tag | Case | Run | Runner CPU | Size | Archive SHA-256 |
| --- | --- | --- | --- | --- | --- |
| `mpas842-dbl-rgcpcam-001` | RGCPCAM | 46937783246 | AMD EPYC 9V74 | 3420342327 B (2 parts) | `7536089c6717d378c66f83f57b96c05fb36c739884ab0678a2410820fec70172` |
| `mpas842-dbl-rgcpcam-002` | RGCPCAM | 46935277666 | Intel Xeon 6975P-C | 3420342484 B (2 parts) | `f32c9f7b1679368239bbdaedb9223e01acc39c6c6fca6aabe77f85571ccf27f7` |
| `mpas842-dbl-rgcpcft-001` | RGCPCFT | 46935336187 | AMD EPYC 7763 | 3054490407 B (2 parts) | `135d7e4662df1dc0deae400a2b27dfc175747d56b9c45fddd4e995ca22c5fdf6` |
| `mpas842-dbl-rgcpcft-002` | RGCPCFT | 46936407284 | Intel Xeon 6975P-C | 3054490433 B (2 parts) | `96512d8362c3c990f752c1a2913b13458947274c7e56b629434604317a1a0f8b` |
| `mpas842-dbl-rgcpkf-001` | RGCPKF | 46935294249 | AMD EPYC 7763 | 3049417944 B (2 parts) | `99be0a7c674c7e75db901d6a57a8e95875f410d86409a9fd63922dcc3789f9a1` |
| `mpas842-dbl-rgcpkf-002` | RGCPKF | 46936387070 | Intel Xeon Platinum 8573C | 3049418056 B (2 parts) | `48568d7f2ecae8e561a352d893549011b093f426441c249db63ac929849be5dc` |
| `mpas842-dbl-rgcpnmp-001` | RGCPNMP | 46935318920 | AMD EPYC 9V74 | 3052451622 B (2 parts) | `2ea207a3014fdc7b008f438da3fabaa8db3df59682d659747396544934a32469` |
| `mpas842-dbl-rgcpnmp-002` | RGCPNMP | 46935620909 | Intel Xeon Platinum 8573C | 3052451536 B (2 parts) | `730b58682600a83f121c4a59f53976abea9ec1ae8ffef96cdb864616d0b484bc` |
| `mpas842-dbl-rgcpntk-001` | RGCPNTK | 46935614365 | AMD EPYC 9V45 | 3055839722 B (2 parts) | `b26186f5605da2bbb4c011d1417c15104fc814ede60e1db53198437ffd28218e` |
| `mpas842-dbl-rgcpntk-002` | RGCPNTK | 46939025366 | Intel Xeon Platinum 8573C | 3055839449 B (2 parts) | `fec1fb8dce5294eb4a857cf7607612fd063895111c20d316ad14c0dcd5130bd8` |
| `mpas842-dbl-rgcptdk-001` | RGCPTDK | 46935260733 | AMD EPYC 9V74 | 3050614859 B (2 parts) | `a735af19a1f0364fe4a1c510da60d6664e39a8a700cbd431621b62b696398e1f` |
| `mpas842-dbl-rgcptdk-002` | RGCPTDK | 46935607281 | Intel Xeon Platinum 8573C | 3050615165 B (2 parts) | `51ab61f011b1e46d5b77f12f910962f1ad21b871d85f97d466af7022fa014b85` |

- Each run's two trials were identical.
- -001 = -002 in every output (`refcompare`): RGCPKF 46957512502, RGCPTDK 46957528491, RGCPNTK 46959750198, RGCPNMP 46957544560, RGCPCFT 46957558456:
  370 files (39 NetCDF) each; RGCPCAM 46957576401: 373 files (42 NetCDF); 0 differences in each.
- `continuity.txt`: the 24:00 checkpoint and the forecast's 24:00 history differ in 40 of the 92 variables both hold
  (as RGCPR) in the five cases restarted at 12:10; RGCPCAM's restart run from 12:00 continues its forecast bit for bit
  (every history and the checkpoint the same).

RGCPYSU, RGCPYSO and RGMYNN (ci/rgpbl/README.md) are the PBL / surface-layer pairs no suite runs: RGCP24
(`convection_permitting`) with `config_pbl_scheme = 'bl_ysu'` and `config_sfclayer_scheme = 'sf_monin_obukhov_rev'`
(RGCPYSU) or `'sf_monin_obukhov'` (RGCPYSO), and RG24 (`mesoscale_reference`) with `config_pbl_scheme = 'bl_mynn'`
(RGMYNN; MPAS runs the MYNN surface layer with it): steps 0-10, the 24 h forecast (history and diagnostics every 3 h,
the restart at 12:10), then `restart/` from that checkpoint to 24:00. Same build asset:

| Tag | Case | Run | Runner CPU | Size | Archive SHA-256 |
| --- | --- | --- | --- | --- | --- |
| `mpas842-dbl-rgcpysu-001` | RGCPYSU | 47220669148 | AMD EPYC 9V74 | 2995601913 B (2 parts) | `2789f61b6bbfa34b03fbd33779de1e769ecdf275028c99c613e2d1d0443ff60d` |
| `mpas842-dbl-rgcpysu-002` | RGCPYSU | 47224915709 | Intel Xeon 6973P-C | 2995603065 B (2 parts) | `31f76d6e8d1cf46b3953a8ed71037c2fcff120d01b0a62f17b7d0acd300a8a19` |
| `mpas842-dbl-rgcpyso-001` | RGCPYSO | 47222230505 | AMD EPYC 7763 | 2995613133 B (2 parts) | `dd43ed478cd62f8466c26c734ab81500dd2fb908db4fde47feaf7f6ad8ea83d1` |
| `mpas842-dbl-rgcpyso-002` | RGCPYSO | 47222225578 | Intel Xeon 6975P-C | 2995613287 B (2 parts) | `4cf8e1170ab38265154da607b1ccb9db1671f588e58b4082891c3d9f5f6b6249` |
| `mpas842-dbl-rgmynn-001` | RGMYNN | 47220691359 | AMD EPYC 9V74 | 2786861673 B (2 parts) | `7a03fbe1253f3ff171b8e53451f7872fa79f062220c16c6ddc813e4ff1a62ebd` |
| `mpas842-dbl-rgmynn-002` | RGMYNN | 47220696937 | Intel Xeon 6975P-C | 2786861738 B (2 parts) | `2425d6aa3e79174fedce67911053e0befb3c19d6ce2d6ae72a52a983f293179c` |

- Each run's two trials were identical.
- -001 = -002 in every output (`refcompare`): RGCPYSO 47236290103 (372 files, 39 NetCDF), RGMYNN 47236295524 (366
  files, 39 NetCDF): 0 differences; RGCPYSU 47237983766 (372 files, 39 NetCDF): its 1 difference is a recipe snapshot
  file only (`ci/rgoffsw/README.md`, which main gained between the two dispatches).

## Clock reference (leap year, config_stop_time, config_start_time = 'file')

RGLY (ci/rgly/README.md) runs RG's package (x1.10242, mesoscale_reference) from 2024-02-28_18:00:00 on RG's analysis
staged as `FILE:2024-02-28_18`: a 24 h forecast that ends by `config_stop_time` (`config_run_duration = 'none'`)
across February 29, with history and diagnostics every 3 h and the restart at 06:10 on February 29, then a restart
run whose start time is read from the forecast's `restart_timestamp` (`config_start_time = 'file'`) with
`config_run_duration = '0_21:00:00'` and the matching `config_stop_time`, to 2024-03-01_03:10 (history and diagnostics
every 3 h, the checkpoint at 18:00). No steps phase. Same build asset:

| Tag | Case | Run | Runner CPU | Size | Archive SHA-256 |
| --- | --- | --- | --- | --- | --- |
| `mpas842-dbl-rgly-001` | RGLY (24 h to the stop time, restart from 'file' 06:10 to March 1 03:10) | 46720753543 | AMD EPYC 9V74 | 2415170743 B (2 parts) | `5c2b09561965e1aacdc89e0fa796568f6e407e8d9bf2eda925404afdc9281be3` |
| `mpas842-dbl-rgly-002` | RGLY | 46720759586 | Intel Xeon 6975P-C | 2415170633 B (2 parts) | `dc93125484a50d1bdbd623fa8ccd6baf621c65cdbb8335fd55f87133b7752dd7` |

- Each run's two trials were identical.
- rgly-001 = rgly-002 (`refcompare` run 46735165011): 333 files, 35 NetCDF, 0 differences.
- RGLY's `continuity.txt`: the restart run's 18:00 checkpoint differs from the forecast's 18:00 history in 39 of 90
  common variables (MPAS behaviour: the restart's alarms start again at 06:10).

## Year-end references (ci/rgye, ci/rgsstye, ci/rgovlelye)

RG's package started on 2024-12-30_00:00:00 (day 365 of a leap year) from RG's analysis staged as
`FILE:2024-12-30_00`, across December 31 (day 366) into January 1 2025 (ci/rgye/README.md): RGYE
(`mesoscale_reference`), RGCPYE (`convection_permitting`), RGCPNMPYE (RGCPYE with Noah-MP) and RGCAMYE (RGYE with the
CAM radiation): steps 0-10, a 49 h forecast (history every 7 h, the restart at 2024-12-31_18:00) and the restart run
to 49:00 across the year end. RGSSTYE (ci/rgsstye/README.md): RGSST's package with `config_dt = 595` s for 2_00:15:40,
whose step at 2024-12-31_23:55:50 takes the deep-soil update's end-of-year branch, RGSST's surface files staged from
2024-12-30_00, the restart run from 2024-12-31_00:17:45. RGOVLELYE (ci/rgovlelye/README.md): RGOVLEL from
2025-01-01_00:00:00 (the decorrelation length's `juldat <= 181`), steps and a 6 h forecast. Double and single
flavours, the -001 releases on Intel and the -002 on AMD runners (`cpu_vendor`); the same build assets:

| Tag | Case | Run | Runner CPU | Size | Archive SHA-256 |
| --- | --- | --- | --- | --- | --- |
| `mpas842-dbl-rgye-001` | RGYE | 49378784315 | Intel | 2548819668 B | `fdc426da97fe0f5449ba6c64fd2e69e80e2aa12e2970f84f8f5f430a9bfa8677` |
| `mpas842-dbl-rgye-002` | RGYE | 49406455759 | AMD | 2548819659 B | `11f55e37d128a249a00341d4de4b73d2cd58e78d3a8aa22129faf315230cfe70` |
| `mpas842-sgl-rgye-001` | RGYE | 49382058623 | Intel | 1340107794 B | `bb96f85f9156c451cd9eed226810356069795c460b80021a0edde6dfeb37d3df` |
| `mpas842-sgl-rgye-002` | RGYE | 49408763374 | AMD | 1340107879 B | `27cc8f0af7ef57e3e31f50697ebcf3e255935567394b69ea2a2efb5fcd8df3a1` |
| `mpas842-dbl-rgcpye-001` | RGCPYE | 49378801457 | Intel | 2852508757 B | `a41b7be8858119021f2f542eada21d494dfd18c5091affd0b0f0258359ffb48e` |
| `mpas842-dbl-rgcpye-002` | RGCPYE | 49414506506 | AMD | 2852508744 B | `0664b8950aa8e6bacdb0ae0804ac31cd8b7e13ee003b881950f0577a7ec3d0df` |
| `mpas842-sgl-rgcpye-001` | RGCPYE | 49378900359 | Intel | 1605519336 B | `393ca0d51f07cdb666de6d4ac10b9b82109832b09ada026081680f34553c56e4` |
| `mpas842-sgl-rgcpye-002` | RGCPYE | 49406579941 | AMD | 1605519476 B | `8f634e5c0c90a738681580d0a190f63642d0b8d3ad5d0dc30fc25ea7ef01ddcc` |
| `mpas842-dbl-rgcpnmpye-001` | RGCPNMPYE | 49382026210 | Intel | 2854304771 B | `33d3aececb538bce713495890bc3d38e2dad122e311019d92e79c725818395c6` |
| `mpas842-dbl-rgcpnmpye-002` | RGCPNMPYE | 49411720391 | AMD | 2854304746 B | `a760b6130cb1524c4f8be7a98069bbd4b85b1db7d36cef1485f9d3f8bf56838a` |
| `mpas842-sgl-rgcpnmpye-001` | RGCPNMPYE | 49378918370 | Intel | 1604353642 B | `bdcf3bd83c77374e8d78f441683a68489476f9c32e77b77f5f0928cbf83aaaac` |
| `mpas842-sgl-rgcpnmpye-002` | RGCPNMPYE | 49406596540 | AMD | 1604353719 B | `8418ff4766f81dd9eb8f5ebb459035d619f7c494864b371f1ebf1d266ee3bd97` |
| `mpas842-dbl-rgcamye-001` | RGCAMYE | 49380073882 | Intel | 2539187079 B | `5f2190bae55fef709dc4a041b0dc6b65a6096b0940fedcc74ae6b731e78c8dd1` |
| `mpas842-dbl-rgcamye-002` | RGCAMYE | 49416357559 | AMD | 2539187028 B | `bfae6bf6582caa4d556e4ab5032ac54c93bcd1866f3677191366188a0adadfbe` |
| `mpas842-sgl-rgcamye-001` | RGCAMYE | 49380128636 | Intel | 1336115780 B | `0b25d4cafd1ef431c2a58bbeb9124acf05b2f5e9df1a6d014818b88a10000c6a` |
| `mpas842-sgl-rgcamye-002` | RGCAMYE | 49406613553 | AMD | 1336115692 B | `806aeea44648b5fc649dd5569da64852b3c98962bbd4da01e961830db39cb098` |
| `mpas842-dbl-rgsstye-001` | RGSSTYE | 49382041450 | Intel | 2668624785 B | `117ba6e4573e8df658b76a1b7b850ee1c8e25e8c8e3f1cce08dc266659445f1d` |
| `mpas842-dbl-rgsstye-002` | RGSSTYE | 49414534832 | AMD | 2668624651 B | `67f30baf65f01fa6d17daea6e54dc46a8b12460ece1c103ba8f0efda663b0a14` |
| `mpas842-sgl-rgsstye-001` | RGSSTYE | 49378950510 | Intel | 1397972521 B | `0c6ccbfcea017e93dae1fede87acf177d28ebf81b3b38b241245d5fe6621fd7f` |
| `mpas842-sgl-rgsstye-002` | RGSSTYE | 49406631732 | AMD | 1397972140 B | `01c4f3d3eae937feaeaf2e2935faf498029182ba106dfa1996904d6eb33d4b62` |
| `mpas842-dbl-rgovlelye-001` | RGOVLELYE | 49378867657 | Intel | 1644649778 B | `f8652226d9d114b17b8d8fc8572e440d9876dae402b07192c2eed321327538dc` |
| `mpas842-dbl-rgovlelye-002` | RGOVLELYE | 49406548749 | AMD | 1644649820 B | `39deed36c165f33e63dc95cdb77462ac441e64e5e75854a99e6572d4b6a1f653` |
| `mpas842-sgl-rgovlelye-001` | RGOVLELYE | 49378971532 | Intel | 922760625 B | `27ffc40d912cd5af49f996cfc4733c856903d46df7804cefc8358741d5d2692d` |

- Each run's two trials were identical.
- mpas842-dbl-rgcamye-001 = mpas842-dbl-rgcamye-002 (`refcompare` run 49431981022): 424 files compared (42 NetCDF), 0 differences.
- mpas842-dbl-rgcpnmpye-001 = mpas842-dbl-rgcpnmpye-002 (`refcompare` run 49436579057): 429 files compared (42 NetCDF), 0 differences.
- mpas842-dbl-rgcpye-001 = mpas842-dbl-rgcpye-002 (`refcompare` run 49438810026): 429 files compared (42 NetCDF), 0 differences.
- mpas842-dbl-rgovlelye-001 = mpas842-dbl-rgovlelye-002 (`refcompare` run 49418236272): 394 files compared (20 NetCDF), 0 differences.
- mpas842-dbl-rgsstye-001 = mpas842-dbl-rgsstye-002 (`refcompare` run 49434295310): 434 files compared (48 NetCDF), 0 differences.
- mpas842-dbl-rgye-001 = mpas842-dbl-rgye-002 (`refcompare` run 49423270070): 424 files compared (42 NetCDF), 0 differences.
- mpas842-sgl-rgcamye-001 = mpas842-sgl-rgcamye-002 (`refcompare` run 49415714946): 424 files compared (42 NetCDF), 0 differences.
- mpas842-sgl-rgcpnmpye-001 = mpas842-sgl-rgcpnmpye-002 (`refcompare` run 49419948649): 429 files compared (42 NetCDF), 0 differences.
- mpas842-sgl-rgcpye-001 = mpas842-sgl-rgcpye-002 (`refcompare` run 49423275660): 429 files compared (42 NetCDF), 0 differences.
- mpas842-sgl-rgsstye-001 = mpas842-sgl-rgsstye-002 (`refcompare` run 49424090147): 434 files compared (48 NetCDF), 0 differences.
- mpas842-sgl-rgye-001 = mpas842-sgl-rgye-002 (`refcompare` run 49418243129): 424 files compared (42 NetCDF), 0 differences.
- `mpas842-sgl-rgovlelye-001` has no AMD twin: the FP32 build refuses the latitude-varying decorrelation length.

## The override sets with convection_permitting

RGCPSST, RGCPOV and RGCPOFF (ci/rgcpsst/README.md, ci/rgcpov/README.md, ci/rgcpoff/README.md) are RGSST, RGOV and
RGOFF with `config_physics_suite = 'convection_permitting'` and the tables phase, on the same packages, phases and
restart runs; RGCPOFF leaves out `config_ysu_pblmix`, which only YSU reads. Same build asset:

| Tag | Case | Run | Runner CPU | Size | Archive SHA-256 |
| --- | --- | --- | --- | --- | --- |
| `mpas842-dbl-rgcpsst-001` | RGCPSST (48 h, restart from 24:00) | 46528088659 | AMD | 3893977599 B (2 parts) | `e6b0082d2ac95aebc689367153581be86b74213118c3dc105372aee79dd6ead6` |
| `mpas842-dbl-rgcpsst-002` | RGCPSST | 46526731760 | Intel | 3893977768 B (2 parts) | `9e1d599349edbe8951b203d8d60dbeeee247009907287f2dfb1b83b803af970b` |
| `mpas842-dbl-rgcpov-001` | RGCPOV (24 h, restart from 12:00) | 46513757301 | AMD | 3097724782 B (2 parts) | `6837257fcedf0e5b6569a7222ef3c0d9326c429c22c707004c017fad81493c8b` |
| `mpas842-dbl-rgcpov-002` | RGCPOV | 46513764941 | Intel | 3097724857 B (2 parts) | `2b5687ea83fd91faeff1259f1cb2c3300351aba0c68e1737b418497d555c537a` |
| `mpas842-dbl-rgcpoff-001` | RGCPOFF (24 h, restart from 12:00) | 46513772179 | AMD | 3065289462 B (2 parts) | `d04fa95aff4b74d5f815f2c1cea5eb1c64e77aa67ce62740fdaa868d8965fa5e` |
| `mpas842-dbl-rgcpoff-002` | RGCPOFF | 46513779192 | Intel | 3065201742 B (2 parts) | `ff4068bc5b95f7ea564f744af885be14382057b0a7124d4c97e3f6dae9f999ea` |

- Each run's two trials were identical.
- rgcpsst-001 = rgcpsst-002 (`refcompare` run 46551675785): 351 files, 59 NetCDF, 0 differences.
- rgcpov-001 = rgcpov-002 (`refcompare` run 46528778641): 326 files, 38 NetCDF, 0 differences.
- rgcpoff-001 = rgcpoff-002 (`refcompare` run 46526141088): 326 files, 38 NetCDF, 0 differences.
- `continuity.txt`: RGCPSST's and RGCPOFF's restart runs equal their uninterrupted forecasts (0 of 101 and 0 of 98
  history variables); RGCPOV's does not, because its 50-min bucket alarm starts again at 12:00, as in RGOV.

## Soundings reference (config_sounding_interval)

RGSND (ci/rgsnd/README.md) runs RG24's package (x1.10242, mesoscale_reference, 24 h, history and diagnostics every
3 h, restart at 12:10) with `config_sounding_interval = '01:00:00'` and the eleven stations of
`ci/rgsnd/sounding_locations.txt` copied into the forecast's run directory; the forecast writes 275 `.snd` files
(each station at 00:00, 01:00, ..., 24:00). No steps phase. Same build asset:

| Tag | Case | Run | Runner CPU | Size | Archive SHA-256 |
| --- | --- | --- | --- | --- | --- |
| `mpas842-dbl-rgsnd-001` | RGSND (24 h, soundings every hour) | 46743713644 | AMD (AuthenticAMD) | 1506965052 B (1 part) | `d2076c28920f583e8f79391b1651cbfb811b620393c4ec5312affcfa957b5b0b` |
| `mpas842-dbl-rgsnd-002` | RGSND | 46736781578 | Intel (GenuineIntel) | 1506965108 B (1 part) | `b2f8b312b2aa444474d46d1d8a092cd6ec7911650c75fb2550f35984fbacadbf` |

- Each run's two trials were identical (20 NetCDF files and the text files, the sounding files included).
- rgsnd-001 = rgsnd-002 (`refcompare` run 46752027596): 589 files, 20 NetCDF, 0 differences.

RGCPSND runs RGCP24's package (`convection_permitting`, the tables phase) and RGKFSND RGKF's package
(`config_convection_scheme = 'cu_kain_fritsch'`, the generated streams; `ci/rgkfsnd/README.md`), each with RGSND's
interval and stations; each forecast writes the same 275 `.snd` files. No steps phase. Same build asset:

| Tag | Case | Run | Runner CPU | Size | Archive SHA-256 |
| --- | --- | --- | --- | --- | --- |
| `mpas842-dbl-rgcpsnd-001` | RGCPSND (24 h, soundings every hour) | 46826868974 | AMD EPYC 9V45 | 1779204230 B (1 part) | `c92a4250c8d61d46dcae9128bcdec3ec73e633d3c5b432f1e4454a7eacb17bc7` |
| `mpas842-dbl-rgcpsnd-002` | RGCPSND | 46836245578 | Intel Xeon 6975P-C | 1779204795 B (1 part) | `18e9ec6e8226bd0c04ffec97fa53d71281a29522b58a886bc5f728a074ff2ff0` |
| `mpas842-dbl-rgkfsnd-001` | RGKFSND (24 h, soundings every hour) | 46827057403 | AMD EPYC 7763 | 1415161706 B (1 part) | `b42097b6e5b43777e7fdafabe2fb50a1b0a597ab46b922f151a2f2e889db0ee6` |
| `mpas842-dbl-rgkfsnd-002` | RGKFSND | 46827061765 | Intel Xeon 6975P-C | 1415161750 B (1 part) | `046ec80d0c3a8dc5d02357be55ab4db7610878ce2033fa2fec94a1fc71c8efb5` |

- rgcpsnd-001 = rgcpsnd-002 in every output (`refcompare` run 46845665423): 604 files, 20 NetCDF; its one
  difference is `recipe/ci/rgkfsnd/README.md`, which main gained between the two dispatches (rgcpsnd-002's recipe
  snapshot has it). (rgcpsnd-002's first dispatch, 46826872911, drew an AMD runner and ran nothing.)
- rgkfsnd-001 = rgkfsnd-002 (`refcompare` run 46840796699): 596 files, 17 NetCDF, 0 differences.

## Incremental analysis update reference (config_IAU_option = 'on')

RGIAU (ci/rgiau/README.md) runs RG's package (x1.10242, mesoscale_reference) with `config_IAU_option = 'on'` and the
default 6 h window. An iau phase runs init_atmosphere on the 06 UTC GFS file of RGL's inputs; the increment file
`iau/x1.10242.AmB.2026-10-12_00.00.00.nc` is 0.25 times the difference of the two initial states. Steps 0-10, a 12 h
forecast (history and diagnostics every 3 h, the restart every 3:10) and the restart phase from the 03:10
checkpoint (inside the window) to 12:00. Same build asset:

| Tag | Case | Run | Runner CPU | Size | Archive SHA-256 |
| --- | --- | --- | --- | --- | --- |
| `mpas842-dbl-rgiau-001` | RGIAU (12 h, IAU on, restart from 03:10) | 46761062711 | AMD (AuthenticAMD) | 2917129704 B (2 parts) | `b1c82cadeb7db907cc9df97b0fd5f86f8a7544370a6c6ec03f3a563a4b6373bc` |
| `mpas842-dbl-rgiau-002` | RGIAU | 46761070009 | Intel (GenuineIntel) | 2917129789 B (2 parts) | `62fa11513cc207815edde19b56e0a265c1e9176fd349b1ca1498f7561bb3b2d7` |

- Each run's two trials were identical (33 NetCDF files, the iau phase's init and increment file included).
- rgiau-001 = rgiau-002 (`refcompare` run 46768934301): 344 files, 33 NetCDF, 0 differences.
- `continuity.txt`: the restart run's 12:00 checkpoint differs from the forecast's 12:00 history in 38 of 90 common
  variables: MPAS's step counter starts again at 1 in the restart run, which adds the increments for another 6 h.

## Ocean mixed layer reference (config_oml1d = true)

RGOML (ci/rgoml/README.md) is RG24 with `config_oml1d = true` (MPAS's 1-d ocean mixed layer; `config_oml_hml0`,
`config_oml_gamma` and `config_oml_relaxation_time` at their Registry defaults): the init, steps 0-10, the 24 h
forecast, then `restart/` from its 12:10 checkpoint to 24:00 with history and diagnostics at 15:10, 18:10 and 21:10 and
the checkpoint at 24:00, as RGR24 is to RG24. Same build asset:

| Tag | Case | Run | Runner CPU | Size | Archive SHA-256 |
| --- | --- | --- | --- | --- | --- |
| `mpas842-dbl-rgoml-001` | RGOML (24 h, restart from 12:10) | 46758506016 | AMD EPYC 9V74 | 2748605963 B (2 parts) | `25d36f801dce7abebc68e139c3673b8efcd9ed1bc82decc855bedd33b5058a68` |
| `mpas842-dbl-rgoml-002` | RGOML | 46758981085 | Intel (GenuineIntel) | 2748606159 B (2 parts) | `0830370fa70f85e3b2b98d639829feba3ba3f4c2ddafa0c8e2d4e5ae8fdc11fb` |

- Each run's two trials were identical.
- rgoml-001 = rgoml-002 (`refcompare` run 46771375565): 346 files, 39 NetCDF, 0 differences.
- The mixed layer is active: in the 12:10 checkpoint `h_oml` spans 30-76.6 m on the water cells and `sst` equals
  `t_oml` there.
- `continuity.txt`: the 24:00 checkpoint and the forecast's 24:00 history differ in 39 of 90 common variables, as
  RGR24's 12:10 restart does (MPAS restarts its physics alarms at the checkpoint).

## CAM radiation reference (config_radt_lw_scheme = 'cam_lw', config_radt_sw_scheme = 'cam_sw')

RGCAM (ci/rgcam/README.md) is RG24 with MPAS's CAM longwave and shortwave radiation (`config_radt_lw_scheme =
'cam_lw'`, `config_radt_sw_scheme = 'cam_sw'`; `CAM_ABS_DATA.DBL` and `CAM_AEROPT_DATA.DBL` from the build's tables):
the init, steps 0-10, the 24 h forecast with history and diagnostics every 3 h and the restart at 12:00 and 24:00, then
`restart/` from the 12:00 checkpoint to 24:00 with history and diagnostics every 3 h and the checkpoint at 24:00.
Same build asset:

| Tag | Case | Run | Runner CPU | Size | Archive SHA-256 |
| --- | --- | --- | --- | --- | --- |
| `mpas842-dbl-rgcam-001` | RGCAM (24 h, restart from 12:00) | 46765613578 | AMD EPYC 7763 | 3075219936 B (2 parts) | `1f9b491a68712880526a4f26a95ce11a7d0c396d05c01e1e008cb5a1bbb075ca` |
| `mpas842-dbl-rgcam-002` | RGCAM | 46759119175 | Intel Xeon 6975P-C | 3075216579 B (2 parts) | `9df10dd9865fa3a6a84373c32494e2bea5b02a6c5aa8cadf8d4d76257c4142e0` |

- Each run's two trials were identical.
- rgcam-001 = rgcam-002 in every output (`refcompare` run 46777103159): 351 files, 42 NetCDF; its one difference is
  `recipe/ci/rgiau/README.md`, which main gained between the two dispatches (rgcam-001's recipe snapshot has it).
- The CAM absorptivities `abstot`, `absnxt`, `emstot` are not in the restart stream: the restart run recomputes them
  at its first step (its CAM alarm rings at the restart time). `continuity.txt`: the restart run equals the
  uninterrupted forecast (0 of 99 history variables at 15:00, 18:00, 21:00 and 24:00; the 24:00 checkpoint's 90 common
  variables equal the history).

## LES references (config_les_model)

SCLES and SCTKE (ci/scles/README.md) run SC's package (the supercell, Kessler, no physics suite) with
`config_les_model = '3d_smagorinsky'` (SCLES) and with `'prognostic_1.5_order'`, `config_les_surface = 'specified'`,
the surface heat and moisture fluxes, the drag coefficient and `config_mix_scalars = true` (SCTKE): SC's init, steps
0-10 and the 60 min forecast (output at 00:30 and 01:00, checkpoint at 00:30:03), `tke` among the scalars. Same build
asset:

| Tag | Case | Run | Runner CPU | Size | Archive SHA-256 |
| --- | --- | --- | --- | --- | --- |
| `mpas842-dbl-scles-001` | SCLES (60 min) | 46782395882 | AMD (AuthenticAMD) | 534095205 B (1 part) | `e21d86c1f3220f0eba34da1b490d30c15673e5c2a18a4b75c70b58837b3cd537` |
| `mpas842-dbl-scles-002` | SCLES | 46784003628 | Intel (GenuineIntel) | 534094896 B (1 part) | `5b0a5611ab9363a101e9aebaae2840083ad9fde261919e8e3dbe65d9bba59158` |
| `mpas842-dbl-sctke-001` | SCTKE (60 min) | 46786514833 | AMD (AuthenticAMD) | 543335305 B (1 part) | `4e8363813b913bad3cd871f338d9bfcfec0db9cccb7ff116bad7318fa0e7efbf` |
| `mpas842-dbl-sctke-002` | SCTKE | 46782408226 | Intel (GenuineIntel) | 543335393 B (1 part) | `5024676748c635207c5fd8244f347e4d2f0058d978f3399698463c458fabebb5` |

- Each run's two trials were identical.
- scles-001 = scles-002 (`refcompare` run 46799223786) and sctke-001 = sctke-002 (`refcompare` run 46802294152):
  310 files, 15 NetCDF, 0 differences each.

## MYNN option references (config_mynn_*, convection_permitting)

RGMYL, RGMYP, RGMYM, RGMYB, RGMYC, RGMYD and RGMYT (ci/rgmy/README.md) are RGCP24's package with sets of the MYNN PBL
options: the tables phase, the init, steps 0-10 and a 6 h forecast (RGMYL: 2 h) whose history also writes the MYNN
fields of diag_physics and the TKE budget; RGMYT also the restart phase from its 03:10 checkpoint to 06:00. Same
build asset:

| Tag | Case | Run | Runner CPU | Size | Archive SHA-256 |
| --- | --- | --- | --- | --- | --- |
| `mpas842-dbl-rgmyl-001` | RGMYL (closure 3.0; 2 h) | 46813437117 | AMD (AuthenticAMD) | 1930642764 B (1 part) | `2879bd6031c8267b520626bdfa9aec65b27762362d5c82e60b304918d7ee3e5f` |
| `mpas842-dbl-rgmyl-002` | RGMYL (closure 3.0; 2 h) | 46813440779 | Intel (GenuineIntel) | 1930642859 B (1 part) | `54ab1ba30c94b53849c494d15f5d13e15fd9f469359aeddb37a0ca71011dd575` |
| `mpas842-dbl-rgmyp-001` | RGMYP (cloudpdf 0, scaleaware 0, dheat_opt 0, mixscalars 0; 6 h) | 46812978486 | AMD (AuthenticAMD) | 1960268103 B (1 part) | `c7cfad99df13fbc5a0016817a25e665ce167fb8671fd123e7ca3abf2de519fe6` |
| `mpas842-dbl-rgmyp-002` | RGMYP (cloudpdf 0, scaleaware 0, dheat_opt 0, mixscalars 0; 6 h) | 46811792531 | Intel (GenuineIntel) | 1960268191 B (1 part) | `1ffa852a448ae3929e4925b78a244de78ec2deed11fd9dfe54442bc3a2edd45c` |
| `mpas842-dbl-rgmym-001` | RGMYM (mixlength 0, stfunc 0; 6 h) | 46811796018 | AMD (AuthenticAMD) | 1963714192 B (1 part) | `cfa3d2b03faf48eb75ac2a891ee50e7690b4501832fd081a24c5ef2946fa9859` |
| `mpas842-dbl-rgmym-002` | RGMYM (mixlength 0, stfunc 0; 6 h) | 46811330388 | Intel (GenuineIntel) | 1963714186 B (1 part) | `f23d041652bd1a75b78f64cb56fcf436b38f8b153e39756ee3815d8bfce78361` |
| `mpas842-dbl-rgmyb-001` | RGMYB (cloudpdf 1, mixlength 1, topdown, edmf_mom, edmf_tke, edmf_output, mixqt, tkebudget; 6 h) | 46810220806 | AMD (AuthenticAMD) | 2001314688 B (2 parts) | `efefb72e0e22d43ca1e67397ccf315c3b0bc07a102e1f05118d6bd5dd5c3156b` |
| `mpas842-dbl-rgmyb-002` | RGMYB (cloudpdf 1, mixlength 1, topdown, edmf_mom, edmf_tke, edmf_output, mixqt, tkebudget; 6 h) | 46810754501 | Intel (GenuineIntel) | 2001314727 B (2 parts) | `b043861a158241f968b99764f818789b5cd6669fc5f234cc59dc4b5632c6826d` |
| `mpas842-dbl-rgmyc-001` | RGMYC (edmf 0, mixclouds 0; 6 h) | 46809316775 | AMD (AuthenticAMD) | 1943558730 B (1 part) | `4e0435a61c3b9307e12ef64521f7c88fd3b207b2fdbec7dfefcc91e66c7c5125` |
| `mpas842-dbl-rgmyc-002` | RGMYC (edmf 0, mixclouds 0; 6 h) | 46809322986 | Intel (GenuineIntel) | 1943558884 B (1 part) | `7d412903ede21f7415b5346cfebb2435a6af76a03566190032361482dd2c2982` |
| `mpas842-dbl-rgmyd-001` | RGMYD (edmf_dd; 6 h) | 46810728060 | AMD (AuthenticAMD) | 1959479449 B (1 part) | `26c96c3375bfa32523400f04a255043ce82793ddfaf92b8001dcdeac312b21cf` |
| `mpas842-dbl-rgmyd-002` | RGMYD (edmf_dd; 6 h) | 46810729117 | Intel (GenuineIntel) | 1959479519 B (1 part) | `382dd4821ed78053d6c3b201655d09e133bbe49bf593c47d88d66297ec155892` |
| `mpas842-dbl-rgmyt-001` | RGMYT (tkeadvect; 6 h, restart from 03:10) | 46809329147 | AMD (AuthenticAMD) | 2286624855 B (2 parts) | `d2d3dfaf9582c4cbcd61dabdacfa41db59e996b1a283212b9c7db1968672bcb8` |
| `mpas842-dbl-rgmyt-002` | RGMYT (tkeadvect; 6 h, restart from 03:10) | 46809335412 | Intel (GenuineIntel) | 2286624875 B (2 parts) | `fdbc21b2fbd1524e1f723c36c491188054acfc6dd31366d60e0976441baa5ad8` |

- Each run's two trials were identical.
- rgmyl-001 = rgmyl-002 (`refcompare` run 46816646937): 329 files, 18 NetCDF, 0 differences.
- rgmyp-001 = rgmyp-002 (`refcompare` run 46816430654): 331 files, 20 NetCDF, 0 differences.
- rgmym-001 = rgmym-002 (`refcompare` run 46815504995): 331 files, 20 NetCDF, 0 differences.
- rgmyb-001 = rgmyb-002 (`refcompare` run 46813796854): 331 files, 20 NetCDF, 0 differences.
- rgmyc-001 = rgmyc-002 (`refcompare` run 46813151960): 331 files, 20 NetCDF, 0 differences.
- rgmyd-001 = rgmyd-002 (`refcompare` run 46814581173): 331 files, 20 NetCDF, 0 differences.
- rgmyt-001 = rgmyt-002 (`refcompare` run 46813442973): 342 files, 23 NetCDF, 0 differences.
- RGMYA (all of RGMYL's, RGMYP's and RGMYM's options together, run 46809292760) and RGMYL with the TKE budget and a 6 h
  forecast (run 46811315016) have no release: MPAS's own forecast stopped near 03:00 (pressure(1) < pressure(2) in
  MPAS_to_phys, then SIGSEGV in sf_mynn).
- RGMYD: DDMF_JPL's stratocumulus branch runs from the first step (57067 `qstar=` lines in rgmyd-002's forecast
  output); it starts condensation_edmf from QCn before QCn is set, yet both trials and both vendors agree.
- RGMYT's `continuity.txt`: the 06:00 checkpoint and the forecast's 06:00 history differ in 48 of 113 common variables.

## Single physics options on RG24's package (cloud overlap, microphysics top, n_microp, greenness)

The single-option cases (`OPTION_CASES`; ci/rgovl/README.md, ci/rgmpg/README.md) are RG24 with one option of
`&physics` changed: the RRTMG cloud overlap 'none', 'random', 'maximum', 'exponential_random' (RGOVLN, RGOVLR,
RGOVLM, RGOVLX) and 'exponential' (RGOVLE), the two exponential overlaps with `config_radt_cld_dcorrlen =
'latitude_varying'` (RGOVLEL, RGOVLXL), `config_microphysics_top = 15000.0` (RGMPT), `config_n_microp = 3` (RGNMIC):
the init, steps 0-10 and a 6 h forecast each; `config_greeness_update = '05:00:00'` (RGGRN): steps 0-10, a 30 h
forecast and `restart/` from its 15:10 checkpoint to 30:00. Same build asset:

| Tag | Cases | Run | Runner CPU | Size | Archive SHA-256 |
| --- | --- | --- | --- | --- | --- |
| `mpas842-dbl-rgovl-001` | RGOVLN, RGOVLR, RGOVLM, RGOVLX | 46800943348 | AMD | 6574630295 B (4 parts) | `008a8e71c915040d9b1266f9cdc9213fdd8cdbaf5ee6880d89c3ff9aa26aee5e` |
| `mpas842-dbl-rgovl-002` | the same | 46799590138 | Intel (GenuineIntel) | 6574630277 B (4 parts) | `95bf62dd7ee49f355fcd0e66d5c5cbd4af775b11817070281e1009c9cb0c9a7c` |
| `mpas842-dbl-rgove-001` | RGOVLE, RGOVLEL, RGOVLXL | 46799660946 | AMD | 4931892465 B (3 parts) | `fce59049a60be6b29a1c2dc5a2b9df6f8f775e44f7eb4727d993b6deb71659b8` |
| `mpas842-dbl-rgove-002` | the same | 46800947956 | Intel (GenuineIntel) | 4931892274 B (3 parts) | `58c10a522073e04ea426a75f1433f29cd03b6ef99f748c5633e4eee77017626b` |
| `mpas842-dbl-rgmpg-001` | RGMPT, RGNMIC, RGGRN | 46799605778 | AMD | 6314205131 B (4 parts) | `05713db609e27529e816262bca8b8174acd265cf1dadb1ff5163ff62e9cc03c4` |
| `mpas842-dbl-rgmpg-002` | the same | 46805222245 | Intel (GenuineIntel) | 6314205209 B (4 parts) | `0e83a5e53f1c6fbcd58cc9dc690090bed6aaff210555ea4cadd54a264bc39c50` |

- Each run's two trials were identical.
- `refcompare`: rgovl-001 = rgovl-002 (run 46816672564: 469 files, 80 NetCDF), rgove-001 = rgove-002 (run
  46816676776: 421 files, 60 NetCDF), rgmpg-001 = rgmpg-002 (run 46816680807: 454 files, 85 NetCDF), 0 differences.
- RGMPT's log: `physics init: config_microphysics_top and level 15000.0 39` (of 55 levels). RGGRN's logs show the
  greenness update 6 times in the forecast (00:00 ... 25:00) and 3 times in the restart run (15:10, 20:10, 25:10).

## Multi-rank references, phase 3 (4 ranks)

RGCPRP4, RGLP4, RGLRP4, RGCAMP4, RGOMLP4, RGIAUP4 and RGSNDP4 (`PARALLEL_CASES`) are RGCPR, RGL, RGLR, RGCAM, RGOML,
RGIAU and RGSND with every `atmosphere_model` run on 4 ranks (`rg_partition`'s longitude sectors of the case's mesh,
for RGL and RGLR of the regional mesh); the init, lbc, iau and tables phases run on one rank. Same build asset:

| Tag | Case | Run | Runner CPU | Size | Archive SHA-256 |
| --- | --- | --- | --- | --- | --- |
| `mpas842-dbl-rgcprp4-001` | RGCPRP4 (RGCPR on 4 ranks) | 46806713411 | AMD (AuthenticAMD) | 2349329729 B | `a683474a42b079d48499659e3b79dd6f862c128f159e0502fb7095937982d318` |
| `mpas842-dbl-rgcprp4-002` | RGCPRP4 | 46813420571 | Intel (GenuineIntel) | 2349332636 B | `ef6e2b1251e68479c810e8879305080359fbe61c158e0f1c32f0b0816851babb` |
| `mpas842-dbl-rglp4-001` | RGLP4 (RGL on 4 ranks) | 46806722727 | AMD (AuthenticAMD) | 651259818 B | `fc568a84160b20b632ad685621f13bce545832dc008395ad62d3ccb48435e8eb` |
| `mpas842-dbl-rglp4-002` | RGLP4 | 46808936325 | Intel (GenuineIntel) | 651259785 B | `f2332b08f4af8208d3fbed33a11fd2d5908410a0b6e01df4568e840abdccaddd` |
| `mpas842-dbl-rglrp4-001` | RGLRP4 (RGLR on 4 ranks) | 46809413508 | AMD (AuthenticAMD) | 784043664 B | `967454d6002c4026995ff8433a7f0443026168d233e8cbd140efc82e336c1ed4` |
| `mpas842-dbl-rglrp4-002` | RGLRP4 | 46809048201 | Intel (GenuineIntel) | 784041134 B | `92249a912b24424a8dcfbe0d3531af934202b3219010bb74074ed3867e4ac372` |
| `mpas842-dbl-rgcamp4-001` | RGCAMP4 (RGCAM on 4 ranks) | 46806739345 | AMD (AuthenticAMD) | 3075306967 B | `79edd10fa143eac025f0424b1c46c7f7ed25c72c39b8845b29b1b85e9a47e6be` |
| `mpas842-dbl-rgcamp4-002` | RGCAMP4 | 46811246867 | Intel (GenuineIntel) | 3075309643 B | `63f87219cdaf6740fe1c97448ad1d75126ab8ec3bb0c155fb1c36863f7fe5988` |
| `mpas842-dbl-rgomlp4-001` | RGOMLP4 (RGOML on 4 ranks) | 46808988895 | AMD (AuthenticAMD) | 2748584339 B | `6af9272f311a1da1b8dd465df93247d2d3c0bfbec2b797090b1b8c7c098a6d23` |
| `mpas842-dbl-rgomlp4-002` | RGOMLP4 | 46808202531 | Intel (GenuineIntel) | 2748584430 B | `6e1c49a1e98b71978121c9a681f0e64d38e636ccc6e68e955462f92f3474b6c3` |
| `mpas842-dbl-rgiaup4-001` | RGIAUP4 (RGIAU on 4 ranks) | 46807619203 | AMD (AuthenticAMD) | 2917215327 B | `20bc1385ab6c4c51af3114f78bcdedfbfa91b44c5b70d2b28795588d16232d44` |
| `mpas842-dbl-rgiaup4-002` | RGIAUP4 | 46807710751 | Intel (GenuineIntel) | 2917215341 B | `089453892ced2f3581c930c032f3510d2e0f82f0d5a644951fec178f3b7acd36` |
| `mpas842-dbl-rgsndp4-001` | RGSNDP4 (RGSND on 4 ranks) | 46809382348 | AMD (AuthenticAMD) | 1507003187 B | `dfd089b125b3713cae12f7fe2975e2c657813256edd7e6f6e2ba2c2a1c420fe6` |
| `mpas842-dbl-rgsndp4-002` | RGSNDP4 | 46807688242 | Intel (GenuineIntel) | 1507001126 B | `3f13e7873d5f7fc215ca2e21170509ca228683f3be84f52d6942f707e4249c19` |

- Each run's two trials were identical.
- `refcompare` -001 vs -002: rglp4 46810309951 (342 files, 0 differences), rgiaup4 46810957421 (349 files, 0),
  rgomlp4 46812332099 (353 files, 0); rglrp4 46811839077 (345 files), rgsndp4 46811823133 (598 files), rgcamp4
  46815329291 (357 files) and rgcprp4 46820128833 (341 files): every output identical, the one difference the recipe
  snapshot's `ci/rgmy/README.md`, which main gained between the two dispatches.

4-rank references of the single scheme changes, `config_microp_re`, the override sets and RGCPSND (every model run on
4 ranks; the init, sfc and tables phases on one rank):

| Tag | Case | Run | Runner CPU | Archive | SHA-256 |
| --- | --- | --- | --- | --- | --- |
| `mpas842-dbl-rgkfp4-001` | RGKFP4 (RGKF on 4 ranks) | 46822413382 | AMD (AuthenticAMD) | 2744328173 B | `6f06f5da3389fadc1a5174767694b377b039b8956fddb14b206d7270673f0d50` |
| `mpas842-dbl-rgkfp4-002` | RGKFP4 | 46832124303 | Intel (GenuineIntel) | 2744332019 B | `184914c790f8dec0b27461b42c3fa238326704b773ca6a9b885e60da540dec5c` |
| `mpas842-dbl-rgnmpp4-001` | RGNMPP4 (RGNMP on 4 ranks) | 46822384550 | AMD (AuthenticAMD) | 2753329658 B | `30aa882266471ffcd39883f6ecd5334e21ae46e2eb7413ccfbf0b6464d2c3c9a` |
| `mpas842-dbl-rgnmpp4-002` | RGNMPP4 | 46831500394 | Intel (GenuineIntel) | 2753335741 B | `bb1df449ae2e8a9b6fc3b23f2f4a2ed1a3a1c379d331eef9056a7b06aaea703a` |
| `mpas842-dbl-rgcftp4-001` | RGCFTP4 (RGCFT on 4 ranks) | 46835610672 | AMD (AuthenticAMD) | 2755887364 B | `748618fcfa81031bb41021fd4302d1e4f6a01ac0478b00304b294d9f391a1b21` |
| `mpas842-dbl-rgcftp4-002` | RGCFTP4 | 46840682393 | Intel (GenuineIntel) | 2755887391 B | `7b13322b984b341516a2bcb51179c8ecbb853bb3a22ae39cec0ad6d3feaf1a21` |
| `mpas842-dbl-rgsfcp4-001` | RGSFCP4 (RGSFC on 4 ranks) | 46823090335 | AMD (AuthenticAMD) | 2752134505 B | `bab8b8a42ad74af7d9385cf7612603160492185b6771f5ffee915c686ee8ba93` |
| `mpas842-dbl-rgsfcp4-002` | RGSFCP4 | 46839077813 | Intel (GenuineIntel) | 2752138545 B | `d390fd5f1dc035cdb7a25fecd27f637e6e3df444f04d96863417cade4bef7887` |
| `mpas842-dbl-rgtdkp4-001` | RGTDKP4 (RGTDK on 4 ranks) | 46824659957 | AMD (AuthenticAMD) | 2741288434 B | `4c33349ddfeefa18149eaff7acde5b339b831d48069e72f5703dcedbee51424a` |
| `mpas842-dbl-rgtdkp4-002` | RGTDKP4 | 46832752354 | Intel (GenuineIntel) | 2741291751 B | `e8c92a5977975f3b41d5ee2987e7ee9de75798b7ef8a606c2e7c48406d255b76` |
| `mpas842-dbl-rgthap4-001` | RGTHAP4 (RGTHA on 4 ranks) | 46826827315 | AMD (AuthenticAMD) | 3170977358 B | `8cb0aaae44e91106a0af3492a75a46134680beea1d7e9c0010318a88c530f682` |
| `mpas842-dbl-rgthap4-002` | RGTHAP4 | 46834670209 | Intel (GenuineIntel) | 3170977795 B | `9f43307e6462c4410245191d9ecca0c86dd3f61cdd651b4a7cf0bd076fc779c6` |
| `mpas842-dbl-rgrep4-001` | RGREP4 (RGRE on 4 ranks) | 46828142363 | AMD (AuthenticAMD) | 2754132665 B | `f93b12605642d057f01b5c7b333598330b8a4d52a810a275cb822c0badbef0f0` |
| `mpas842-dbl-rgrep4-002` | RGREP4 | 46839148491 | Intel (GenuineIntel) | 2754132699 B | `cca9977ac2aae60fc56f9e74b938cece9ca58f79d2704e90e3ec75db5dda866b` |
| `mpas842-dbl-rgcprep4-001` | RGCPREP4 (RGCPRE on 4 ranks) | 46826877214 | AMD (AuthenticAMD) | 2483751477 B | `148901e8e5745fb1588f1df9fdd3858ad04e13e1eaf9912c710be116d7aad027` |
| `mpas842-dbl-rgcprep4-002` | RGCPREP4 | 46844044693 | Intel (GenuineIntel) | 2483751777 B | `73b80ba3a31094b8d91c0b10aaf7960bcc73d0b93219bec766133ababf87cce2` |
| `mpas842-dbl-rgcprrep4-001` | RGCPRREP4 (RGCPRRE on 4 ranks) | 46833993123 | AMD (AuthenticAMD) | 2352482347 B | `6bf45d7479033a5b23fa78d735be47f06787d3e94b4e2efb000c94968b3ecaf2` |
| `mpas842-dbl-rgcprrep4-002` | RGCPRREP4 | 46841499419 | Intel (GenuineIntel) | 2352482265 B | `e2a0a697bb79069d13bb35279aff598beaff269cdbc12dfcaedcaba06455d2ee` |
| `mpas842-dbl-rgsstp4-001` | RGSSTP4 (RGSST on 4 ranks) | 46823053701 | AMD (AuthenticAMD) | 3544258465 B | `7ddfd0a831ff61319f91eecc68e7d745b33e4c9fa9882bc8af904df7bb4274f9` |
| `mpas842-dbl-rgsstp4-002` | RGSSTP4 | 46839494194 | Intel (GenuineIntel) | 3544261899 B | `f07da962d3e8f25a6e287e2299dc21d55230d466ba5814f525bbb682798a0dbc` |
| `mpas842-dbl-rgovp4-001` | RGOVP4 (RGOV on 4 ranks) | 46822589424 | AMD (AuthenticAMD) | 2761317154 B | `d964f6c40613c428fd83bcdfc00132d33448261783775b1bd7a72efda366a630` |
| `mpas842-dbl-rgovp4-002` | RGOVP4 | 46838630544 | Intel (GenuineIntel) | 2761320895 B | `89b21f7a55da7a726ca72111798f25ba7d5a40136087c43c5f29603df4182343` |
| `mpas842-dbl-rgoffp4-001` | RGOFFP4 (RGOFF on 4 ranks) | 46822619604 | AMD (AuthenticAMD) | 2737339010 B | `0f4bd1146e02dcb6a2e5c76d31ea31cf0bfd5d1be9ac7dba116216e304d46a45` |
| `mpas842-dbl-rgoffp4-002` | RGOFFP4 | 46839114612 | Intel (GenuineIntel) | 2737342699 B | `de68ac875f2fcdabba34c2754b9a899cace7dd53ebb8729f0e7c343144a69daa` |
| `mpas842-dbl-rgcpsstp4-001` | RGCPSSTP4 (RGCPSST on 4 ranks) | 46822495991 | AMD (AuthenticAMD) | 3893557399 B | `55e8356beb3060068f901cee76d84ade5cf6f0ec35eadbe67b5fa1d0d5abd2e9` |
| `mpas842-dbl-rgcpsstp4-002` | RGCPSSTP4 | 46840295796 | Intel (GenuineIntel) | 3893561476 B | `d9f19280e3080f2d71f5ccb48e70728d60f700e89f99ab2fbc11b7e676a12a42` |
| `mpas842-dbl-rgcpovp4-001` | RGCPOVP4 (RGCPOV on 4 ranks) | 46828181508 | AMD (AuthenticAMD) | 3097896746 B | `3ad4c49ff2de524996a5238843a482790ae257d4b5e4ac0615f4b024ec7afe01` |
| `mpas842-dbl-rgcpovp4-002` | RGCPOVP4 | 46840729909 | Intel (GenuineIntel) | 3097896623 B | `b7bf441d6cd10a82f6bc15016deb98e88ff18b620dbd1eaaf52bfa1b8e3cbd74` |
| `mpas842-dbl-rgcpoffp4-001` | RGCPOFFP4 (RGCPOFF on 4 ranks) | 46826530408 | AMD (AuthenticAMD) | 3065447580 B | `eb25fb52e067ec0ee2ce3338c73148dd8aad85a4960ff7cb9e494546172c2a5f` |
| `mpas842-dbl-rgcpoffp4-002` | RGCPOFFP4 | 46840762019 | Intel (GenuineIntel) | 3065413986 B | `c8e3d32f21c451bfefc7ba32558dc21e66fe75e3d0f6129ff082cbfb788692de` |
| `mpas842-dbl-rgcpsndp4-001` | RGCPSNDP4 (RGCPSND on 4 ranks) | 46827228488 | AMD (AuthenticAMD) | 1779098536 B | `3e6a13452b3c1abe0c63680a6565fe88831ccd3838afbeb6d2c1adb5602bf7d1` |
| `mpas842-dbl-rgcpsndp4-002` | RGCPSNDP4 | 46842569082 | Intel (GenuineIntel) | 1779098584 B | `b380f622f695d9302611c2089f7a85423cadeb364a2341f11f491f87f875d67f` |

- `refcompare` -001 vs -002: rgrep4 46844427429 (355 files, 0 differences), rgcftp4 46846472054 (355, 0), rgcpovp4
  46848770113 (360, 0), rgcpsndp4 46847894020 (605, 0), rgcprrep4 46849599294 (343, 0); rgkfp4 46838616549 (355 files),
  rgnmpp4 46838590934 (355), rgtdkp4 46839490833 (355), rgsfcp4 46844032243 (355), rgovp4 46842931511 (355), rgoffp4
  46843659315 (355), rgthap4 46841480512 (360), rgcpoffp4 46848744952 (360), rgcprep4 46850448627 (346), rgsstp4
  46847918635 (380) and rgcpsstp4 46851306261 (385): every output identical, the differences only recipe snapshot files
  (`ci/rgkfsnd/README.md`, `ci/rgnm/README.md`) that main gained between the two dispatches.

## Noah-MP option references (config_noahmp_iopt_*, mesoscale_reference)

RGNMA ... RGNMH (ci/rgnm/README.md) are RGNMP's package with the other `config_noahmp_iopt_*` values MPAS v8.4.2
runs, several per case: the init, steps 0-10, the 24 h forecast and the restart phase from 12:00 to 24:00. Two cases
per release, same build asset:

| Tag | Cases | Run | Runner CPU | Size | Archive SHA-256 |
| --- | --- | --- | --- | --- | --- |
| `mpas842-dbl-rgnmab-001` | RGNMA, RGNMB | 46826187920 | AMD EPYC 7763 | 5506930863 B (3 parts) | `46e3e91c0ff8a35eb55d3c2f50a9168e640e0422624746b003c97c637d3f614b` |
| `mpas842-dbl-rgnmcd-001` | RGNMC, RGNMD | 46834709556 | AMD EPYC 7763 | 5508006700 B (3 parts) | `43b4341e85fd164a9232102336c794cd2e40caae51346c6671350a03f1656d8d` |
| `mpas842-dbl-rgnmef-001` | RGNME, RGNMF | 46836118702 | AMD EPYC 9V74 | 5506621764 B (3 parts) | `ab8be91a84928cd0365a5ec1dd10592225dfc19678c33ec99afc8bb257d6ee2e` |
| `mpas842-dbl-rgnmgh-001` | RGNMG, RGNMH | 46831328933 | AMD EPYC 9V74 | 5505453648 B (3 parts) | `3a80cb1c1225b6949a7767339d092137ee3a69a5a099a4965abc5bc2721754d1` |

- The Intel runs (Xeon 6975P-C): rgnmab-002 46832286708, rgnmcd-002 46826135083, rgnmef-002 46826144405, rgnmgh-002
  46826153804. Each run's two trials were identical.
- `refcompare` -001 against -002: rgnmab 46850614905, rgnmcd 46856525385, rgnmef 46858176609, rgnmgh 46855149032:
  428 files, 76 NetCDF each, every output identical; the one difference is the recipe snapshot file
  `ci/rgkfsnd/README.md`, which main gained between the two dispatches.

## Urban physics reference (config_urban_physics = true, Noah-MP)

RGURB (ci/rgurb/README.md) is RGDEF's package on x1.40962 (RG120's init; six urban cells, x1.10242 has none) with
`config_lsm_scheme = 'sf_noahmp'` and `config_urban_physics = true`: the init, steps 0-10, the 24 h forecast and the
restart phase from 12:00 to 24:00.

| Tag | Cases | Run | Runner CPU | Size | Archive SHA-256 |
| --- | --- | --- | --- | --- | --- |
| `mpas842-dbl-rgurb-001` | RGURB | 46916686372 | AMD | 10059923841 B (6 parts) | `c3d0f0f216dcad1b04cdb0e43413a1ac0e457b6866606ec9f54871aff048ad56` |

- The Intel run: rgurb-002 46913317447.
- `refcompare` -001 against -002 (run 46972628006): 363 files, 38 NetCDF, 0 differences.

## UGWP gravity-wave drag references (config_gwdo_scheme = 'bl_ugwp_gwdo')

RGUGWP and RGNGW (ci/rgugwp/README.md) are RG24's package with the NOAA-GSL UGWP drag; the init writes
`x1.10242.ugwp_oro_data.nc` from NCAR's `topo_ugwp` data (`config_native_gwd_gsl_static = true`); RGNGW adds
`config_ngw_scheme = true` (NCAR's `ugwp_limb_tau.nc`) and `config_ugwp_diags = true`. Steps 0-10, the 24 h forecast
and the restart phase from 12:10 to 24:00. Same build asset:

| Tag | Case | Run | Runner CPU | Size | Archive SHA-256 |
| --- | --- | --- | --- | --- | --- |
| `mpas842-dbl-rgugwp-001` | RGUGWP | 46795859928 | AMD EPYC 7763 | 2750593341 B (2 parts) | `60ff49970f9b4e5e73081ad84694187285427d9efc462fc1727a7686fb60abcf` |
| `mpas842-dbl-rgugwp-002` | RGUGWP | 46792011307 | Intel Xeon 6975P-C | 2750593503 B (2 parts) | `92b46c15a1605d1cc4dee3ee044c44eb4d428d80663515489d0535c38dcf9f1c` |
| `mpas842-dbl-rgngw-001` | RGNGW | 46804285472 | AMD EPYC 9V45 | 2793796259 B (2 parts) | `f4863080651a3acc8311cd4b30e5bb952ec6f6103360f718ebe73d5b779243e3` |
| `mpas842-dbl-rgngw-002` | RGNGW | 46792020786 | Intel Xeon 6975P-C | 2793794275 B (2 parts) | `6e0a2042335b6147608943a6ee0d94d1f8c996c075fcb0ce8103830b13db2a6b` |

- rgugwp-001 = rgugwp-002 (`refcompare` run 47112430698): 351 files, 40 NetCDF, 0 differences.
- rgngw-001 = rgngw-002 (`refcompare` run 47112437768): 361 files, 48 NetCDF, every output identical; its two
  differences are the recipe snapshot files `ci/rgmpg/README.md` and `ci/rgovl/README.md`, which main gained between
  the two dispatches (only rgngw-001's snapshot has them).

## Single schemes off and MYNN closure 2.0

RGXLW, RGXMP, RGXLSM (RG24's package) and RGCPXLW, RGCPXMP, RGCPXLSM (RGCP24's) switch one scheme off; RGMY2 sets
`config_mynn_closure = 2.0` on RGCP24's package (ci/rgoffsw/README.md). The init, steps 0-10 and a 6 h forecast. Same
build asset:

| Tag | Case | Run | Runner CPU | Size | Archive SHA-256 |
| --- | --- | --- | --- | --- | --- |
| `mpas842-dbl-rgxlw-001` | RGXLW (RG24, longwave radiation off; 6 h) | 47221947808 | AMD (AuthenticAMD) | 1633186108 B (1 part) | `68d7eb1eafe2abedd9b1e3f7577119875e50a015d5825e0bcb58d282c0ba42cd` |
| `mpas842-dbl-rgxlw-002` | RGXLW (RG24, longwave radiation off; 6 h) | 47221033449 | Intel (GenuineIntel) | 1633186015 B (1 part) | `4e99b4243db64aab4fa38955c1eb500434f717a2f8a29f876b9609a3c4e5b7a1` |
| `mpas842-dbl-rgxmp-001` | RGXMP (RG24, microphysics off; 6 h) | 47223054266 | AMD (AuthenticAMD) | 1734195682 B (1 part) | `02227b78ceaa885b47352bb1985200708eab2772fd0fb1eebf73d8faa9a175d8` |
| `mpas842-dbl-rgxmp-002` | RGXMP (RG24, microphysics off; 6 h) | 47223206137 | Intel (GenuineIntel) | 1734195797 B (1 part) | `16ecae0c74da98bf230bea5791ee0d97eedf3b905eb56c28a84477a6a46e8462` |
| `mpas842-dbl-rgxlsm-001` | RGXLSM (RG24, land surface off; 6 h) | 47220925544 | AMD (AuthenticAMD) | 1644409535 B (1 part) | `ab2fc37d6663397ab004b03397833a9810c48dac07c59a93fb9d655871a76cf3` |
| `mpas842-dbl-rgxlsm-002` | RGXLSM (RG24, land surface off; 6 h) | 47222185640 | Intel (GenuineIntel) | 1644409535 B (1 part) | `ff1fc6f75bbf81caf6282f4c75790109533035d56095c314110594a18aae1981` |
| `mpas842-dbl-rgcpxlw-001` | RGCPXLW (RGCP24, longwave radiation off; 6 h) | 47225055757 | AMD (AuthenticAMD) | 1893506614 B (1 part) | `29cadaf52efa3c78f03b7813acff73f47c069239bade078df96e7bfe511cab76` |
| `mpas842-dbl-rgcpxlw-002` | RGCPXLW (RGCP24, longwave radiation off; 6 h) | 47224193064 | Intel (GenuineIntel) | 1893506692 B (1 part) | `2a97aed363789376039eb6382591750ea766794bfd4882e4dd13be2fb9af0c6c` |
| `mpas842-dbl-rgcpxmp-001` | RGCPXMP (RGCP24, microphysics off; 6 h) | 47225979910 | AMD (AuthenticAMD) | 1960749176 B (1 part) | `7c7a1de779d6e810249a8d40779f1d2fb50510ae850d58046e2af73c05c8fbcb` |
| `mpas842-dbl-rgcpxmp-002` | RGCPXMP (RGCP24, microphysics off; 6 h) | 47224218069 | Intel (GenuineIntel) | 1960749301 B (1 part) | `eceb947931f458110d79e90843f94a3f750db9d7e2799ef0b69feaa6c638b855` |
| `mpas842-dbl-rgcpxlsm-001` | RGCPXLSM (RGCP24, land surface off; 6 h) | 47225105544 | AMD (AuthenticAMD) | 1905155615 B (1 part) | `4b377a5b27cf5f31a8a87d81fef81a831fc6857f1795727076bfefeb5fdfe194` |
| `mpas842-dbl-rgcpxlsm-002` | RGCPXLSM (RGCP24, land surface off; 6 h) | 47224230361 | Intel (GenuineIntel) | 1905155710 B (1 part) | `43a29c8aafd16309861f967360c575ccd1d1e2acec2ec5caae429b7086d46649` |
| `mpas842-dbl-rgmy2-001` | RGMY2 (RGCP24, config_mynn_closure = 2.0; 6 h) | 47223161349 | AMD (AuthenticAMD) | 1955381792 B (1 part) | `d686ed170d2a6182d402d064fe85c511d07991eb67281f352315ac4ed2c8ea38` |
| `mpas842-dbl-rgmy2-002` | RGMY2 (RGCP24, config_mynn_closure = 2.0; 6 h) | 47225163221 | Intel (GenuineIntel) | 1955381861 B (1 part) | `5de8ece4f2016baf70b7588acbe97130957e61d78905f1958cfc43f7fa81c9df` |

- Each run's two trials were identical.
- rgxlw-001 = rgxlw-002 (`refcompare` run 47225836561): 340 files, 20 NetCDF, 0 differences.
- rgxmp-001 = rgxmp-002 (`refcompare` run 47226334486): 340 files, 20 NetCDF, 0 differences.
- rgxlsm-001 = rgxlsm-002 (`refcompare` run 47225841195): 340 files, 20 NetCDF, 0 differences.
- rgcpxlw-001 = rgcpxlw-002 (`refcompare` run 47229701826): 345 files, 20 NetCDF, 0 differences.
- rgcpxmp-001 = rgcpxmp-002 (`refcompare` run 47230751752): 345 files, 20 NetCDF, 0 differences.
- rgcpxlsm-001 = rgcpxlsm-002 (`refcompare` run 47229661869): 345 files, 20 NetCDF, 0 differences.
- rgmy2-001 = rgmy2-002 (`refcompare` run 47229667209): 345 files, 20 NetCDF, 0 differences.
- No release: MPAS 8.4.2 stops with SIGSEGV in the first physics step of the steps phase with
  - the shortwave radiation off, RGXSW and RGCPXSW (runs 47220882877, 47221047159, 47223094061, 47223252892): in
    `rrtmg_lwrad`, whose `xlat = xlat_p` (mpas_atmphys_driver_radiation_lw.F:871) only `allocate_radiation_sw`
    (mpas_atmphys_driver_radiation_sw.F:125) and the `cam_lw` branch of `allocate_radiation_lw` (:162) allocate;
  - the PBL off, RGXPBL and RGCPXPBL (runs 47220896958, 47224174359, 47222042618, 47225149821): in `driver_gwdo`, which
    copies `kpbl` (mpas_atmphys_driver_gwdo.F:520-534) that only the PBL writes;
  - the surface layer off with `bl_mynn`, RGCPXSFC (runs 47222103135, 47224242843): in `sfclayer_from_MPAS`; MPAS runs
    `sf_mynn` (mpas_atmphys_control.F:280-281) but the `sfclayer` package, active from the namelist's value, leaves its
    fields unallocated.

## RG past one day with dt 588 s; GOCART aerosols with convection_permitting and on 4 ranks

RGXT is RG with `config_dt = 588.0` and a 24:10:24 forecast (ci/rgxt/README.md): the first radiation step after one
day (86436 s) is not a whole number of minutes, where MPAS's physics `xtime_s` (seconds since the start modulo one
day) decides the shortwave hour angle's rounding. RGCPTHAG is RGCPTHA with RGTHAG's GOCART-initialised aerosols, and
RGTHAGP4 is RGTHAG on 4 ranks (ci/rgtha/README.md). Same build asset:

| Tag | Case | Run | Runner CPU | Size | Archive SHA-256 |
| --- | --- | --- | --- | --- | --- |
| `mpas842-dbl-rgxt-001` | RGXT (RG, dt 588 s; 24:10:24) | 47385040833 | AMD (AuthenticAMD) | 1617667125 B (1 part) | `439beb3198aa1b5fe77735d5ff66ffc263f63f43e771df42f935540514591b63` |
| `mpas842-dbl-rgxt-002` | RGXT (RG, dt 588 s; 24:10:24) | 47382440693 | Intel (GenuineIntel) | 1617667151 B (1 part) | `7dcddffd07c7fdb1fede423e0693490bb2d7078f32ac92dd8f237d5e0903d583` |
| `mpas842-dbl-rgcpthag-001` | RGCPTHAG (24 h, restart from 12:10) | 47377921110 | AMD (AuthenticAMD) | 3297139189 B (2 parts) | `b1b3571df8947d544611d220f890665f7801776eeaaad9f06bbd81bb3a415dc7` |
| `mpas842-dbl-rgcpthag-002` | RGCPTHAG | 47387862912 | Intel (GenuineIntel) | 3297139299 B (2 parts) | `99ae841569eb6f7076d2636a301b06b0d2d09d911c509f8bad99b85719856661` |
| `mpas842-dbl-rgthagp4-001` | RGTHAGP4 (RGTHAG on 4 ranks; 24 h, restart from 12:00) | 47380832726 | AMD (AuthenticAMD) | 3215363388 B (2 parts) | `8a246ab0f9039b0ac773f77c4c5d2fe2100bcca1efa0cee3b7007d69dacb3e1e` |
| `mpas842-dbl-rgthagp4-002` | RGTHAGP4 | 47377937068 | Intel (GenuineIntel) | 3215363443 B (2 parts) | `4c194f0df9145a032bc73a885715d3bebe23254eb6fb2fdbf339fc4c751e1d93` |

- Each run's two trials were identical.
- rgxt-001 = rgxt-002 (`refcompare` run 47394334817): 354 files, 25 NetCDF, 0 differences.
- rgthagp4-001 = rgthagp4-002 (`refcompare` run 47392968929): 380 files, 38 NetCDF, 0 differences.
- rgcpthag-001 = rgcpthag-002 (`refcompare` run 47404477850): 381 files, 39 NetCDF, every output identical; its one difference is the recipe snapshot file `ci/rgxt/streams.init_atmosphere`, which main gained between the two dispatches. `mpas842-dbl-rgcpthag-003` (run 47387870188, Intel) is a second Intel dispatch made while the vendor checks kept refusing runners; it was cancelled after it had published and is not used.

## Single-precision references

MPAS-Atmosphere 8.4.2 built with `PRECISION=single` (mpas-build run 47446284664, asset
`mpas-8.4.2-single-7be24aab...`, SHA-256 `e22c1d8481ca99a44525453cdb660688f7e53b112d584c8e9f4441a95bcd988c`): the
same recipe without `-fdefault-real-8 -fdefault-double-8`, so RKIND is binary32. `mpasref` with `flavour = single`
writes the every-step and initdump streams in single precision, requires every float of every output to be 4
bytes, and preloads `ci/mvec_intel_r4` (CPPWRF 492d33c9 `tests/phys/libmvec_intel.cpp`): the single build calls
libmvec's `_ZGVbN4vv_powf`, which takes `rcpps` as the double log does, and init_atmosphere `_ZGVbN2v_acos`
(`rsqrtps`); the preload gives Intel's bits for them on any runner. CPPMPAS's FP32 build is compared with these
(CPPMPAS docs/FP32_PLAN.md).

| Tag | Case | Run | Runner CPU | Size | Archive SHA-256 |
| --- | --- | --- | --- | --- | --- |
| `mpas842-sgl-mw-001` | MW | 47447684776 | AMD EPYC 7763 | 19717142 B (1 part) | `f629c832aaba5b252f7b7e1b2aa74346f41f970959c25fad253c6f51d8d0a1b3` |
| `mpas842-sgl-mw-002` | MW | 47449677721 | Intel | 19718395 B (1 part) | `91640919a98bca97c704c3f0fa7557919d9b82058cdf8f16507c7c5a9163cb79` |
| `mpas842-sgl-jw-001` | JW | 47448363817 | AMD | 653303891 B (1 part) | `0f0802358efb4804e8823b27a658857f04bf8f0b3e6b44aaa7373cdb60eb002b` |
| `mpas842-sgl-jw-002` | JW | 47447087032 | Intel | 653303816 B (1 part) | `7de27268e5a2d1ea4bb0b99a5bf7ebd3200085f935f7cc6a8574993ab6d5d497` |
| `mpas842-sgl-sc-001` | SC | 47449029963 | AMD | 227401197 B (1 part) | `e939fc755f5892afa3ebc94572577b9d1c9a466c8bdacc7760d760ac7d64bfbf` |
| `mpas842-sgl-sc-002` | SC | 47447096313 | Intel | 227401236 B (1 part) | `4cd77f4c1bc327ab2c40dd166472d6bb0f03e2277db7fdf7390b27b5bfde1f9e` |
| `mpas842-sgl-rg-001` | RG | 47452079142 | AMD | 911732485 B (1 part) | `c0aa0f8ccae7e01e43315c2a7de925057fb4e2a899a713f19e9dc1f923eec347` |
| `mpas842-sgl-rg-002` | RG | 47450782793 | Intel | 911732600 B (1 part) | `7b4be0e246dd204b261ee15c9c5ba5d999bde2515ee11263ca3ef6a58b030502` |
| `mpas842-sgl-rgcp-001` | RGCP | 47517345983 | AMD | 1155141659 B (1 part) | `83c216093121078ef248201ded612df2bc5d30c92002ce6ee8de2b990a2bcf6f` |
| `mpas842-sgl-rgcp-002` | RGCP | 47517353107 | Intel | 1155141942 B (1 part) | `d0216c5b3a9761c9929e27a15c1ca02496b04c6388d684bebf199dc7244e8d92` |
| `mpas842-sgl-rgcpr-001` | RGCPR | 47517649234 | Intel | 1368013102 B (1 part) | `7491ac59cce31c7358d6daeeb7c34d8fa709d927b10e8dcd178414928b1218d3` |

- Each run's two trials were identical.
- mw-001 = mw-002 (`refcompare` run 47450816853), jw-001 = jw-002 (run 47455017299), sc-001 = sc-002 (run
  47457002943), rg-001 = rg-002 (run 47455022002), rgcp-001 = rgcp-002 (run 47519848876; the Thompson tables of the
  tables phase included): every file identical.

## RGOV's cadences one part at a time (ci/rgcd)

RGOV's package with one part of its eight cadence options kept at RGOV's values and the others at RGSST's generated
namelist (ci/rgcd/README.md, `CADENCE_CASES`): RGCDLW, RGCDRAD, RGCDCU, RGCDPBL, RGCDBK, RGCDBS and their
`convection_permitting` twins RGCPCD*; steps 0-10, the 24 h forecast and the restart run from 12:00. Double and single
flavours, the -001 releases on Intel and the -002 on AMD runners (`cpu_vendor`), each pair identical through
refcompare; the same build assets. RGCDSW / RGCPCDSW (the SW interval alone) are defined but MPAS stops in their steps
phase (runs 50496441327, 50505902633; ci/rgcd/README.md), so `rgcda` and `rgcpcda` hold the LW case alone:

| Tag | Case | Run | Runner CPU | Size | Archive SHA-256 |
| --- | --- | --- | --- | --- | --- |
| `mpas842-dbl-rgcda-001` | RGCDLW | 50514105307 | Intel | 2752493606 B | `5f1d43ad872136b44681b74713f885a825495a035614f1ff1db4f9010bda4444` |
| `mpas842-dbl-rgcda-002` | RGCDLW | 50514116682 | AMD | 2752493588 B | `abbb043f67b41582d274e5d5adb2eaaeb1900aca39866a1515d0aa6815648c83` |
| `mpas842-dbl-rgcdb-001` | RGCDRAD, RGCDCU | 50496463547 | Intel | 5508722778 B | `150ff5727dcbf93c4e75469e63d4216fa44478c6b54906c72a23e1045ba15ca9` |
| `mpas842-dbl-rgcdb-002` | RGCDRAD, RGCDCU | 50496474597 | AMD | 5508723015 B | `2adcece5fc581f2c67789f547b6c75c96fc6bcc8ccaa248767997db4183f7931` |
| `mpas842-dbl-rgcdc-001` | RGCDPBL, RGCDBK | 50500671550 | Intel | 5508280468 B | `1e7afe93280fcba7ed24c44979d52ec6e67144a98445273b7118b3756611d01b` |
| `mpas842-dbl-rgcdc-002` | RGCDPBL, RGCDBK | 50514663832 | AMD | 5508280408 B | `c863c60d99ca7f35a099cac88e4f4d0ac606f901605b72f99a26f29cd713f38e` |
| `mpas842-dbl-rgcdd-001` | RGCDBS | 50496510216 | Intel | 2755439082 B | `9c19496a9f801610434a08a0b7cb9c9c810156de6043f5e55fe18695c5a23dc3` |
| `mpas842-dbl-rgcdd-002` | RGCDBS | 50498635193 | AMD | 2755438879 B | `b954eb9af79a63aebf796557fddf704f4b0d8f3fe4cf92f8ba53daa4dc3a3ae6` |
| `mpas842-dbl-rgcpcda-001` | RGCPCDLW | 50517333009 | Intel | 3091478741 B | `8c8f1fc11eb41041e03c3891821457731be0a000db73808fce7b9212fbabea40` |
| `mpas842-dbl-rgcpcda-002` | RGCPCDLW | 50519963681 | AMD | 3091478702 B | `d402f6c1d60cfc89791bdc34e01fb7bcc3cd539f71f9f430dfdc53bf5908683f` |
| `mpas842-dbl-rgcpcdb-001` | RGCPCDRAD, RGCPCDCU | 50502746609 | Intel | 6184224882 B | `8712274797a7ab634726e82fc2d2d852a87886811a5e167805a22d6171c21e39` |
| `mpas842-dbl-rgcpcdb-002` | RGCPCDRAD, RGCPCDCU | 50507464339 | AMD | 6184224929 B | `54c568dec096f06a065078275eddc931aa624522ddf74c9751d4a2f26077cf95` |
| `mpas842-dbl-rgcpcdc-001` | RGCPCDPBL, RGCPCDBK | 50510714604 | Intel | 6185712196 B | `66e1cd4218e4eee6e245aca7d1eff724f09a3edd152121a4488a36589c9762da` |
| `mpas842-dbl-rgcpcdc-002` | RGCPCDPBL, RGCPCDBK | 50509589984 | AMD | 6185712099 B | `e12afb4cd589a83aede1ebc2edf43f152ff6a8ff77916e580d88c59ae03140bf` |
| `mpas842-dbl-rgcpcdd-001` | RGCPCDBS | 50512322222 | Intel | 3094667269 B | `bbb1931f4bd111b7d731b3ea068b3c2a92f60a313b7918d3a4ae06dcc52c5830` |
| `mpas842-dbl-rgcpcdd-002` | RGCPCDBS | 50511260989 | AMD | 3094667106 B | `541c7ea065fc2a3566986bbd709f810ffef45e7903a13cf6d9a75b661573f462` |
| `mpas842-sgl-rgcda-001` | RGCDLW | 50519975045 | Intel | 1427081586 B | `2e6cd64093acf79ad6dab512e57fc02160101f00ec6e8fbf4d820ac483840e6e` |
| `mpas842-sgl-rgcda-002` | RGCDLW | 50521622049 | AMD | 1427081493 B | `2593f38bc60ef4336ab9ed75a50a8ad17a2754553f5f57e17106495ee6389bdc` |
| `mpas842-sgl-rgcdb-001` | RGCDRAD, RGCDCU | 50521054737 | Intel | 2857447845 B | `23b3a03d9a55a92e9ad52b3350e37b7061903fa3a89255eff2d5727e25271efa` |
| `mpas842-sgl-rgcdb-002` | RGCDRAD, RGCDCU | 50513889424 | AMD | 2857447761 B | `de6397d0960c7c52aca555a514a44be0994477f2fdd94021c94cd15596d05acf` |
| `mpas842-sgl-rgcdc-001` | RGCDPBL, RGCDBK | 50521067094 | Intel | 2858181615 B | `ebc57fda26ce98fe4e129678ae22ed80dddf4d3213fa07ef8935dd38f39ac5c4` |
| `mpas842-sgl-rgcdc-002` | RGCDPBL, RGCDBK | 50528734525 | AMD | 2858181577 B | `9155050507c94e1aa572f8d6ffaeb25814deef0bd35c9bcd101aa2ed048e4961` |
| `mpas842-sgl-rgcdd-001` | RGCDBS | 50524906042 | Intel | 1428538110 B | `3bfeaf1976dee6a7172ca99b43e30aee4bb4f3e559595896473b9bc8698e42a1` |
| `mpas842-sgl-rgcdd-002` | RGCDBS | 50523807721 | AMD | 1428538223 B | `3ddbdfb578895ec88b19622f3e81f282e8b8eec3383ee6cf26e50fb0607aa75f` |
| `mpas842-sgl-rgcpcda-001` | RGCPCDLW | 50525460611 | Intel | 1706990236 B | `bb5343e760e7468daaae4847dc38ec5629631261dd8e173a8960aedc85279275` |
| `mpas842-sgl-rgcpcda-002` | RGCPCDLW | 50529307762 | AMD | 1706990207 B | `eeda960a056b6fd6ace0633f8dcb87f7b86fddc140f2c57e72f6231660e4afb0` |
| `mpas842-sgl-rgcpcdb-001` | RGCPCDRAD, RGCPCDCU | 50527089938 | Intel | 3413804445 B | `1acfc5aebd66d44ba7160d2abc7e6ef49e43f16635ec3c7bd39355815f1f97a1` |
| `mpas842-sgl-rgcpcdb-002` | RGCPCDRAD, RGCPCDCU | 50527103008 | AMD | 3413804656 B | `78ba447aaeefbd1882847d6c20afcde1cb2c546c3112d6cfffac4d30daf692e9` |
| `mpas842-sgl-rgcpcdc-001` | RGCPCDPBL, RGCPCDBK | 50529814217 | Intel | 3415169624 B | `19db276588251ee5b49a9999eaa0b27b87afe50bf0e49a19834cddd275f52a3a` |
| `mpas842-sgl-rgcpcdc-002` | RGCPCDPBL, RGCPCDBK | 50528758053 | AMD | 3415169691 B | `af95f798eef3ed1b314f74cd1f2813f4324b107229718cd315a81b93e7642544` |
| `mpas842-sgl-rgcpcdd-001` | RGCPCDBS | 50530896739 | Intel | 1708747859 B | `ac7211e64ede78d19c745b1a74029e8bfc3b34b94942e4ceeca033d3068f083b` |
| `mpas842-sgl-rgcpcdd-002` | RGCPCDBS | 50531948309 | AMD | 1708747877 B | `4860e651791be78cf9a2a68e032740efdaca16069eb9dcb3a504f3f0c12d2736` |

## The partition file in a directory (ci/rgpd)

RGPDP2, RGPDP4 and RGCPPDP4 (`PARALLEL_CASES`, `PARTITION_DIR_CASES`): RG's package with
`config_block_decomp_file_prefix = 'partitions/x1.10242.graph.info.part.'`, the steps, the 24 h forecast and the restart
from 12:10 to 24:00 on 2 or 4 ranks (ci/rgpd/README.md). Each `-001` / `-002` pair is identical through `refcompare`
(sgl-rgpdp2: 50891269680, sgl-rgpdp4: 50897988029, sgl-rgcppdp4: 50899938488, dbl-rgpdp2: 50900927404, dbl-rgcppdp4: 50900933793, dbl-rgpdp4: 50901911968):

| Release | Case | Run | CPU | Size | SHA-256 |
| --- | --- | --- | --- | --- | --- |
| `mpas842-dbl-rgpdp2-001` | RGPDP2 | 50892223044 | Intel | 2744612889 B | `df216c75b79a275778ccc1d2b987df6703baa13dd59062d7e6c0dd0b0c28aa12` |
| `mpas842-dbl-rgpdp2-002` | RGPDP2 | 50892239175 | AMD | 2744612835 B | `b6c5356fcd0dd863e527503a7c6b3e3ca8c4890297618aba76a64983fc219a16` |
| `mpas842-dbl-rgpdp4-001` | RGPDP4 | 50894190242 | Intel | 2744629028 B | `31f1eeda70553c01843a546ddb620c7458981bbd3641d2db6cdfb10c67c6b63e` |
| `mpas842-dbl-rgpdp4-002` | RGPDP4 | 50885405973 | AMD | 2744628531 B | `d49d051cce0fee6e56271101430074f1d24e113c180a4f497957025d637b01e3` |
| `mpas842-dbl-rgcppdp4-001` | RGCPPDP4 | 50892268207 | Intel | 3052331255 B | `470a6a7e40e4fc9d47fa18e7783bf7886429d424accbce37895986bf8dc4bdae` |
| `mpas842-dbl-rgcppdp4-002` | RGCPPDP4 | 50885432963 | AMD | 3052330714 B | `cda2850954c302809918efb9a4fc0737d8f78c9a794452cc3cffdd459f0cd2f3` |
| `mpas842-sgl-rgpdp2-001` | RGPDP2 | 50885385540 | Intel | 1433237873 B | `10bbaaec7a7e421c33d4f62d911c2ac0a669075af761e0f4b26baa851ba5b250` |
| `mpas842-sgl-rgpdp2-002` | RGPDP2 | 50885392873 | AMD | 1433237863 B | `43130946f6f6a93d7b267ca203cbac4d761d27288194a2a97a5a5fbedc308a02` |
| `mpas842-sgl-rgpdp4-001` | RGPDP4 | 50886506883 | Intel | 1433272032 B | `107da6345125be12df94abdc6742bacb3d2bceccdb83c0431bd607b0743f9e4b` |
| `mpas842-sgl-rgpdp4-002` | RGPDP4 | 50886520202 | AMD | 1433271966 B | `687c8d3c500d691b7f7999c0a76b361fa6f715f8fb1f6933906db98e5ca1b31b` |
| `mpas842-sgl-rgcppdp4-001` | RGCPPDP4 | 50891261957 | Intel | 1700767856 B | `322fb6f8b9e28d35d4faf9bae5a0fd92ea31f013005086ea37760ee59ebef968` |
| `mpas842-sgl-rgcppdp4-002` | RGCPPDP4 | 50885444874 | AMD | 1700767467 B | `c2c187386621a49fdcf98cc973c65c694c201731e4575a7bcc2814516ef9a860` |

## The dynamics coefficients and step counts: RGDYA, RGDYB, RGDYC, RGCPDYA, RGDYL (and RGCPDYAP4 on 4 ranks)

RGDY and RGCPDY (`DYN_CASES`, [ci/rgdy](ci/rgdy/README.md)): RG's package with only the dynamics options changed. Intel -001 and
AMD -002 have the same bytes in every NetCDF, namelist, streams and table file (refcompare, no DATA-DIFF or FILE-DIFF). The runs
marked * end as failed: the only entries are `MISSING recipe/ci/...` for recipe files of other cases that were added to this
repository between the two runs. Runs: dbl-rgcpdya 50941365982*, dbl-rgcpdyap4 50939754759*, dbl-rgdya 50932967587*, dbl-rgdyb 50932121067*, dbl-rgdyc 50933863220*, dbl-rgdyl 50933868019*, sgl-rgcpdya 50944584619*, sgl-rgcpdyap4 50942969021, sgl-rgdya 50938119378*, sgl-rgdyb 50938124868*, sgl-rgdyc 50938936733*, sgl-rgdyl 50940551784*.

| release | case | run | CPU | archive | SHA-256 |
|---|---|---|---|---|---|
| `mpas842-dbl-rgdya-001` | RGDYA | 50918321386 | Intel | 1989319285 B | `2dfef8c05038cabd8005b4edda98c10be55fd00d1a39c8833e86fe1ee1e6b5d9` |
| `mpas842-dbl-rgdya-002` | RGDYA | 50927842587 | AMD | 1989328276 B | `a77a7549165d72364cd10398dedd9729ad3066fd826d77665cc4916f30cfe698` |
| `mpas842-dbl-rgdyb-001` | RGDYB | 50918336038 | Intel | 1957656934 B | `c8860726944407a958d00f0a77c28b39a5e38549eaf3a26485dfb3f0f06fcbdc` |
| `mpas842-dbl-rgdyb-002` | RGDYB | 50927857261 | AMD | 1957665197 B | `f16b925cd26e9fb3f41e8c3050ad38223246868af89311f0e22d2367a37743a8` |
| `mpas842-dbl-rgdyc-001` | RGDYC | 50918350880 | Intel | 1983711175 B | `b4eefa14b83a789a6ba20c2d02f2045a988de037789857e045ae910687d43495` |
| `mpas842-dbl-rgdyc-002` | RGDYC | 50928721575 | AMD | 1983719783 B | `b672a312a44582174c93e5dc9211644ddefb75251f2a22e1f689566ff338d08c` |
| `mpas842-dbl-rgcpdya-001` | RGCPDYA | 50918365960 | Intel | 2280470853 B | `7454db365ce9c20bb48d06dbce473c1581cd471bbb5c8aa585ccdca41403ce2b` |
| `mpas842-dbl-rgcpdya-002` | RGCPDYA | 50930377358 | AMD | 2280479603 B | `db1c57bf3ccbd0cbd98070f88288b44481b62d2f6f2d9791083d394647e9a2a9` |
| `mpas842-dbl-rgdyl-001` | RGDYL | 50918380998 | Intel | 696084211 B | `efdad2121a5b48f1912e7f6ac9e2f566a50525d0db13996063dbb7570675cdf1` |
| `mpas842-dbl-rgdyl-002` | RGDYL | 50930390207 | AMD | 696094158 B | `a9aaa6cd797da96720de40b586dbfe0b66b52b5601eba9196a24584e5699d4ab` |
| `mpas842-dbl-rgcpdyap4-001` | RGCPDYAP4 | 50918395515 | Intel | 2280462542 B | `dbbc7970eda9943f2384abacad2970dd94e4486d833e1ea1ad60a71e1d28282a` |
| `mpas842-dbl-rgcpdyap4-002` | RGCPDYAP4 | 50932107128 | AMD | 2280410772 B | `bfeabbe7b6ca4ad6474d88ba2b006d10d749eaeb1fd7ed7086969b74f97b99a4` |
| `mpas842-sgl-rgdya-001` | RGDYA | 50919303988 | Intel | 1076637670 B | `37bef153241293dbf04975f2e156aaf9111c1f487f275b1012f40a047a29f800` |
| `mpas842-sgl-rgdya-002` | RGDYA | 50933836706 | AMD | 1076646776 B | `d7cc354e32c3c65b3a3e65b1c72a7b238456132822f839d7ed0ff85a4d49ad1e` |
| `mpas842-sgl-rgdyb-001` | RGDYB | 50924257043 | Intel | 1061939784 B | `790fd4102e7c44dcbcf7694e2351972e114cc165bd27fa14fb7789f6c1033090` |
| `mpas842-sgl-rgdyb-002` | RGDYB | 50933850428 | AMD | 1061944710 B | `149e23388f983ba7d5bee476a603a04f4362a962fe35588765568796230414d9` |
| `mpas842-sgl-rgdyc-001` | RGDYC | 50924271512 | Intel | 1074774793 B | `3a2b9130af3568f5ab6643b15118ddf9003c9c6fdc44fa1c142439a982aa4aa9` |
| `mpas842-sgl-rgdyc-002` | RGDYC | 50936418266 | AMD | 1074779686 B | `76654bdaaeff75ba53f4a5ab6bcc6a2ab719ba550240cd1b1e7c7c80bb9eaebc` |
| `mpas842-sgl-rgcpdya-001` | RGCPDYA | 50924286383 | Intel | 1333108146 B | `a6ae668329e165f85892239a6c2f39749cbfa0296e5470991a1855de7fa470a9` |
| `mpas842-sgl-rgcpdya-002` | RGCPDYA | 50938072727 | AMD | 1333111980 B | `db330794ed978fe5fdd078ac120abd56f9bad8f494b52c542fe5d7afbf736760` |
| `mpas842-sgl-rgdyl-001` | RGDYL | 50924300214 | Intel | 331959896 B | `39d45baf1ad29db03b559eda27168f314b96f77e9c77f24e64e572073c268937` |
| `mpas842-sgl-rgdyl-002` | RGDYL | 50938087930 | AMD | 331963336 B | `b329e272ac6b406801c342f2e57ce606cba9146be405b6b5999d5b9cc5896163` |
| `mpas842-sgl-rgcpdyap4-001` | RGCPDYAP4 | 50927829563 | Intel | 1332998923 B | `c42cd3e292e1ab16e6df056071126f155fc1ed0b2fcea6022315bc261aba19f3` |
| `mpas842-sgl-rgcpdyap4-002` | RGCPDYAP4 | 50938102388 | AMD | 1332999086 B | `f9843289ba8ba8e0e364a548334fa13a7f71a3307be8fd37452acd5b9cf6d7e9` |

RGDYD (global, `config_dt` 400 s, 8 dynamics steps of 3 acoustic steps) and RGDYM (limited area, 720 s, 7 of 10), the largest step
counts of these cases. Intel -001 and AMD -002 are identical (refcompare, 0 differences): dbl-rgdyd 51000949478, dbl-rgdym
51001813466, sgl-rgdyd 51004346769, sgl-rgdym 51003500739.

| release | case | run | CPU | archive | SHA-256 |
|---|---|---|---|---|---|
| `mpas842-dbl-rgdyd-001` | RGDYD | 50989127797 | Intel | 1987589619 B | `115b57b40d1e75c186fcab6bd48410ddf97ebd8048303110f65fb08dd00880dd` |
| `mpas842-dbl-rgdyd-002` | RGDYD | 50994921413 | AMD | 1987589563 B | `ee25a5c5e8a2edc6f14e847873f9181a4c974c24a09828ed786165ea5e2736e0` |
| `mpas842-dbl-rgdym-001` | RGDYM | 50989141539 | Intel | 695978668 B | `0e4898b4d9dfde43e6cb04f6729c0b2dc736d08dd1cdc9a1ce6a872a0687eae8` |
| `mpas842-dbl-rgdym-002` | RGDYM | 50995723579 | AMD | 695978302 B | `83e6354afea07fe5968dba00be5575cb625eea1cb29407fe1db974d28f62775c` |
| `mpas842-sgl-rgdyd-001` | RGDYD | 50989154643 | Intel | 1074625286 B | `bbec9271e16990ec5ffc305e48c088abc207ef1210ca423ea9c62e667656fd03` |
| `mpas842-sgl-rgdyd-002` | RGDYD | 50996614763 | AMD | 1074634498 B | `84ec73ab2caee5acf173f548b5a5e0e3a343f7137ba65c56c5c5ad9964a86031` |
| `mpas842-sgl-rgdym-001` | RGDYM | 50991633994 | Intel | 331906777 B | `cc92feec8ca22e4745f074dca18ea667f09c3330a523ebbc91a1030076efea91` |
| `mpas842-sgl-rgdym-002` | RGDYM | 50999218527 | AMD | 331906824 B | `1ba453ee3dd2c1c2e08718f997c768ad9ec1b014e37f67a7efb6d56e7a78de38` |

## The physics call intervals and buckets: RGIVA, RGIVB, RGIVC, RGCPIVA, RGCPIVB, RGCPIVF (and RGIVBP4 on 4 ranks)

RGIV and RGCPIV (`INTERVAL_CASES`, [ci/rgiv](ci/rgiv/README.md)). Intel -001 and AMD -002 compared by refcompare, every run a
success. Runs: dbl-rgiva 51113634201, dbl-rgivb 51111300940, dbl-rgivc 51113627070, dbl-rgcpiva 51114767601, dbl-rgcpivb 51112488615, dbl-rgcpivf 51112471993, dbl-rgivbp4 51115900267, sgl-rgiva 51118221763, sgl-rgivb 51115909818, sgl-rgivc 51117056657, sgl-rgcpiva 51118231062, sgl-rgcpivb 51117048091, sgl-rgcpivf 51117038380, sgl-rgivbp4 51118241787.

| release | case | run | CPU | archive | SHA-256 |
|---|---|---|---|---|---|
| `mpas842-dbl-rgiva-001` | RGIVA | 51044944678 | Intel | 1988080473 B | `9b0fef33d4e06bc5b1508f17d0422ac28dfca3a264ad44430ef2af8225e024d4` |
| `mpas842-dbl-rgiva-002` | RGIVA | 51083336323 | AMD | 1988080493 B | `6b4a846edf0468ce5246d4700fa9621fc16b3a77c9b5b626e0c16e3a3dbc348d` |
| `mpas842-dbl-rgivb-001` | RGIVB | 51036938683 | Intel | 1995888211 B | `5597ca9041126678ff973dd021d97ced9e2b98fa06a1d2d18912c80e4a4c10c0` |
| `mpas842-dbl-rgivb-002` | RGIVB | 51070121839 | AMD | 1995888198 B | `169fee4eece47283112ad2232fcc212837f40a5f6548476b3ce1a756032c43ad` |
| `mpas842-dbl-rgivc-001` | RGIVC | 51042958006 | Intel | 1989239887 B | `5b92b07a797451d4ba3a678606cd6e7f5f090e083181dc8d4167c2cdcfae14e8` |
| `mpas842-dbl-rgivc-002` | RGIVC | 51076577519 | AMD | 1989239915 B | `526cc99304c143569f853061b4441a3159732561d4a8b09473a23255b2370c6b` |
| `mpas842-dbl-rgcpiva-001` | RGCPIVA | 51049783498 | Intel | 2288086904 B | `cac9659021fd1763085ab8be196ba3c5b99dc0c5b8965f28e3d348f7f5bc0d4a` |
| `mpas842-dbl-rgcpiva-002` | RGCPIVA | 51087873519 | AMD | 2288086850 B | `27e09bf7dd997aa20f4db18f9210742326e0271133a53ea448fe7df26176d6d9` |
| `mpas842-dbl-rgcpivb-001` | RGCPIVB | 51036971351 | Intel | 2281365401 B | `a8973b60f46c7b4453efc7fc13205e9fb9454a29666df63c751fe810d00b776e` |
| `mpas842-dbl-rgcpivb-002` | RGCPIVB | 51076559337 | AMD | 2281365379 B | `0244f8c803e2c266ebd4e50a1f1d91a56d275d4a44bc429052730756067adb96` |
| `mpas842-dbl-rgcpivf-001` | RGCPIVF | 51036955529 | Intel | 1282418166 B | `27a9122506f524afeecf01e517cab630058e795645e5580944668f7e6a55d9a1` |
| `mpas842-dbl-rgcpivf-002` | RGCPIVF | 51072288349 | AMD | 1282418191 B | `8a4ff9cdc5eef81e62f43cc85fd12b685df9ad8ebe4946ba38c9696cec10aaeb` |
| `mpas842-dbl-rgivbp4-001` | RGIVBP4 | 51050771448 | Intel | 1995963866 B | `ce99730900e69b3abc9407b4b47e1e35e07a3b582cbb2d76f3a64d9a6179019e` |
| `mpas842-dbl-rgivbp4-002` | RGIVBP4 | 51087892288 | AMD | 1995963804 B | `4df402b54a58e27e28e44738819700458f994b91a2276c5f4893d27f07b53c2d` |
| `mpas842-sgl-rgiva-001` | RGIVA | 51064837463 | Intel | 1076470320 B | `34ff5f51336d0d071effcb2d4044f4e25a03a8194ba05553964775c68386a9a4` |
| `mpas842-sgl-rgiva-002` | RGIVA | 51105389020 | AMD | 1076470379 B | `f4962e57fdb2b42451dc6f26eb99e6b5cb8e13ef6b140bd8afdd0fad7be98670` |
| `mpas842-sgl-rgivb-001` | RGIVB | 51050788058 | Intel | 1080852415 B | `f944191f91a254c467338d6a266b1033e97521b48874d564f99fb3719605b71e` |
| `mpas842-sgl-rgivb-002` | RGIVB | 51090226133 | AMD | 1080858518 B | `de2fdf3b5fd962528da83b72e28b03b5147dc279e0513364966a9f018c9f743c` |
| `mpas842-sgl-rgivc-001` | RGIVC | 51058800151 | Intel | 1077113280 B | `caf355e821e90b978d677f2da1499cf5b887df93bfb427143ce05e94b2dacf93` |
| `mpas842-sgl-rgivc-002` | RGIVC | 51100725787 | AMD | 1077117951 B | `6a88502779b7dd93988e112f15f9ccdab1cdc7faf50151214123f5a782a549cf` |
| `mpas842-sgl-rgcpiva-001` | RGCPIVA | 51064856531 | Intel | 1338453534 B | `f7fc9d6781410dfd6bd2efffc7602bcb5460d8ba11d44ef80fea8a0bbc6b6b2f` |
| `mpas842-sgl-rgcpiva-002` | RGCPIVA | 51107756338 | AMD | 1338453345 B | `841fb916b8e8b04160109b04e04f0744dbd300daad379e4c0f361582ce3d8bfa` |
| `mpas842-sgl-rgcpivb-001` | RGCPIVB | 51058782444 | Intel | 1333604865 B | `5cb3d0c796ace74b1569e43e7f0302c2a95162084f9f5a735de699faaac3ca91` |
| `mpas842-sgl-rgcpivb-002` | RGCPIVB | 51097271131 | AMD | 1333604924 B | `db657ea78f7db776bf959c349c9d1f7268233242bc15f2a8412101b507154da0` |
| `mpas842-sgl-rgcpivf-001` | RGCPIVF | 51054753863 | Intel | 708677625 B | `d8e722febcb2645e12e23cf62d56ff37df0655eedccd3756d7f9fab4010f35a9` |
| `mpas842-sgl-rgcpivf-002` | RGCPIVF | 51094918771 | AMD | 708677607 B | `35ee2b2cf38da15d1ff04445e20eb485fa00d41597147b99ea7d80baf99ab9dd` |
| `mpas842-sgl-rgivbp4-001` | RGIVBP4 | 51067982870 | Intel | 1080805307 B | `bdb0b4cac3552e68f4c2b0a33c77b4c40e8167693e5bc272648d4bf1279ba41a` |
| `mpas842-sgl-rgivbp4-002` | RGIVBP4 | 51107776524 | AMD | 1080818483 B | `e4621875afd4b4e0713e10b1924c164a942057fc98eab3f7fa8bc6c9b2c641c5` |

## Hourly radiation on 8 and 16 ranks, and with dynamics options: RGIVP8, RGIVP16, RGCPIVP8, RGCPIVP16, RGIVDY, RGCPIVDY

Both radiation intervals 01:00:00 ([ci/rgiv](ci/rgiv/README.md)). Intel -001 and AMD -002 compared by refcompare, every run a
success. Runs: dbl-rgivp8 51693151145, dbl-rgivp16 51693829708, dbl-rgcpivp8 51694509432, dbl-rgcpivp16 51699827286, dbl-rgivdy 51694535001, dbl-rgcpivdy 51695223190, sgl-rgivp8 51693164470, sgl-rgivp16 51693842217, sgl-rgcpivp8 51694522524, sgl-rgcpivp16 51700510499, sgl-rgivdy 51695209631, sgl-rgcpivdy 51695237131.

| release | case | run | CPU | archive | SHA-256 |
|---|---|---|---|---|---|
| `mpas842-dbl-rgivp8-001` | RGIVP8 | 51663701109 | Intel | 3093397864 B | `3f45062e2690c72f024e30bd5dc7c68e9a8bb87f72870959b594e5b0ba0ca90c` |
| `mpas842-dbl-rgivp8-002` | RGIVP8 | 51677729550 | AMD | 3093397760 B | `ff8bea4423610e51659c15f19f67e1e2c9c8bc6ba4f30e5ab96dc150811e3a24` |
| `mpas842-dbl-rgivp16-001` | RGIVP16 | 51663730810 | Intel | 3093573025 B | `57f604b0162aa2abf12c5d92b056f6c86741f2d158dda8b31e8b6436842b9f21` |
| `mpas842-dbl-rgivp16-002` | RGIVP16 | 51681119854 | AMD | 3093573170 B | `9a08ba9f69e1ac2f9d8db458bb10495d245783d0e41dde269f7da631af584b73` |
| `mpas842-dbl-rgcpivp8-001` | RGCPIVP8 | 51663760796 | Intel | 3433978599 B | `2405762becf4046b42605f124a6fd2bd482e3eed7b9352e0557d468c6cf07bf1` |
| `mpas842-dbl-rgcpivp8-002` | RGCPIVP8 | 51681147787 | AMD | 3433978495 B | `648bd9b6cbf72051e78d4d5faa2e77da7a48a155b3e72ea2556c1d8caf0c3fab` |
| `mpas842-dbl-rgcpivp16-001` | RGCPIVP16 | 51672772685 | Intel | 3433749778 B | `8cd41da9b5d0500298f838e91eb33b27874059ce5951757e0daa58da814f0ae9` |
| `mpas842-dbl-rgcpivp16-002` | RGCPIVP16 | 51690476446 | AMD | 3433750589 B | `05e51bdfc2b395bb2b50946a396913f59e72147c678f4d6f8040c9ba52614f1b` |
| `mpas842-dbl-rgivdy-001` | RGIVDY | 51668422508 | Intel | 1989340903 B | `1a4b3759e6d7f76b20a26e177f2b67ac0744304a7176d9080af07031ce2eaf0a` |
| `mpas842-dbl-rgivdy-002` | RGIVDY | 51686559295 | AMD | 1989342300 B | `bbe738abe2b64eb883d69553a5241a3a8de914a6942722c5dd8a64ad67eacc35` |
| `mpas842-dbl-rgcpivdy-001` | RGCPIVDY | 51670594610 | Intel | 2280230993 B | `b780b8b97657b47e321b1a6b5b6e43d511d0e55433ddbbce845fd6298d4c1b62` |
| `mpas842-dbl-rgcpivdy-002` | RGCPIVDY | 51689834688 | AMD | 2280232042 B | `c0a1017d7a6b0ffc3a9d5784b7b738b6ac8ca72b3628971e05317280a50406e2` |
| `mpas842-sgl-rgivp8-001` | RGIVP8 | 51663715777 | Intel | 1589351918 B | `6cd00cdd4e9fa1fd410d9aba5de654f35d9345284f6384bcf6e81d891e5b59bc` |
| `mpas842-sgl-rgivp8-002` | RGIVP8 | 51681105629 | AMD | 1589351800 B | `7ecc3cc71fa537f31ebe5a28cceb1cad8a2f434d708bb761ee667be748dca88a` |
| `mpas842-sgl-rgivp16-001` | RGIVP16 | 51663745777 | Intel | 1589344827 B | `b2e7c24093c90c2429be875d68f9bd5e98d991bbaa284612e5423cf3f585f6d4` |
| `mpas842-sgl-rgivp16-002` | RGIVP16 | 51681133553 | AMD | 1589345061 B | `ba8d30e533d1d91fe9d7ab71376a970adf868e5401c88aedccf5ca2f916be163` |
| `mpas842-sgl-rgcpivp8-001` | RGCPIVP8 | 51663775162 | Intel | 1868859875 B | `02094a59b908982e7409a3399725b1d3162ee5077ebeb42bc41714980c0c2bb8` |
| `mpas842-sgl-rgcpivp8-002` | RGCPIVP8 | 51685904351 | AMD | 1868860503 B | `f0506a6c59ad145059bc67c34aadc949596a4ac24d7c890f90bb8ac5113212e0` |
| `mpas842-sgl-rgcpivp16-001` | RGCPIVP16 | 51676308242 | Intel | 1868829473 B | `bc2aa9e99b58f6c5682819e09f0f5fb89707bd1b47edf7321c05742afbce7586` |
| `mpas842-sgl-rgcpivp16-002` | RGCPIVP16 | 51692477599 | AMD | 1868830964 B | `7c7edf6c1ce9342f24046be8afd074f7a41073eeab6467e39c6d1ad3bd598cdc` |
| `mpas842-sgl-rgivdy-001` | RGIVDY | 51669157094 | Intel | 1076574019 B | `6cacaad8d6f4fc97d0109037df26274793145e0b42a55d56279d9df2b6009aa7` |
| `mpas842-sgl-rgivdy-002` | RGIVDY | 51687253897 | AMD | 1076574088 B | `e7859c6084a77de9990d59983d39c2d7e5f46dda5fec60154e041d2bc29f49e9` |
| `mpas842-sgl-rgcpivdy-001` | RGCPIVDY | 51671336097 | Intel | 1333040594 B | `e82095f551e07b8518206ee1fec42a7635703d230e342cd7ddf60265062c599c` |
| `mpas842-sgl-rgcpivdy-002` | RGCPIVDY | 51689846715 | AMD | 1333041767 B | `8d18ec022f4bf8a4f5742aaf4b985ac1b07677b173fb43f28527e5a856bbf7da` |

## The variable-resolution mesh on 8 ranks and the year end on 4: RGV48RP8, RGCPV48P8, RGYEP4, RGCPYEP4

x5.30210 on NCAR's METIS partition ([ci/rgv48](ci/rgv48/README.md)) and RGYE and RGCPYE on 4 ranks ([ci/rgye](ci/rgye/README.md)).
Intel -001 and AMD -002 compared by refcompare, every run a success. Runs: dbl-rgv48rp8 51771558519, dbl-rgcpv48p8 51773394812, dbl-rgyep4 51775931466, dbl-rgcpyep4 51777203460, sgl-rgv48rp8 51772792388, sgl-rgcpv48p8 51774627257, sgl-rgyep4 51776568160, sgl-rgcpyep4 51777818530.

| release | case | run | CPU | archive | SHA-256 |
|---|---|---|---|---|---|
| `mpas842-dbl-rgv48rp8-001` | RGV48RP8 | 51714616637 | Intel | 7215067693 B | `658da910461c7c96c7b46b62e5590848cbf93a4ad7ae277e85f721bccf48b0aa` |
| `mpas842-dbl-rgv48rp8-002` | RGV48RP8 | 51735010853 | AMD | 7215067766 B | `f0f005c14a25f995e1c80615519aa304a582389d9e09a98f3b9bda71252e318c` |
| `mpas842-dbl-rgcpv48p8-001` | RGCPV48P8 | 51714642459 | Intel | 7622402906 B | `a4e7ad8dc4882fc7d419a02466d52a420ca9cad0534cadd7a03d67e78ada02e5` |
| `mpas842-dbl-rgcpv48p8-002` | RGCPV48P8 | 51745518358 | AMD | 7622402798 B | `941f1d2e49b2f8c2d0b58122fbf12bacee48c20810c730a04ba684340ee6ccb6` |
| `mpas842-dbl-rgyep4-001` | RGYEP4 | 51714666884 | Intel | 2548977047 B | `e4aa2c9c4224b333941e401a78981831f806a6b58bb4fa126c48ac5b54df844f` |
| `mpas842-dbl-rgyep4-002` | RGYEP4 | 51746893667 | AMD | 2548977152 B | `f178c6706f714ddc339a81b515db4edba8824ccad8d2160ed48be0d3d32a061f` |
| `mpas842-dbl-rgcpyep4-001` | RGCPYEP4 | 51732457845 | Intel | 2852669401 B | `2e68a2344fc5e33978e7e4219362641f832e56b223c283b54997d98e85cde76d` |
| `mpas842-dbl-rgcpyep4-002` | RGCPYEP4 | 51760033384 | AMD | 2852669491 B | `10e7a3ef715e05e52d8bbfa4319012838dbbde6329c44b6ceb948ddfa5e48753` |
| `mpas842-sgl-rgv48rp8-001` | RGV48RP8 | 51714629512 | Intel | 3515078275 B | `811cf717b9be5a4fa960ec7899aa48b964f0f62151a540c58152ac3f283a44f4` |
| `mpas842-sgl-rgv48rp8-002` | RGV48RP8 | 51741557206 | AMD | 3515078283 B | `16982be55e413e6dd4b64d09aac17249ef8f57aa6c45422482780e6cf52857d7` |
| `mpas842-sgl-rgcpv48p8-001` | RGCPV48P8 | 51714654219 | Intel | 3823368592 B | `644ad1d525a1e298b035af77e63e66258bae56b16b4a3869b1b3c50e2197fc1c` |
| `mpas842-sgl-rgcpv48p8-002` | RGCPV48P8 | 51746880074 | AMD | 3823368486 B | `1d9bfcc274bdc07630ca5c36f66e46b47e315aeb1b137c057099e71761814e01` |
| `mpas842-sgl-rgyep4-001` | RGYEP4 | 51714679898 | Intel | 1340151609 B | `a639773cf974e32cfc9fa2038307ada53fc7c9a2dc52ddaef5c192e54d591565` |
| `mpas842-sgl-rgyep4-002` | RGYEP4 | 51746908383 | AMD | 1340151493 B | `daf0f7dc5217cc5dca5c4f5069a583542e6233446723bef561624d4c90866609` |
| `mpas842-sgl-rgcpyep4-001` | RGCPYEP4 | 51733741461 | Intel | 1605519139 B | `a16b34891f4ff25bcc8dff834462bfd92ec8a00af89704da2ddbd631201bfb26` |
| `mpas842-sgl-rgcpyep4-002` | RGCPYEP4 | 51770926364 | AMD | 1605519159 B | `ebc73cff72935e531747c8c11f6b6b17c8bf2a10d4c0d7f6630988a25ed70dbf` |

## Fine uniform regional meshes with convection_permitting (ci/rgcpf)

RGCPF10, RGCPF08, RGCPF06, RGCPF05 and RGCPF03 (`FINE_CASES`, [ci/rgcpf](ci/rgcpf/README.md)): regular hexagons of 10, 8, 6, 5 and 3 km (4375 cells, 2779 of
them interior) centred at 17.0 N, 94.6 E, made by MPAS-Tools' project_hexes; 12 October 2026 00 UTC, steps 0-10, a 12 h (3 km: 6 h) forecast
and the restart from its first checkpoint (05:00; 3 km: 02:30), equal to the forecast in every variable. Each run's two trials were identical. Intel -001 and AMD -002 have the
same bytes in every case file: `refcompare` runs dbl-rgcpf10 50942180404, dbl-rgcpf03 50956389986*, sgl-rgcpf10 50963634439, sgl-rgcpf03 50963640086,
dbl-rgcpf08 50990055300, dbl-rgcpf06 50990060044, dbl-rgcpf05 50991330392, sgl-rgcpf08 50990064870, sgl-rgcpf06 50990069300, sgl-rgcpf05 50990073576
(* ends as failed: its only entries are `MISSING recipe/ci/...` for recipe files of other cases added between the two runs).

Interior columns in which the schemes act (double precision). `config_mynn_edmf_output` is 0 in the references, so their edmf_* fields are zero;
the plumes were counted in `mpasdebug` runs with it set to 1 (RGCPF10 50941809122, 08 50990078635, 06 50990083690, 05 50991335324, 03 50947582259), which reproduce the reference's checkpoint fields:

| | RGCPF10 | RGCPF08 | RGCPF06 | RGCPF05 | RGCPF03 |
| --- | --- | --- | --- | --- | --- |
| MYNN plumes, largest hourly count | 2508 | 2439 | 2318 | 2270 | 1963 |
| MYNN plumes with cloud water, largest hourly count | 625 | 756 | 711 | 1048 | 1312 |
| Grell-Freitas deep convection at 05:00 / 10:00 (3 km: 06:00) | 84 / 588 | 90 / 750 | 57 / 784 | 45 / 684 | 109 / 725 |
| Boundary-layer clouds at 05:00 | 2252 | 2375 | 2637 | 2761 | 2779 |

| Tag | Case | Run | CPU | Size | Archive SHA-256 |
| --- | --- | --- | --- | --- | --- |
| `mpas842-dbl-rgcpf10-001` | RGCPF10 | 50922050671 | Intel | 1965097640 B | `fdd6722a8fb9b228943b4ddff5826f3fb2bdfc56d1194001aaf949773f5ff34d` |
| `mpas842-dbl-rgcpf10-002` | RGCPF10 | 50922981421 | AMD | 1965097408 B | `7ee7ed3d6fd32950e11dbe9c79b4c720355eb560cb2ea8b788997d27818a9807` |
| `mpas842-sgl-rgcpf10-001` | RGCPF10 | 50949931933 | Intel | 1020554717 B | `79a51f9fb4de18f4b302cdfb64ca7519c07a0a02358b70d353066d607cfe995c` |
| `mpas842-sgl-rgcpf10-002` | RGCPF10 | 50947604529 | AMD | 1020554400 B | `28ef3bf7564095cbdd166839eabdd2a585add56f12c78c75bada3fe838100259` |
| `mpas842-dbl-rgcpf03-001` | RGCPF03 | 50925687118 | Intel | 1631681772 B | `6a39997d9e9614c6b3e318852618036fc5376c969ca739013c8a3705729f68d9` |
| `mpas842-dbl-rgcpf03-002` | RGCPF03 | 50923008512 | AMD | 1631678221 B | `50a559442ffdaa5fd7dba6f495670402a37173eebeb57573927bfdaa89bb8037` |
| `mpas842-sgl-rgcpf03-001` | RGCPF03 | 50947609471 | Intel | 861925282 B | `6db8f5648948a348b081317be2b63e6e8e133ce7b67479913cddad2b03ad9441` |
| `mpas842-sgl-rgcpf03-002` | RGCPF03 | 50947615031 | AMD | 861925685 B | `83f3a4cf585ba557cfdf9bfabfddf336161faa0884f2f14eadf2fe5ba583fcd4` |
| `mpas842-dbl-rgcpf08-001` | RGCPF08 | 50964499501 | Intel | 1963923824 B | `4e75483a2a6932c28046b348fa5556f1cc40092f150da7307972c4c273e3d309` |
| `mpas842-dbl-rgcpf08-002` | RGCPF08 | 50963669583 | AMD | 1963923675 B | `fa8378aaf88a676ee08927ef2c1a957f3bb02791533b6d13b062188d1405fb48` |
| `mpas842-sgl-rgcpf08-001` | RGCPF08 | 50966087076 | Intel | 1019735946 B | `a39590ddb7924c1823a4e14db8d11dfcebca09d66fcadbb65904af7922860aba` |
| `mpas842-sgl-rgcpf08-002` | RGCPF08 | 50963680626 | AMD | 1019735887 B | `f4f07065f76c359b57d586d6cf76c4106a1c8e7332c13447b364755fe4a72ca5` |
| `mpas842-dbl-rgcpf06-001` | RGCPF06 | 50966097018 | Intel | 1970213545 B | `3650e14421a1d1c42cfd9bac7f4b13e337c33c8dab5cdbbf1aa46f73cef37fa7` |
| `mpas842-dbl-rgcpf06-002` | RGCPF06 | 50964532704 | AMD | 1970213632 B | `a04afe370426438d3876a0f418646c280649a1dfade8e7cc5c3421aad07ca147` |
| `mpas842-sgl-rgcpf06-001` | RGCPF06 | 50963698170 | Intel | 1022698989 B | `2ebd8d89d00ec1b96ec2bf7b6c5689952f62e4608123beb350c776a56c9707bc` |
| `mpas842-sgl-rgcpf06-002` | RGCPF06 | 50963704138 | AMD | 1022715233 B | `c5921f8494a1905fc83ca75daacc728495044aa5f29dcdca7df097699e64f673` |
| `mpas842-dbl-rgcpf05-001` | RGCPF05 | 50964544170 | Intel | 1975147560 B | `ce250b2f14b43ec1888a65486339a724f9988743152c5a19e89c469bb36a338f` |
| `mpas842-dbl-rgcpf05-002` | RGCPF05 | 50965329839 | AMD | 1975147520 B | `da97a92ee688c0e9bae3a12a29e54f5bba65ef273df7f5c92001477ed2aaee97` |
| `mpas842-sgl-rgcpf05-001` | RGCPF05 | 50963722608 | Intel | 1024575201 B | `2d309ff314fc58ecd4eec5e1116ded33722f3a287744c7b9029a80820c057431` |
| `mpas842-sgl-rgcpf05-002` | RGCPF05 | 50963729090 | AMD | 1024575221 B | `a388f8561be1e4c39937f5f60b660c57a1b9b48cce5856f45cb9e42e81b40af8` |

## Regional meshes with their tool's own meshDensity (ci/rgcpt)

RGCPT06, RGCPT03, RGLT15, RGLT05 and RGCPVL ([ci/rgcpt](ci/rgcpt/README.md)): four meshes of MPAS-Tools' `project_hexes` with the `meshDensity` the tool
writes (dx 6035 to 6069, 2756 to 2791, 14835 to 15034 and 4987 to 5009 m) and an MPAS-Limited-Area cut of x5.30210 (48 to 240 km); `convection_permitting`
in RGCPT06, RGCPT03 and RGCPVL, `mesoscale_reference` in RGLT15 and RGLT05; 12 October 2026 00 UTC, steps 0-10, a 12 h (RGCPT03: 6 h) forecast and the
restart from its first checkpoint (05:00; RGCPT03: 02:30). Each run's two trials were identical. Intel -001 and AMD -002 are identical in
every file: `refcompare` runs dbl-rgcpt06 51100033690, dbl-rgcpt03 51140704337, dbl-rglt15 51103509082, dbl-rglt05 51134146056, dbl-rgcpvl 51115102872,
sgl-rgcpt06 51144041396, sgl-rgcpt03 51168786875, sgl-rglt15 51142888231, sgl-rglt05 51168794957, sgl-rgcpvl 51153823968 (0 differences each).

| Tag | Case | Run | CPU | Size | Archive SHA-256 |
| --- | --- | --- | --- | --- | --- |
| `mpas842-dbl-rgcpt06-001` | RGCPT06 | 51006104424 | Intel | 2001965474 B | `9bf9a5190103f9dd0f2c511a633dbc374697d9867edc345360a2356003e8cf4b` |
| `mpas842-dbl-rgcpt06-002` | RGCPT06 | 51065490838 | AMD | 2001969079 B | `15273e58d11196065575ebd0ba8c6be0f86b618208365936ee225bff8047cc97` |
| `mpas842-sgl-rgcpt06-001` | RGCPT06 | 51036778057 | Intel | 1040189054 B | `4e7a0fcbda5372cf608ad5cd6e182f244e35aa7b0dc378b5ef488ba9d988fab5` |
| `mpas842-sgl-rgcpt06-002` | RGCPT06 | 51115095332 | AMD | 1040190709 B | `de24362a05e2012e15744b71d459ebfcf1d60965cf1bd8219410a8b1ae70bb55` |
| `mpas842-dbl-rgcpt03-001` | RGCPT03 | 51020688987 | Intel | 1779496051 B | `3ad6b2711056d2ac57154bf1e2f4302bcdeb3b1926ff9640d326927567074015` |
| `mpas842-dbl-rgcpt03-002` | RGCPT03 | 51100024656 | AMD | 1779498342 B | `0f1124854fb02f76cb6430d2979402e15b1f5ae576f781fa149f5f79b2cd98f2` |
| `mpas842-sgl-rgcpt03-001` | RGCPT03 | 51065482916 | Intel | 935323465 B | `353069993340202fa3bfb5e75f4d1a02096b6b1ad12cdaff6c8fc4aa840e3d56` |
| `mpas842-sgl-rgcpt03-002` | RGCPT03 | 51144026471 | AMD | 935323111 B | `25b75f58ec8530829be34b4a06aeac01200ff540ecc540e1820434bfa11da51d` |
| `mpas842-dbl-rglt15-001` | RGLT15 | 51008304343 | Intel | 1711941124 B | `9d1a256849ff0f53a91085c879f725505c5bacc2202d0097208eeefd51edbb8b` |
| `mpas842-dbl-rglt15-002` | RGLT15 | 51087263110 | AMD | 1711946452 B | `a91d57d3a5f61934874e439bd021a94e0250617219e47af70262f946d06a26ea` |
| `mpas842-sgl-rglt15-001` | RGLT15 | 51050463703 | Intel | 787693644 B | `aa48b7da250fae0959429572f192ebca6d10e75086b9bbc7b5ccc3e2cdeeacd7` |
| `mpas842-sgl-rglt15-002` | RGLT15 | 51134139449 | AMD | 787675381 B | `af9baed4fcfc307a5b3ae7b0c4a8e33719e753505dad7c28670a47aa316b5def` |
| `mpas842-dbl-rglt05-001` | RGLT05 | 51024760168 | Intel | 1908147817 B | `471d05716e9d2e80789b58af71250bbabc42c828d742c9562078e1d4ecb52c82` |
| `mpas842-dbl-rglt05-002` | RGLT05 | 51103496062 | AMD | 1908148873 B | `a0cc84f0ea1071e6e077ea688f63c0089a076f894f66f29c31193967191ce950` |
| `mpas842-sgl-rglt05-001` | RGLT05 | 51064441771 | Intel | 870718428 B | `def06e4803c69227406f0b897a26c62b98994fad4c98a9f208d2dce5b9592c7f` |
| `mpas842-sgl-rglt05-002` | RGLT05 | 51144033528 | AMD | 870662913 B | `7c09bb956ad8f49c6892c792a77777b26d394b8c2da99647ee862c5aac2cdfb5` |
| `mpas842-dbl-rgcpvl-001` | RGCPVL | 51006117589 | Intel | 2891028331 B | `224f789bdf16bc0a9e1db9ffb1c181075bcac7773f0485902d70130c013cd782` |
| `mpas842-dbl-rgcpvl-002` | RGCPVL | 51093066038 | AMD | 2891032143 B | `363cec375fffbefe0ed972105ef314b5af3f7a4b4f7633e595ea8da1b5864e3a` |
| `mpas842-sgl-rgcpvl-001` | RGCPVL | 51052410575 | Intel | 1492699139 B | `3c4ed67b84dd37eee2d67697e376e46380def2cef27cd838d630c1d72b163622` |
| `mpas842-sgl-rgcpvl-002` | RGCPVL | 51140696663 | AMD | 1492699261 B | `2cdf1ff0f1b0408aa5fed45387893111bd9a6bfcb31f401612e2b4bb15dca2a6` |

## RGKF120 and RGKFR48 (Kain-Fritsch on finer cells, FP64 and FP32)

RGKF120 (x1.40962, 120 km) and RGKFR48 (x5.30210 turned, 48 to 240 km) run Kain-Fritsch where its closure time leaves 3600 s
([ci/rgkf](ci/rgkf/README.md)): steps 0-10, a 24 h (RGKFR48: 9 h) forecast and the restart run from 12:00 (04:36). The Intel and AMD
runs are identical in every file: `refcompare` runs dbl-rgkf120 51276937666, sgl-rgkf120 51312821379 (452 files, 38 NetCDF each),
dbl-rgkfr48 51319620104, sgl-rgkfr48 51314750284 (448 files, 30 NetCDF each), 0 differences each.

| Tag | Case | Run | Runner CPU | Archive | SHA-256 |
| --- | --- | --- | --- | --- | --- |
| `mpas842-dbl-rgkf120-001` | RGKF120 | 51181655931 | Intel | 10036028610 B | `ab22ea84e16d03fcede9706743d5fbdf879e090af84fbe16a81d1cbf709c4df6` |
| `mpas842-dbl-rgkf120-002` | RGKF120 | 51222620399 | AMD | 10036028442 B | `3133ab96a195c576a2fe57b3f327ca3b11fd225b52dc8372888e0b563cc4c32c` |
| `mpas842-sgl-rgkf120-001` | RGKF120 | 51265347967 | Intel | 4719053181 B | `e1a7982c28aed91af4b66f360a3d78df6ec5a7d1502cbbc2834d244f130241fd` |
| `mpas842-sgl-rgkf120-002` | RGKF120 | 51276931872 | AMD | 4719053219 B | `52786796d134617bdb578e049fb8dede647470fb297f294ac5363b7c49073f42` |
| `mpas842-dbl-rgkfr48-001` | RGKFR48 | 51234316436 | Intel | 7027943043 B | `e2754df07e45d7d5e69dbe8976b943802135276455d71bca11279329d85e7900` |
| `mpas842-dbl-rgkfr48-002` | RGKFR48 | 51270433913 | AMD | 7027943153 B | `522ba0d4523f4d46a278370dcdc8aa6bf504b92d484ab887e1dfab90136be730` |
| `mpas842-sgl-rgkfr48-001` | RGKFR48 | 51277814695 | Intel | 3436691557 B | `90bea553188f9b064f601b6f5950995f2aeef26fcaa13b949b7dcaa2b8a5c8e1` |
| `mpas842-sgl-rgkfr48-002` | RGKFR48 | 51276926479 | AMD | 3436691637 B | `15b604367f3eff332d950e28ef308e2416137625af06b23e3e984b6d643a2b1f` |

RGCPLP4, RGCPLP8, RGCPLRP4, RGCPLRP8, RGCPF10P4, RGCPF06P3, RGCPF06P4, RGCPF06P16, RGCPF03P4 and RGCPF03P8 run `convection_permitting` on a
limited area on 3, 4, 8 and 16 MPI ranks ([ci/rgcplp](ci/rgcplp/README.md)). -001 (AMD) and -002 (Intel) are identical in every output
(`refcompare`): sgl-rgcplp 51464911367, dbl-rgcplp 51464059546, dbl-rgcpf06p4 51465743000, sgl-rgcpf10p4 51466587749, dbl-rgcpf10p4 51466581610, sgl-rgcpf03p4 51467409251, sgl-rgcpf06p4 51465749382, dbl-rgcpf03p4 51467403457, dbl-rgcpf06p3 51468214656, sgl-rgcpf06p3 51470657807, sgl-rgcpf06p16 51473070776, dbl-rgcpf06p16 51477870682, sgl-rgcpf03p8 51479477091, dbl-rgcpf03p8 51485721602.

| Tag | Cases | Run | Runner CPU | Archive | SHA-256 |
| --- | --- | --- | --- | --- | --- |
| `mpas842-dbl-rgcplp-001` | RGCPLP4, RGCPLP8, RGCPLRP4, RGCPLRP8 | 51353427504 | AMD | 3879176591 B (2 parts) | `ee15b6b8b6f3ab64a115f4c657a0dd298b6e03d8cc8efca58b174e9993c62b19` |
| `mpas842-sgl-rgcplp-001` | RGCPLP4, RGCPLP8, RGCPLRP4, RGCPLRP8 | 51352263307 | AMD | 2343875420 B (2 parts) | `dd6977b0cf6057910c38e1cdc9f40a5bb9a95b842173d04ddeadec440f03115b` |
| `mpas842-dbl-rgcpf06p4-001` | RGCPF06P4 | 51353456149 | AMD | 1970248761 B | `eb04b054bbeda771c61f30922e212028fabd34396baeb558ff1edc36a1e61d65` |
| `mpas842-sgl-rgcpf06p4-001` | RGCPF06P4 | 51353481166 | AMD | 1022814810 B | `a79830ce13350b7bac389723af0d292d11347d4d92c2d07769d7fe745f84b67a` |
| `mpas842-dbl-rgcpf10p4-001` | RGCPF10P4 | 51367536963 | AMD | 1965052193 B | `c731bd2f0464cc65168b04ce1556e33f19c584b10153c478de191aa0923e7150` |
| `mpas842-sgl-rgcpf10p4-001` | RGCPF10P4 | 51371945156 | AMD | 1020598373 B | `e978aacff09265e77d5357851808064fbe0cb1cb3cf1598f12a13f6ca7ce50d6` |
| `mpas842-dbl-rgcpf03p4-001` | RGCPF03P4 | 51371971006 | AMD | 1631673692 B | `4aa7f18397c6079301871fa1c1cea0bada5838a3a9671df8f88584aee9d94eb7` |
| `mpas842-sgl-rgcpf03p4-001` | RGCPF03P4 | 51394783507 | AMD | 862040292 B | `55139f321f9629434accdfd14531102085d31158e0d3b43e72f9c31f0a30715e` |
| `mpas842-dbl-rgcpf06p3-001` | RGCPF06P3 | 51381843725 | AMD | 1970120515 B | `126c37d1d219d29fa4a0e7bae9e3b40d59bdb13b04e7408b018735c750e7ac26` |
| `mpas842-sgl-rgcpf06p3-001` | RGCPF06P3 | 51381867271 | AMD | 1022661934 B | `c2d8989511941da853e40c759862c7a7c7892594099b541c8a4753a7594b6456` |
| `mpas842-dbl-rgcpf06p16-001` | RGCPF06P16 | 51394806340 | AMD | 1969885212 B | `220f326086143b30666819a0ceba67f90a11ff24b24ad595b8eac9657c6cf1a3` |
| `mpas842-sgl-rgcpf06p16-001` | RGCPF06P16 | 51394831849 | AMD | 1022559866 B | `3e73d47888013397c43d3c3d2e94333831d6fcb9bd9140f028e66c9749fbc9bf` |
| `mpas842-dbl-rgcpf03p8-001` | RGCPF03P8 | 51413684550 | AMD | 1631693930 B | `41843f761a3e9c650e4514d12128deda3bb22edf65eb0f4f4b57cf135e35f057` |
| `mpas842-sgl-rgcpf03p8-001` | RGCPF03P8 | 51414744573 | AMD | 862059121 B | `d070ced06f84d3d85b3064fd5e57f73760d4b644144974a6d9eea9b6a9a62864` |
| `mpas842-dbl-rgcplp-002` | RGCPLP4, RGCPLP8, RGCPLRP4, RGCPLRP8 | 51435826164 | Intel | 3879177983 B (2 parts) | `aa898780afdfaf1eeefdde299743650b4e15c924d11406533fed47a119cb2c19` |
| `mpas842-sgl-rgcplp-002` | RGCPLP4, RGCPLP8, RGCPLRP4, RGCPLRP8 | 51438744779 | Intel | 2343876545 B (2 parts) | `1bba60d21497e57259a37af169b822d6a9ff610f6079251c599d45c35723ac83` |
| `mpas842-dbl-rgcpf06p4-002` | RGCPF06P4 | 51440704012 | Intel | 1970229648 B | `65d03a8a74ff746f7e031f02701eef5a71c174351ce511656302f6eeafde6d62` |
| `mpas842-sgl-rgcpf06p4-002` | RGCPF06P4 | 51454204732 | Intel | 1022816724 B | `f87c642b940c0ffa22b393efc9b5904d569e7953f87b3d3fda400fd3be398d03` |
| `mpas842-dbl-rgcpf10p4-002` | RGCPF10P4 | 51452262930 | Intel | 1965051790 B | `fb2541ef8c0795f4e88adbb6e49fe0320ee6aa41e6ce652ecf4ca57c4e09e5a1` |
| `mpas842-sgl-rgcpf10p4-002` | RGCPF10P4 | 51450241596 | Intel | 1020598247 B | `cfd9aa05d3dde1a3fe43ccd61601a20bd369a2c2726a900c06abe5b2735d8ff2` |
| `mpas842-dbl-rgcpf03p4-002` | RGCPF03P4 | 51452283917 | Intel | 1631673296 B | `5d903fe6e0ad8d91f2acb92d345e57f8db4ef275bf4ef82605e16f010558212d` |
| `mpas842-sgl-rgcpf03p4-002` | RGCPF03P4 | 51452307559 | Intel | 862040753 B | `e72330f406a8d2f7a39209ec8b4de92d172ab201023a4d0c191b7aa7883d49d9` |
| `mpas842-dbl-rgcpf06p3-002` | RGCPF06P3 | 51452328566 | Intel | 1970238273 B | `73b7b92d5677405a2da86071aab948e2a4d015d844e25c021cff7948c37388af` |
| `mpas842-sgl-rgcpf06p3-002` | RGCPF06P3 | 51458707104 | Intel | 1022662598 B | `ec04e11b003598a650596211b8218d97ab819f2cb16e70fe4a3d874954f775df` |
| `mpas842-dbl-rgcpf06p16-002` | RGCPF06P16 | 51460523919 | Intel | 1970028401 B | `d81af48194c2f87d6751f16182fed0dc8c2a4532580c6dbf3aade0bda414dfde` |
| `mpas842-sgl-rgcpf06p16-002` | RGCPF06P16 | 51461432440 | Intel | 1022561617 B | `16bd5be37b55397236403a118159ad20aaacb07d3c595669f074efa507721c5f` |
| `mpas842-dbl-rgcpf03p8-002` | RGCPF03P8 | 51463213898 | Intel | 1631694854 B | `391c41b9ab39b6adccf3de7bd2ab75150ff90eb4bdc9d7907b2e9365bbf1916e` |
| `mpas842-sgl-rgcpf03p8-002` | RGCPF03P8 | 51462338430 | Intel | 862060599 B | `6f9e3c88061af477fe21700b9b6289f293acc9dd9f37a122919a9fe80134e4ab` |

RGCPT06P4, RGCPT03P4, RGCPVLP4, RGCPVLP8 (`convection_permitting`), RGLT15P3, RGLT15P4, RGLT15P16, RGLTVLP3 and RGLTVLP4 (`mesoscale_reference`) run regional meshes with
their tool's own `meshDensity` on 3, 4, 8 and 16 MPI ranks ([ci/rgltp](ci/rgltp/README.md)). -001 and -002 ran on CPUs of different vendors and are identical in every output
(`refcompare`): dbl-rgcpt06p4 51653063092, sgl-rgcpt06p4 51653831756, dbl-rgcpt03p4 51656077344, sgl-rgcpt03p4 51653837086, dbl-rgcpvlp4 51651542699, sgl-rgcpvlp4 51651547763, dbl-rgcpvlp8 51652310482, sgl-rgcpvlp8 51653057992, dbl-rglt15p3 51653842555, sgl-rglt15p3 51654578005, dbl-rglt15p4 51650782559, sgl-rglt15p4 51650787980, dbl-rglt15p16 51654582887, sgl-rglt15p16 51655330416, dbl-rgltvlp3 51646909634, sgl-rgltvlp3 51648451368, dbl-rgltvlp4 51649227608, sgl-rgltvlp4 51649998673.

| Tag | Cases | Run | Runner CPU | Archive | SHA-256 |
| --- | --- | --- | --- | --- | --- |
| `mpas842-dbl-rgcpt06p4-001` | RGCPT06P4 | 51519522914 | Intel | 2002031871 B (2 parts) | `78cc601d78fc66e1ba48274faa42aa3e841f0692412fa68466802fd8a7f12b34` |
| `mpas842-sgl-rgcpt06p4-001` | RGCPT06P4 | 51519539399 | AMD | 1040130683 B | `1df3575b3a07f5969f0f86cf459ca82087b63a818a68c44411ac9daf178e9ed1` |
| `mpas842-dbl-rgcpt03p4-001` | RGCPT03P4 | 51521768341 | AMD | 1779570704 B | `966c1c039b42be60bb41b9446124750f45c5a50829ff401a0ffdc3c5a539c120` |
| `mpas842-sgl-rgcpt03p4-001` | RGCPT03P4 | 51525611854 | AMD | 935252573 B | `20ab8ebe0b3cbafbe9d35aa8765ae79f392d97d44c2acd2719bb7cf73942eed3` |
| `mpas842-dbl-rgcpvlp4-001` | RGCPVLP4 | 51492006607 | Intel | 2891051248 B (2 parts) | `9274596f78f1766f3c512fa33c4f73f296f3dfb68c33f33aafeffdb928a4eafc` |
| `mpas842-sgl-rgcpvlp4-001` | RGCPVLP4 | 51492027161 | Intel | 1492601547 B | `411853ae858a1bb4d7ed13c60ebdf4de343bfc8a6d64f06b9f4b7a9ea2987e52` |
| `mpas842-dbl-rgcpvlp8-001` | RGCPVLP8 | 51511039611 | AMD | 2891074237 B (2 parts) | `cf248ecae340fdda7bed911b8834ab675af898f144d7a73e97730c6d43e3e4f0` |
| `mpas842-sgl-rgcpvlp8-001` | RGCPVLP8 | 51515040985 | AMD | 1492561322 B | `87f24f338ad26e218dcc82f9ea7038cd68a1bc5fb14122f263edce44859abff9` |
| `mpas842-dbl-rglt15p3-001` | RGLT15P3 | 51536414566 | AMD | 1711874115 B | `035f3d8941043f66ee93ef8775d190bc35f2bec4a247f25ee7db943d8dea2496` |
| `mpas842-sgl-rglt15p3-001` | RGLT15P3 | 51544480638 | AMD | 787690949 B | `c801aa02b8a29a55215d3c238c3b41c70181856fa0444a0ac2164bd61c696a18` |
| `mpas842-dbl-rglt15p4-001` | RGLT15P4 | 51503682478 | AMD | 1711830493 B | `3016d87c20ab73d8444ff8137dfac532e49d0f17312028cdaab4c1518b032a8e` |
| `mpas842-sgl-rglt15p4-001` | RGLT15P4 | 51503699050 | AMD | 787715704 B | `5e716082c80881d8dfbb1bd77a14994af02e53d82980deb5457c0a38b8e23aed` |
| `mpas842-dbl-rglt15p16-001` | RGLT15P16 | 51552005855 | Intel | 1711916171 B | `156f1053372b1fdac318626234a29d4fcbe16df52cb44644064c2d7529db49d4` |
| `mpas842-sgl-rglt15p16-001` | RGLT15P16 | 51560586024 | AMD | 787730849 B | `fe1e3652bd121b1ff5d31d71654355f862ae3dc6813a7339ef5e987539f58f44` |
| `mpas842-dbl-rgltvlp3-001` | RGLTVLP3 | 51514585542 | AMD | 2611351282 B (2 parts) | `455ca172d8903039f01598c77383a9b42d0b8cb69bb7598554bfea19c8281978` |
| `mpas842-sgl-rgltvlp3-001` | RGLTVLP3 | 51515023375 | AMD | 1237759263 B | `0e21c1586132b66a932e8529adfc16a3756146f7e7cad2ec95927d362c3144d2` |
| `mpas842-dbl-rgltvlp4-001` | RGLTVLP4 | 51491926209 | AMD | 2611327182 B (2 parts) | `5d949a507b897db67fa1b8ad62670142000be1557788558e4c1731d3058629ab` |
| `mpas842-sgl-rgltvlp4-001` | RGLTVLP4 | 51491943244 | AMD | 1237844558 B | `664df2b218c9c81f0b6d23467d057f81234d0956b8da5aa2de6ff28ec3d92eb7` |
| `mpas842-dbl-rgcpt06p4-002` | RGCPT06P4 | 51630634560 | AMD | 2002107805 B (2 parts) | `7c6bbdc14ba53cb422cc5f37078df27561c44108454e525b3300d631c2a06ea8` |
| `mpas842-sgl-rgcpt06p4-002` | RGCPT06P4 | 51629779871 | Intel | 1040130778 B | `4b240a2eefdbbcd5e45374b2596bc7439962184c81ce96347eca976eaad92705` |
| `mpas842-dbl-rgcpt03p4-002` | RGCPT03P4 | 51638945750 | Intel | 1779615339 B | `69bbf190e121d10859ce46df539217b53cda6ec1cfd49957f20e0d47d080352a` |
| `mpas842-sgl-rgcpt03p4-002` | RGCPT03P4 | 51637317816 | Intel | 935252474 B | `1192ffbbf543b98d8020092f2ff186630a8f1cb2076fec0e05c6dbd482e95856` |
| `mpas842-dbl-rgcpvlp4-002` | RGCPVLP4 | 51601406552 | AMD | 2891052897 B (2 parts) | `b774c784274ebd69498dc57961e8049dc7887ccb1e03192fe4c4b2d54d990d3c` |
| `mpas842-sgl-rgcpvlp4-002` | RGCPVLP4 | 51604036869 | AMD | 1492682122 B | `df4137768cd0d81a3e5ec4a1c2a6aadbff1b58a98b7315a9ead20b7b806e5c8a` |
| `mpas842-dbl-rgcpvlp8-002` | RGCPVLP8 | 51616229366 | Intel | 2891075652 B (2 parts) | `77e7f3ae13f16531350a9fbdfe2a9c0038a09c9973a7dfd410cb7e16c17aea85` |
| `mpas842-sgl-rgcpvlp8-002` | RGCPVLP8 | 51617117272 | Intel | 1492561516 B | `10bab842b7b5c997b2bb1298f642199567418a20ae412c4de5c117d8a365c07c` |
| `mpas842-dbl-rglt15p3-002` | RGLT15P3 | 51637336457 | Intel | 1711919882 B | `f16e2ac205502b3ffc986e5215cfd0a0f581a6dd335eadb5b636ad0f734e6d36` |
| `mpas842-sgl-rglt15p3-002` | RGLT15P3 | 51639755481 | Intel | 787691378 B | `91078b6587aa4da9f363ee4ee06233858b4bf74bb57e9889bfef2b8c1058fcbf` |
| `mpas842-dbl-rglt15p4-002` | RGLT15P4 | 51592084137 | Intel | 1711876444 B | `74bc1aa0c70af9b3515bc9b738639fd12183b15673df9f118701e487e199ad1e` |
| `mpas842-sgl-rglt15p4-002` | RGLT15P4 | 51594673274 | Intel | 787713075 B | `a1996fd11288996ed033dcad9c26e5bf5963aa1ffa451be25357d1f20bb82082` |
| `mpas842-dbl-rglt15p16-002` | RGLT15P16 | 51644540135 | AMD | 1711843979 B | `b4993a71f8d0657a73967da6f0a1b80ca0935c1d2dd44fa4ce767419f78387bf` |
| `mpas842-sgl-rglt15p16-002` | RGLT15P16 | 51647677683 | Intel | 787730968 B | `b82a7dbcd75b5a85728891475dd591327361958274dc0101c0f8235686421af7` |
| `mpas842-dbl-rgltvlp3-002` | RGLTVLP3 | 51569859214 | Intel | 2611351187 B (2 parts) | `1376a5a1c703090f417e747b18668e60c3b7984e381cd05cc531d937f16a0f2b` |
| `mpas842-sgl-rgltvlp3-002` | RGLTVLP3 | 51576465730 | Intel | 1237758609 B | `f9f111c019691e9af2431410cfe01e4c4dd31a58b747e629f2c93d16fc00bf95` |
| `mpas842-dbl-rgltvlp4-002` | RGLTVLP4 | 51583771570 | Intel | 2611328754 B (2 parts) | `47ab88f71d60b315010ef9b0851a51a5b417b60417d989d7a5cceb84f1b35b99` |
| `mpas842-sgl-rgltvlp4-002` | RGLTVLP4 | 51586288362 | Intel | 1237827266 B | `201c1799843bb1e180d5245a6806cf317d95643c828569cf77d5ff661997828b` |

## The ends of ranges: RGIVN, RGCPDT20, RGKFDT20, RGCPTHAS15, RGCPTHADT1, RGCPTHADT20, RGDYO, JWDT, RG60L, RGL60

`config_dt` 1200 s with a physics suite and SW `none` ([ci/rgiv](ci/rgiv/README.md)), 15, 60 and 1200 s with the aerosol-aware Thompson scheme ([ci/rgtha](ci/rgtha/README.md)), an odd number of acoustic steps on a limited area ([ci/rgdy](ci/rgdy/README.md)), the
baroclinic wave with `config_dt` 720 s, and two larger meshes: RG60's `x1.163842` ([ci/rg60](ci/rg60/README.md)) and 74554 cells cut from it ([ci/rgl](ci/rgl/README.md)). One rank.
-001 on Intel, -002 on AMD, compared by `refcompare` without a difference: dbl-rgdyo 51873471747, sgl-rgdyo 51876746328, dbl-rgkfdt20 51876170947, sgl-rgkfdt20 51877867652, dbl-rgcpdt20 51875585011, sgl-rgcpdt20 51877321999, dbl-rgivn 51875572699, sgl-rgivn 51876758291, dbl-rgcpthadt20 51901578394, sgl-rgcpthadt20 51902112796, dbl-rgcpthadt1 51898404727, sgl-rgcpthadt1 51900496748, dbl-rgcpthas15 51898717235, sgl-rgcpthas15 51900275946, dbl-jwdt 51879528611, sgl-jwdt 51880076541, sgl-rg60l 51880604795, dbl-rgl60 51883375143, sgl-rgl60 51882806588.
RG60L in FP64 did not fit into one job on the AMD runner (355 min): there RG60H, its first 1 h 36 min ([ci/rg60](ci/rg60/README.md)), was run on AMD, and its files of 00:00 and its checkpoint of 01:36 equal RG60L's byte for byte but for `config_run_duration`, `file_id` and `parent_id`.

| Tag | Case | Run | Runner CPU | Size | Archive SHA-256 |
| --- | --- | --- | --- | --- | --- |
| `mpas842-dbl-rgdyo-001` | RGDYO | 51868009531 | Intel | 696162017 B (1 part) | `3b6df0b904bbbf70e9381c9c7ce17d4c240f71d2e7d08572479f54615ef8feda` |
| `mpas842-dbl-rgdyo-002` | RGDYO | 51870889519 | AMD | 696162118 B (1 part) | `00d2f957ec1fa5a9c800b56fc6696d23bed8468f3df7e5aefd570b412d3ee131` |
| `mpas842-sgl-rgdyo-001` | RGDYO | 51869746051 | Intel | 332017810 B (1 part) | `3e9aeb2baf0b6eac0bd249f5bbcbb5813b73fdcb0546da7c2c538d9554f42fd2` |
| `mpas842-sgl-rgdyo-002` | RGDYO | 51873239364 | AMD | 332018386 B (1 part) | `8f96602b80e204b284f25d855bec98bf9b1f8b37e9cf1c1e435cbf65d89ac3d2` |
| `mpas842-dbl-rgkfdt20-001` | RGKFDT20 | 51868042545 | Intel | 1985999290 B (1 part) | `f58243ba92152d2abcdeb8bea1534d68e2ae010778858c86862a6aa1b79b4629` |
| `mpas842-dbl-rgkfdt20-002` | RGKFDT20 | 51872075603 | AMD | 1986000882 B (1 part) | `a4443aa7d8720b23f6248f7ac72b5255714ed34affda7232629900fb966c3da1` |
| `mpas842-sgl-rgkfdt20-001` | RGKFDT20 | 51867976888 | Intel | 1076739645 B (1 part) | `a3ec55c7f056f5d0b359dff0c25004dfd7ee2af6a869ffe8e8f0936bfd226692` |
| `mpas842-sgl-rgkfdt20-002` | RGKFDT20 | 51874984397 | AMD | 1076741099 B (1 part) | `d03c8688bdea7d8f7c87f1e9f62b507e691ee5b116cf0b8f9c7d039adab56e54` |
| `mpas842-dbl-rgcpdt20-001` | RGCPDT20 | 51868031593 | Intel | 2286624026 B (2 parts) | `cff02dd5739d916650ac56561e5d93612aa48bddd4391f5e41d627fa5e89f81c` |
| `mpas842-dbl-rgcpdt20-002` | RGCPDT20 | 51870909998 | AMD | 2286624102 B (2 parts) | `4c64a8ccbc4f1d94d58a48cd768c61a280fd9c5fe49b3c24600e30a864dbbddd` |
| `mpas842-sgl-rgcpdt20-001` | RGCPDT20 | 51870324473 | Intel | 1337317873 B (1 part) | `bf80cd1441597285e69a17ede03408b659db73cf4d89b7592b4b31be17eb08a0` |
| `mpas842-sgl-rgcpdt20-002` | RGCPDT20 | 51874374288 | AMD | 1337318718 B (1 part) | `1a47759c1a54bb88a8a41dbddd34f77c81f0d0eb913e8ed17c926d03bba9a673` |
| `mpas842-dbl-rgivn-001` | RGIVN | 51868020830 | Intel | 1991357104 B (1 part) | `4ba90fed5144b834bd01fec3cd251b1c6adc345d335fc9f864ffc394ed92ae2f` |
| `mpas842-dbl-rgivn-002` | RGIVN | 51870899577 | AMD | 1991357372 B (1 part) | `837eedeee775357c2a7994149f989fb2942367553989fcfaccdababbe4796acd` |
| `mpas842-sgl-rgivn-001` | RGIVN | 51870313054 | Intel | 1078645633 B (1 part) | `d132dea47d367ab492ca3d06b71fdcd145bcdf20517efdd253001b85daeb63b8` |
| `mpas842-sgl-rgivn-002` | RGIVN | 51874363831 | AMD | 1078646802 B (1 part) | `afbfb8f82274dd0dcd1dd5fee415faf80684a8b714fb967a460c3fb4937674da` |
| `mpas842-dbl-rgcpthadt20-001` | RGCPTHADT20 | 51895089350 | Intel | 2413744681 B (2 parts) | `41e5355291422128df4d04a9dd55af2282d9a4c16ab3a1bad66ba21a57767136` |
| `mpas842-dbl-rgcpthadt20-002` | RGCPTHADT20 | 51897846045 | AMD | 2413744658 B (2 parts) | `e0feae2829eb4c4ea5ac326d51021e7735ced4489bb0131882373b89ee96c1d4` |
| `mpas842-sgl-rgcpthadt20-001` | RGCPTHADT20 | 51895110594 | Intel | 1384745520 B (1 part) | `ea23d396bdcb31a442f4c7f4fec805a6aab2cfa0b6f33e7cd174170889748f16` |
| `mpas842-sgl-rgcpthadt20-002` | RGCPTHADT20 | 51898395301 | AMD | 1384745507 B (1 part) | `e53b091a5fc127ac82cd7d8570b3d52d11868ff356ebc9b5c0f17b397a5aeab8` |
| `mpas842-dbl-rgcpthadt1-001` | RGCPTHADT1 | 51895078208 | Intel | 2318013102 B (2 parts) | `d03eaefdd82a3bb43ec561560dca544e733b0cd7b6dc675582e352b6ebe8bb0b` |
| `mpas842-dbl-rgcpthadt1-002` | RGCPTHADT1 | 51895121202 | AMD | 2318013018 B (2 parts) | `28dbe0b73d38d016a786f07cc387127a86d025a18d6874026cb444446b4d0900` |
| `mpas842-sgl-rgcpthadt1-001` | RGCPTHADT1 | 51895100128 | Intel | 1344990101 B (1 part) | `12efc9980c887cb578d7fddb4c7d980eb859f2656fe0d7a97cc2c7135a1a390d` |
| `mpas842-sgl-rgcpthadt1-002` | RGCPTHADT1 | 51898385924 | AMD | 1344990148 B (1 part) | `961af686e897859c48eb955ce64adb8efe0ba7693a1efd193556ba4dce5ba135` |
| `mpas842-dbl-rgcpthas15-001` | RGCPTHAS15 | 51895473568 | Intel | 2303981734 B (2 parts) | `73d233c4517c2f8b5e6ca390c6307515d5d390fc7c3335adca79c45214fa7559` |
| `mpas842-dbl-rgcpthas15-002` | RGCPTHAS15 | 51895493729 | AMD | 2303981745 B (2 parts) | `0f1c207d5a7e788a37a5f69b8e16963fcae872f46e221583366954947a4e6272` |
| `mpas842-sgl-rgcpthas15-001` | RGCPTHAS15 | 51895483849 | Intel | 1338677736 B (1 part) | `a05e2b63de76028b5ae0ff286e7df639a2954570e8df826f99972b8218509e6e` |
| `mpas842-sgl-rgcpthas15-002` | RGCPTHAS15 | 51895503750 | AMD | 1338677745 B (1 part) | `7035123f59e2cb67431d421633485cefb1dfeca7cf20a7ccb57208e915019186` |
| `mpas842-dbl-jwdt-001` | JWDT | 51870324820 | Intel | 1659821242 B (1 part) | `82a8e30cf43d9369addb91306292edc3feaeb54041c0074688aa2398dbc788bc` |
| `mpas842-dbl-jwdt-002` | JWDT | 51870346405 | AMD | 1659821282 B (1 part) | `46f67d10d8a28ec0c64f9fb5638651ee5aae0ff492b9dbafce35ef0f2fdb5f6c` |
| `mpas842-sgl-jwdt-001` | JWDT | 51870336139 | Intel | 663136231 B (1 part) | `e7d6ca9770f857f6440d985de9d10435066ef6e073f6888f71a76a6705c3157a` |
| `mpas842-sgl-jwdt-002` | JWDT | 51873936575 | AMD | 663136334 B (1 part) | `326a30eb48d13bd4980bbde0649707cb2de88adcde14fd5447d2d0e167e6c1dc` |
| `mpas842-dbl-rg60l-001` | RG60L | 46097281302 | Intel | 8959612967 B (5 parts) | `78c9275d8dd352364e55b44a5da44d14b7facdd43754c9d273fb92a56035dd11` |
| `mpas842-dbl-rg60h-002` | RG60H | 51907439527 | AMD | 7408149047 B (4 parts) | `829011a53547a66da0269a29a703abfef3e4d6aa831e0341670e7eb04f055959` |
| `mpas842-sgl-rg60l-001` | RG60L | 51869196232 | Intel | 4072991241 B (3 parts) | `370b4b8e27512aed5229dc519968599eba1d0fbdab1846734b945272380227c3` |
| `mpas842-sgl-rg60l-002` | RG60L | 51869205951 | AMD | 4072991216 B (3 parts) | `0e9af456951dc41041eca439612f20d347be6be012811427bfbed7a639b33686` |
| `mpas842-dbl-rgl60-001` | RGL60 | 51871065657 | Intel | 4499387647 B (3 parts) | `ea25db0c008261a02a3f8ab5a51633eea8e2f900829c2401bf3871bee2a20545` |
| `mpas842-dbl-rgl60-002` | RGL60 | 51876224249 | AMD | 4499387607 B (3 parts) | `675fc057152a2c67d6023affebb81c6f5ba6c7b70561a95a3f643e1bb43fa9f3` |
| `mpas842-sgl-rgl60-001` | RGL60 | 51873365542 | Intel | 2038024998 B (2 parts) | `8097f5d2c1453045580cef3f51c3a7989abe6ff2219af7f1bb9f5042ba1bb383` |
| `mpas842-sgl-rgl60-002` | RGL60 | 51877886059 | AMD | 2038024961 B (2 parts) | `042a5aaeecb2a7e1ab743e8eb9c963d7a57cdfde868c61906037a08446c9d72b` |

## Defined, not run yet

| Cases | Notes |
| --- | --- |
| DT121, DT121A, DT130, DT130A, DT134, DT134A, DT3, CPDT3, RGTHAW, RGTHAI, RGPOG, RGPOGP4, RGZT28, RGZT34, RGCPZT28, RGCPZT34, SCSED63T | [ci/rgdt3](ci/rgdt3/README.md) |
| 120 option sets and 14 other cases on 48 ranks with blocks of 1 to 40 cells, `<case>P48` | [ci/rgsets48](ci/rgsets48/README.md) |
| RG480S15, RG480S1200, RG642, RG252, RG252S15, RG162, RG92, RG42, RG42S15, RG12, RG12S15, RG12S300, their RGCP twins, and RGRE12C | [ci/rg12](ci/rg12/README.md) |
| 30 km and 15 km on a rented machine | [ci/large](ci/large/README.md) |
| RGNM, RGCPNM, SCNM, SCMIX, RGLUS, RGLOG, RGSTP, RGDUR, RGMPTH, RGNL127, RGCPNL127, RGDAC, RGCPDAC, RGUGWPP4, RGRAY, RGRAY2, RGCAMD, RGCAMD8, RGPDF, MWRK3, SCRK3, RGSCA, RGVEL, RGTH, RGNL101, RGCPNL101 | [ci/rgone](ci/rgone/README.md) |
| RGZERO, RGEQUAL, RGEQUALR, RGLZERO, RGWARN, RGOVER, RGDOVER; RG, RGCP and RGCPTHA with AUX, AUXREV, AUXOFF, AUXDIA, AUXSAME, AUXNONE, AUXONCE, MAX; RGHIST, RGIAUH, RGLHIST, SCLESH, SCTKEH | [ci/rgout](ci/rgout/README.md) |
| RGPIO*, RGCPPIO*, RGLPIO* (I/O tasks and strides, 53 cases) | [ci/rgpio](ci/rgpio/README.md) |
| RGINTOK, RGSTRAEX, RGR24MULT, RGR24TS, MWSTR, RGSUSDATE, RGSUSREF, RGSUSROT, RGSSTREF, RGSSTROT, RGSSTTOK | [ci/rgsio](ci/rgsio/README.md) |
| RGTUT, RGTUTP2, RGTUTP4, RGTUTR, RGTUTMV, RGSSTD, RGTUL60, RGLBC3, RGLBC1, RGNODIAG | [ci/rgtut](ci/rgtut/README.md) |
