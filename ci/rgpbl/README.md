# The PBL / surface-layer pairs no suite runs

`physics_namelist_check` ties the surface layer to the PBL (`mpas_atmphys_control.F:292-310`): with `bl_mynn` the
surface layer is always `sf_mynn` (`:298-299`, whatever `config_sfclayer_scheme` says), and `bl_ysu` takes only an MM5
surface layer, `sf_monin_obukhov` or `sf_monin_obukhov_rev` (`:300-307`, any other one stops the run). The suites run
YSU with the revised MM5 layer (`mesoscale_reference`, RG24; the original one is RGSFC) and MYNN with its own layer
(`convection_permitting`, RGCP24). These cases run the other pairs either suite accepts:

| Case | Package | Options added to `&physics` after `config_physics_suite` | In place of |
| --- | --- | --- | --- |
| RGCPYSU | RGCP24 (`convection_permitting`) | `config_pbl_scheme = 'bl_ysu'`, `config_sfclayer_scheme = 'sf_monin_obukhov_rev'` | MYNN PBL and surface layer |
| RGCPYSO | RGCP24 (`convection_permitting`) | `config_pbl_scheme = 'bl_ysu'`, `config_sfclayer_scheme = 'sf_monin_obukhov'` | MYNN PBL and surface layer |
| RGMYNN | RG24 (`mesoscale_reference`) | `config_pbl_scheme = 'bl_mynn'` (the surface layer becomes `sf_mynn`) | YSU PBL and the revised MM5 layer |

Every other scheme stays the suite's. The `sfclayer` package is on in all three (`Registry.xml:485-490`, on the
namelist's value). With YSU, Grell-Freitas reads YSU's `kpbl`, `rthblten`, `rqvblten` and the MM5 layer's `hfx` /
`qfx`; `config_ysu_pblmix` keeps its Registry default (false). With MYNN in `mesoscale_reference` the `bl_mynn_in`
package adds `ni` to WSM6's scalars (`Registry.xml:1701-1748`): MYNN mixes `qc`, `qi`, `qs` and `ni`, which WSM6
does not read, and the New Tiedtke convection reads MYNN's `rqvblten` / `rthblten` and the MYNN layer's `hfx` / `qfx`.

Phases (`ci/cases.py` `OPTION_CASES`, `RESTART_CASES`): RGCPYSU and RGCPYSO the Thompson tables phase, then all
three init, steps 0-10, the 24 h forecast with history and diagnostics every 3 h and one restart at 12:10, and the
restart phase from that checkpoint to 24:00 with history and diagnostics every 3 h and the checkpoint at 24:00.
`continuity.txt` records the restart run against the forecast. The inputs are RG's.
