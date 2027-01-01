# The first run of NCAR's tutorial

NCAR's MPAS-Atmosphere tutorial starts with a 240 km run at `config_dt = 1200.0`, both radiation schemes every hour, and a `surface`
stream with `input_interval="86400"`. It leaves `config_sst_update` at its default, false. MPAS reads every input stream whose alarm
rings (`mpas_atm_core.F:785-812`), so `sst` and `xice` change once a day in that run too; the option only adds the alarm of the physics
(`mpas_atmphys_manager.F:557-566`). Definitions: `DAILY_SURFACE` in `ci/cases.py`. None has run.

| Case | Base | `config_dt` (s) | Radiation | `config_sst_update` |
| --- | --- | --- | --- | --- |
| RGTUT | RGSUS | 1200 | both every hour | false |
| RGSSTD | RGSUS | 720 | both every 30 minutes | true |

`config_sstdiurn_update` and `config_deepsoiltemp_update` are false. `init_atmosphere_model` (case 8) writes the surface file from GFS's
fields of 00 UTC on 12 and 13 October, with the interval written as `86400` there as well.

Steps 0-10; a forecast of 30 hours with history every 6 hours and a checkpoint at 24:00; a restart run from it to 30:00. The second record
is read at 24:00 by both. The job fails if the `sst` of the two records is the same, if MPAS's log does not have exactly the expected reads,
or if the last history of either run does not hold the second record's `sst` in most cells.
