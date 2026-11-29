# RGNMP: the Noah-MP land surface scheme with mesoscale_reference

RGNMP runs MPAS-Atmosphere 8.4.2 on RG's 240-km x1.10242 with RG's init (case 7) and the package of RGSST
(`ci/rgsst/README.md`: MPAS's generated default namelist and streams, RGDEF's) for 24 h, with the Noah-MP land
surface scheme in place of the suite's Noah.

## Changes to RGSST's package

`namelist.atmosphere`, `&physics`: `config_lsm_scheme = 'sf_noahmp'` (the suite would resolve `'suite'` to
`'sf_noah'`, `mpas_atmphys_control.F:131-141`). The `&physics_lsm_noahmp` record keeps its generated values, the
Registry defaults of the 23 `config_noahmp_iopt_*` options (`physics/Registry_noahmp.xml:52-165`).

Nothing else is needed:
- the `sf_noahmp_in` package adds the Noah-MP state (`diag_physics_noahmp`, `output_noahmp`) and the static soil
  fields `soilcomp`, `soilcl1`-`soilcl4` (`physics/Registry_noahmp.xml`, `mpas_atmphys_packages.F:177-192`);
- RG's init already writes those static fields (init_atmosphere's `config_noahmp_static` defaults to true); with
  `config_noahmp_iopt_soil = 1` Noah-MP reads only the dominant soil category `isltyp`
  (`mpas_atmphys_lsm_noahmpinit.F:309-320`);
- `init_lsm_noahmp` reads `NoahmpTable.TBL`, which the build stages with the other tables, and initialises the
  Noah-MP state from the init file (`mpas_atmphys_lsm_noahmpinit.F`).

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

Noah-MP's snow layers, canopy water, vegetation and aquifer state are in the restart stream (`diag_physics_noahmp`);
`init_lsm_noahmp` does not initialise them again on a restart (`mpas_atmphys_lsm_noahmpinit.F:336`).
`continuity.txt` records the restart run against the forecast.
