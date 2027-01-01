# Idealized cases: steps, levels, meshes, ranks and split rain that no reference has

Definitions: `IDEAL_CASES` and `IDEAL_PARALLEL` in `ci/cases.py`. None has run. The inputs are the base's (NCAR's packages) unless the table says otherwise. Each case has
steps 0-10 with every state, and a forecast with two history intervals and a checkpoint; JW30 and JW30S180 have one phase.

| Case | Base | Change | Steps of the forecast | What no reference had |
| --- | --- | --- | --- | --- |
| JWDT3, JWDT750 | JW | `config_dt` = 180, 750 s | 12 | a step below 300 s and one above 720 s on 120-km cells |
| JW30 | JW | NCAR's 30-km mesh x1.655362, `config_len_disp` = 30000 m, 450 s | 10 | the dry dynamics on 655,362 cells |
| JW30S180 | JW | the same, 180 s | 10 | the usual step of that mesh |
| JW642L4, JW642L256 | JW642 | 4 and 256 levels | 384 | the fewest and the most levels on a sphere |
| JWDTP2, JWDTP8 | JWDT | 2 and 8 ranks, 720 s | 240 | the long step on other rank counts than 1 and 4 |
| MWDT1, MWDT2, MWDT7 | MW | `config_dt` = 1, 2, 7 s | 1200, 600, 200 | steps on both sides of 3 and 6 s |
| MWNL4, MWNL25, MWNL256 | MW | 4, 25 and 256 levels | 60 | level counts beside 41 and 70 |
| MWDT3P4 | MWDT3 | 4 ranks, 3 s | 1200 | the short step on several ranks |
| SCDT1, SCDT2 | SC | `config_dt` = 1, 2 s | 900, 450 | Kessler with a step below 3 s |
| SCDT6 | SC | mesh, `config_len_disp` and step twice SC's: 6 s | 150 | Kessler with a step between 3 and 60 s |
| SCDT6P4 | SCDT6 | 4 ranks | 150 | the same on several ranks |
| SCLESDT6, SCTKEDT6 | SCLES, SCTKE | as SCDT6 | 150 | the LES models with another step than 3 s |
| SCY6 | SC | the plane six times beside itself in y: 168,480 cells | 12 | a plane of more than 56,160 cells |
| SCSED90 | SCSED | 30 times SC's mesh, 90 s | 12 | split sedimentation with 90 s and 40 levels |
| SCSED129 | SCSED | 129 levels, 5 times SC's mesh, 15 s, rain within 75 km | 60 | split sedimentation with more than 128 levels |
| SCLESSED, SCTKESED | SCLES, SCTKE | mesh, `config_len_disp` and step 20 times SC's (60 s), rain in the initial state | 15 | split sedimentation with the LES models |
| SCSEDP4 | SCSED | 4 ranks | 15 | split sedimentation on several ranks |

The partitions are NCAR's own, from the packages.

**JW30's mesh.** NCAR's 30-km mesh comes as a static file: single precision, on a sphere of 6371229 m. init_atmosphere's case 2 multiplies by the Earth's radius, so it needs the unit
sphere. `unit_sphere` divides the lengths by the radius and the areas by its square, writes them in double precision and requires that the cells cover the sphere to 1e-4. The files of
two trials do not fit on the runner's disk, so a job makes one trial (`ONE_TRIAL_CASES`). The states after steps 1, 2 and 10 stay. The swap and disk sizes are estimates.

**Checks.** A job fails if its option had nothing to do:

- `check_rain` (every case with rain in the initial state, SCSED too): Kessler must split the first fall of the rain into at least two parts, `nint(0.5 + Courant number / 0.75)`.
- `validate_cloud` (SCDT1, SCDT2, SCDT6, SCDT6P4, SCLESDT6, SCTKEDT6): cloud water in the history at a time after the start.
- `ci/test_scripts.py`: `test_ideal_cases`, `test_rain_parts`, `test_cloud`, `test_unit_sphere`, and `test_double_plane` with six copies.

**May fail.** JWDT750 and MWDT7 are above the usual step of their mesh. JW30 has an acoustic step of 75 s on 30-km cells.
SCSED129 was first defined with 30 s: MPAS ended in NaN in both precisions. Its vertical diffusion is explicit, and K dt / dz**2 was 0.62 (the limit is 0.5); with 15 s
it is 0.31, close to SCSED63's 0.30. Not run yet with 15 s.
SCSED90 ends after 18 minutes because MPAS had NaN after half an hour with this scale. SCLESSED and SCTKESED
may be unstable at 60 s, and the runs with 4 and 256 levels have not been tried. Where MPAS does not finish there is no reference, and the case is taken out.
