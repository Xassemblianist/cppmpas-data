# Counting Kessler's sub-steps (has not run)

`module_mp_kessler.F` splits a column's sedimentation into `nfall` sub-steps and computes `nfall` again after each one. The states MPAS
writes only show the first `nfall` of a few steps. This run counts what happens in every column of every call.

`kessler_count.patch` adds integers to `kessler`, and one line of text per call in `kessler_count.txt` of the run directory. No real
variable and no output field changes.

| In the line | Meaning |
| --- | --- |
| `call` | the call of `kessler` since the program started: one a time step on one rank |
| `max_passes`, `column` | the most passes through the loop `column_sedimentation` of any column, and the first column with that many |
| `grew` | how often a recomputed `nfall` was larger than the sub-steps that were left |
| `passes` | 33 numbers: columns with 0, 1, ... 31 passes, and with 32 or more |
| `first` | the same for the `nfall` computed before the loop |
| `max_first` | the largest `nfall` computed before the loop, exactly |

Workflow `kcount`, one job for each case and precision: SCSED26, SCSED45 and SCSED63, double and single, with `source`
`mpas842-dbl-scsed26-001`, `mpas842-sgl-scsed26-001` and so on. Each job builds MPAS with the patch, runs the case twice as a reference is run
(`ci/ref.py`: steps, forecast) and compares every NetCDF file with the published one.
**The counts are valid only with 0 differences**; otherwise the job fails.

The published cases have no restart phase. One more run of the same build, `ci/kcount/restart.py`, therefore counts the steps from the
forecast's checkpoint (00:08) to its end, and prints where its last state differs from the forecast's. `ci/kcount/count.py` requires each phase's file with one
line a step (steps 10, forecast 15, restart 7) and every column in every line; it then prints `ALL PHASES COUNTED`. A missing or short file fails.

The result is `kcount.txt`: for each phase the most sub-steps with their call and column, and the columns by number of sub-steps. The
limit for CPPMPAS is the largest `most sub-steps` over the phases of a case, for each level count and precision.

**SCSED63T** (`ci/rgdt3/README.md`): the same, `source` `mpas842-dbl-scsed63t-001` or `mpas842-sgl-scsed63t-001`; steps 10, forecast 10, restart 4.

# Thompson's branch for calls above 120 s (has not run)

DT121, DT130, DT134 and DT121A, DT130A, DT134A (`ci/rgdt3/README.md`). `thompson_count.patch` adds integers to `module_mp_thompson.F` and one line a call in `warm_count.txt`:
the levels that entered the branch `dt > 120`, and those where snow (`snow`) or graupel (`graupel`) had collected cloud water for it to move. No
real variable changes. `ci/kcount/warm.py` requires 0 differences from the published reference, one line for each call of the scheme, and in the
forecast and the restarted run at least one level where the branch moved something (not in steps 0-10: they are too early). It then prints
`THE BRANCH MOVED CLOUD WATER IN THE FORECAST AND THE RESTARTED RUN`. Case `DT121` to `DT134A`, `source` its published
reference, both precisions.
