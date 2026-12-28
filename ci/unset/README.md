# Does MPAS read memory that it never set? (has not run)

Workflow `unset`, four jobs one after another: `malloc` and `memcheck`, each in double and single precision. Nothing is published; the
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

**Controls.** Before the runs, `planted.f90` reads an element that it never set. `malloc` must show three values for it with `fresh` and with
`reuse`, and `heap.c` whether the blocks are mapped; `memcheck` must name its branch and its output with their lines.

Not covered: `init_atmosphere_model` and `build_tables`, more than one rank, and options outside the two suites.
