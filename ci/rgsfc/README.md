# RGSFC: the original MM5 surface layer with mesoscale_reference

RGSFC runs MPAS-Atmosphere 8.4.2 on RG's 240-km x1.10242 with RG's init (case 7) and the package of RGSST
(`ci/rgsst/README.md`: MPAS's generated default namelist and streams, RGDEF's) for 24 h, with the original MM5
Monin-Obukhov surface layer (`physics_wrf/module_sf_sfclay.F`) in place of the suite's revised one
(`sf_monin_obukhov_rev`).

## Changes to RGSST's package

`namelist.atmosphere`, `&physics`: `config_sfclayer_scheme = 'sf_monin_obukhov'` (the suite would resolve
`'suite'` to `'sf_monin_obukhov_rev'`, `mpas_atmphys_control.F:140`). Nothing else is needed: MPAS accepts both
schemes with YSU (`mpas_atmphys_control.F:270-290`), both activate the same `sfclayer` package, and the driver
differs only in the lake fields the revised scheme alone allocates (`mpas_atmphys_driver_sfclayer.F:204-213`),
the init (`sfclayinit`, `:823-824`) and the call (`sfclay`, `:890-949`).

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

The scheme's state (`ust`, `mol`, `zol`, `regime`, ...) is in the restart stream; `continuity.txt` records the
restart run against the forecast.
