# The single scheme changes with convection_permitting

RGCPKF, RGCPTDK, RGCPNTK, RGCPNMP, RGCPCFT and RGCPCAM are RGCP24 (`ci/rgcp/README.md`: RG's package with
`config_physics_suite = 'convection_permitting'`, the Thompson tables phase, steps 0-10 and a 24 h forecast with
history and diagnostics every 3 h) with one scheme option added to `&physics` after `config_physics_suite`
(`ci/cases.py` `OPTION_CASES`, RGCPCAM `CAM_CASES`). An option set in the namelist overrides the suite's choice
(`mpas_atmphys_control.F:143-153` resolves only `'suite'`); every other scheme stays the suite's: Thompson, the
MYNN PBL and surface layer, the GWDO, RRTMG, `cld_fraction`, Noah, Grell-Freitas.

| Case | Option | In place of |
| --- | --- | --- |
| RGCPKF | `config_convection_scheme = 'cu_kain_fritsch'` | Grell-Freitas |
| RGCPTDK | `config_convection_scheme = 'cu_tiedtke'` | Grell-Freitas |
| RGCPNTK | `config_convection_scheme = 'cu_ntiedtke'` | Grell-Freitas |
| RGCPNMP | `config_lsm_scheme = 'sf_noahmp'` (the `&physics_lsm_noahmp` defaults of RG's namelist) | Noah |
| RGCPCFT | `config_radt_cld_scheme = 'cld_fraction_thompson'` | `cld_fraction` |
| RGCPCAM | `config_radt_lw_scheme = 'cam_lw'`, `config_radt_sw_scheme = 'cam_sw'` | RRTMG LW and SW |

`physics_namelist_check` accepts each of them with this suite (`mpas_atmphys_control.F:176-310`): every value is in
its scheme's list, and the only pair it ties is the surface layer to the PBL (`:280-290`: with `bl_mynn` the surface
layer is always `sf_mynn`), which none of them changes. With the MYNN PBL the Tiedtke schemes read MYNN's `rqvblten`
(the New Tiedtke also `rthblten`) and the MYNN surface layer's `hfx` / `qfx`
(`mpas_atmphys_driver_convection.F:803-846`); Kain-Fritsch reads neither. Noah-MP runs after the MYNN surface layer
and writes `hfx`, `qfx`, `lh`, `qsfc` and `znt` back (`mpas_atmphys_driver_lsm_noahmp.F:238-277, 718-758`), which the
MYNN PBL then reads. The Thompson cloud fraction and CAM read Thompson's `qc`, `qi`, `qs` (CAM also `qg`).

Phases: tables, init, steps 0-10, the 24 h forecast with one restart at 12:10 (RGCPCAM: at 12:00 and 24:00,
`FORECAST_RESTART_SECONDS`, as RGCAM, so the CAM alarms keep their phase), and the restart phase from that checkpoint
to 24:00 with history and diagnostics every 3 h and the checkpoint at 24:00 (`RESTART_CASES`): Kain-Fritsch's `nca`,
`w0avg` and tendencies, Noah-MP's state and the cloud fractions go through the restart file. `continuity.txt`
records the restart run against the forecast. The inputs are RG's.
