# Diffusion lengths, durations, dates, soundings, ranks and streams that no reference has

Definitions: from `ONE_RUNS` on in `ci/cases.py`. None has run.

**One run without a restart**, of 12 steps (the soundings 25). The states after steps 1, 2 and 10 stay, the history and the checkpoint are of its end.

| Case | Base | Change | What no reference had |
| --- | --- | --- | --- |
| RG12L240, RG642L240, RGCP642L240 | RG12, RG642, RGCP642 | `config_len_disp` = 240000 m, 600 s | a length far below the cells' on the smallest meshes |
| RGRE12L240 | RGRE12C | `config_len_disp` = 240000 m, 1200 s | the same with `config_microp_re = true` |
| RGLEN16, RGCPLEN20 | RGN, RGCPN | `config_len_disp` = 16000, 20000 m on 240-km cells | the physics that takes the length at a small value |
| RG60DT20 | RG60L | 1200 s | a long step on 60-km cells |
| RGV48S150 | RGV48B | 150 s | a step between 15 and 240 s on x5.30210 |
| RGAPR | RGN | start 15 April 23:30; the end by `config_stop_time`, `config_run_duration = 'none'` | midnight in April, and an end by the stop time without a restart |
| RGCPSEP | RGCPN | start 22 September 23:30 | midnight at the equinox |
| RGCAM1869 | RGCAM | start 28 February 1869 | the first years of CAM's table of CO2 |
| RGSND2, RGCPSND2 | RGSND, RGCPSND | `config_sounding_interval` = 2 h | soundings that skip hours: 00, 02 and 04 UTC |

The three dates have RG's analysis under another name, as in `ci/rgaxis`: the weather is that of 12 October 2026.

**Longer forecasts**, files every 3 h: RG60L6 (RG60L for 6 h), RG72 and RGCP72 (RG24 and RGCP24 for 72 h, past the 49 h of the longest reference). One trial, in a job of its own.

**RGIAUD595** is RGIAU with 595 s: the window of 6 h is 36.3 steps, and `NINT` gives 36. 39 steps, so that three have no increment; the restart run from step 35 has four.

**Several ranks.** The base is on one rank with the same steps.

| Case | Ranks | What |
| --- | --- | --- |
| RGDT20P2 | 2 | 1200 s on halves of 5121 cells, 18 steps, the restart run from step 9 |
| RGLD6P4 | 4 | a limited area with 360 s, 12 steps |
| RGTHA120P4, RGTHAD10P4 | 4 | the aerosol-aware Thompson scheme on 120-km cells, and with 600 s |
| RGCP480P4 | 4 | convection_permitting on 2562 cells, 1800 s |
| DT130P4 | 4 | Thompson's branch for calls above 120 s |
| RGTHAIP4, RGTHAWP4 | 4 | only the ice-friendly, only the water-friendly aerosol in the init file, and that in the cells of rank 0 alone. MPAS asks for the maximum over all ranks: a rank that asked only itself would take the profile. The job looks at the first state on every rank (`check_rank0`): the aerosol of the file as it was, 0 on ranks 1 to 3, and the other one's profile everywhere |

**`ci/rgpop4`'s streams.** RGPOM720P2: RGPOMP2 with 720 s. RGPOMTP4 and RGPOPTP4: RGPOMP4 and RGPOPP4 on blocks of 2558, 2559, 2562 and 2563 cells, RGPOPTP4 with the cold start only. A job fails if a
stream lacks a time or a number of variables, or has a value that is not finite.

**May fail.** RG60DT20 has 20 s per km. Where MPAS does not finish there is no reference, and the case is taken out. The disk sizes of the cases with one trial are estimates.
