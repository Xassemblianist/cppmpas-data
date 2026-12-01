# RGOML: MPAS's 1-d ocean mixed layer on RG24's forecast

RGOML is RG24 (`ci/rg/README.md`: RG's mesh x1.10242, init and namelists, a 24 h forecast with history every 3 h and
one restart one step after 12 h) with the 1-d ocean mixed layer of `physics/mpas_atmphys_driver_oml.F` and
`physics/physics_wrf/module_sf_oml.F` on:

- `namelist.atmosphere`: `config_oml1d = true`, added to `&physics` (the generated namelist leaves the option out,
  `in_defaults="false"`, Registry.xml:2533). The other options of the group keep their Registry defaults
  (Registry.xml:2538-2551): `config_oml_hml0 = 30.0` (the constant initial mixed-layer depth, so the init sets
  `h_oml = h_oml_initial = 30` and reads no mixed-layer depth field, mpas_atmphys_init.F:354-361),
  `config_oml_gamma = 0.14` and `config_oml_relaxation_time = 864000.`.
- `driver_oml1d` runs every step after the surface layer and before the LSM (mpas_atmphys_driver.F:280) over the
  water cells (`xland > 1.5`) and sets `sst` and `skintemp` to the mixed-layer temperature.

Phases: init, steps 0-10, the 24 h forecast, and the restart phase from the forecast's 12:10 checkpoint to 24:00 with
history and diagnostics every 3 h after it and its checkpoint at 24:00 (`RESTART_CASES`, as RGR24 is to RG24). The
mixed layer's state (`t_oml`, `t_oml_initial`, `t_oml_200m_initial`, `h_oml`, `h_oml_initial`, `hu_oml`, `hv_oml`)
is in the restart stream (Registry.xml:916-922), so the restart reads it back. The inputs are RG's.
