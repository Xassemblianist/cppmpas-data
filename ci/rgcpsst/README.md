# RGCPSST: the surface updates of RGSST with convection_permitting

RGCPSST is RGSST (`ci/rgsst/README.md`: x1.10242, RG's init, MPAS's generated default namelist and streams, the
`surface` stream every 6 h from init_atmosphere case 8, 48 h, a restart from 24:00) with
`config_physics_suite = 'convection_permitting'` (`CP_NAMELIST` in `ci/cases.py`, also written in the package's
`namelist.atmosphere`). Nothing else changes: `config_sst_update`, `config_sstdiurn_update` and
`config_deepsoiltemp_update` are `true`, as in RGSST, and the surface files are RGSST's.

The suite runs Thompson, Grell-Freitas, MYNN (with the MYNN surface layer), the YSU GWDO, RRTMG and Noah. The SST,
sea-ice, skin-SST and deep-soil updates (`mpas_atmphys_update_surface.F`, called from `physics_timetracker`,
`mpas_atmphys_manager.F:239-254`) are the same code for both suites.

## Phases (`ci/cases.py`)

1. `init`: case 7, RG's namelist and streams.
2. `sfc`: init_atmosphere case 8 writes `x1.10242.sfc_update.nc` (9 records, every 6 h, 00 UTC 12 Oct to 00 UTC
   14 Oct), as in RGSST.
3. `tables`: MPAS's build_tables writes the four Thompson tables (THOMPSON_CASES).
4. `steps`: 10 steps with the bisection and initdump streams.
5. `forecast`: 48 h with the package's streams: history every 6 h, diagnostics every 3 h, restarts at 24:00 and
   48:00.
6. `restart`: from `restart.2026-10-13_00.00.00.nc` to 48:00, history and diagnostics every 3 h, the checkpoint at
   48:00 (`RESTART_CASES`).
