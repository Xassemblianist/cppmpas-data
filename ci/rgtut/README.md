# The runs of NCAR's tutorial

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

RGTUTP2 and RGTUTP4 are RGTUT on two and four ranks, on blocks by longitude (`rg_partition`).

RGTUTR is RGTUT again; its restart run has what the tutorial adds to its own: a stream `sfc_winds` of `u10` and `v10` with
`output_interval="60:00"`, and soundings every three hours at the tutorial's three stations. MPAS resets only the alarms of `restart`,
`output` and `diagnostics` at a restart (`mpas_atm_core.F:665-673`), so both are also written at the restart time.

RGTUTMV is the tutorial's variable-resolution run: NCAR's x5.30210 at `config_dt = 240.0`, the radiation intervals at their defaults of
30 minutes, and the same `surface` stream with `config_sst_update` false. A forecast of 27 hours with a checkpoint at 24:00 and a restart run
of 3 hours, one trial a job.

RGTUL60 is RGL60 with the namelist of the tutorial's regional run: `config_number_of_sub_steps = 2` and `config_epssm = 0.1`, 3 hours
from a cold start and a restart run from 01:36. The tutorial's own area is another one.

RGLBC3 and RGLBC1 are RGL (3,621 cells of 120 km, 720 s) with boundaries every three hours, the interval of MPAS's own `streams.atmosphere`
(`Registry.xml:1185-1192`), and every hour. `init_atmosphere_model` (case 9) reads RGL's six-hourly GFS files under three-hourly and hourly
names, so the boundaries move two and six times as fast as the weather did. Steps 0-10; 6 hours with a checkpoint at 02:24, 2 hours with one
at 00:36; the restart runs begin inside an interval and read on.

RGNODIAG has no stream `diagnostics` in its streams file, `output` every two of four steps of 600 s, and the fields of the diagnostics in
a stream of every step. MPAS asks for that stream's interval, gets an error and goes on with a string that no routine has set
(`mpas_atmphys_manager.F:625-632`). The job prints the steps in which MPAS computed the diagnostics and accepts
any; the error log must hold that one message.
