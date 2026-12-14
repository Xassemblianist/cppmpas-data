# RGOVLELYE: the latitude-varying decorrelation length in January

RGOVLEL's case (`ci/rgovl/README.md`: RG's package with `config_radt_cld_overlap = 'exponential'` and
`config_radt_cld_dcorrlen = 'latitude_varying'`, steps 0-10 and a 6 h forecast) started on 2025-01-01_00:00:00 from
RG's analysis staged as `FILE:2025-01-01_00` (as RGLY stages it, `ci/rgly/README.md`). The RRTMG McICA
decorrelation length takes `juldat <= 181` here (`module_ra_rrtmg_lw.F:2229-2233`, `module_ra_rrtmg_sw.F:1534-1538`),
RGOVLEL's October start (day 285) the other branch.

- `namelist.atmosphere`: `config_start_time = '2025-01-01_00:00:00'`.
- `namelist.init_atmosphere`: `config_start_time` and `config_stop_time` = `2025-01-01_00:00:00`.
