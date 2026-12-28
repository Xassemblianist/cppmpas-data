# One option set off the mesh it ran on (none of these cases has run)

`<case><kind>`: the option set of the one-rank case `<case>` on another kind of mesh, 165 cases on one rank. Definitions: `OFF_CASES` and what follows it
in `ci/cases.py`.

| Kind | Mesh, step, package | Cases, `mesoscale_reference` / `convection_permitting` | Trials a job |
| --- | --- | --- | --- |
| `M60` | x1.163842, 360 s, RG60's: the largest mesh of `mesoscale_reference` | 47 / 0 | 1 |
| `M120` | x1.40962, 720 s, RG120's: the largest of `convection_permitting` | 1 / 37 | 2 |
| `M240` | x1.10242, 600 s, RG's | 0 / 1 | 2 |
| `MV` | x5.30210 (240-48 km), 240 s, RGV48's | 37 / 0 | 2 |
| `ML` | RGL's limited area, 3,621 cells of 120 km, 720 s | 22 / 16 | 2 |
| `ML60` | RGL60's limited area, 74,554 cells of 60 km, 360 s | 3 / 1 | 2 |

- **One phase:** `forecast`, 12 steps, writes the state after steps 1, 2 and 10 (every variable of the step files of the other cases), history and
  diagnostics at both ends and the checkpoint at the end. No step is run twice: no `steps`, `suite` or restart phase. MPAS writes the state after
  every step, because a stream has one interval; `after_phase` deletes the others.
- **More steps** where the option acts later: buckets (looked at every 50 minutes) to the second time; soundings and surface files to 01:00; the
  greenness alarm at 05:00 (RGGRN, at 120 km instead of 60); `config_sfc_albedo` on the limited area to 06:00, because it is night there until 04:00.
- **Radiation is called twice** or more: at 00:00 and from 00:30, which is step 6 at 360 s and step 8 at 240 s.
- **RGCPNMPM120, RGNMPMV, RGREML, RGCPRREML** (`OFF_ALL_PHASES`) were defined before this: steps 0-10, the phase `suite`, 12 steps, a restart run from step 6.
  RGNMPMV has a static phase and one trial a job.
- **The static file of x5.30210** comes from the release `mpas842-dbl-rgv48-001` (single precision: `mpas842-sgl-rgv48-001`), whose static phase is the
  same. `ci/inputs.sh` checks each part of the archive against `static.sha256` (the release's own list) and takes the one file. It saves about an hour a trial.
- **No `initdump`:** it is written before the first step, so it is that of the mesh's own case.
- **One trial a job** (`M60`, RGNMPMV): such a release is a reference only with a second one from the other CPU vendor and an acceptance record
  (`ci/acceptance.py`), so `cpu_vendor` must be given, and the case has its job to itself.
- **The options** are not written again: the lines come from the tables of the one-rank case, or from what its package changes in `&physics`
  (`package_options`).
- **Evidence that the option acted** (`off_evidence`): a field, where one tells (the surface temperature, the deep-soil lags, `snoalb`, the emptied
  buckets, the soundings, urban cells) or the log line of the greenness update; the job fails without it. For the other option sets the job only prints
  that it has none: that they act is shown by the runs of the same option set elsewhere, most of them against the suite's own options (`ci/rgsets48`).
  RGDYLML60, RGDYMML60, RGDYOML60, RGCPIVFML60 and RGCPIVFM240 have no such twin. Their options act in the published FP64 runs on another mesh: after
  step 10 RGDYL, RGDYM and RGDYO differ from RGL in u, theta and qv in 3,222 of 3,621 cells, RGCPIVF from RGCPF10 in 3,889 of 4,375.
- **Not here:** `config_IAU_option` on a limited area, which CPPMPAS refuses (`check_iau_supported`).
