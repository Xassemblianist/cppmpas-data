# One option set off the mesh it ran on (none of these cases has run)

`<case><kind>`: the option set of the one-rank case `<case>` on another kind of mesh. Definitions: `OFF_CASES` and what follows it in `ci/cases.py`.

| Kind | Mesh, step, package | Runs | Trials a job |
| --- | --- | --- | --- |
| `M60` | x1.163842, 360 s, RG60's: the largest mesh of `mesoscale_reference` | one phase | 1 |
| `M120` | x1.40962, 720 s, RG120's: the largest of `convection_permitting` | one phase (RGCPNMPM120: all phases) | 2 |
| `MV` | x5.30210 (240-48 km), 240 s, RGV48's, with its static phase | all phases | 1 |
| `ML` | RGL's limited area, 3,621 cells of 120 km, 720 s | all phases | 2 |

- **One phase:** `forecast`, 12 steps, writes the state after steps 1, 2 and 10 (every variable of the step files of the other cases), history and
  diagnostics at both ends and the checkpoint at the end. No step is run twice: no `steps`, `suite` or restart phase. MPAS writes the state after
  every step, because a stream has one interval; `after_phase` deletes the others.
- **Radiation is called twice** in 12 steps of 360 s: at 00:00 and at 00:30, in step 6. With 720 s every 30 minutes too, which is 2.5 steps.
- **All phases:** steps 0-10; the phase `suite`; the 12 steps; the restart run, 6 steps from step 6, if the one-rank case has one. On x5.30210 the
  static phase takes most of the time, so one phase would save less than a quarter.
- **No `initdump`:** it is written before the first step, so it is that of the mesh's own case.
- **One trial a job** (`M60`, `MV`): such a release is a reference only with a second one from the other CPU vendor and an acceptance record
  (`ci/acceptance.py`), so `cpu_vendor` must be given, and the case has its job to itself.
- **The options** are not written again: the lines come from the tables of the one-rank case, or from what its package changes in `&physics`
  (`package_options`).
- **Evidence that the option acted** (`validate_set`). All phases: as in `ci/rgsets48`, the job fails if the state after step 10 is that of the
  suite's own options. One phase: a field, where one tells (the surface temperature, the deep-soil lags, `snoalb`, the emptied buckets, the soundings,
  urban cells). For the other option sets the job only prints that it has no evidence of its own: that they act is shown at 240 km, by their case in
  `ci/rgsets48`.
