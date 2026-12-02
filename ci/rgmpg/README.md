# RGMPT, RGNMIC, RGGRN: microphysics top, config_n_microp and the greenness update on RG24's package

Each case is RG24 (`ci/rg/README.md`: RG's mesh x1.10242, init and namelists, history every 3 h) with one option of
`&physics` added after `config_physics_suite` (the generated namelist leaves them out, `in_defaults="false"`,
Registry.xml:2306-2314, 2341-2344):

- RGMPT: `config_microphysics_top = 15000.0`. physics_init sets `mp_top_level` to the highest level whose mid-point
  height is at most that (mpas_atmphys_init.F:275-284); above it microphysics_to_MPAS keeps theta_m and qv, sets
  qc, qr, qi, qs, qg, rainprod, evapprod and rt_diabatic_tend to zero, the effective radii to their background
  values and the WSM6 tendencies to zero (mpas_atmphys_interface.F:936-946, 999-1014, 1088-1101). RG's model top is
  30 km, so the default 45 km leaves every level to the microphysics. Steps 0-10 and a 6 h forecast.
- RGNMIC: `config_n_microp = 3`. MPAS 8.4.2 reads the option nowhere: `n_microp` comes from the scheme
  (mpas_atmphys_manager.F:686-694; 1 for WSM6). The case records that its output is RG24's. Steps 0-10 and a 6 h
  forecast.
- RGGRN: `config_greeness_update = '05:00:00'`. The alarm interpolates the monthly greenness fraction and
  background albedo to the current day (mpas_atmphys_manager.F:231-236, 549-555, monthly_interp_to_date) every 5 h
  from the clock's start. A 30 h forecast, so the update at 25:00 reads the next day (with the default 24 h the
  update falls at 24:00), then the restart phase from the 15:10 checkpoint to 30:00 (history and diagnostics every
  3 h after it, the checkpoint at the end), where the alarm is anchored at the restart time (15:10, 20:10, 25:10).

`config_greeness_update = 'none'` is not a case: mpas_set_timeInterval reads the seconds of 'none' with a
list-directed integer read (mpas_timekeeping.F:1562), a run-time error. The inputs are RG's.
