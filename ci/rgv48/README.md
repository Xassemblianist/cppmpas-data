# RGV48, RGV48L: the RG case on the 240-48 km variable-resolution mesh x5.30210

RGV48 and RGV48L are RG's recipe (`ci/rg/README.md`) on NCAR's 240-48 km variable-resolution mesh x5.30210 (30210
cells; the refinement is centred on 0° N, 0° E, as NCAR publishes it), the mesh of the MPAS tutorial's
variable-resolution exercise, with the same GFS first-guess file (2026-10-12 00 UTC) and the same
`mesoscale_reference` physics suite.

- RGV48, like RG: steps 0-10 with the bisection and initdump streams, then a 2 h forecast with hourly history and
  one restart one step after 1 h.
- RGV48L: a 12 h forecast (`ci/cases.py` `LONG_CASES`), history and diag every 3 h, one restart one step after 6 h,
  and no steps phase (`NO_STEPS_CASES`; RGV48 has it): with two static phases of up to 3686 s each (AMD EPYC 7763), a 24 h
  forecast (360 steps of 240 s, 12 h took 2779-3003 s) twice does not fit in the 355-min job on every runner.

## Why this mesh

NCAR's variable-resolution meshes on its mesh page start at 163842 cells (92-25 km x4.163842, ci/rgvr), and that
one does not fit in a GitHub runner job on one rank: the reasons, with the measured numbers, are in
ci/rgvr/README.md. So these cases use the largest NCAR variable-resolution mesh that fits: x5.30210, which NCAR
serves from the same mesh directory (`https://www2.mmm.ucar.edu/projects/mpas/atmosphere_meshes/x5.30210.tar.gz`)
and uses in its tutorial.

Measured (runs 46097754964, 46097588796, 46097228289, 46097618523): the static phase takes 2206-3686 s depending on
the runner CPU, at 6.6 GB resident (the GWDO stage's global 30" arrays; with the 16 GiB swap file of `SWAP_GIB` the
used memory plus swap peaked at 8.3 GB), the 10 steps 186-211 s and the 2 h forecast 531-566 s, all at 6.5 GB.

## Static fields

NCAR publishes only the grid for its variable-resolution meshes (`x5.30210.tar.gz`: `x5.30210.grid.nc`, the
graph file and its partitions), no static file. So these cases have a fifth phase, `static`, run before `init` in
each trial: `init_atmosphere_model` (one rank, as every run) with the static and GWDO stages on the grid file, which
writes `x5.30210.static.nc`; the trial's `init` then reads that file with RG's init namelist (static stages off,
vertical grid and first-guess interpolation on). Both trials' static files are compared like every other output and
the published one is in `static/`.

The static stage reads the WPS geographic data sets that MPAS 8.4.2 uses for the default `config_*_data` options
(`mpas_init_atm_static.F`, `mpas_init_atm_gwd.F`), each NCAR's WPS tarball, from the `inputs` release (pinned in
`ci/upstream.tsv` and `ci/upstream.sha256`):

| Data set | Used for |
| --- | --- |
| `topo_gmted2010_30s` | terrain (`config_topo_data = 'GMTED2010'`) and the GWDO fields |
| `modis_landuse_20class_30s` | land use (`MODIFIED_IGBP_MODIS_NOAH`) |
| `soiltype_top_30s` | soil category (`STATSGO`) |
| `soiltemp_1deg` | deep soil temperature |
| `greenfrac_fpar_modis` | vegetation fraction (`MODIS`) |
| `albedo_modis` | monthly albedo (`MODIS`) |
| `maxsnowalb_modis` | maximum snow albedo (`MODIS`) |
| `soilgrids` | `soilcomp` and the soil texture layers `soilcl1`-`soilcl4`, read because `config_noahmp_static` is true by default (`mpas_init_atm_static.F:1199`); NCAR's static files hold them too |
| `landuse_30s` | land use for the GWDO statistics, a path fixed in `mpas_init_atm_gwd.F:635` whatever `config_landuse_data` is |

`ci/cases.py` extracts them once per run under `/work/geog/` (each tarball must hold one directory of its name);
the receipt lists their SHA-256 (`cases.<ID>.geog_sha256`).

## Changes from ci/rgvr

The files here are ci/rgvr's, with these changes only:

- Every `x4.163842` file name is `x5.30210`, in the streams, the static streams and `config_block_decomp_file_prefix`.
- `namelist.atmosphere`: `config_dt = 240.0` (the value the MPAS tutorial gives for this mesh: "a value of 240
  seconds is reasonable") and `config_len_disp = 48000.0`, the grid's `nominalMinDc` (48.0 km on MPAS's
  6371.229-km sphere). As in RGVR, `config_h_ScaleWithMesh` keeps its default, true.

`ci/cases.py` changes only `config_run_duration` and the stream intervals, as for RG.

## RGV48R and RGCPV48: the restart and the convection_permitting suite

RGV48R is RGV48's package; RGCPV48 is the same with one change, `config_physics_suite = 'convection_permitting'`
(`ci/cases.py` `CP_NAMELIST`, as RGCP is to RG), and the `tables` phase (`ci/rgcp/README.md`). Phases of both, each run
twice as every case:

- `static` and `init`, as RGV48's;
- `steps`: 10 steps of 240 s with the bisection and initdump streams;
- `forecast`: 6 h (90 steps), history every 3 h, diagnostics every 3 h, one restart at 03:04;
- `restart`: `config_do_restart = true` from the 03:04 checkpoint to 06:00 (44 steps), history and diagnostics every
  44 min, the checkpoint at 06:00. `continuity.txt` compares its 06:00 files with the forecast's.

RGV48RP2, RGV48RP4, RGCPV48P2 and RGCPV48P4 run every model phase on 2 or 4 ranks (`PARALLEL_CASES`; `tables`, `static`
and `init` stay on one). The partition is `rg_partition`'s, as for the other real-data meshes: longitude sectors of
nearly equal cell counts. The first cut is at longitude 0, through the centre of the refinement, so ranks hold cells
of very different spacing and exchange halos across it.

RGV48RP8 and RGCPV48P8 are the same on 8 ranks with the partition a user of this mesh has: NCAR's own METIS file
`x5.30210.graph.info.part.8` from the mesh archive (`ARCHIVE_PARTITIONS`). Its blocks have 3762, 3778, 3780, 3781, 3775, 3776,
3778 and 3780 cells: every remainder by 4.

Releases: `mpas842-dbl-` and `mpas842-sgl-` `rgv48r`, `rgcpv48`, `rgv48rp2`, `rgv48rp4`, `rgcpv48p2`, `rgcpv48p4`, `rgv48rp8` and `rgcpv48p8`, `-001`
made on an Intel and `-002` on an AMD runner, compared with `refcompare`.
