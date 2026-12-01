# RGLY: MPAS's clock in a leap year, config_stop_time and config_start_time = 'file'

RGLY is RG's package (`ci/rg/README.md`: x1.10242, `mesoscale_reference`, `config_dt = 600`) started in a leap year,
across February 29, with the two clock options that RG's other cases leave at their defaults.

## Changes to RG's package

- `namelist.atmosphere`: `config_start_time = '2024-02-28_18:00:00'`.
- `namelist.init_atmosphere`: `config_start_time` and `config_stop_time` = `2024-02-28_18:00:00`.
- The first-guess file is RG's 00 UTC GFS analysis of 2026-10-12, staged as `FILE:2024-02-28_18`, as RGDT stages it
  under another hour (`ci/rgdt/README.md`): `init_atmosphere` opens the file named after the start time and does not
  compare the date inside it (`mpas_init_atm_cases.F:3462`). The initial state is those fields valid at
  2024-02-28 18 UTC. This is a test of the clock and of everything that reads the date (the solar geometry, the
  julian day of the radiation and the ozone climatology, the monthly surface fields, the alarms and the file names),
  not a meteorological analysis.

## Phases (`ci/cases.py`)

1. `init`: case 7.
2. `forecast`: `config_run_duration = 'none'` and `config_stop_time = '2024-02-29_18:00:00'` (CLOCK_CASES), so
   `atm_simulation_clock_init` creates the clock with the stop time (`mpas_atm_core.F:351-353`): 24 h, 144 steps.
   History and diagnostics every 3 h (LONG_CASES), one restart one step after the midpoint, 2024-02-29_06:10:00,
   whose time the forecast writes to `restart_timestamp` (`mpas_atm_core.F:893-902`).
3. `restart`: `config_do_restart = true` and `config_start_time = 'file'`: the start time is read from
   `restart_timestamp` in the run directory (`mpas_atm_core.F:329-334`), a copy of the forecast's made just before the
   phase runs (`ci/cases.py` `before_phase`). `config_run_duration = '0_21:00:00'` and the consistent
   `config_stop_time = '2024-03-01_03:10:00'`: the clock takes the duration and compares the two
   (`mpas_atm_core.F:341-350`, no warning). 126 steps from 2024-02-29_06:10 into March 1, with history and
   diagnostics every 3 h after the restart (09:10 ... 03:10 on March 1) and one checkpoint at 2024-02-29_18:00, a
   time of the forecast's history (`continuity.txt` compares the two). The run's own checkpoint replaces the copied
   `restart_timestamp`.

No steps phase (RG has it).

## What the case exercises

- February 29 of a gregorian leap year (`ESMF_CalendarMod.F90:475-499 isleap`) in the clock's date arithmetic, the
  `xtime` of every record, the file names, the alarms and `restart_timestamp`.
- The day of the year after February 29 (March 1 is day 61), which the physics takes for the radiation's julian day
  (`mpas_atmphys_manager.F:199-206`) and the ozone climatology.
- A start time on February 29, read from `restart_timestamp`.
