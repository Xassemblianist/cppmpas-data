# RGYE, RGCPYE, RGCPNMPYE, RGCAMYE: the physics across the end of a leap year

RG's package (`ci/rg/README.md`: x1.10242, `config_dt = 600`) started on 2024-12-30_00:00:00 and run across
December 31 into January 1 2025. 2024 is a leap year: December 30 is day 365, December 31 day 366, and January 1
2025 day 1 of a common year.

## Changes to RG's package

- `namelist.atmosphere`: `config_start_time = '2024-12-30_00:00:00'`.
- `namelist.init_atmosphere`: `config_start_time` and `config_stop_time` = `2024-12-30_00:00:00`.
- The first-guess file is RG's 00 UTC GFS analysis of 2026-10-12, staged as `FILE:2024-12-30_00`, as RGLY stages
  it (`ci/rgly/README.md`): `init_atmosphere` opens the file named after the start time and does not compare the
  date inside it (`mpas_init_atm_cases.F:3462`). This is a test of everything that reads the date, not a
  meteorological analysis.

RGCPYE adds RGCP's change (`config_physics_suite = 'convection_permitting'`, `CP_NAMELIST`, with the tables phase),
RGCPNMPYE RGCPNMP's (RGCPYE with `config_lsm_scheme = 'sf_noahmp'`), RGCAMYE RGCAM's (`config_radt_lw_scheme =
'cam_lw'`, `config_radt_sw_scheme = 'cam_sw'`).

## Phases (`ci/cases.py`)

1. `tables` (RGCPYE, RGCPNMPYE): `build_tables`.
2. `init`: case 7.
3. `steps`: steps 0-10 with the bisection and initdump streams.
4. `forecast`: 49 h (294 steps) to 2025-01-01_01:00:00, history every 7 h, diagnostics every 3 h (the package's),
   one restart at 42:00 (2024-12-31_18:00:00, a multiple of the CAM absorptivity interval of 6 h). The last six
   steps are on January 1: the greenness alarm rings at 48:00 (2025-01-01_00:00:00), the radiation every 30 min.
5. `restart`: from the 42:00 checkpoint to 49:00 (42 steps) across the year end, with history, diagnostics and the
   checkpoint at its end, the forecast's last history time (`continuity.txt`).

## What the cases exercise

- `monthly_interp_to_date` (`mpas_atmphys_date_time.F:152-225`): the December-January interval (`l = 12` on
  December 30 and 31, `l = 0` on January 1, months 12 and 1), with `get_julgmt`'s saved leap-year February.
- The RRTMG ozone climatology (`mpas_atmphys_o3climatology.F:279-312` and `getfactors`): day 365 (`ijul = 0` ->
  365), day 366 (`mod(366, 365) = 1`), the cycle's December and January sides.
- `landuse_init_forMPAS`'s season for a cold start on day 365 (`julday >= 288`, `mpas_atmphys_landuse.F:265-267`).
- RGCPNMPYE: Noah-MP's year length (366, then 365) and its phenology's monthly interpolation across December and
  January in both hemispheres (`PhenologyMainMod.F90:70-91`).
- RGCAMYE: the CAM ozone and aerosol climatologies' year wrap, the CO2 interpolation into the next year
  (`module_ra_cam.F:450-460`), and the absorptivities zeroed again when `xtime_s` is 0 at 24:00 and 48:00.

## RGYEP4 and RGCPYEP4: the year end on 4 ranks

RGYE and RGCPYE with every model run (steps, forecast, restart) on 4 ranks; `tables` and `init` stay on one. The partition is
`graph_partition`'s with blocks of 41, 2562, 3631 and 4008 cells (`SIZED_PARTITIONS`): a small block and every remainder by 4,
the lanes of the single-precision loops over a rank's own cells. Releases: `mpas842-dbl-` and `mpas842-sgl-` `rgyep4` and
`rgcpyep4`, `-001` made on an Intel and `-002` on an AMD runner, compared with `refcompare`.
