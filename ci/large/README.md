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
| `x480d90` | x1.2562 | 90 s | 3 | GitHub runner | which schemes act within three steps of 90 s |

**Digests.** `results/<part>/digests/<program>.txt`, and all of them in `results/<part>/digests.txt` (a session without parts is its own part): the SHA-256 of the raw values of every variable of every file MPAS wrote and CPPMPAS wrote (initial and state files; `digests.py`), taken when the program has ended, beside the next one, and always before a file is deleted. `digests.py compare NEW REFERENCE...` compares two machines variable by variable.

**Preloaded library.** Some of glibc's vector functions take `rcpps` or `rsqrtps`, whose results AMD and Intel define differently. Every program gets Intel's results from the library of its precision, as in `ci/ref.py`:
`libmvec_double.so` (`ci/mvec_intel`: log, log10), `libmvec_single.so` (`ci/mvec_intel_r4`: also powf, acos, asin, tan and their float forms). `kit.sh` reads the calls from MPAS's executables and stops when one of these functions is missing (`large.py preload KIT`).
The kits before this rule gave FP32 the FP64 library: **MPAS's first FP32 run of the 30-km session on AMD (28 December 2026, `single1`) is not a reference**; it was made again with the right library. The FP32 initial file is the same with either. A single exception is allowed by name: `init_atmosphere_model` in FP64
calls acos (Gaussian first guesses) and asin (static stage), which no session reaches.

**Memory guard.** `large.py` prints what each program is expected to need before the start and looks at the memory in use (MemTotal less MemAvailable) twice a second.
Above its limit (`x15` 760 GiB, `x30` 420, `x30i` 210, `x442a` and `x442b` 415 of 442) it ends the part, whatever runs; the next part goes on.

**One deadline.** `LIMIT_END` beside `run.sh` holds the end of the session in epoch seconds; `run.sh` reads it every 10 s and ends the container then. `x15` 6 h 40 min, `x30i` 2 h 50 min,
`x442a` 6 h 35 min, `x442b` 5 h 25 min (30 % over the expected time, with preparation, digests and comparisons). A file that is missing, empty or unreadable, or a time that is over or more than two days away, changes nothing: the last good limit stays, and `run.log` says so.
`run.sh` never stops the machine. The kill timer at the provider is the one that counts for the money; it belongs 30 min after `LIMIT_END` (an outage of 20 min and one more copy). To give two more hours: **first the provider's timer**, then

```bash
ssh -n "$HOST" 'cd kit && sudo bash run.sh limit 7200'    # prints the new end once the session has taken it, else NOT TAKEN
```

**A stalled program** is stopped in two cases: less than 30 s of CPU time in 10 min; or no new state file for 3 times the expected time (at least 10 min) and less than half of one CPU
in the last 10 min. A program that keeps a core busy goes on until the session's limit, and the log says WARNING (the mirror prints it). A rank of MPI that hangs spins, so it counts as busy; to end only that program, its ranks included, and go on with the next part:

```bash
ssh -n "$HOST" 'sudo touch kit/results/x15s/CANCEL_mpas_single48'    # results/<part>/CANCEL_<program>, the names as in session.log
```

**Evidence and runs are separate.** No program waits for a digest, a record, a comparison or a copy of a log, or fails with one. What fails is tried again three times and once more at the end of the session; what is then missing stands in the last line. A digest or a comparison that takes more than 30 min is ended and counts as failed.
The comparison can be repeated from the files at any later time, also after a session that was cut off: `sudo env NO_STOP=1 bash run.sh x442a again` runs no program.

**The verdict** is given against what the plan alone says (`inventory.py`, `init_variables.txt`), printed before the start: the files, their `xtime`, every variable with type and shape, the numbers of comparisons and digests. Two programs that agree on another experiment do not pass.
One function gives it, `inventory.judge`, and from the results on the disk alone: the comparisons, the digests of both programs, their logs and the library seen in every rank. It is asked before state files are deleted, after each part, for every part again at the end, by `again`,
and by `fetch.sh` about the copy it has received: a session that ended with 0 is not acknowledged while its copy lacks anything. By hand: `python3 ci/large/inventory.py x442a got-x442a/results`.

| Part | Comparisons | Digests | GiB of all files |
| --- | --- | --- | --- |
| `x15s` | 3 | 296 | 84 |
| `x15s1` | 2 | 242 | 64 |
| `x30cp` | 34 | 2,240 | 308 |
| `x30ml` | 26 | 1,672 | 218 |

**What is kept.** Files are deleted only when their pair is the same in all of this and its record is on the disk. Everything else stays in `work` until you delete it; `results/KEPT` has the sizes and the command. The last line of `session.log` (`ALL OF x442a: ...`) says it for every part, `results/STATUS` how the session ended:
0 every file the same, 1 not, 3 refused, 4 a damaged kit, 5 Docker, 6 the time limit, 7 a signal, 8 the container was ended from outside.

**One session a machine.** `run.sh` makes the directory `/run/cppmpas-large.lock`, which holds its container's id. A second start, from any directory, ends with 3 and changes nothing. `run.sh` ends only its own container. `results` and `work` of an earlier session must be moved away first.

**`INIT_RANKS=48`** runs `init_atmosphere_model` on 48 ranks. Not before it is known that the file is the same on a large mesh (PRO48).

**MPAS's start on one rank** grows with the square of the cells: it searches lists of its cells, edges and vertices in a hash table of 27,183 lists whatever the mesh (`mpas_hash.F`).
Its timer `initialize` without `read_ICs`: 1.0 s at 240 km, 3.0 s at 120 km, 126 s (Intel) and 198 s (AMD) at 30 km. At 15 km this gives 53 min and the reading 2 min; on 28 December 2026
the rule of that time (2.5 times an expectation in proportion to the cells) ended a healthy run after 39 min; the second one had its first file after 3,700 s, beside other programs, and that is what the table below now takes. On 48 ranks it does not matter: 166 s at 15 km.

**Expected** (30 km as measured on an AMD EPYC 7H12, times the cells; GiB resident at the peak, minutes):

| Program | 15 km GiB | 15 km min | ends at | 30 km GiB | 30 km min | ends at (`x30i`) |
| --- | --- | --- | --- | --- | --- | --- |
| `init_double` | 96 | 86 | 86 | 24 | 21 | 21 |
| `mpas_double1` | 519 | 157 | 242 | 130 | 59 | 79 |
| `cppmpas_double1` | 349 | 70 | 313 | 87 | 35 | 114 |
| `mpas_double48` | 683 | 15 | 328 | 171 | 9 | 123 |
| `cppmpas_double48` | 434 | 15 | 343 | 108 | 9 | 132 |
| `init_single` | - | - | - | 12 | 19 | 19 |
| `mpas_single1` | - | - | - | 65 | 41 | 60 |
| `cppmpas_single1` | - | - | - | 44 | 28 | 88 |
| `mpas_single48` | - | - | - | 90 | 4 | 137 |
| `cppmpas_single48` | - | - | - | 55 | 7 | 144 |

These minutes hold neither unpacking nor the last comparisons (at 30 km about 6 s a file).

**Expected for `x442a` and `x442b`** (AMD EPYC 7H12, 60 CPUs; the ends with preparation, digests and comparisons). A program may be silent for the last two columns, before the first file and between two, before it must show a busy core:

| Part | Program | GiB | min | of it to the first file | silent, start | silent, between |
| --- | --- | --- | --- | --- | --- | --- |
| `x15s` | `init_single` | 50 | 80 | 80 | 239 | - |
| `x15s` | `mpas_single48` | 362 | 8 | 1 | 10 | 10 |
| `x15s` | `cppmpas_single48` | 224 | 11 | 3 | 10 | 13 |
| `x15s1` | `mpas_single1` | 261 | 134 | 61 | 184 | 214 |
| `x15s1` | `cppmpas_single1` | 176 | 57 | 4 | 12 | 156 |
| `x442a` | **ends** at 105 and 301 min; 19.9 USD at 3.98 an hour, 25.9 with 30 % more | | | | | |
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

Run `submit.sh` from the reviewed data checkout after its commit reaches main. The workflow checks the requested revision against its own revision and the checkout.
The preparation logs and revision record are under `evidence/` in the artifact.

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

The kit holds the image as a file, both programs, the inputs and the partition. For `x30i` the commit must have the FP32 rows of `RG30P48 in session x30` (234a1a33 has only FP64: FP32 on several ranks stops there). The commit must accept the mesh (1.3.0 refuses more than 163,842 cells)
and gather in pieces. `kit.sh` builds it with `CPPMPAS_PENDING_RUNS=ON`, which accepts the sessions' own configurations before they have matched.

`x15` needs its static file (1,396,860,114 bytes) in the release `inputs` and its SHA-256 in `ci/upstream.sha256`. The workflow `static` brings it there from NCAR and prints the line; `kit.sh` refuses the file until the line is committed:

```bash
gh workflow run static.yml -R Xassemblianist/cppmpas-data --ref main
gh run view <run> -R Xassemblianist/cppmpas-data --log | grep -oE '[0-9a-f]{64}  x1\.2621442_static\.tar\.gz' | sort -u >> ci/upstream.sha256    # one line; then commit it
```

### First ten minutes of x442a or x442b

Before renting, inspect the rehearsal and production artifacts, check both source commits and run
`(cd kit-x442 && sha256sum --strict -c SHA256SUMS)`. Keep this approved directory in place until collection ends.
Use a separate new destination for each session. Reserve 4 GiB for x442a or 6 GiB for x442b. Each of two copies includes 1 GiB for logs and summaries plus up to 256 MiB per run for extracts.
For a virtual disk set `export COLLECTOR_FREE_GIB=35` with the actual free GiB on the underlying drive. The smaller of that and the filesystem figure counts.
Admission also prints the additional space for all states (both sides plus 2% for file overhead). Leave extra room for refused copies or unusually large logs.

At rental start set the independent provider cutoff. Give the actual rental start and confirmed cutoff as epoch seconds.
Allow 425 or 355 minutes **from launch**, plus the time before it. From the external collector run

```bash
bash ci/large/first10.sh x442a "$HOST" kit-x442 got-x442a "$DATA_COMMIT" "$START" "$END"
```

This starts the real session and the four-minute mirror. It expects AMD, Ubuntu 24.04 and cgroup v2.
`GO` means initialization and collection were observed. See `first10.log`, `mirror.log` and `mirror.pid` in the destination.
`STOP` can come after launch. Check the log, lock and remote status before acting. The timer stops the checks only.
Test a twenty-minute outage separately during initialization with another way to watch the machine.

### On a mismatch

1. **Extend and confirm the provider timer first.** Allow for checksums, transfers and retries. If the session needs more time too, then extend `run.sh limit` as above.
2. **Read the mirrored extract.** For example, open `got-x442a/results/x15s/single48.extract.json` and `single48.differences.txt` beside it.
   Each run reports its first differing pair in time order. Check the filename, variable counts, zero-based first indices, MPAS and CPPMPAS values and raw hexadecimal bytes.
   `max_abs` excludes undefined differences such as NaNs (`undefined` counts these). Opposite zeros count as different with magnitude zero.
   Missing and incompatible variables are named separately. If extraction failed, see the one-line warning in the part's `session.log`. The verdict still stands.
3. **Decide which pair to fetch.** Review every run in `results/KEPT`. Use the run directory without `/cppmpas` and the state basename from the summary.
   Check real free space again, including room for the mirror. One x15s pair takes about 21 GiB. Use another destination if needed.
   Omit the filename for a whole run, or omit both arguments after the destination for everything once the session has ended.

   ```bash
   bash ci/large/fetch.sh kept "$HOST" got-x442a x15s/single48 state.2026-10-12_00.01.30.nc
   ```

4. **Release only after** the selected transfers have verified both checksums, the mirror has confirmed the terminal receipt and you have checked the manifest, verdict and `STATUS`.
   The inventory check verifies consistency. An interrupted session may leave only diagnostics.

   ```bash
   (cd got-x442a/results && sha256sum --strict -c MANIFEST)
   python3 ci/large/inventory.py x442a got-x442a/results kit-x442/SOURCE
   ```

The adjacent `.extract.gz` holds differing elements for up to eight variables, in order of preference
`theta u w rho qv qc qr qi qs qg ni nr`, then alphabetical. Read the decompressed stream in JSON variable order.
For each variable read `saved` packed records, each an unsigned 64-bit little-endian flat index (zero-based, last dimension fastest)
followed by the two raw values in the stated `dtype`. The 256 MiB compressed limit applies across variables in a run.
Only whole blocks fit. A `cut` gives the reason and `count - saved` gives the number omitted. Summaries cover the full fields.

### Manual commands

On the rented machine (Ubuntu 24.04, x86 with AVX2 and FMA). `$HOST` is `user@address`; an artifact needs a GitHub login, so it goes through this computer. `x30i` in place of `x15` for the other session:

```bash
tar -C kit-x15 -cf - . | ssh "$HOST" 'mkdir -p kit && tar -xf - -C kit'
bash ci/large/fetch.sh once "$HOST" got-x15 x15 kit-x15/SOURCE      # BEFORE the start: this way of fetching works with this user and sudo
ssh -n "$HOST" 'cd kit && sudo env NO_STOP=1 nohup bash run.sh x15 >> nohup.log 2>&1 < /dev/null &'
bash ci/large/fetch.sh mirror "$HOST" got-x15 x15 kit-x15/SOURCE    # every 4 min until the session has ended; each copy is checked against its SHA-256, outages are waited out
bash ci/large/fetch.sh kept "$HOST" got-x15      # what a mismatch left, if anything (62 GiB for x15s, 149 for the FP64 pair of x30cp on 48 ranks)
python3 ci/large/digests.py compare got-x30i/results/x30i/digests.txt "$AMD"    # after x30i; $AMD: the file AMD_30km.digests
```

`run.sh` refuses to start without `NO_STOP=1`: the machine is left on so that the results can be fetched, and whoever rented it must delete it with the provider's own command, on a timer of their own.

`run.sh` checks every SHA-256, prints the CPU's vendor, loads the image and runs the session. `REQUIRE_CPU_VENDOR=AuthenticAMD` or `GenuineIntel` (the default of `x30i`) stops before any work on the other vendor,
and `x15` stops on less than 770 GiB, `x442a` and `x442b` on less than 435 GiB of memory or 48 CPUs, on less than 425 GiB of it available, or less than 150 and 600 GiB of free disk after unpacking (30 more before), `x30i` on less than 215.
In each rank of every program `large.py` looks whether the library is really mapped, and ends a program without it.
