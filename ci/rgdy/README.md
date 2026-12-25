# RGDY and RGCPDY: the dynamics coefficients and step counts

The other physics references run MPAS's default dynamics options. These cases change the ones users tune, with RG's
package (RGL's for RGDYL and RGDYM) otherwise unchanged (`DYN_CASES` in `ci/cases.py`). An option the package's namelist lacks is
added after `config_smdiv`.

| Option | default | RGDYA | RGDYB | RGDYC | RGCPDYA | RGDYL | RGDYD | RGDYM |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `config_dt` (s) | 600 (RG) | | | | | 720 (RGL) | 400 | 720 (RGL) |
| `config_dynamics_split_steps` | 3 | | 2 | 1 | 4 | 2 | 8 | 7 |
| `config_number_of_sub_steps` | 4 | | 6 | 2 | 5 | 6 | 3 | 10 |
| `config_smdiv` | 0.1 | 0.0875 | 0.0 | | 0.1235 | 0.1125 | 0.0915 | 0.1065 |
| `config_visc4_2dsmag` | 0.05 | 0.0435 | 0.0 | | 0.0615 | 0.0565 | 0.0465 | 0.0535 |
| `config_smagorinsky_coef` | 0.125 | 0.1775 | | 0.0 | 0.2165 | 0.1465 | 0.1385 | 0.1335 |
| `config_del4u_div_factor` | 10.0 | 7.3 | | | 12.7 | 8.9 | 9.1 | 11.3 |
| `config_coef_3rd_order` | 0.25 | 0.3175 | | 1.0 | 0.4125 | 0.2875 | 0.2715 | 0.2635 |
| `config_apvm_upwinding` | 0.5 | 0.6175 | 0.0 | | 0.3725 | 0.4475 | 0.5325 | 0.4715 |
| `config_epssm` | 0.0 | 0.0775 | | | 0.1325 | 0.0925 | 0.0675 | 0.1115 |
| `config_relax_zone_divdamp_coef` | 6.0 | | | | | 4.7 | | 5.3 |
| `config_zd` | 22000 | 17321.7 | 35000 | | 15432.1 | 18765.4 | 19283.7 | 20123.4 |
| `config_xnutr` | 0.2 | 0.1375 | | 0.0 | 0.2825 | 0.1625 | 0.1775 | 0.2125 |
| `config_epssm_minimum` | 0.1 | 0.1325 | | | 0.1775 | 0.1225 | 0.1175 | 0.1085 |
| `config_epssm_maximum` | 0.5 | 0.4325 | | | 0.6225 | 0.5425 | 0.4725 | 0.5175 |
| `config_epssm_transition_bottom_z` | 30000 | 11234.5 | | 16000 | 8765.4 | 13579.1 | 12345.6 | 14567.8 |
| `config_epssm_transition_top_z` | 50000 | 23456.7 | | 16000 | 19876.5 | 24681.3 | 22222.3 | 26789.1 |

- RGDYA, RGCPDYA, RGDYL: every real coefficient at a value with a long binary fraction. The epssm transition lies inside the
  model (top 30 km), so all three branches of `mpas_atm_core.F:1352-1381` run; with the defaults only the first does.
- RGDYB: the values at which MPAS leaves code out: no APVM upwinding (`mpas_atm_time_integration.F:7372`), no 4th-order
  mixing (`mpas_atm_dissipation_models.F:728, 1073, 1306`), and `config_zd` above the model top (no w damping).
- RGDYC: one dynamics step per transport step with two acoustic steps, no Smagorinsky viscosity, and an epssm
  transition of no width (a step at 16 km).
- MPAS 8.4.2 reads `config_epssm` only to warn that it is no longer supported (`mpas_atm_time_integration.F:174-203`).
- RGCPDYA is convection_permitting (`CP_NAMELIST`, the tables phase); RGCPDYAP4 is the same on 4 ranks (`rg_partition`).
- RGDYL is limited-area: RGL's package, the lbc phase to 06 UTC (two boundary files).
- RGDYD, RGDYM: more steps than the others and step lengths that are not exact binary numbers. RGDYD: dt 400 s, dynamics
  steps of 400 / 8 = 50 s (a division by 8 is exact at every dt), acoustic steps of 50 / 3 s; three acoustic steps, so rk
  steps 1 and 2 both take one. RGDYM, limited-area as RGDYL: dynamics steps of 720 / 7 s, acoustic steps of 72 / 7 s, so the
  times at which the substeps read the boundary state are not exact either.

Phases: `tables` (RGCPDYA only), `init`, `lbc` (RGDYL, RGDYM), `steps` (10 steps with the bisection and initdump streams),
`forecast` (6 h, history every 3 h, one checkpoint at 03:10; RGDYD 03:06:40, RGDYL and RGDYM 03:12) and `restart` (from that checkpoint to 06:00,
output at the end, RGDYL and RGDYM every 84 min).

Releases, one case each: `mpas842-dbl-` and `mpas842-sgl-` `rgdya`, `rgdyb`, `rgdyc`, `rgcpdya`, `rgdyl`, `rgdyd`, `rgdym` and `rgcpdyap4`,
`-001` made on an Intel and `-002` on an AMD runner, compared with `refcompare`.

RGDYO is RGDYL with 5 acoustic steps (`config_number_of_sub_steps`): rk steps 1 and 2 then take 5 / 2 = 2 of them, and the boundary times they
read are two fifths of the dynamics step, not a half. Phases and releases (`rgdyo`) as RGDYL's.
