# RGSST: SST and sea-ice updates, the diurnal SST cycle and the deep-soil temperature update

RGSST runs MPAS-Atmosphere 8.4.2 with the three time-dependent lower-boundary options of `&physics` on:
`config_sst_update`, `config_sstdiurn_update` and `config_deepsoiltemp_update`. The mesh is RG's 240-km x1.10242,
and the init (case 7) is RG's. The forecast lasts 48 h, so it crosses eight SST updates and two day boundaries of the
deep-soil update. It has a restart run from the 24:00 checkpoint as well.

## The surface update file

MPAS's `init_atmosphere` case 8 (`init_atm_case_sfc`, `mpas_init_atm_surface.F:29-101`) writes
`x1.10242.sfc_update.nc`. This is the `surface` stream: `sst` and `xice` every 6 h from 2026-10-12 00 UTC to
2026-10-14 00 UTC, 9 records in one file. Case 8 reads the default prefix `SST` (`config_sfc_prefix`), so its inputs
are staged as `SST:2026-10-12_00` ... `SST:2026-10-14_00`. In the `inputs` release they are
`rgsst-gfs-sfc-20261012T00.wps` ... `rgsst-gfs-sfc-20261014T00.wps`.

These files are WPS 4.6.0 `ungrib.exe` output, from the binary and run setup that made RG's `rg-gfs-*.wps`. The GRIB
input is the NCEP GFS 0.25° cycle of 2026-10-12 00 UTC, f000 to f048 every 6 h (`gfs.t00z.pgrb2.0p25.fHHH`, from
the NOAA GFS archive on AWS, `noaa-gfs-bdp-pds/gfs.20261012/00/atmos/`). f000 to f024 are byte-identical to the GRIB
files of RG and RGL. The Vtable is `Vtable.GFS`, cut down to its `SEAICE`, `LANDSEA` and `SKINTEMP` lines (the
header, those three lines and the separator, unchanged). These are the fields case 8 reads:

- `LANDSEA` is the source mask;
- `SKINTEMP` gives `sst`;
- `SEAICE` gives `xice` (`mpas_init_atm_surface.F:170-270`).

The `&ungrib` namelist is `out_format = 'WPS'`, `prefix = 'SST'`, with `interval_seconds = 21600` over the 48 h.

Checks on the files:

- The same `ungrib.exe` run with the full `Vtable.GFS` on f000 and f024 reproduces `rg-gfs-20261012T00.wps` and
  `rg-gfs-20261013T00.wps` byte for byte (SHA-256 `0b40e474…`, `39c0d4b5…`).
- In both, each field of the reduced file (its version, header, projection, wind-flag and data records) appears byte
  for byte as the same field in the full file.

## The runs

The atmosphere's namelist and streams are RGDEF's: MPAS's own generated defaults (`ci/rgdef/README.md`). These are
the only changes:

- `namelist.atmosphere`:
  - `config_run_duration = '2_00:00:00'` (RGDEF: 1 day);
  - `config_sst_update = true`, `config_sstdiurn_update = true`, `config_deepsoiltemp_update = true` (generated:
    false);
  - `config_block_decomp_file_prefix = 'x1.10242.graph.info.part.'`.
- `streams.atmosphere`:
  - the file names `x1.40962.*` become `x1.10242.*`;
  - the `surface` stream reads every 6 h, `input_interval="6:00:00"` (generated: `none`).

Everything else is as generated:

- `config_dt = 720.0`.
- No `config_len_disp`: MPAS takes the init file's `nominalMinDc`, 240000 m.
- `config_frac_seaice = true` (`xice_threshold = 0.02`).
- History every 6 h, diagnostics every 3 h, and the restart every day: checkpoints at 24:00 and 48:00.

`namelist.init_atmosphere` and `streams.init_atmosphere` are RG's (case 7). The sfc phase uses `.sfc` copies of
them with these changes:

- `config_init_case = 8`;
- `config_stop_time = '2026-10-14_00:00:00'`;
- `config_fg_interval = 21600`;
- the `surface` output stream writes every 6 h, `output_interval="6:00:00"` (generated: `86400`).

Its input stream is the static file, as generated.

## Phases of a trial (`ci/cases.py`)

1. `init`: case 7.
2. `sfc`: case 8, which writes `x1.10242.sfc_update.nc`.
3. `steps`: 10 steps with the bisection and initdump streams.
4. `forecast`: 48 h with the package's streams.
5. `restart`: `config_do_restart = true` from `restart.2026-10-13_00.00.00.nc` to 48:00, with history and
   diagnostics every 3 h and the checkpoint at 48:00 (`RESTART_CASES`).

Every model run links the sfc phase's file. MPAS's input alarm of the `surface` stream and the physics alarm of the
SST update (`mpas_atmphys_manager.F:556-565`) both start at the clock's start time. On the restart run that is
24:00, so both the file read and `physics_update_sst` happen again at the restart time. `continuity.txt` records
the restart run against the uninterrupted forecast at 30:00, 36:00, 42:00 and 48:00.

The surface files are not copied into the published package. Their SHA-256 are in `provenance.json`
(`sfc_first_guess_sha256`).
