# One more value of an option each (none of these cases has run)

Definitions: the block of this name in `ci/cases.py`. Mesh x1.10242 (240 km) but for SCSED63T.

| Case | What it is | Phases |
| --- | --- | --- |
| DT130 | RGCP (`convection_permitting`) with `config_dt` 130 s | steps 0-10; 60 steps (2:10), history every 30, checkpoint at step 31; restart to step 60 |
| DT130A | the same with `mp_thompson_aerosols` | as DT130 |
| DT121, DT121A | DT130 and DT130A with 121 s | as DT130, 60 steps (2:01) |
| DT134, DT134A | with 134 s | as DT130, 60 steps (2:14) |
| DT3, CPDT3 | RG and RGCP with `config_dt` 3 s | steps 0-10; 200 steps, history every 100, checkpoint at step 101; restart to step 200 |
| RGTHAW, RGTHAI | RGTHAG (`ci/rgtha`) with `nifa` or `nwfa` of the init file set to zero | steps 0-10; 6 h, checkpoint at 03:12; restart to 06:00 |
| RGPOG, RGPOGP4 | RGCPTHAG and RGCPTHAGP4 with RGPOT's streams (`ci/rgpo`) | a cold start of 24 steps; restart from step 12, 24 steps |
| RGZT28, RGZT34, RGCPZT28, RGCPZT34 | 55 levels to 28 and 34 km, either suite | RGN's: steps 0-10; 6 h, checkpoint at 03:10; restart to 06:00 |
| SCSED63T | SCSED63 (`ci/rgnl`) on a mesh 40 times SC's with 120 s | steps 0-10; 10 steps, checkpoint at step 6 |

**DT121, DT130, DT134, and with A.** The Thompson scheme takes NINT(`config_dt` / 90 s) calls a step. A call is longer than 120 s, the condition of
`module_mp_thompson.F:2558`, only for steps of 121 to 134 s (whole seconds; from 135 s on there are two calls): DT121 and DT134 are its ends. The branch then gives the cloud water that snow and graupel collect above 0 C to the
rain. The stream `warm` holds the state of every step. The job fails when no cell above 0.5 C has cloud water together with snow or graupel. That
shows the conditions, not the branch itself: the workflow `kcount` counts the levels it changed (`ci/kcount/README.md`).

**Length of DT130.** 30 minutes from the cold start are not enough: the start has no cloud or snow. A run of CPPMPAS with a counter in the branch
(DT130's namelist, FP64) had no level with something to move in calls 1 to 20, one in call 21 (after 43 min), 23 in call 33 and 63 in call 41. The case therefore runs
60 steps and restarts at step 31, so that the forecast and the restarted run both pass through the branch. DT121 and DT134 have the
same 60 steps and restart; their levels have not been counted yet, `kcount` does that.

**RGTHAW, RGTHAI.** MPAS decides for each aerosol by itself whether the init holds a climatology (`mpas_atmphys_init_microphysics.F:180, 211`): one
gets the exponential profile, the other keeps GOCART's values. The job requires those two lines in the logs, and the zero field in the init file.

**RGPOG, RGPOGP4.** `taod5502d` and `taod5503d` from GOCART's aerosols. The restart file does not hold them. The restarted run writes the stream
`pool` at the restart itself, before its first shortwave call; the job requires that record and prints its range.

**RGZT28 and the others.** RRTMG's longwave adds a layer for every 4 hPa above the model top, so their number follows from the top.

**SCSED63T.** 0.38 s of time step for each metre of its 317 m layers.
