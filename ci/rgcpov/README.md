# RGCPOV: the physics cadences and the bucket rollover of RGOV with convection_permitting

RGCPOV is RGOV (`ci/rgov/README.md`: x1.10242, RG's init, RGSST's package for 24 h, the restart every 12 h) with
`config_physics_suite = 'convection_permitting'` (`CP_NAMELIST` in `ci/cases.py`, also written in the package's
`namelist.atmosphere`). RGOV's overrides are unchanged:

| Option | Value | With convection_permitting |
| --- | --- | --- |
| `config_radtlw_interval` | `'01:00:00'` | the LW alarm (`mpas_atmphys_manager.F:467-484`) |
| `config_radtsw_interval` | `'00:20:00'` | the SW alarm, off-step with dt 720 s |
| `config_conv_interval` | `'00:30:00'` | Grell-Freitas runs when the convection alarm rings (`mpas_atmphys_driver.F:351-361`); its tendencies and `cuprec` are kept in between. Grell-Freitas has no `stepcu` argument |
| `config_pbl_interval` | `'00:24:00'` | `dt_pbl = 1440 s` for MYNN, the GWDO, Noah and the sea ice, which still run every step |
| `config_bucket_update` | `'00:50:00'` | the rain and radiation bucket alarms (`:593-613`) |
| `config_bucket_rainc` | `2.0` | `rainc` (Grell-Freitas) rolls over into `i_rainc` (`mpas_atmphys_driver_convection.F:1089-1097`) |
| `config_bucket_rainnc` | `2.0` | Thompson's `rainnc` rolls over into `i_rainnc` (`precip_to_MPAS`, `mpas_atmphys_driver_microphysics.F:625-629`) |
| `config_bucket_radt` | `5.0e6` | the 16 radiation accumulators roll over (`mpas_atmphys_update.F`) |

## Phases (`ci/cases.py`)

1. `tables`: MPAS's build_tables writes the four Thompson tables (THOMPSON_CASES).
2. `init`: case 7, RG's namelist and streams.
3. `steps`: 10 steps with the bisection and initdump streams.
4. `forecast`: 24 h with the package's streams: history every 6 h, diagnostics every 3 h, restarts at 12:00 and
   24:00.
5. `restart`: from `restart.2026-10-12_12.00.00.nc` to 24:00, history and diagnostics every 3 h, the checkpoint at
   24:00 (`RESTART_CASES`). The 50-min bucket alarm starts again at 12:00, as in RGOV.
