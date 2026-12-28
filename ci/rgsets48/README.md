# Every option set, and what else ran on small blocks, on 48 ranks (only RGNMPP48 has run)

120 cases: `<case>P48` is the option set of the one-rank case `<case>` on 48 ranks, with RGNP48's kind of partition: one block of every size from
1 to 40 cells and eight large ones (`every_size`). Definitions: `SET_CASES`, `SET_RUNS`, `SET_EVIDENCE` in `ci/cases.py`. The namelist is the
one-rank case's but for the lengths. One form: a single forecast, 12 steps where the option
acts in them, with the states after steps 1, 2 and 10 and the checkpoints; where the one-rank case has a restart run, so has this one.

| Step | Steps | Restart from step | Start (hour) | Evidence | Cases |
| --- | --- | --- | --- | --- | --- |
| 720 s | 12 | 6 | 00 | suite | 41: RGKFP48 RGOFFP48 RGTHAP48 RGCPOFFP48 RGTHAGP48 RGTDKP48 RGCFTP48 RGSFCP48 RGREP48 RGURBP48 RGSUDP48 RGCPSUDP48 RGOSCUP48 RGOSGWP48 RGOSCLDP48 RGOSALBP48 RGOSSNOP48 RGOSYSUP48 RGCPOSCUP48 RGCPOSGWP48 RGCPOSCLDP48 RGCPOSALBP48 RGCPOSSNOP48 RGCDLWP48 RGCDSWP48 RGCDRADP48 RGCDCUP48 RGCDPBLP48 RGCPCDLWP48 RGCPCDSWP48 RGCPCDRADP48 RGCPCDCUP48 RGCPCDPBLP48 RGNMAP48 RGNMBP48 RGNMCP48 RGNMDP48 RGNMEP48 RGNMFP48 RGNMGP48 RGNMHP48 |
| 600 s | 12 | 7 | 00 | suite | 21: RGCPKFP48 RGCPNMPP48 RGCPTHAP48 RGCPTHAGP48 RGMYNNP48 RGCPTDKP48 RGCPNTKP48 RGCPCFTP48 RGCPYSUP48 RGCPYSOP48 RGCPRREP48 RGOMLP48 RGUGWPP48 RGNGWP48 RGIVAP48 RGIVCP48 RGDYAP48 RGDYBP48 RGDYCP48 RGCPDYAP48 RGMYTP48 |
| 600 s | 12 | none | 00 | suite | 20: RGMYLP48 RGMYPP48 RGMYMP48 RGMYBP48 RGMYCP48 RGMY2P48 RGOVLNP48 RGOVLRP48 RGOVLMP48 RGOVLEP48 RGOVLXP48 RGOVLELP48 RGOVLXLP48 RGMPTP48 RGXLWP48 RGXMPP48 RGXLSMP48 RGCPXLWP48 RGCPXMPP48 RGCPXLSMP48 |
| 600 s | 16 | 7 | 00 | suite | 5: RGCPIVP48 RGCPIVAP48 RGCPIVBP48 RGIVDYP48 RGCPIVDYP48 |
| 720 s | 20 | 10 | 00 | suite, buckets | 2: RGOVP48 RGCPOVP48 |
| 720 s | 12 | 4 | 10-11_23 | suite, sst, tlag | 2: RGSSTP48 RGCPSSTP48 |
| 1200 s | 12 | 7 | 00 | suite | 2: RGIVP48 RGIVNP48 |
| 600 s | 42 | 36 | 00 | suite | 2: RGCAMP48 RGCPCAMP48 |
| 600 s | 12 | none | 00 | sounding | 2: RGSNDP48 RGCPSNDP48 |
| 720 s | 12 | 6 | 00 | sst | 2: RGSUSP48 RGCPSUSP48 |
| 720 s | 12 | 4 | 10-11_23 | tlag | 2: RGSUTP48 RGCPSUTP48 |
| 720 s | 12 | 6 | 00 | suite, sst | 2: RGSUSDP48 RGCPSUSDP48 |
| 720 s | 12 | 4 | 10-11_23 | sst, tlag | 2: RGSUSTP48 RGCPSUSTP48 |
| 720 s | 12 | 4 | 10-11_23 | suite, tlag | 2: RGSUDTP48 RGCPSUDTP48 |
| 720 s | 12 | 6 | 00 | buckets printed | 2: RGCDBKP48 RGCPCDBKP48 |
| 720 s | 20 | 10 | 00 | buckets | 2: RGCDBSP48 RGCPCDBSP48 |
| 720 s | 12 | none | 00 | sounding | 1: RGKFSNDP48 |
| 600 s | 40 | 34 | 00 | suite | 1: RGIAUP48 |
| 400 s | 26 | 10 | 00 | suite | 1: RGIVBP48 |
| 400 s | 12 | 7 | 00 | suite | 1: RGDYDP48 |
| 600 s | 12 | none | 00 | same | 1: RGNMICP48 |
| 600 s | 31 | 25 | 00 | green | 1: RGGRNP48 |

Three cases keep separate steps 0-10: RGNMPP48 (as it ran: 6 h, a restart from 03:12, two trials), SCLESP48 and SCTKEP48 (15 minutes, 300 steps of 3 s).

**Length.** With 12 steps the restart is from step 6 or 7. Longer or moved runs, because the option acts later:

- RGCAM, RGCPCAM, 42 steps: CAM's absorptivities are computed every 6 h, at 00:00 and in the restart from 06:00 (step 36).
- Deep-soil temperature, 12 steps from 23:00: the lagged skin temperature moves in the first step after midnight. The restart is before midnight, so both
  runs pass it. `tmn` itself changes only at the second end of a day: **not shown here**, the one-rank cases of 48 h have it.
- SST updates: a surface file every hour (RGSST's 6-hourly files under other times), so both runs read a new one.
- RGGRN, 31 steps: the greenness alarm every 5 h acts at 05:00; the restart from 04:10 passes it too. The second alarm at 10:00 is not reached.
- RGIAU, 40 steps: the analysis window of 6 h; the restart from 05:40 passes its end.
- Hourly or 90-minute call intervals (RGCPIV*, RGIVDY, RGCPIVDY 16 steps, RGIVB 26): a second call after the restart.
- Small buckets (RGOV, RGCDBS and twins), 20 steps: 2 mm of rain must have fallen somewhere. **Not tried:** the job fails if no bucket was emptied.
- RGCDBK, RGCPCDBK: the default bucket sizes; whether a bucket was emptied is printed, not required, and in 2.4 h it is unlikely.

**No restart run** for the cases whose one-rank reference has none.

**Evidence** (`validate_set`; the job fails without it):

- `suite`: the phase `suite` is steps 0-10 again on the same ranks with the suite's own options (Noah-MP's options and the urban land use: Noah-MP's
  defaults; SCLES and SCTKE: SC). The state after step 10 must differ in u, theta or a scalar. The number of cells is printed for each.
- `same`: RGNMIC. MPAS reads `config_n_microp` nowhere, so the state must be the same.
- `sst`: the field changes from the init file to the end of the forecast, and from the first checkpoint to the end of the restarted run.
- `tlag`: the lagged skin temperature has a new value in the last checkpoint of the forecast and of the restarted run.
- `green`: the log has the greenness update; `vegfra` is that of the day and cannot show it. The restarted run's count is printed.
- `buckets`: `i_rainc`, `i_rainnc` and `i_acswdnt` are above 0 somewhere in the last checkpoint of the forecast and of the restarted run.
- `sounding`: the sounding files, checked as in the one-rank cases (`ci/rgsnd/README.md`).

## What else CPPMPAS 1.2.2 took on fewer than 18 cells (`MORE_SETS`, 14 cases)

| Cases | What | Runs |
| --- | --- | --- |
| RGYEP48, RGCPYEP48, RGCPNMPYEP48, RGCAMYEP48 | the year end (`ci/rgye`) | 12 steps from 31 December 23:00, a restart from step 4, before midnight |
| RGSSTYEP48 | the end of the deep soil's year (`ci/rgsstye`) | 146 steps of 595 s from 31 December 00:00, checkpoints after steps 73 and 146, a restart from step 73: the year's mean needs a whole day before it (`ci/rgaxis/README.md`) and is written in the last step. The job checks `tyear_mean` in the last checkpoint of both runs |
| RGOVLELYEP48 | the cloud overlap in January (`ci/rgovlelye`) | 12 steps from 1 January, no restart |
| RGDT20P48, RGCPDT20P48, RGKFDT20P48, RGCPTHADT20P48 | `config_dt` 1200 s | 12 steps, a restart from step 7 |
| RGV48P48 | the mesh of variable resolution x5.30210, with the static file of release `mpas842-dbl-rgv48-001` | 12 steps of 240 s, a restart from step 7 |
| RGPOMP48, RGPOPP48 | `ci/rgpop4`'s streams (fields outside MPAS's default streams) with either suite | a cold start of 24 steps, a restart from step 12 |
| RGSTRP48 | `ci/rgstr`'s output forms (precision, clobber_mode, filename_interval, reference_time, packages) | the same |

Not here, because 1.2.2 refused them with a physics suite: other level counts than 55, cells finer than the references' 15 km
(`mesoscale_reference`) or 12 km (`convection_permitting`).

These 14, but for RGSSTYEP48, have no evidence of their own: the date, the step, the mesh or the streams are the option.

## Trials, jobs and minutes

**One trial a job,** except RGNMPP48. A case becomes a reference with a second release from the other CPU vendor, equal files (`refcompare`) and an
acceptance record. Several cases fit into one job; the job itself costs 5.5 minutes (measured on RGNMPP48), a case with `convection_permitting` and
Thompson's tables 2.5 to 3 more. Put the bucket cases and RGGRNP48 into jobs of their own, so that a failure costs nothing else.

Measured: RGNMPP48 in FP64 on an Intel Xeon 6975P: 18 min 46 s with two trials, 5.2 s a step in the slower phases, 6.4 GB of memory and swap at the peak, archive 2.0 GB.
Estimated from it, minutes a case without the job's 5.5, Intel / AMD:

| Case | FP64 | FP32 | Archive GB FP64 / FP32 |
| --- | --- | --- | --- |
| mesoscale, 12 steps, with `suite` and restart | 3 / 5 | 2 / 3 | 1.1 / 0.6 |
| the 134 cases in 21 jobs, hours in all, with the jobs' own time | 11.8 / 17.3 | 9.1 / 12.9 | |

Swap: 16 GB (`SWAP_GIB`). Cells of RGURBP48 (40,962) and RGV48P48 (30,210) are three to four times the others': their memory is not measured.
