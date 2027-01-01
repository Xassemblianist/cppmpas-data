# Reference case lines

From the repository root, check the active table or a proposed replacement.

```sh
python3 ci/spec/spec.py
python3 ci/spec/spec.py path/to/cases.tsv
python3 ci/cases.py list RGDS9,RGFIX,RG
python3 ci/cases.py inputs RGCPNMPTINYP4 RGCPSM25 RGDS9 RGFIX
```

Each command reads local files only. The input IDs in the last example are
`RGCPNMP RGCP RG RG`. The input script resolves IDs before applying its usual rules.
A one-rank helper without an input entry uses its input parent.

## Writing a line

Copy the header of [cases.tsv](cases.tsv). Use literal tabs between columns.
Every column needs a value. Line numbers include the header.

| Column | Meaning |
|---|---|
| name, base | New uppercase ID and an existing written global real-data case. No chains. |
| namelist | Space-separated atmosphere assignments such as `config_smdiv=0.08 config_mix_scalars=true`. Use unquoted strings, `true` or `false`, and `-` for no edits. |
| streams | `base` uses the package lists. `diag` adds the RGDG fields. `swdnb` keeps only xtime and swdnb in history and uses the existing sunlight check. |
| config_dt, steps | Whole seconds per step and forecast step count. Repeating the base dt here keeps it. |
| keep | `1,2,10` or another increasing list keeps these forecast states. The forecast writes every step before pruning. `steps` runs the usual separate ten-step phase with its initial dump. `-` requests history without either state stream. |
| history | Interval in seconds. It must divide the forecast and be a multiple of dt. |
| restart | `none` disables checkpoint output. `12+0` writes a checkpoint every 12 steps. `19+17` continues for 17 steps from the first checkpoint at step 19. The continuation writes history, diagnostics and its checkpoint at its end. |
| ranks, partition | Use `1` and `even` for a serial case. On several ranks, `even` grows balanced graph blocks, `sectors` sorts by longitude, a comma list gives owned counts in rank order, and `archive` needs a known partition for that mesh and rank count. |
| precisions, device | `64`, `32` or `64,32` and `CPU`, `GPU` or `CPU,GPU`. Precision limits staging. Device describes the planned comparison and does not change the reference executable. |
| witness | `differs:w,theta_m@10`, `differs:STATE@1` or `same`. See below. |
| source | Physical line in `in/NEW_CASES.tsv`. The name (including an explicit CHANGE/NAME review), base, precision, device and ranks must agree. Simple F counts, the full set of edits and the ordered layout must agree too. |

The source reader accepts comma-separated assignments or ordered slash-separated
block sizes. Ambiguous changes need review. It uses the snapshot when the full
table is absent. With the full table under `in/`, run
`python3 ci/spec/spec.py --snapshot` there to refresh [sources.tsv](sources.tsv).
It holds the checked IDs and only the cited rows so an independent checkout can check them.

The supported bases use the checked-in global packages, ordinary forecast
validation and the existing input roles. The reader refuses idealized clocks,
regional boundaries, init rewrites, extra input phases, special stream validators
and other setups it cannot carry over. It checks dynamics, damping, physics
and Noah-MP options against Registry types and possible values. Some Registry
entries disagree with examples in the written tables. For instance, the
Registry specifies even acoustic substeps. An odd value on a new assignment
is refused. Inherited values are left alone.

The checker resolves suite choices, including the MYNN surface layer.
It compares real values at each requested precision. A continuation must
end on a forecast history record. Active RRTMG longwave calls require a
simultaneous shortwave call. The checker
checks for a second active radiation call and one more step. It compares the
effective options, package and init inputs, output lists, mesh, partition and
schedule with written and generated cases. A new name, device, precision or
witness alone cannot create a distinct case. File-dependent checks, including
the archive partition length, still run at staging.

To refresh [registry.json](registry.json) from the pinned source, run

```sh
python3 ci/spec/extract.py "$MPAS_SRC/src"   # MPAS_SRC: a checkout of MPAS-Model at the pinned revision
```

The table records the revision and SHA-256 of each file read. It includes
the physics Registry fragments, init soil fields and suite choices from
`mpas_atmphys_control.F`. Normal case selection needs no source tree.

## Proving activity

Include the written base in the same reference job as each generated
case, for example `CASE_LIST=RGDS9,RGFIX,RG`. Order is immaterial. The base
runs its normal trials and can serve several cases. Allow for its run time
and storage. A base that requires a job to itself cannot be paired this way.

After validation and staging, the run compares each generated case with
its base using the job's provenance. It saves the result in the generated
case's `witness.txt` and includes it in the archive manifest. The reference
directory becomes available only after every check passes. If a witness fails,
the job still reports every result and retains the pending directory in the
failure diagnostics.

For a separate diagnostic comparison, keep each archive's `provenance.json`
beside the case directories. Archives from different jobs must have matching
recorded run settings and environments. Set `FLAVOUR=single` for single precision.
Two local trials with package meshes can also be compared. Their result is
marked local only because executable identity is unknown.

```sh
python3 ci/spec/witness.py CASE_DIR BASE_DIR
```

The step is counted from the cold start. The checker looks up actual xtime
records, using a common state stream first and otherwise common history.
It checks every named variable. At least one must differ in its raw value
bytes. A change of dt must be the only edit for a difference. It maps to
the same elapsed seconds in the base. Only
`differs:STATE@1` compares the first step at different times, using u, w,
rho_zz and theta_m. `same` requires equal dt and compares all time-dependent
numeric fields except the time coordinate at every shared positive state and
history record of the corresponding streams. Missing records, incompatible
arrays and empty comparisons fail. For a difference, only the field additions
and removals predicted for the two stream lists and packages are allowed.
No tolerance is used. The result lists
field names, paths, zero-based record indices, steps and sample counts.
A setting difference needs a physical edit on the same partition and a
field with an active writer. Use `same` for rank-only changes. The unequal
first-step exception cannot separate the effect of elapsed time.

This check is separate from trial determinism and restart continuity.
A difference establishes an effect on the selected fields. It cannot isolate
individual options changed together or establish numerical correctness.
Count a combined change only for the combination. Equality establishes no activity.

## Importing reviewed lines

`python3 ci/spec/import_spec2.py` reads the final JSON lists from `in/spec2/`.
It writes [imported.tsv](imported.tsv) and [skipped.tsv](skipped.tsv), leaving
the active lines alone. The latter gives the first refusal per source line.
The reader admits RIGHT or CHANGE with kind NAME only. It needs explicit
evidence of no new input, script or port work and a concrete witness.
It accepts structured changes with config_dt and streams, explicit keep and
history, and a null restart or checkpoint and continue counts. The positive
example in `Cases.test_import` shows the fields. Prose, costs and schedule
nicknames do not supply missing values. Check the combined table before use.

The separate [witness proposals](witness_proposed.tsv) cite the review text.
Their steps are suggestions. Some observations need a special stream, a
different control or an equality check. They do not enable any cases.

## Dry checks

Run `python3 ci/spec/test_spec.py` and repeat with `FLAVOUR=single`.
The 77 rows in [probes.tsv](probes.tsv) include the expected refusal text.
The replay checks every staged file and link, then reads the two staged
definitions against the original line and package controls.
