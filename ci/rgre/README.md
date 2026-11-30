# RGRE: the microphysics' effective radii in RRTMG with mesoscale_reference

RGRE runs MPAS-Atmosphere 8.4.2 on RG's 240-km x1.10242 with RG's init (case 7) and the package of RGSST
(`ci/rgsst/README.md`: MPAS's generated default namelist and streams, RGDEF's) for 24 h, with
`config_microp_re = true`.

## Changes to RGSST's package

`namelist.atmosphere`, `&physics`: `config_microp_re = true` (Registry default `false`). With the suite's WSM6 and
both RRTMG schemes, `physics_run_init` sets `has_reqc = has_reqi = has_reqs = 1` (`mpas_atmphys_manager.F:746-760`).
Then:

- WSM6's wrapper calls `mp_wsm6_effectRad_run` with `do_microp_re = .true.` after every microphysics step
  (`physics_wrf/module_mp_wsm6.F:208-231`; MMM-physics `mp_wsm6_effectRad.F90`): `re_cloud`, `re_ice` and
  `re_snow` hold the WSM6 radii (background values where there is no condensate).
- The LW and SW radiation copy them into `re_cloud`, `re_ice`, `re_snow` of RRTMG
  (`mpas_atmphys_driver_radiation_lw.F:416-445`, `mpas_atmphys_driver_radiation_sw.F:497-526`), which uses them
  instead of its own `relcalc` / `reicalc` (`inflg = 5`, `iceflg = 5`: the snow path enters the cloud optics;
  `module_ra_rrtmg_lw.F:12049-12153`, `module_ra_rrtmg_sw.F:10416-10520`); `rre_cloud`, `rre_ice`, `rre_snow` are
  RRTMG's radii of the cloudy layers (`mpas_atmphys_driver_radiation_lw.F:684-714`).

No package or field depends on the option. Against RGSST, as RGOV, RGOFF, RGCFT and RGTHA: the run lasts
`'1_00:00:00'`, `config_sst_update`, `config_sstdiurn_update` and `config_deepsoiltemp_update` are `false` (as
generated), the restart is written every `12:00:00` and the `surface` stream is `input_interval="none"` (as
generated).

## Phases (`ci/cases.py`)

1. `init`: case 7, RG's namelist and streams.
2. `steps`: 10 steps with the bisection and initdump streams.
3. `forecast`: 24 h with the package's streams: history every 6 h, diagnostics every 3 h, restarts at 12:00 and
   24:00.
4. `restart`: from `restart.2026-10-12_12.00.00.nc` to 24:00, history and diagnostics every 3 h, the checkpoint at
   24:00 (`RESTART_CASES`). The restart stream carries `re_cloud`, `re_ice` and `re_snow` (`Registry.xml:696-698`),
   which the first radiation call after the restart reads. `continuity.txt` records the restart run against the
   forecast.
