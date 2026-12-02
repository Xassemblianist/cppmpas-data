# RGOVL*: the RRTMG cloud overlap options on RG24's package

Each case is RG24 (`ci/rg/README.md`: RG's mesh x1.10242, init and namelists, history every 3 h) with the cloud
overlap of the RRTMG longwave and shortwave McICA subcolumn generators changed in `namelist.atmosphere` (`&physics`,
after `config_physics_suite`; the generated namelist leaves both options out, `in_defaults="false"`,
Registry.xml:2416-2423). A run takes one value, so each value is a case:

| Case | `config_radt_cld_overlap` | `config_radt_cld_dcorrlen` | `cldovrlp` / `idcor` |
| --- | --- | --- | --- |
| RGOVLN | `'none'` | (default `'constant'`) | 0 / 0 |
| RGOVLR | `'random'` | | 1 / 0 |
| RGOVLM | `'maximum'` | | 3 / 0 |
| RGOVLE | `'exponential'` | | 4 / 0 |
| RGOVLX | `'exponential_random'` | | 5 / 0 |
| RGOVLEL | `'exponential'` | `'latitude_varying'` | 4 / 1 |
| RGOVLXL | `'exponential_random'` | `'latitude_varying'` | 5 / 1 |

The default `'maximum_random'` (2) is RG24 itself. The drivers map the names to `cldovrlp` and `idcor` on every
radiation call (mpas_atmphys_driver_radiation_lw.F:850-861, mpas_atmphys_driver_radiation_sw.F:904-915);
`config_radt_cld_dcorrlen` is read only with the two exponential overlaps. `cldovrlp` becomes `icld` of
`rrtmg_lwrad` / `rrtmg_swrad` (module_ra_rrtmg_lw.F:11754, module_ra_rrtmg_sw.F:10182): 0 skips the McICA generator
(clear sky), 1-5 select the overlap in `generate_stochastic_clouds` (module_ra_rrtmg_lw.F:2380-2640 and its _sw twin),
`idcor = 1` the latitude- and day-dependent decorrelation length of `mcica_subcol_lw` / `_sw` (:2225-2240).

Phases: init, steps 0-10 and a 6 h forecast (history and diagnostics every 3 h, one restart at 03:10). The overlap
has no state of its own, so no restart phase. The inputs are RG's.
