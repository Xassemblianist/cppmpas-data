# RGSU and RGCPSU: RGSST's surface updates one part at a time

RGSST (`ci/rgsst/README.md`) turns on three options of the generated namelist together: `config_sst_update`,
`config_sstdiurn_update` and `config_deepsoiltemp_update`. Each case here keeps only some of them on, with RGSST's
package otherwise unchanged (`SURFACE_CASES` in `ci/cases.py`); the others are set back to their generated value
`false`.

| Case | On | What MPAS does with it (`mpas_atmphys_manager.F`) |
| --- | --- | --- |
| RGSUS | `config_sst_update` | the sfcbdy alarm every 6 h (`:556-565`) and `physics_update_sst` when it rings (`:241-245`) |
| RGSUD | `config_sstdiurn_update` | `physics_update_sstskin` every step (`:248-249`) |
| RGSUT | `config_deepsoiltemp_update` | `physics_update_deepsoiltemp` every step (`:252-254`) |
| RGSUSD | `config_sst_update`, `config_sstdiurn_update` | the SST update and the skin cycle |
| RGSUST | `config_sst_update`, `config_deepsoiltemp_update` | the SST update and the deep-soil update |
| RGSUDT | `config_sstdiurn_update`, `config_deepsoiltemp_update` | the skin cycle and the deep-soil update |

Without `config_sst_update` the `surface` stream is set back to its generated `input_interval="none"`: MPAS reads an
input stream at its own input alarm whatever `config_sst_update` is (`mpas_atm_core.F:785-812`), so RGSST's
6-hourly interval would still overwrite `sst` and `xice` without the update that uses them. These cases have no sfc
phase and use RG's inputs only; RGSUS, RGSUSD and RGSUST have RGSST's sfc phase and surface files.

RGCPSUS ... RGCPSUDT are the same six with `config_physics_suite = 'convection_permitting'` (`CP_NAMELIST`) and the
tables phase, as RGCPSST is to RGSST.

## Phases (`ci/cases.py`)

As RGSST's and RGCPSST's: `tables` (RGCPSU* only), `init` (case 7), `sfc` (only with `config_sst_update`), `steps`
(10 steps with the bisection and initdump streams), `forecast` (48 h with the package's streams: history every 6 h,
diagnostics every 3 h, restarts at 24:00 and 48:00) and `restart` (from `restart.2026-10-13_00.00.00.nc` to 48:00,
history and diagnostics every 3 h, the checkpoint at 48:00).

## Releases

One case per release, double and single precision, made on an Intel (`-001`) and an AMD (`-002`) runner and compared
with `refcompare`: `mpas842-dbl-rgsus-001`, ..., `mpas842-dbl-rgcpsudt-002` (the case ID in lower case).
