# Every option set, and what else ran on small blocks, on 48 ranks (none of these cases has run)

120 cases: `<case>P48` is the option set of the one-rank case `<case>` on 48 ranks, with RGNP48's kind of partition: one block of every size from
1 to 40 cells and eight large ones (`every_size`). Definitions: `SET_CASES`, `SET_RUNS`, `SET_EVIDENCE` in `ci/cases.py`. The namelist is the
one-rank case's but for the lengths. Every case writes steps 0-10 and its checkpoints; where the one-rank case has a restart run, so has this one.

| Forecast | Restart from | Evidence | Cases |
| --- | --- | --- | --- |
| 06:00 | 03:12 | suite | 42: RGKFP48 RGNMPP48 RGOFFP48 RGTHAP48 RGCPOFFP48 RGTHAGP48 RGTDKP48 RGCFTP48 RGSFCP48 RGREP48 RGURBP48 RGSUDP48 RGCPSUDP48 RGOSCUP48 RGOSGWP48 RGOSCLDP48 RGOSALBP48 RGOSSNOP48 RGOSYSUP48 RGCPOSCUP48 RGCPOSGWP48 RGCPOSCLDP48 RGCPOSALBP48 RGCPOSSNOP48 RGCDLWP48 RGCDSWP48 RGCDRADP48 RGCDCUP48 RGCDPBLP48 RGCPCDLWP48 RGCPCDSWP48 RGCPCDRADP48 RGCPCDCUP48 RGCPCDPBLP48 RGNMAP48 RGNMBP48 RGNMCP48 RGNMDP48 RGNMEP48 RGNMFP48 RGNMGP48 RGNMHP48 |
| 06:00 | 03:10 | suite | 26: RGCPKFP48 RGCPNMPP48 RGCPTHAP48 RGCPTHAGP48 RGCPIVP48 RGMYNNP48 RGCPTDKP48 RGCPNTKP48 RGCPCFTP48 RGCPYSUP48 RGCPYSOP48 RGCPRREP48 RGOMLP48 RGUGWPP48 RGNGWP48 RGIVAP48 RGIVCP48 RGCPIVAP48 RGCPIVBP48 RGIVDYP48 RGCPIVDYP48 RGDYAP48 RGDYBP48 RGDYCP48 RGCPDYAP48 RGMYTP48 |
| 06:00 | none | suite | 19: RGMYPP48 RGMYMP48 RGMYBP48 RGMYCP48 RGMY2P48 RGOVLNP48 RGOVLRP48 RGOVLMP48 RGOVLEP48 RGOVLXP48 RGOVLELP48 RGOVLXLP48 RGMPTP48 RGXLWP48 RGXMPP48 RGXLSMP48 RGCPXLWP48 RGCPXMPP48 RGCPXLSMP48 |
| 06:00 | none | sounding | 3: RGSNDP48 RGCPSNDP48 RGKFSNDP48 |
| 06:00 | 03:12 | suite, buckets | 2: RGOVP48 RGCPOVP48 |
| 48:24 | 24:12 | suite, sst, tmn | 2: RGSSTP48 RGCPSSTP48 |
| 06:00 | 03:20 | suite | 2: RGIVP48 RGIVNP48 |
| 12:00 | 06:00 | suite | 2: RGCAMP48 RGCPCAMP48 |
| 18:00 | 09:00 | sst | 2: RGSUSP48 RGCPSUSP48 |
| 48:24 | 24:12 | tmn | 2: RGSUTP48 RGCPSUTP48 |
| 18:00 | 09:00 | suite, sst | 2: RGSUSDP48 RGCPSUSDP48 |
| 48:24 | 24:12 | sst, tmn | 2: RGSUSTP48 RGCPSUSTP48 |
| 48:24 | 24:12 | suite, tmn | 2: RGSUDTP48 RGCPSUDTP48 |
| 24:00 | 12:00 | buckets printed | 2: RGCDBKP48 RGCPCDBKP48 |
| 06:00 | 03:12 | buckets | 2: RGCDBSP48 RGCPCDBSP48 |
| 06:00 | 03:06 | suite | 2: RGIVBP48 RGDYDP48 |
| SC's | none | suite | 2: SCLESP48 SCTKEP48 |
| 09:00 | 03:10 | suite | 1: RGIAUP48 |
| 02:00 | none | suite | 1: RGMYLP48 |
| 06:00 | none | same | 1: RGNMICP48 |
| 15:00 | 07:10 | vegfra | 1: RGGRNP48 |

**Length.** The schemes, their switches, the call intervals and the buckets act from the first steps on, or many times in 6 h. Longer runs:

- RGCAM, RGCPCAM, 12 h: CAM's absorptivities are computed every 6 h, at 00:00 and at the restart's 06:00.
- SST updates, 18 h: the surface file has 06:00 and 12:00; the restart is from 09:00.
- Deep-soil temperature, 48:24: it changes in the first step after midnight; the restart is from 24:12, so once before and once after it.
- RGGRN, 15 h: the greenness alarm every 5 h acts at 05:00 and, in the run restarted from 07:10, at 12:10.
- RGIAU, 9 h: the analysis window of 6 h and 3 h after it.
- RGCDBK, RGCPCDBK, 24 h: the default bucket sizes; whether a bucket was emptied is printed, not required.
- RGMYL, 2 h: MPAS itself stops near 3 h with this option.

**No restart run** for the cases whose one-rank reference has none.

**Evidence** (`validate_set`; the job fails without it):

- `suite`: the phase `suite` is steps 0-10 again on the same ranks with the suite's own options (Noah-MP's options and the urban land use: Noah-MP's
  defaults; SCLES and SCTKE: SC). The state after step 10 must differ in u, theta or a scalar. The number of cells is printed for each.
- `same`: RGNMIC. MPAS reads `config_n_microp` nowhere, so the state must be the same.
- `sst`, `tmn`, `vegfra`: the field changes between the init file and the checkpoint, and again up to the end of the restarted run.
- `buckets`: `i_rainc`, `i_rainnc` and `i_acswdnt` are above 0 somewhere in the last checkpoint of the forecast and of the restarted run.
- `sounding`: the sounding files, checked as in the one-rank cases (`ci/rgsnd/README.md`).

## What else CPPMPAS 1.2.2 took on fewer than 18 cells (`MORE_SETS`, 14 cases)

| Cases | What | Runs |
| --- | --- | --- |
| RGYEP48, RGCPYEP48, RGCPNMPYEP48, RGCAMYEP48, RGSSTYEP48, RGOVLELYEP48 | the year end (`ci/rgye`, `ci/rgsstye`, `ci/rgovlelye`) | the one-rank cases': 49 h with the year end at 48 h and a restart before it (RGSSTYE 48:15; RGOVLELYE, from 1 January, 6 h without a restart) |
| RGDT20P48, RGCPDT20P48, RGKFDT20P48, RGCPTHADT20P48 | `config_dt` 1200 s | 6 h, a restart from 03:20 |
| RGV48P48 | the mesh of variable resolution x5.30210 | RGV48's: steps 0-10, 2 h, a restart |
| RGPOMP48, RGPOPP48 | `ci/rgpop4`'s streams (fields outside MPAS's default streams) with either suite | a cold start of 24 steps, a restart from step 12 |
| RGSTRP48 | `ci/rgstr`'s output forms (precision, clobber_mode, filename_interval, reference_time, packages) | the same |

Not here, because 1.2.2 refused them with a physics suite: other level counts than 55, cells finer than the references' 15 km
(`mesoscale_reference`) or 12 km (`convection_permitting`).
