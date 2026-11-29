# RGTDK: the original Tiedtke convection with mesoscale_reference

RGTDK runs MPAS-Atmosphere 8.4.2 on RG's 240-km x1.10242 with RG's init (case 7) and the package of RGSST
(`ci/rgsst/README.md`: MPAS's generated default namelist and streams, RGDEF's) for 24 h, with the original Tiedtke
convection scheme (`physics_wrf/module_cu_tiedtke.F`) in place of the suite's New Tiedtke.

## Changes to RGSST's package

`namelist.atmosphere`, `&physics`: `config_convection_scheme = 'cu_tiedtke'` (the suite would resolve `'suite'`
to `'cu_ntiedtke'`, `mpas_atmphys_control.F:131-134`). Nothing else is needed: `cu_tiedtke` activates the same
package as New Tiedtke, `cu_ntiedtke_in` (`mpas_atmphys_packages.F:134-136`), and `init_convection` does nothing for
it (`mpas_atmphys_driver_convection.F:361-402`).

Against RGSST, as RGOV, RGOFF and RGKF: the run lasts `'1_00:00:00'`, `config_sst_update`, `config_sstdiurn_update`
and `config_deepsoiltemp_update` are `false` (as generated), the restart is written every `12:00:00` and the
`surface` stream is `input_interval="none"` (as generated).

## Phases (`ci/cases.py`)

1. `init`: case 7, RG's namelist and streams.
2. `steps`: 10 steps with the bisection and initdump streams.
3. `forecast`: 24 h with the package's streams: history every 6 h, diagnostics every 3 h, restarts at 12:00 and
   24:00.
4. `restart`: from `restart.2026-10-12_12.00.00.nc` to 24:00, history and diagnostics every 3 h, the checkpoint at
   24:00 (`RESTART_CASES`).

The scheme reads the previous step's `rqvblten` and `rqvdynten` (`mpas_atmphys_driver_convection.F:817-825`) from
its second call on (`initflag = 0`, also on the first step of a restart). MPAS never computes `rqvdynten` for
`cu_tiedtke` (`mpas_atm_time_integration.F:2767-2796` tests only `cu_grell_freitas` and `cu_ntiedtke`), so it stays
0. `continuity.txt` records the restart run against the forecast.
