# RGDY and RGCPDY: the dynamics coefficients and step counts

The other physics references run MPAS's default dynamics options. These cases change the ones users tune, with RG's
package (RGL's for RGDYL) otherwise unchanged (`DYN_CASES` in `ci/cases.py`). An option the package's namelist lacks is
added after `config_smdiv`.

| Option | default | RGDYA | RGDYB | RGDYC | RGCPDYA | RGDYL |
| --- | --- | --- | --- | --- | --- | --- |
| `config_dynamics_split_steps` | 3 | | 2 | 1 | 4 | 2 |
| `config_number_of_sub_steps` | 4 | | 6 | 2 | 5 | 6 |
| `config_smdiv` | 0.1 | 0.0875 | 0.0 | | 0.1235 | 0.1125 |
| `config_visc4_2dsmag` | 0.05 | 0.0435 | 0.0 | | 0.0615 | 0.0565 |
| `config_smagorinsky_coef` | 0.125 | 0.1775 | | 0.0 | 0.2165 | 0.1465 |
| `config_del4u_div_factor` | 10.0 | 7.3 | | | 12.7 | 8.9 |
| `config_coef_3rd_order` | 0.25 | 0.3175 | | 1.0 | 0.4125 | 0.2875 |
| `config_apvm_upwinding` | 0.5 | 0.6175 | 0.0 | | 0.3725 | 0.4475 |
| `config_epssm` | 0.0 | 0.0775 | | | 0.1325 | 0.0925 |
| `config_relax_zone_divdamp_coef` | 6.0 | | | | | 4.7 |
| `config_zd` | 22000 | 17321.7 | 35000 | | 15432.1 | 18765.4 |
| `config_xnutr` | 0.2 | 0.1375 | | 0.0 | 0.2825 | 0.1625 |
| `config_epssm_minimum` | 0.1 | 0.1325 | | | 0.1775 | 0.1225 |
| `config_epssm_maximum` | 0.5 | 0.4325 | | | 0.6225 | 0.5425 |
| `config_epssm_transition_bottom_z` | 30000 | 11234.5 | | 16000 | 8765.4 | 13579.1 |
| `config_epssm_transition_top_z` | 50000 | 23456.7 | | 16000 | 19876.5 | 24681.3 |

- RGDYA, RGCPDYA, RGDYL: every real coefficient at a value with a long binary fraction. The epssm transition lies inside the
  model (top 30 km), so all three branches of `mpas_atm_core.F:1352-1381` run; with the defaults only the first does.
- RGDYB: the values at which MPAS leaves code out: no APVM upwinding (`mpas_atm_time_integration.F:7372`), no 4th-order
  mixing (`mpas_atm_dissipation_models.F:728, 1073, 1306`), and `config_zd` above the model top (no w damping).
- RGDYC: one dynamics step per transport step with two acoustic steps, no Smagorinsky viscosity, and an epssm
  transition of no width (a step at 16 km).
- MPAS 8.4.2 reads `config_epssm` only to warn that it is no longer supported (`mpas_atm_time_integration.F:174-203`).
- RGCPDYA is convection_permitting (`CP_NAMELIST`, the tables phase); RGCPDYAP4 is the same on 4 ranks (`rg_partition`).
- RGDYL is limited-area: RGL's package, the lbc phase to 06 UTC (two boundary files).

Phases: `tables` (RGCPDYA only), `init`, `lbc` (RGDYL only), `steps` (10 steps with the bisection and initdump streams),
`forecast` (6 h, history every 3 h, one checkpoint at 03:10, RGDYL 03:12) and `restart` (from that checkpoint to 06:00,
output at the end, RGDYL every 84 min).

Releases, one case each: `mpas842-dbl-` and `mpas842-sgl-` `rgdya`, `rgdyb`, `rgdyc`, `rgcpdya`, `rgdyl` and `rgcpdyap4`,
`-001` made on an Intel and `-002` on an AMD runner, compared with `refcompare`.
