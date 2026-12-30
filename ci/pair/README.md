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
| `box.py` | CPPMPAS's own container, started from the runner: its inputs read-only, an empty output directory, no network, nothing else |
| `inventory.py` | the files a run must write and its number of steps, from its namelist and streams alone, before it runs |
| `registry.py`, `registry.json` | every variable, dimension and attribute of those files, from MPAS's Registry; `registry.py make MPAS_SOURCE` writes the table |
| `headers.json` | headers of files that MPAS wrote, for the test of `registry.py` |
| `keep.tsv`, `differed.tsv` | the cases whose full archives must be published: priority 1, and every case that ever differed |
| `digest.py`, `vectors.json` | the digests; the same files are in CPPMPAS, `tests/digests` |
| `accept.py` | `collect`: every planned case has its result; `make`: the kept reference from an Intel and an AMD run |
| `audit.py` | a second reader: checks the digests, and files against them, without the code that wrote them |
| `receipt.py` | what one side of an acceptance must hold: build, environment, texts, the inputs that the plan names, commands |
| `history.py`, `replay.py` | receipts of real differences; the request for a replay of a pinned reference |
| `test_pair.py`, `test_fixes.py`, `test_gates.py` | tests with stand-ins, no model needed |

## What is compared

Every phase both models run, every file: twice, by `ci/nc_same.py` through the NetCDF library and by digests read from the raw bytes, two programs without
common code. The set of files, the number of records and their times must also be those of `inventory.py`, and the contents of each file those of `registry.py`, on both sides: what both models leave out is found too. CPPMPAS can write to its output directory, the directory of its last word, /tmp and /dev/shm; the last two vanish with its container.
At the end the second reader checks that MPAS's files are still those of the digests made before CPPMPAS ran; if not, the verdict is MPAS_INVALID whatever the comparison said.
The preload library reports the executable and rank from each process. The launcher alone cannot satisfy this check.
Before the first phase the loader must name the preload library for the program that will run, and `cppmpas device` must say that it is the build for pending comparisons, in the right precision. A case that `mpasref` thins out
(`state_steps`) is compared with all its states. CPPMPAS cannot read what MPAS wrote, except the files its run starts from.
A file that is MPAS's own, a link to it or a copy of it (the same random `file_id`) is an error.

| Verdict | Meaning |
|---|---|
| SAME | every file, record, variable, attribute and dimension, in order; the only verdict with which a job succeeds |
| PLANTED | exactly the requested change, after all unmodified files matched. The job fails and the reference cannot qualify |
| DIFFERENT | a difference; the reason names phase, file, variable and record, the log the first value |
| REFUSED | CPPMPAS has no verified port of the configuration: a result of its own, never "same" |
| CRASH, TIMEOUT | CPPMPAS did not end by itself after the right number of steps. CPPMPAS_RESULT says how it ended, never the exit status alone or a phrase |
| MPAS_CHANGED | a replay in which MPAS did not write what was accepted |
| MPAS_INVALID, NONDETERMINISTIC | MPAS failed, or did not write what its streams say; its two trials differ |
| UNSUPPORTED | the comparison cannot cover the case (below); normally found at preflight |
| INCOMPLETE, NOT_RUN | no result: an error of the scripts, missing evidence; no time or disk left |

## What stays

For each case and job (artifact `pair-*`, 90 days): `mpas.json.gz` (digests by file, variable and record), `result.json`, `provenance.json` (commits, container, CPU, preload
library, sums of mesh and inputs), `recipe.tar.gz` (namelists, streams, logs), `job.log` with the line VERDICT. `accept.py make` turns the results of an Intel and
an AMD run (two workflow runs) into one directory; it refuses anything but two complete SAME of one recipe, and any value that is missing, also on both sides.
The recipe keeps both program probes and each phase's completion line. The port's optional `run-key-v2` and `run-facts-v1` lines are in `result.json` under `cppmpas.run_lines` by phase.
Acceptance rebuilds the output list, record counts and variable names from the retained texts.
It prints the line for `tests/digests/accepted.tsv` of CPPMPAS: the later test reads only a reference whose sum is there. Both sides of any other verdict stay 14 days (artifact `failed-*`).
The full archive of MPAS's files is published, as `mpasref` does, for the cases of `keep.tsv`,
`differed.tsv` and `archive_cases` and for every case that ends DIFFERENT, also when the job fails; `accept.py` refuses a case of the lists without one.
`submit.sh` adds the new rows to `ci/pair/differed.tsv`: commit them. The jobs release holds a receipt for every real difference.
Submission stops while one of them is not a committed row. Keep the receipts on the release.

Dispatch `pair-accept.yml` with two distinct run IDs, their attempt numbers, both full commits (data and CPPMPAS) and the complete space-separated list such as `RGREML:dbl RGREML:sgl`.
The accepted artifact needs permanent storage and a reviewed pin in the port repository before use.
For replay, set `REPLAY` to that case directory and request one case, precision and vendor. Use a fresh archive number.
The requested port commit must contain the pin. Replay checks out the accepted data commit, which fixes recipe, image and packages, and compares MPAS's digests with the accepted ones.
It keeps both sides even on success. `accept.py archive` checks logical contents of an unpacked reference and counts planned omissions.
Verify the archive's physical checksums separately.

Set `PLANT=CASE:PHASE/FILE:VARIABLE:RECORD[:ELEMENT]` with one precision. Record and flat element are zero based.
The default is the last element of the record. Only after all phases match does the test flip one low bit and compare again.
Collection requires exactly one `PLANTED` with the requested location and bits. A genuine difference keeps its own verdict.

### Spoiled runs

`SPOIL` makes the port or the reference wrong before the route has judged them, for the proof that it sees them: words separated by blanks,

- `value@CASE:PHASE/FILE:VARIABLE:RECORD[:ELEMENT]`: one bit of CPPMPAS's file, before its comparison. Must end DIFFERENT, with each such value named.
- `without@CASE:PHASE/FILE:VARIABLE`: CPPMPAS's file lacks the variable. Must end DIFFERENT.
- `lose@CASE:PHASE/FILE`, `extra@CASE:PHASE/FILE`: CPPMPAS's file is not there; there is one more, a copy of another. Must end DIFFERENT.
- `short@CASE:PHASE`: CPPMPAS's namelist ends one step early. Must end CRASH, with the number of steps.
- `reference@CASE:PHASE/FILE:VARIABLE:RECORD[:ELEMENT]`: one bit of MPAS's file, after its comparison. Must end MPAS_INVALID, whatever else is wrong.

The batch has exactly the cases that SPOIL names. A spoiled run is never SAME and never accepted, publishes no archive and leaves no receipt, also when its
process dies: the parent process marks it.

## What it cannot do

- Phases `streams` and the cases of FORM_CASES: their files depend on `clobber_mode`, `reference_time` and files of an earlier run, which `inventory.py` does not know.
- The phase `steps` with `initdump.nc`, a stream of the init block's arrays that CPPMPAS does not write. New cases take the form of one phase with `state_steps`.
- The idealised cases: CPPMPAS writes MPAS's streams with a physics suite only.
- `CLOCK_CASES` in `pair.py prepare`: their restart reads the forecast's time file.
