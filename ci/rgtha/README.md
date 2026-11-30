# RGTHA: the aerosol-aware Thompson microphysics with mesoscale_reference

RGTHA runs MPAS-Atmosphere 8.4.2 on RG's 240-km x1.10242 with RG's init (case 7) and the package of RGSST
(`ci/rgsst/README.md`: MPAS's generated default namelist and streams, RGDEF's) for 24 h, with the aerosol-aware
Thompson microphysics (`config_microp_scheme = 'mp_thompson_aerosols'`) in place of the suite's WSM6.

## Changes to RGSST's package

`namelist.atmosphere`, `&physics`: `config_microp_scheme = 'mp_thompson_aerosols'` (the suite would resolve
`'suite'` to `'mp_wsm6'`, `mpas_atmphys_control.F:133`). This activates the package `mp_thompson_aers_in`
(`mpas_atmphys_packages.F:92-93`): the scalars `nc`, `nifa` and `nwfa` after `ni` and `nr`, the emissions `nwfa2d`
and `nifa2d`, and the RRTMG shortwave aerosol optics of the water- and ice-friendly aerosols (`aer_opt = 3`,
`mpas_atmphys_driver_radiation_sw.F:531-586`). The suite's PBL is YSU, which does not mix the aerosols.

Against RGSST, as RGOV, RGOFF, RGKF and RGTDK: the run lasts `'1_00:00:00'`, `config_sst_update`,
`config_sstdiurn_update` and `config_deepsoiltemp_update` are `false` (as generated), the restart is written every
`12:00:00` and the `surface` stream is `input_interval="none"` (as generated).

## Initial aerosols

The init runs without `QNWFA_QNIFA_SIGMA_MONTHLY.dat`, so init_atmosphere leaves `mp_thompson_aers_in` off
(`mpas_init_atm_core_interface.F:200-202`) and `x1.10242.init.nc` holds no `nc`, `nifa` or `nwfa`. The model then
finds both aerosols zero everywhere and sets MPAS's exponential profiles and `nwfa2d`
(`init_thompson_aerosols_forMPAS`, `mpas_atmphys_init_microphysics.F:95-253`). The droplet activation table
`CCN_ACTIVATE_DATA` is MPAS-Data's (the build's `tables/`).

## Phases (`ci/cases.py`)

1. `tables`: MPAS's build_tables writes the four Thompson tables (THOMPSON_CASES), which the model runs read.
2. `init`: case 7, RG's namelist and streams.
3. `steps`: 10 steps with the bisection and initdump streams.
4. `forecast`: 24 h with the package's streams: history every 6 h, diagnostics every 3 h, restarts at 12:00 and
   24:00.
5. `restart`: from `restart.2026-10-12_12.00.00.nc` to 24:00, history and diagnostics every 3 h, the checkpoint at
   24:00 (`RESTART_CASES`). The restart reads `nwfa2d`, `nifa2d` and the scalars from the checkpoint
   (`init_thompson_aerosols_forMPAS` returns after the table, `mpas_atmphys_init_microphysics.F:142`).
   `continuity.txt` records the restart run against the forecast.
