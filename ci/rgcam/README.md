# RGCAM: the CAM longwave and shortwave radiation on RG24's forecast

RGCAM is RG24 (`ci/rg/README.md`: RG's mesh x1.10242, init and namelists, `config_dt = 600`, LW and SW radiation
every 30 min, a 24 h forecast with history every 3 h) with MPAS's CAM radiation schemes:

- `namelist.atmosphere`, `&physics`: `config_radt_lw_scheme = 'cam_lw'` and `config_radt_sw_scheme = 'cam_sw'`,
  added after `config_physics_suite` (`CAM_CASES`; the generated namelist leaves both out, so the suite's RRTMG
  would run). Every other option is the suite's: WSM6, `cld_fraction`, the New Tiedtke convection, YSU, the
  MM5-revised surface layer, Noah, the GWDO. `config_camrad_abs_update` keeps its Registry default `'06:00:00'`.
- `physics_init` calls `camradinit` for both schemes (`mpas_atmphys_driver_radiation_lw.F:795-796`,
  `_sw.F:824-825`): it reads `CAM_ABS_DATA.DBL` and `CAM_AEROPT_DATA.DBL` (`mpas_atmphys_camrad_init.F:346, 614`)
  and the `OZONE_*.TBL` files from the run directory, all among the build's tables (MPAS-Data `physics_wrf/files`),
  which every run directory links.
- The CAM absorptivities and emissivity are recomputed when the CAM alarm rings (`mpas_atmphys_manager.F:567-574`,
  every 6 h from the clock's start) and kept between the radiation calls in module arrays.

Phases: init, steps 0-10, the 24 h forecast with the restart written at 12:00 and 24:00
(`FORECAST_RESTART_SECONDS`), and the restart phase from the 12:00 checkpoint to 24:00 with history and diagnostics
every 3 h after it and its checkpoint at 24:00 (`RESTART_CASES`). `abstot`, `absnxt` and `emstot` are not in the
restart stream (Registry.xml:650-925) and `radiation_camlw_to_MPAS` is never called: the restart run zeroes the CAM
arrays at its first step (`xtime_s` = 0 there, `mpas_atmphys_driver_radiation_lw.F:545-570`) and its CAM alarm,
anchored at the restart time, rings at that step, so the absorptivities are recomputed at 12:00 as in the forecast.
`continuity.txt` records the restart run against the forecast. The inputs are RG's.
