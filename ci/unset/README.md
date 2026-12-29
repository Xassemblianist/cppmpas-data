# Does MPAS read memory that it never set?

Workflow `unset`, modes `malloc`, `dirty`, `memcheck`, `set` and `heap`, each in double and single precision. `malloc` and `memcheck` ran on
2026-12-28 (run 52217434371); `dirty` and `set` ran on 2026-12-28 (run 52342771566); `heap` has not run. Nothing is published; the
results are the artifacts `unset-MODE-FLAVOUR`, with everything in `result.txt`.

**malloc.** The published `atmosphere_model` runs the phases `steps`, `forecast` and `restart` of RG480 and RGCP480 (2,562 cells) and of RG252
and RGCP252 (252 cells) again, with seven settings of glibc's `malloc`:

| Setting | Blocks | Fresh memory holds |
| --- | --- | --- |
| `none` | glibc's own rule | zeros or old values |
| `fresh-unset`, `fresh-85`, `fresh-170` | from 4096 bytes on, each mapped on its own | zeros, `AA`, `55` |
| `reuse-unset`, `reuse-85`, `reuse-170` | all from the heap, which gives nothing back | old values, `AA`, `55` |

`MALLOC_PERTURB_` = 85 fills with the complement, `AA`. Every NetCDF file is compared with the published one (`ci/nc_same.py`). `none` must give
the published files; otherwise the job fails with `NO ANSWER`. A line `DIFFERS` under another setting proves a read of unset memory and names the
file (its time), the variable, how many values and the first of them. The restart starts from the published checkpoint.

**memcheck.** MPAS built with `-g`; the job stops if its machine code (`.text`) is not the published executable's. RG252 and RGCP252, the same
three phases, under valgrind with `--track-origins=yes`. Each error is one line: `UNSET` or `OTHER`, whether a frame of MPAS is in the stack, the
source line, and where the memory came from. The complete logs are in the artifact.

**dirty.** As `malloc`, with `dirty.c` preloaded. `MALLOC_PERTURB_` cannot reach the stack, and its bytes 85 and 170 are finite numbers, so it
misses a read whose value is multiplied by 0. `dirty.c` writes a chosen word below the stack pointer after every `malloc` and `free` (the frames of
the routines called next start with it), or into every new block of the heap. Settings: `stack-one`, `stack-finite`, `stack-nan`, `heap-nan`.
Expected: only `heap-nan` changes something, and only in RGCP480 and RGCP252 (`module_cu_gf.mpas.F:4784` reads `qco(i,ktop+1)`, never set, times 0).

**set.** `memcheck` on a build whose only change is `qco=0.` in `CUP_gf_sh`. If that element is the only origin, what stays is the message of the
MPI library and the two places in `bl_ysu.F90`; the files must be the published ones. Its machine code differs from the published one on purpose.

**heap.** RGCP480 and RGCP252, the three phases, with `heap-nan` and without any setting, on the build of `set`. The 12 runs that `heap-nan` stopped in
`dirty` must give the published files if `qco` was the only cause. Control: the published executable must still fail (RGCP252, `steps`).

**Controls.** Before the runs, `planted.f90` reads an element that it never set. `malloc` must show three values for it with `fresh` and with
`reuse`, and `heap.c` whether the blocks are mapped; `memcheck` must name its branch and its output with their lines.

Not covered: `init_atmosphere_model` and `build_tables`, more than one rank, and options outside the two suites.
