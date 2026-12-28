# Large runs on a rented machine: 30 km (has run on AMD and Intel) and 15 km

MPAS and CPPMPAS run the same case on one machine and are compared there, file by file, bit for bit. `mesoscale_reference`, 55 levels, RG60's
namelist and first-guess file (`ci/rg60`), started by MPAS's `init_atmosphere_model` in each precision.

| Session | Mesh | `config_dt` | Steps | Machine | Programs |
| --- | --- | --- | --- | --- | --- |
| `x15` | x1.2621442, 15 km | 90 s | 1 on one rank, 2 on 48 | 800 GiB, 120 CPUs | FP64, one program at a time: MPAS, then CPPMPAS on one rank; MPAS, then CPPMPAS on 48 |
| `x30i` | x1.655362, 30 km | 180 s | 3 | Intel, 225 GiB, 26 CPUs | one rank, FP64 and FP32 side by side, in each MPAS, then CPPMPAS; then 48 ranks alone, FP64, then FP32 |
| `x30` | the same | 180 s | 3 | 442 GiB | as `x30i` |
| `x442a` | x1.2621442, 15 km | 90 s | 2 on 48 ranks, then 1 on one | AMD, 442 GiB, 60 CPUs | FP32 only, one program at a time (parts `x15s`, `x15s1`) |
| `x442b` | x1.655362, 30 km | 180 s | 12 on 48 ranks, 3 on one | the same | `x30cp`: convection_permitting, as `x30i`; then `x30ml`: mesoscale_reference on 48 ranks. FP64 and FP32 |
| `x480pa`, `x480pb` | x1.2562 | 1800 s | the same | GitHub runner | the rehearsals of `x442a` and `x442b`, kit `x480p` |
| `x480` | x1.2562, 480 km | 1800 s | 1 and 2 | GitHub runner | the rehearsal of `x15`, 4 ranks for 48 |
| `x480b` | x1.2562 | 1800 s | 3 | GitHub runner | CPPMPAS beside MPAS on one rank from its first file on, to rehearse the guard |
| `x480i` | x1.2562 | 1800 s | 3 | GitHub runner | the rehearsal of `x30i` |
| `x480d90` | x1.2562 | 90 s | 3 | GitHub runner | which schemes act within three steps of 90 s |

**Digests.** `results/digests.txt`: the SHA-256 of the raw values of every variable of every file MPAS wrote (initial and state files; `digests.py`), taken while the run goes on, a file
when the next one is there, and always before a file is deleted. `digests.py compare NEW REFERENCE...` compares two machines variable by variable.

**Preloaded library.** Some of glibc's vector functions take `rcpps` or `rsqrtps`, whose results AMD and Intel define differently. Every program gets Intel's results from the library of its precision, as in `ci/ref.py`:
`libmvec_double.so` (`ci/mvec_intel`: log, log10), `libmvec_single.so` (`ci/mvec_intel_r4`: also powf, acos, asin, tan and their float forms). `kit.sh` reads the calls from MPAS's executables and stops when one of these functions is missing (`large.py preload KIT`).
The kits before this rule gave FP32 the FP64 library: **MPAS's first FP32 run of the 30-km session on AMD (28 December 2026, `single1`) is not a reference**; it was made again with the right library. The FP32 initial file is the same with either. A single exception is allowed by name: `init_atmosphere_model` in FP64
calls acos (Gaussian first guesses) and asin (static stage), which no session reaches.

**Memory guard.** `large.py` prints what each program is expected to need before the start and looks at the memory in use (MemTotal less MemAvailable) twice a second.
Above 760 GiB (`x15`) or 210 GiB (`x30i`) with more than one program running it stops the least valuable one that may be stopped, at 30 km the FP32 run. It runs again from its start, alone, after the 48 ranks. Nothing is dropped.
`x15` never has two running, so there the guard only writes a line: on one rank MPAS holds 120 to 127 GiB at 30 km for more than half of the time, so about 480 to 508 at 15 km, and CPPMPAS beside it would need 283 to 349 more.

In a session of parts (`x442a`, `x442b`) the guard (415 GiB of 442) ends the part, also with one program running; the next part goes on.

**Limits.** `run.sh`: `x15` 6 h 40 min, second timer 30 min later; `x30i` 2 h 50 min, each with the second timer 10 min later; `x442a` 6 h 20 min and `x442b` 5 h 25 min (30 % over the expected time, with preparation, digests and comparisons), the second timer 15 min later.

**The limit can be moved while the session runs**: `LIMIT_END` beside `run.sh` holds its end in epoch seconds; both timers read it every 20 s, and `run.log` says when it was moved. Two more hours from now:

```bash
ssh -n "$HOST" 'echo $(($(date +%s) + 7200)) | sudo tee kit/LIMIT_END'
```

The kill timer of whoever rented the machine is another one: set it 15 min after `LIMIT_END`, so that the results can be fetched, and move it first. Never stop a `sleep` of `run.sh`.

**A stalled program** is stopped in two cases: less than 30 s of CPU time in 10 min; or no new state file for 3 times the expected time (at least 10 min) and less than half of one CPU
in the last 10 min. A program that keeps a core busy goes on until the session's limit, and the log says that it takes longer than expected. A rank of MPI that hangs spins, so it counts as busy; to end only that program, its ranks included, and go on with the next part:

```bash
ssh -n "$HOST" 'sudo touch kit/results/x15s/CANCEL_mpas_single48'    # results/<part>/CANCEL_<program>, the names as in session.log
```

**What is kept.** Digests of every file of both programs; the record of a comparison is on the disk before the files are deleted; the settings, printed output and error logs of every run, also of `init_atmosphere_model`.
Files that differ stay in `work`, and the last line of `session.log` (`ALL OF x442a: ...`) names them: fetch them before the machine is deleted. `SAVE_COMMAND` is called after every change of the digests, records and verdicts, and again when it fails;
a session whose last save fails ends with 6. `work` must not be there when `run.sh` starts.

**MPAS's start on one rank** grows with the square of the cells: it searches lists of its cells, edges and vertices in a hash table of 27,183 lists whatever the mesh (`mpas_hash.F`).
Its timer `initialize` without `read_ICs`: 1.0 s at 240 km, 3.0 s at 120 km, 126 s (Intel) and 198 s (AMD) at 30 km. At 15 km this gives 53 min and the reading 2 min; on 28 December 2026
the rule of that time (2.5 times an expectation in proportion to the cells) ended a healthy run after 39 min. On 48 ranks it does not matter: 166 s at 15 km.

**Expected** (30 km as measured on an AMD EPYC 7H12, times the cells; GiB resident at the peak, minutes):

| Program | 15 km GiB | 15 km min | ends at | 30 km GiB | 30 km min | ends at (`x30i`) |
| --- | --- | --- | --- | --- | --- | --- |
| `init_double` | 96 | 82 | 82 | 24 | 21 | 21 |
| `mpas_double1` | 519 | 110 | 193 | 130 | 59 | 79 |
| `cppmpas_double1` | 349 | 69 | 262 | 87 | 35 | 114 |
| `mpas_double48` | 683 | 15 | 277 | 171 | 9 | 123 |
| `cppmpas_double48` | 434 | 15 | 292 | 108 | 9 | 132 |
| `init_single` | - | - | - | 12 | 19 | 19 |
| `mpas_single1` | - | - | - | 65 | 41 | 60 |
| `cppmpas_single1` | - | - | - | 44 | 28 | 88 |
| `mpas_single48` | - | - | - | 90 | 4 | 137 |
| `cppmpas_single48` | - | - | - | 55 | 7 | 144 |

These minutes hold neither unpacking nor the last comparisons (at 30 km about 6 s a file).

**Expected for `x442a` and `x442b`** (AMD EPYC 7H12, 60 CPUs; the ends with preparation, digests and comparisons). A program may be silent for the last two columns, before the first file and between two, before it must show a busy core:

| Part | Program | GiB | min | of it to the first file | silent, start | silent, between |
| --- | --- | --- | --- | --- | --- | --- |
| `x15s` | `init_single` | 50 | 76 | 76 | 229 | - |
| `x15s` | `mpas_single48` | 362 | 8 | 1 | 10 | 10 |
| `x15s` | `cppmpas_single48` | 224 | 11 | 3 | 10 | 13 |
| `x15s1` | `mpas_single1` | 261 | 127 | 55 | 164 | 214 |
| `x15s1` | `cppmpas_single1` | 176 | 57 | 4 | 11 | 156 |
| `x442a` | **ends** at 102 and 290 min; 19.3 USD at 3.98 an hour, 25.0 with 30 % more | | | | | |
| `x30cp` | `init_double` | 24 | 21 | 21 | 62 | - |
| `x30cp` | `mpas_double1` | 153 | 70 | 5 | 14 | 82 |
| `x30cp` | `cppmpas_double1` | 103 | 42 | 2 | 10 | 55 |
| `x30cp` | `mpas_double48` | 218 | 18 | 1 | 10 | 10 |
| `x30cp` | `cppmpas_double48` | 145 | 17 | 1 | 10 | 10 |
| `x30cp` | `init_single` | 12 | 19 | 19 | 57 | - |
| `x30cp` | `mpas_single1` | 75 | 49 | 5 | 14 | 64 |
| `x30cp` | `cppmpas_single1` | 51 | 34 | 1 | 10 | 47 |
| `x30cp` | `mpas_single48` | 121 | 9 | 0 | 10 | 10 |
| `x30cp` | `cppmpas_single48` | 81 | 12 | 1 | 10 | 10 |
| `x30ml` | `mpas_double48` | 171 | 15 | 1 | 10 | 10 |
| `x30ml` | `cppmpas_double48` | 108 | 14 | 1 | 10 | 10 |
| `x30ml` | `mpas_single48` | 90 | 7 | 0 | 10 | 10 |
| `x30ml` | `cppmpas_single48` | 56 | 10 | 1 | 10 | 10 |
| `x442b` | **ends** at 196 and 248 min; 16.5 USD at 3.98 an hour, 21.4 with 30 % more | | | | | |

convection_permitting takes 1.18 (FP64) and 1.15 (FP32) times the memory of mesoscale_reference, measured in MPAS at 120 and 240 km, and 0.35 GiB a process for the tables of the Thompson scheme.

Each run writes the stream `state` at the start and after every step: u, w, theta, rho, the scalars, and the fields each scheme leaves
(`SCHEMES` in `large.py`). Equal files are deleted after the comparison; logs, times, memory and the table of schemes stay.

**Partition on 48 ranks**: `x1.<cells>.graph.info.part.48` from `cases.rg_partition`: the cells sorted by longitude and cut into 48 sectors whose
sizes differ by at most one cell. No METIS.

**Steps.** Three at 30 km; at 15 km one on one rank and two on 48. Measured at 480 km, columns in which the scheme's field was not zero:

| Scheme | First step, `config_dt` 1800 s | First step, `config_dt` 90 s | Seen in |
| --- | --- | --- | --- |
| WSM6 | 1 | 1 (cloud water, ice, snow); surface rain and graupel in step 2; rain water not in 3 steps | rainnc, qc, qr, qi, qs, qg |
| new Tiedtke | 1 | 1 | rainc, rthcuten |
| YSU | 1 | 1 | rublten, rthblten, rqvblten |
| GWDO | 1 | 1 | dusfcg, dvsfcg |
| RRTMG longwave, shortwave | 1 | 1 | rthratenlw, rthratensw |
| Surface layer, Noah | 1 | 1 | hfx, qfx, ust; smois, tslb |
| Cloud fraction | 2 | not in 3 steps | cldfrac |

The cloud fraction is computed at the radiation calls only, every 30 minutes, and the first one is before any cloud exists. With 90 s its second call is in
step 21, with 180 s in step 11, with RG60's 360 s in step 6. So two steps show every scheme but the cloud fraction and clouds in the radiation, and a third adds nothing to that list.
One step (15 km on one rank) also leaves out surface rain of WSM6 and graupel, and every step that starts from what the physics left in the step before, with radiation tendencies kept from an earlier call;
at 15 km only the 48 ranks carry these. The cloud fraction, clouds in the radiation and, with 90 s, rain water are
**not claimed** at 30 and 15 km. In `x442b` the 48 ranks take 12 steps, so the second radiation call (step 11) is inside, with the clouds of the first ten steps. The workflow `acted` prints the same table from RG60's reference at 60 km (`gh workflow run acted.yml`). Every session prints it for
its own runs.

**Times and memory.** `results/table.txt`: for each run and program the seconds between the state files (a step and the writing of one file), the whole run, and the peak of resident memory summed
over the ranks; for MPAS also its own timer, which leaves the output out.

**Rehearsed** at 480 km without a container, with 1.2.2 and the gather in pieces of 64 KiB: FP64 on 1 and 4 ranks, FP32 on 1; 324 variables compared,
no value different. 1.2.2 writes the scalars at another place of the file, so `large.py` reports its files as different; a tree of 1.3.0 gave equal files.
`run.sh` with a stand-in for Docker: a normal end, the time limit, the wrong vendor and a damaged file. `source.sh` with a real bundle against GitHub's main. The plans, the guard and the stall rule: with stand-ins for the programs (`ci/test_scripts.py`).

**Fields above 2 GiB.** On several ranks CPPMPAS gathers a field on rank 0 with 32-bit byte counts. u at 15 km in FP64 is 3.5 GB: 1.2.2 stops with
`MPI: gather too large` (it writes nothing wrong). At 30 km the largest gathered field of the stream has 0.9 GB, so a 30-km run cannot show that larger ones work.
The runs on 48 ranks need a CPPMPAS commit that gathers in pieces; it is tested on small meshes with pieces of 64 KiB, which takes the same path. MPAS
itself writes in pieces of less than 2 GiB (`smiol.c:2650, 2824`).

## Commands

First the rehearsal, which makes the 480-km kit and runs `run.sh` on a GitHub runner, then the kits. In this repository, with `$CPPMPAS` a local clone or worktree that has the commit:

```bash
bash ci/large/submit.sh x480 "$CPPMPAS" <commit>
bash ci/large/submit.sh x15 "$CPPMPAS" <commit>    # the run keeps the kit as its artifact large-x15 for 7 days
bash ci/large/submit.sh x480p "$CPPMPAS" <commit>   # the rehearsal of x442a and x442b
bash ci/large/submit.sh x442 "$CPPMPAS" <commit>    # one kit for both
gh run download <run> -R Xassemblianist/cppmpas-data -n large-x15 -D kit-x15    # <run>: the number at the end of the address submit.sh prints
```

**The kit is no release**: it is the artifact `large-<session>` of the run, deleted after 7 days. Beside the programs it has their source: `SOURCE` names the CPPMPAS commit, and `cppmpas.bundle`, whose SHA-256 is in
`SOURCE` and `SHA256SUMS`, holds what GitHub's main lacks. `source.sh DIR COMMIT cppmpas.bundle SHA256` checks it out. A commit on main needs no bundle, and the kit has none.
`run.sh` checks both files with the others and copies `SOURCE` to the results.

**The commit need not be on GitHub**, where only main is. `submit.sh` sends what main lacks as a git bundle to the release `jobs`, starts the workflow with its name and SHA-256, and deletes it
once the run has fetched it (it looks every 5 minutes). `source.sh` clones main, checks the SHA-256, takes the commit from the bundle and stops when it holds another one. By hand: `kit.sh SESSION COMMIT OUT BUNDLE SHA256`.

The kit holds the image as a file, both programs, the inputs and the partition. For `x30i` and `x480i` the commit must have the FP32 rows of `RG30P48 in session x30` and `RG480P4 in session x480` (234a1a33 has only FP64: FP32 on several ranks stops there). The commit must accept the mesh (1.3.0 refuses more than 163,842 cells)
and gather in pieces. `kit.sh` builds it with `CPPMPAS_PENDING_RUNS=ON`, which accepts the sessions' own configurations before they have matched.

`x15` needs its static file (1,396,860,114 bytes) in the release `inputs` and its SHA-256 in `ci/upstream.sha256`. The workflow `static` brings it there from NCAR and prints the line; `kit.sh` refuses the file until the line is committed:

```bash
gh workflow run static.yml -R Xassemblianist/cppmpas-data --ref main
gh run view <run> -R Xassemblianist/cppmpas-data --log | grep -oE '[0-9a-f]{64}  x1\.2621442_static\.tar\.gz' | sort -u >> ci/upstream.sha256    # one line; then commit it
```

On the rented machine (Ubuntu 24.04, x86 with AVX2 and FMA). `$HOST` is `user@address`; an artifact needs a GitHub login, so it goes through this computer. `x30i` in place of `x15` for the other session:

```bash
tar -C kit-x15 -cf - . | ssh "$HOST" 'mkdir -p kit && tar -xf - -C kit'
ssh -n "$HOST" 'cd kit && sudo env NO_STOP=1 nohup bash run.sh x15 > nohup.log 2>&1 < /dev/null &'
mkdir -p results-x15 && ssh -n "$HOST" 'tar -C kit/results -cf - .' | tar -xf - -C results-x15    # at any time, and at the end
python3 ci/large/digests.py compare results-x30i/digests.txt "$AMD"    # after x30i; $AMD: the file AMD_30km.digests
```

With `NO_STOP=1` the machine is left on so that the results can be fetched: whoever rented it must delete it with the provider's own command, on a timer of their own. Without it, `run.sh` runs `STOP_COMMAND` and powers the machine off;
a provider may charge for a machine that is only powered off.

`run.sh` checks every SHA-256, prints the CPU's vendor, loads the image and runs the session. `REQUIRE_CPU_VENDOR=AuthenticAMD` or `GenuineIntel` (the default of `x30i`) stops before any work on the other vendor,
and `x15` stops on less than 770 GiB, `x442a` and `x442b` on less than 435 GiB of memory or 150 and 600 GiB of free disk, `x30i` on less than 215. Without `NO_STOP=1` the machine is stopped at the end, on an error, after the limit, and by the second timer.
