# RGKF: Kain-Fritsch convection with mesoscale_reference

RGKF runs MPAS-Atmosphere 8.4.2 on RG's 240-km x1.10242 with RG's init (case 7) and the package of RGSST
(`ci/rgsst/README.md`: MPAS's generated default namelist and streams, RGDEF's) for 24 h, with the Kain-Fritsch
convection scheme in place of the suite's New Tiedtke.

## Changes to RGSST's package

`namelist.atmosphere`, `&physics`: `config_convection_scheme = 'cu_kain_fritsch'` (the suite would resolve `'suite'`
to `'cu_ntiedtke'`, `mpas_atmphys_control.F:157-166`). Nothing else is needed: the `cu_kain_fritsch_in` package adds
`nca`, `w0avg`, `cubot`, `cutop`, `rqrcuten` and `rqscuten` (`Registry.xml:2692-2743, 3621-3628`), and
`init_convection` sets `nca = -100` and builds the scheme's tables (`kf_lutab`,
`mpas_atmphys_driver_convection.F:387-400`).

Against RGSST, as RGOV and RGOFF: the run lasts `'1_00:00:00'`, `config_sst_update`, `config_sstdiurn_update` and
`config_deepsoiltemp_update` are `false` (as generated), the restart is written every `12:00:00` and the `surface`
stream is `input_interval="none"` (as generated).

## Phases (`ci/cases.py`)

1. `init`: case 7, RG's namelist and streams.
2. `steps`: 10 steps with the bisection and initdump streams.
3. `forecast`: 24 h with the package's streams: history every 6 h, diagnostics every 3 h, restarts at 12:00 and
   24:00.
4. `restart`: from `restart.2026-10-12_12.00.00.nc` to 24:00, history and diagnostics every 3 h, the checkpoint at
   24:00 (`RESTART_CASES`).

Kain-Fritsch carries state across steps (`nca`, the convective time left in a column; `w0avg`, the running mean of
the vertical velocity; `cubot`, `cutop` and the six tendencies, which stay applied while `nca` counts down), all of
them in the restart stream. `continuity.txt` records the restart run against the forecast.

## RGKF120, RGKFV48 and RGKFR48: Kain-Fritsch on finer cells

The closure time of a deep column is `dx / VCONV` (`VCONV`: the mean wind of the condensation level and of the level near half
the surface pressure), cut to 1800-3600 s and rounded to time steps (`module_cu_kfeta.F:1317-1325`); where `dx / VCONV` is shorter than
that, the tendencies last only `dx / VCONV` (`:2247`). At RGKF's 240 km it leaves 3600 s only above 66.7 m/s. These cases run
the scheme where ordinary winds are enough. `dx` is `config_len_disp / meshDensity**0.25` per cell (`mpas_atmphys_driver_convection.F:769`).

- RGKF120: RGDEF's package (`ci/rgdef/README.md`, MPAS's generated namelist and streams on the 120-km x1.40962) with
  `config_convection_scheme = 'cu_kain_fritsch'`. Steps 0-10, 24 h (history every 6 h, diagnostics every 3 h, checkpoints at 12:00 and
  24:00), and the restart phase from 12:00 to 24:00 with history and diagnostics every 3 h, as RGKF.
- RGKFV48: RGV48's package (`ci/rgv48/README.md`, the 240-48 km x5.30210, `config_len_disp = 48000.0`) with the same line. The static
  phase, steps 0-10, 9 h with history and diagnostics every 3 h and a checkpoint at 04:36, and the restart phase from it to 09:00 (66
  steps of 240 s, history and diagnostics every 22 steps, the checkpoint at the end).
- RGKFR48: RGKFV48 with the mesh turned by MPAS-Tools' `grid_rotate` (`mesh_tools/grid_rotate`, unmodified, from the pinned archive of
  `ci/rgcpf`; `rotate_mesh` in `ci/rgcpf/make_mesh.py`, the result pinned in `ci/rgcpf/mesh.sha256`): NCAR's refinement, centred on
  0 N, 0 E, moves to 45 S, 115 W. Everything else is RGKFV48's.

What the columns take, from `nca` written at every step in debug runs of the published forecasts (`mpasdebug`):

| Case | Run | Deep triggers | at 3600 s (rounded) | between the cuts | 1800 s or shorter |
| --- | --- | --- | --- | --- | --- |
| RGKF120, 0-6 h | 51218513613 | 18636 | 18618 | 18 | 0 |
| RGKFV48, 0-4 h | 51229396885 | 9187 | 9187 | 0 | 0 |
| RGKFR48, 0-4 h | 51265342329 | 7905 | 4473 | 1483 | 1949 |

In RGKFV48 the 48 km cells lie on the equator, where the wind of the deep columns stays below 14 m/s, so it does not test the closure
time; only its first run (`mpas842-dbl-rgkfv48-001`) was made. RGKFR48 replaces it: with RGKF120's winds, the storm track around
45 S, 115 W has the most deep columns with `dx / VCONV` below 1800 s.
In RGKFR48's first 4 h, 1483 deep columns (`dx` 48-60 km) lie between the cuts, 594 at the 8 steps of 1800 s and 1355 last 5 to 7
steps, `dx / VCONV` itself (`:2247`; `dx` 48.0-48.6 km). None lasts fewer than 5 steps.

`nca` right after a call is the number of steps the tendencies last times `config_dt`, so an hourly or per-step output of it shows
which of the values above a column took.
