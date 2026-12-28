# RGNM, RGCPNM, SCNM, SCMIX, RGLUS, RGLOG, RGSTP, RGDUR, RGMPTH, RGNL127, RGCPNL127, RGDAC, RGCPDAC, RGUGWPP4,
RGRAY, RGRAY2, RGCAMD, RGCAMD8, RGPDF, MWRK3, SCRK3, RGLRK3, SCMPT, SCBUK

One change each to a case that has been run. Not run yet.

| Case | Base | Change | What it reaches in MPAS 8.4.2 |
| --- | --- | --- | --- |
| RGNM, RGCPNM | RGN, RGCPN | `config_monotonic = false` | the ordinary transport in the third Runge-Kutta step (`mpas_atm_time_integration.F:2953-3079`); `rqvdynten` = 0 for the convection (2782-2786) |
| SCNM | SC | `config_monotonic = false` | the same with Kessler's three scalars |
| SCMIX | SC | `config_mix_scalars = true` | the horizontal mixing of the scalars without an LES model (`mpas_atm_dissipation_models.F:1334-1409`) |
| RGLUS | RGL | `config_split_dynamics_transport = false` and `config_relax_zone_divdamp_coef = 2.0` for 6.0; also `config_dt = 180` for 720, 6 h for 24 h, the restart run from 03:03, one record in it | the scalars' lateral boundaries in every Runge-Kutta step (`mpas_atm_time_integration.F:2509-2537`) |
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
| MWRK3, SCRK3 | MW, SC | `config_time_integration_order = 3` | the first Runge-Kutta step of a third, in one acoustic step, and the implicit coefficients made again (`mpas_atm_time_integration.F:2066-2078`, 2210-2223) |
| RGLRK3 | RGL, with RGDYL's phases | the same | the lateral boundaries at a third of the step (2329-2332, 2451-2468, 2704) and the split transport's density weight of a third (4752) |
| SCMPT | SC | `config_microphysics_top = 8000.0` | Kessler's `qc`, `qr` and `rt_diabatic_tend` set to 0 above it (`mpas_atmphys_interface.F:938-946`) |
| SCBUK | SC | `config_bucket_update = '00:05:00'`, `config_bucket_rainnc = 0.1` | nothing: without a convection scheme `l_acrain` stays false (`mpas_atmphys_manager.F:344`, 709), so `rainnc` passes 0.1 mm and `i_rainnc` stays 0 |

RGLUS needs `config_relax_zone_divdamp_coef = 2.0`: with the default 6.0 MPAS 8.4.2 itself fails without the split, at 360 s (runs 52366004973, 52366023255)
and at 180 s (runs 52384621093, 52384597344): the largest wind passes 140 m/s in the 8th and in the 9th step. The filter of the relaxation zone
(`mpas_atm_time_integration.F:8108-8198`) has the factor `dcEdge**2 * (mask - 1) / 5 / (10 * dt)` with `dt` = `config_dt` (2337), not the dynamics' step. Split
in three, a dynamics step applies a third of it; without the split all of it, and `config_dt` cancels. On this mesh (11,067 edges, 97 to 127 km) the largest
eigenvalue times the dynamics' step is -2.53; the three stages of `config_time_integration_order = 2` are stable to -2.0, and that mode grows 2.38 times per
step (1.03 with order 3, whose limit is -2.51; 0.36 per dynamics step with the split in three). With 2.0 it is -1.75, a factor of 0.56. MPAS confirms it: the
same run at 180 s with 2.0 alone changed keeps its largest wind between 74 and 79 m/s for all 6 h (run 52392652108). The global runs without the split (MW, SC) have no such zone.

RGLOG changes two switches: it shows the scalars' lines and that the winds' are absent. The winds' lines are in every case with the defaults.
RGSTP and RGDUR also differ from RGN in their length and in the added stream `end`.

RGN's phases: steps 0-10, a 6 h forecast with history every 3 h and one checkpoint one step after 3 h, and the restart run from it to 06:00.
RGSTP and RGDUR have the forecast alone.
