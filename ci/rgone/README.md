# RGNM, RGCPNM, SCNM, SCMIX, RGLUS, RGLUSC, RGLOG, RGSTP, RGDUR, RGMPTH, RGNL127, RGCPNL127, RGDAC, RGCPDAC, RGUGWPP4,
RGRAY, RGRAY2, RGCAMD, RGCAMD8, RGPDF, MWRK3, SCRK3, RGLRK3, SCMPT, SCBUK, SCTKESP, RGLESV, RGSCA, RGVEL, RGTH, RGNL101, RGCPNL101

One change each to a case that has been run. Not run yet.

| Case | Base | Change | What it reaches in MPAS 8.4.2 |
| --- | --- | --- | --- |
| RGNM, RGCPNM | RGN, RGCPN | `config_monotonic = false` | the ordinary transport in the third Runge-Kutta step (`mpas_atm_time_integration.F:2953-3079`); `rqvdynten` = 0 for the convection (2782-2786) |
| SCNM | SC | `config_monotonic = false` | the same with Kessler's three scalars |
| SCMIX | SC | `config_mix_scalars = true` | the horizontal mixing of the scalars without an LES model (`mpas_atm_dissipation_models.F:1334-1409`) |
| RGLUS | RGL | `config_split_dynamics_transport = false` and `config_relax_zone_divdamp_coef = 2.0` for 6.0; also `config_dt = 180` for 720, 6 h for 24 h, the restart run from 03:03, one record in it | the scalars' lateral boundaries in every Runge-Kutta step (`mpas_atm_time_integration.F:2509-2537`) |
| RGLUSC | RGLTC | `config_split_dynamics_transport = false` with the default `config_relax_zone_divdamp_coef = 6.0`; also `config_dt = 360` for 720 | the same without the split where the default filter is stable (below); 568 cells of 169 to 269 km |
| RGLOG | RGN | `config_print_global_minmax_vel = false`, `config_print_global_minmax_sca = true` | the log's lines of the scalars alone (`mpas_atm_time_integration.F:8907-8927`) |
| RGSTP, RGDUR | RGN, 2 h | the end at 01:55:00, by `config_stop_time` and by `config_run_duration` | 12 steps of 600 s, the last one past the end; a stream with `output_interval="final_only"` |
| RGMPTH | RGN | `config_microp_scheme = 'mp_thompson'` | the Thompson scheme with New Tiedtke, YSU and the MM5 surface layer |
| RGNL127, RGCPNL127 | RGN, RGCPN | `config_nvertlevels = 127` | the columns of every scheme; with RRTMG's layers above the top about 130 |
| RGDAC, RGCPDAC | RGN, RGCPN | `config_do_DAcycling = true` in the restart run | the coupled state made again from the checkpoint's `u`, `w`, `theta`, `rho` (`mpas_atm_core.F:522`) |
| RGUGWPP4 | RGUGWP | every model run on 4 ranks | the orographic statistics on each rank's cells |
| RGRAY | RGN | `config_rayleigh_damp_u = true` | the damping of `u` in the upper 6 levels, 5 days (`mpas_atm_time_integration.F:6608-6631`) |
| RGRAY2 | RGN | the same with `config_rayleigh_damp_u_timescale_days = 2.0`, `config_number_rayleigh_damp_u_levels = 10` | the same with other values |
| RGCAMD | RGN | `config_mpas_cam_coef = 0.2` | the least horizontal viscosity of the upper 4 levels (`mpas_atm_time_integration.F:6390-6408`) |
| RGCAMD8 | RGN | the same with `config_number_cam_damping_levels = 8` | the same in 8 levels |
| RGPDF | RGN | `config_monotonic = false`, `config_positive_definite = true` | the monotonic transport by the second option, with `rqvdynten` = 0 (`mpas_atm_time_integration.F:2782-2786`, 3044) |
| RGSCA, RGVEL | RGLOG, RG | two steps with the log's extrema of the scalars alone and of the winds alone | six lines `scalar` or the lines `w` and `u` a step, and no others (`mpas_atm_time_integration.F:8873-8928`) |
| RGTH | RGMPTH | 12 steps, with `rthmpten` in the history | Thompson's scheme in the suite `mesoscale_reference`; all eight scalars are nonzero |
| RGNL101, RGCPNL101 | RGNL100, RGCPNL100 | `config_nvertlevels = 101`, 12 steps, with the tendencies of convection and longwave radiation (and `qke`) in the history | one level more than the schemes' arrays of 100 |
| MWRK3, SCRK3 | MW, SC | `config_time_integration_order = 3` | the first Runge-Kutta step of a third, in one acoustic step, and the implicit coefficients made again (`mpas_atm_time_integration.F:2066-2078`, 2210-2223) |
| RGLRK3 | RGL, with RGDYL's phases | the same | the lateral boundaries at a third of the step (2329-2332, 2451-2468, 2704) and the split transport's density weight of a third (4752) |
| SCMPT | SC | `config_microphysics_top = 8000.0` | Kessler's `qc`, `qr` and `rt_diabatic_tend` set to 0 above it (`mpas_atmphys_interface.F:938-946`) |
| SCBUK | SC | `config_bucket_update = '00:05:00'`, `config_bucket_rainnc = 0.1` | nothing: without a convection scheme `l_acrain` stays false (`mpas_atmphys_manager.F:344`, 709), so `rainnc` passes 0.1 mm and `i_rainnc` stays 0 |
| SCTKESP | SCTKE | `config_split_dynamics_transport = true`, `config_dynamics_split_steps = 3` | the TKE's production and the scalars' horizontal mixing in the first of three dynamics steps alone (`mpas_atm_dissipation_models.F:440`, 1334), their vertical mixing in each of them (:1559) |
| RGLESV | RGN | `config_les_model = '3d_smagorinsky'`, `config_les_surface = 'varying'`, `config_mix_scalars = true` | the surface layer's `ustm`, `hfx` and `qfx` as the lowest fluxes of the LES model's vertical mixing (`mpas_atm_dissipation_models.F:918-923`, 1532-1534). Whether MPAS is stable with it at 240 km is not known |

**RGLUS has `config_relax_zone_divdamp_coef = 2.0`.** What was seen: with the default 6.0 MPAS 8.4.2 itself fails without the split on RGL's mesh, at 360 s (runs 52366004973,
52366023255) and at 180 s (runs 52384621093, 52384597344); the largest wind passes 140 m/s in the 8th and in the 9th step. With 2.0 alone changed the run at 180 s keeps
its largest wind between 74 and 79 m/s for all 6 h (run 52392652108).

What the source says: the filter of the relaxation zone (`mpas_atm_time_integration.F:8108-8198`) has the factor
`dcEdge**2 * (mask - 1) / 5 / (10 * dt * meshScalingRegionalEdge)` with `dt` = `config_dt` (2337), not the dynamics' step. Split in three, a dynamics step applies a third of it;
without the split all of it, and `config_dt` cancels.

What was calculated, not measured: the largest eigenvalue `z` (times the dynamics' step) of this filter alone, as a linear operator on each limited area at hand, and the factor
by which its mode grows in one step without the split. The stages of `config_time_integration_order = 2` are stable to -2.0, those of order 3 to -2.51. The other tendencies
are left out, so a factor above 1 does not prove that MPAS fails on that mesh, nor one below 1 that it runs.

| Limited area | `meshDensity` in the zone, fourth root | `z` with 6.0 | order 2 | order 3 | `z` with 2.0 | order 2 |
| --- | --- | --- | --- | --- | --- | --- |
| RGL (120 km), a region of 521 cells of x1.40962 | 1 | -2.53, -2.51 | 2.38, 2.31 | 1.03, 0.99 | -1.75, -1.73 | 0.56, 0.53 |
| two regions of x1.10242 (240 km), 3,322 and 515 cells | 1 | -2.54, -2.53 | 2.41, 2.37 | 1.05, 1.03 | -1.77, -1.76 | 0.59, 0.57 |
| RGCPF0276 to RGCPF30, 10 meshes; RGCPT03, RGCPT06, RGLT05, RGLT15 | 0.99 to 1 | -2.53 | 2.36 to 2.37 | 1.02 to 1.03 | -1.65 | 0.41 |
| four regions of finer icosahedral meshes at 15 and 30 km | 1 | -2.50 | 2.28 to 2.29 | 0.98 | -1.74, -1.75 | 0.54, 0.55 |
| RGCPVL | 0.20 to 1.00 | -2.55 | 2.46 | 1.07 | -1.92 | 0.85 |
| a region of 1,465 cells of x5.30210 | 0.31 to 0.96 | -2.37 | 1.90 | 0.78 | -1.66 | 0.43 |
| RGLTW | 0.20 to 0.81 | -2.08 | 1.17 | 0.42 | -1.93 | 0.86 |
| **RGLTC**, and three more regions where x5.30210 is coarse | 0.20 to 0.25 | **-0.60**, -0.52 to -0.50 | **0.53**, 0.58 to 0.60 | 0.54, 0.59 to 0.61 | -0.47, -0.43 to -0.35 | 0.61, 0.64 to 0.70 |

So with 6.0 the filter alone is unstable at order 2 on 25 of these 29 meshes and stable on the 4 last: RGLUSC runs there with the default. The global runs without the split (MW, SC) have no such zone.

RGLOG changes two switches: it shows the scalars' lines and that the winds' are absent. The winds' lines are in every case with the defaults.
RGSTP and RGDUR also differ from RGN in their length and in the added stream `end`.

RGN's phases: steps 0-10, a 6 h forecast with history every 3 h and one checkpoint one step after 3 h, and the restart run from it to 06:00.
RGSTP and RGDUR have the forecast alone.
