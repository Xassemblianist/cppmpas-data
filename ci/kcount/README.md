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

Workflow `kcount`, one job for each case and precision: SCSED26, SCSED45 and SCSED63, double and single, with `source`
`mpas842-dbl-scsed26-001`, `mpas842-sgl-scsed26-001` and so on. Each job builds MPAS with the patch, runs the case twice as a reference is run
(`ci/ref.py`: steps, forecast, restart) and compares every NetCDF file with the published one.
**The counts are valid only with 0 differences**; otherwise the job fails.

The result is `kcount.txt`: for each phase the most sub-steps with their call and column, and the columns by number of sub-steps. The
limit for CPPMPAS is the largest `most sub-steps` over the phases of a case, for each level count and precision.
