# RGCPRE: the microphysics' effective radii in RRTMG with convection_permitting

RGCPRE is RGCP24 (`ci/rgcp/README.md`: RG's package with `config_physics_suite = 'convection_permitting'`, the
Thompson tables phase, steps 0-10 and a 24 h forecast with history and diagnostics every 3 h and one restart at
12:10) with one more change.

## Changes to RG's package

`namelist.atmosphere`, `&physics`: `config_microp_re = true` after `config_physics_suite` (which `ci/cases.py`
sets to `'convection_permitting'`, `CP_NAMELIST`, as for RGCP24). With the suite's Thompson microphysics and both
RRTMG schemes, `physics_run_init` sets `has_reqc = has_reqi = has_reqs = 1` (`mpas_atmphys_manager.F:746-760`).
Then:

- `mp_gt_driver` calls `calc_effectRad` for every column after each Thompson substep
  (`physics_wrf/module_mp_thompson.F:1353-1366, 4809-4913`): `re_cloud`, `re_ice`, `re_snow`.
- The LW and SW radiation pass them to RRTMG instead of its own radii (`inflg = iceflg = 5`), as in RGRE
  (`ci/rgre/README.md`).

## Phases (`ci/cases.py`)

1. `tables`: MPAS's build_tables writes the four Thompson tables (THOMPSON_CASES).
2. `init`: case 7, RG's namelist and streams.
3. `steps`: 10 steps with the bisection and initdump streams.
4. `forecast`: 24 h, history and diagnostics every 3 h, one restart at 12:10 (LONG_CASES).

No restart phase.
