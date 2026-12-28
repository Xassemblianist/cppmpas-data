# ci/pair: MPAS and CPPMPAS in one job, digests instead of archives

The workflow `pair` runs MPAS (trials A and B, or A alone where `ci/cases.py` ONE_TRIAL_CASES says so) and then CPPMPAS from trial A's inputs, and compares while
both sets of files are there. MPAS alone gives the expected answer: its digests are written before CPPMPAS starts. `mpasref` and `refcompare` stay as they
are for every case whose files are inputs of other tests.

| File | What it does |
|---|---|
| `submit.sh` | starts a batch for any local CPPMPAS commit (git bundle), waits, fetches the results |
| `plan.py`, `minutes.tsv` | which cases share a job (about 100 minutes); the times are estimates until a case has run |
| `host.sh` | the runner's side: `build` (CPPMPAS with CPPMPAS_PENDING_RUNS=ON), `run`, `archive` |
| `pair.py` | one case after another, each in a process of its own, around `ci/ref.py`'s own main (its class Hooks) |
| `port.py` | CPPMPAS's command lines, the direct comparison, and `regress`, the later test against the digests |
| `inventory.py` | the files a run must write, from its namelist and streams alone, before it runs |
| `digest.py`, `vectors.json` | the digests; the same files are in CPPMPAS, `tests/digests` |
| `accept.py` | the kept reference from an Intel and an AMD job |
| `test_pair.py` | tests with stand-ins, no model needed |

## What is compared

Every phase both models run, every file: twice, by `ci/nc_same.py` through the NetCDF library and by digests read from the raw bytes, two programs without
common code. The set of files, the number of records and their times must also be those of `inventory.py`, on both sides. A case that `mpasref` thins out
(`state_steps`) is compared with all its states. A file that is MPAS's own, a link to it or a copy of it (the same random `file_id`) is an error.

| Verdict | Meaning |
|---|---|
| SAME | every file, record, variable, attribute and dimension, in order; the only verdict with which a job succeeds |
| DIFFERENT | a difference; the reason names phase, file, variable and record, the log the first value |
| REFUSED | CPPMPAS has no verified port of the configuration: a result of its own, never "same" |
| CRASH, TIMEOUT | CPPMPAS ended otherwise |
| MPAS_INVALID, NONDETERMINISTIC | MPAS failed, or did not write what its streams say; its two trials differ |
| UNSUPPORTED | the comparison cannot cover the case (below); found before a model runs |
| INCOMPLETE, NOT_RUN | no result: an error of the scripts, missing evidence; no time or disk left |

## What stays

For each case and job (artifact `pair-*`, 90 days): `mpas.json.gz` (digests by file, variable and record), `result.json`, `provenance.json` (commits, container, CPU, preload
library, sums of mesh and inputs), `recipe.tar.gz` (namelists, streams, logs), `job.log` with the line VERDICT. `accept.py make` turns the results of an Intel and
an AMD job into one directory; it refuses anything but two complete SAME of one recipe. Both sides of any other verdict stay 14 days (artifact `failed-*`).
`archive_cases` also publishes the full archive, as `mpasref` does. `accept.py archive` checks an unpacked archive, of this route or of `mpasref`, against the digests;
the states that an archive leaves out by plan (`state_steps`) are counted.

`plant` flips one bit in one of CPPMPAS's files before the comparison: such a run must end DIFFERENT with that file, variable and record, and is never accepted.

## What it cannot do

- Phases `streams` and the cases of FORM_CASES: their files depend on `clobber_mode`, `reference_time` and files of an earlier run, which `inventory.py` does not know.
- The phase `steps` with `initdump.nc`, a stream of the init block's arrays that CPPMPAS does not write. New cases take the form of one phase with `state_steps`.
- The idealised cases: CPPMPAS writes MPAS's streams with a physics suite only.
- `CLOCK_CASES` in `pair.py prepare`: their restart reads the forecast's time file.
