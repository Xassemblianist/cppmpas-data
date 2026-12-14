# RGSSTYE: the SST, diurnal SST and deep-soil updates across the end of a leap year

RGSST's package (`ci/rgsst/README.md`: MPAS's generated default namelist and streams on x1.10242,
`config_sst_update`, `config_sstdiurn_update` and `config_deepsoiltemp_update` on) started on 2024-12-30_00:00:00
from RG's analysis staged as `FILE:2024-12-30_00` (`ci/rgye/README.md`).

## Changes to RGSST's package

- `namelist.atmosphere`: `config_start_time = '2024-12-30_00:00:00'`, `config_dt = 595.0` (generated: 720),
  `config_run_duration = '2_00:15:40'` (292 steps).
- `streams.atmosphere`: history every 73 steps, `output_interval="12:03:55"` (the history interval must be a
  multiple of the step).
- `namelist.init_atmosphere`: start and stop time 2024-12-30_00:00:00; `namelist.init_atmosphere.sfc`: start
  2024-12-30_00:00:00, stop 2025-01-01_00:15:40, the end of the forecast.
- The surface files are RGSST's nine 6-hourly GFS surface files (`rgsst-gfs-sfc-20261012T00.wps` ...
  `20261014T00.wps`) staged as `SST:2024-12-30_00` ... `SST:2025-01-01_00` in order; case 8 opens each file by the
  time's name (`mpas_init_atm_surface.F:170-270`).

## Why 595 s

`physics_update_deepsoiltemp` (`mpas_atmphys_update_surface.F:533-562`) updates at a step within `dt/2` of the end
of a day and takes the end-of-year branch (`yrday - julian <= 1`) only at a step in the last `dt/2` before
midnight of December 31. A step that divides the day never lands there. With 595 s from 00:00 the steps near
midnight are 2024-12-30_00:00:00 (day accumulated), 2024-12-30_23:57:55 (day accumulated, two days) and
2024-12-31_23:55:50 (250 s before midnight: the end of the year, `tyear_mean = tyear_accum / 2`); 2025-01-01_00:05:45
is 345 s after midnight, outside `dt/2`.

## Phases (`ci/cases.py`)

1. `init`: case 7. 2. `sfc`: case 8, nine records from 2024-12-30_00 to 2025-01-01_00.
3. `steps`: steps 0-10. 4. `forecast`: 292 steps, history every 73 steps, diagnostics as generated (3 h: the first
   step at or after each 3 h), the restart one step after the midpoint, 2024-12-31_00:17:45.
5. `restart`: from that checkpoint to the end (145 steps), history and diagnostics every 29 steps, the checkpoint at
   the end; its accumulators (`tday_accum`, `nsteps_accum`, `tyear_accum`, `ndays_accum`, `tlag`) come from the
   checkpoint, and it crosses the end of the year again.
