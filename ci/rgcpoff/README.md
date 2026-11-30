# RGCPOFF: single schemes off and the albedo switches with convection_permitting

RGCPOFF is RGOFF (`ci/rgoff/README.md`: x1.10242, RG's init, RGSST's package for 24 h, the restart every 12 h) with
`config_physics_suite = 'convection_permitting'` (`CP_NAMELIST` in `ci/cases.py`, also written in the package's
`namelist.atmosphere`), without RGOFF's `config_ysu_pblmix = true`.

| Option | RGCPOFF | With convection_permitting |
| --- | --- | --- |
| `config_convection_scheme` | `'off'` | no Grell-Freitas; its package `cu_grell_freitas_in` is off |
| `config_gwdo_scheme` | `'off'` | no gravity-wave drag over orography |
| `config_radt_cld_scheme` | `'off'` | `physics_namelist_check` sets `cld_incidence` for the radiation (`mpas_atmphys_control.F:279-289`) |
| `config_sfc_albedo` | `false` | the background albedo from `LANDUSE.TBL`, Noah's `USEMONALB = .false.` |
| `config_sfc_snowalbedo` | `false` | Noah's snow albedo from `VEGPARM.TBL` (`maxalb`) |

`config_ysu_pblmix` is left at its Registry default: MPAS reads it only for YSU (`mpas_atmphys_driver_pbl.F:382-393`),
so with MYNN it changes nothing.

## Phases (`ci/cases.py`)

1. `tables`: MPAS's build_tables writes the four Thompson tables (THOMPSON_CASES).
2. `init`: case 7, RG's namelist and streams.
3. `steps`: 10 steps with the bisection and initdump streams.
4. `forecast`: 24 h with the package's streams: history every 6 h, diagnostics every 3 h, restarts at 12:00 and
   24:00.
5. `restart`: from `restart.2026-10-12_12.00.00.nc` to 24:00, history and diagnostics every 3 h, the checkpoint at
   24:00 (`RESTART_CASES`).
