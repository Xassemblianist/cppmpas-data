# RGUGWP and RGNGW: the NOAA-GSL unified gravity wave drag on RG24's forecast

Both cases are RG24 (`ci/rg/README.md`: RG's mesh x1.10242, init and namelists, a 24 h forecast with history every
3 h and one restart one step after 12 h) with the UGWP drag suite of `physics/mpas_atmphys_driver_gwdo.F:733-838`,
`physics/physics_wrf/module_bl_ugwp_gwdo.F` and the external NOAA-GSL UGWP source pinned in MPAS's `Externals.cfg`
(tag `MPAS_20241223` = c1c893e, `ugwp-c1c893e.tar.gz` of the build):

- RGUGWP, the orographic drag only: `config_gwdo_scheme = 'bl_ugwp_gwdo'`.
- RGNGW, with the non-stationary drag and the diagnostics: also `config_ngw_scheme = true` and
  `config_ugwp_diags = true`; `config_knob_ugwp_tauamp` keeps its default `0.13e-3`.

The options are added to `&physics` after `config_physics_suite` (the generated namelist leaves them out,
`in_defaults="false"`, Registry.xml:2376-2394).

## Inputs, as MPAS's documentation gives them to users

NCAR's static data page (https://www2.mmm.ucar.edu/projects/mpas/site/downloads/static.html) lists, for the UGWP suite:

- `topo_ugwp.tar.gz` (https://www2.mmm.ucar.edu/projects/mpas/topo_ugwp.tar.gz): the large-scale (`topo_ugwp_2.5m`)
  and small-scale (`topo_ugwp_30s`) terrain that init_atmosphere reads with `config_native_gwd_gsl_static = true`
  (mpas_gsl_oro_data_lg_scale.F:145, mpas_gsl_oro_data_sm_scale.F:141), unpacked into the geographic data directory.
- `ugwp_limb_tau.nc` (https://www2.mmm.ucar.edu/projects/mpas/ugwp_limb_tau.nc): the momentum flux table that the
  `ugwp_ngw_in` stream reads with `config_ngw_scheme = true`.

Both are in the `inputs` release (role UGWP, `ci/upstream.tsv`, `ci/upstream.sha256`).

## Phases

- init: RG's init (init_atmosphere case 7) with `config_native_gwd_gsl_static = true` and `config_geog_data_path`
  the directory where `topo_ugwp.tar.gz` is unpacked. The GSL stage runs before the vertical grid and the first-guess
  interpolation (mpas_init_atm_cases.F:234-245) and writes only the 20 statistics of the `ugwp_oro_data` stream
  (`x1.10242.ugwp_oro_data.nc`, package `gwd_gsl_stage_out`); the init file's fields are RG's.
- steps 0-10, the 24 h forecast, and the restart phase from the forecast's 12:10 checkpoint to 24:00 with history and
  diagnostics every 3 h after it and its checkpoint at 24:00 (`RESTART_CASES`, as RGR24 is to RG24).
- Every model run links the init's `x1.10242.ugwp_oro_data.nc`, which the `ugwp_oro_data_in` stream of RG's
  generated streams reads in physics_init (mpas_atmphys_init.F:454-457, also on the restart); RGNGW's runs also link
  the package's `ugwp_limb_tau.nc` (`ugwp_ngw_in`, :458-472). RGNGW's forecast writes `diag_ugwp` every 6 h (RG's
  streams, as generated) from 00:00 to 24:00, its restart phase at 18:10.

`validate` checks the oro file and its fields, the links, and the diag_ugwp files.
