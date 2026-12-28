# One option set off the mesh it ran on (none of these cases has run)

`<case><kind>`: the option set of the one-rank case `<case>` on another kind of mesh. Definitions: `OFF_CASES` and what follows it in `ci/cases.py`.

| Kind | Mesh, step, package | Trials a job | Restart run |
| --- | --- | --- | --- |
| `M60` | x1.163842, 360 s, RG60's: the largest mesh of `mesoscale_reference` | 1 | no |
| `M120` | x1.40962, 720 s, RG120's: the largest of `convection_permitting` | 2 | yes |
| `MV` | x5.30210 (240-48 km), 240 s, RGV48's, with its static phase | 1 | yes |
| `ML` | RGL's limited area, 3,621 cells of 120 km, 720 s | 2 | yes |

- **Runs:** steps 0-10; the phase `suite`; a forecast of 12 steps with history and diagnostics at both ends and the checkpoint at the end; the restart
  run, 6 steps from step 6 (a fifth more steps), where the one-rank case has one. At 60 km a second pair of restart files would cost more than that.
- **No `initdump`:** it is written before the first step, so it is that of the mesh's own case.
- **One trial a job** (`M60`, `MV`): such a release is a reference only with a second one from the other CPU vendor and an acceptance record
  (`ci/acceptance.py`), so `cpu_vendor` must be given, and the case has its job to itself.
- **The options** are not written again: the lines come from the tables of the one-rank case, or from what its package changes in `&physics`
  (`package_options`).
- **Evidence** (`validate_set`; the job fails without it): as in `ci/rgsets48`. By default the phase `suite`, the same 10 steps with the suite's own
  options (Noah-MP's options: Noah-MP's defaults), must end in another state.
