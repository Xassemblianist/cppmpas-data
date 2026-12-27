# Large runs on a rented machine: 30 km, then 15 km (neither has run)

MPAS and CPPMPAS run the same case on one machine and are compared there, file by file, bit for bit. `mesoscale_reference`, 55 levels, RG60's
namelist and first-guess file (`ci/rg60`), started by MPAS's `init_atmosphere_model` in each precision.

| Session | Mesh | `config_dt` | Steps | Runs, in this order |
| --- | --- | --- | --- | --- |
| `x30` | x1.655362, 30 km | 180 s | 3 | FP64 on one rank, FP32 on one rank, FP64 on 48 ranks |
| `x15` | x1.2621442, 15 km | 90 s | 2 | FP64 on one rank, FP64 on 48 ranks, FP32 on one rank; the last is the first to be dropped when the time ends |
| `x480` | x1.2562, 480 km | 1800 s | 3 | the rehearsal, 4 ranks for 48 |
| `x480d90` | x1.2562 | 90 s | 3 | which schemes act within three steps of 90 s |

Each run writes the stream `state` at the start and after every step: u, w, theta, rho, the scalars, and the fields each scheme leaves
(`SCHEMES` in `large.py`). Equal files are deleted after the comparison; logs, times, memory and the table of schemes stay.

**Partition on 48 ranks**: `x1.<cells>.graph.info.part.48` from `cases.rg_partition`: the cells sorted by longitude and cut into 48 sectors whose
sizes differ by at most one cell. No METIS.

**Steps.** Three at 30 km, two at 15 km. Measured at 480 km, columns in which the scheme's field was not zero:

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
step 21, with 180 s in step 11, with RG60's 360 s in step 6. So two steps show every scheme but the cloud fraction and clouds in the radiation, and a third adds nothing to that list: these are
**not claimed** at 30 and 15 km. The workflow `acted` prints the same table from RG60's reference at 60 km (`gh workflow run acted.yml`). Every session prints it for
its own runs.

**Times and memory.** `results/table.txt`: for each run and program the seconds between the state files (a step and the writing of one file), the whole run, and the peak of resident memory summed
over the ranks; for MPAS also its own timer, which leaves the output out. `x30` measures both precisions on one rank first; all of it, with unpacking, ends after `LIMIT_SECONDS`, 5 h by default.

**Rehearsed** at 480 km without a container, with 1.2.2 and the gather in pieces of 64 KiB: FP64 on 1 and 4 ranks, FP32 on 1; 324 variables compared,
no value different. 1.2.2 writes the scalars at another place of the file, so `large.py` reports its files as different; a tree of 1.3.0 gave equal files.
`run.sh` with a stand-in for Docker: a normal end, the time limit, the wrong vendor and a damaged file. `source.sh` with a real bundle against GitHub's main. Not rehearsed: the rest of `kit.sh`, the image and 48 ranks.

**Fields above 2 GiB.** On several ranks CPPMPAS gathers a field on rank 0 with 32-bit byte counts. u at 15 km in FP64 is 3.5 GB: 1.2.2 stops with
`MPI: gather too large` (it writes nothing wrong). At 30 km the largest gathered field of the stream has 0.9 GB, so a 30-km run cannot show that larger ones work.
The runs on 48 ranks need a CPPMPAS commit that gathers in pieces; it is tested on small meshes with pieces of 64 KiB, which takes the same path. MPAS
itself writes in pieces of less than 2 GiB (`smiol.c:2650, 2824`).

## Commands

First the rehearsal, which makes the 480-km kit and runs `run.sh` on a GitHub runner, then the kits. In this repository, with `$CPPMPAS` a local clone or worktree that has the commit:

```bash
bash ci/large/submit.sh x480 "$CPPMPAS" <commit>
bash ci/large/submit.sh x30 "$CPPMPAS" <commit>    # the run keeps the kit as its artifact large-x30 for 7 days
gh run download <run> -R Xassemblianist/cppmpas-data -n large-x30 -D kit-x30    # <run>: the number at the end of the address submit.sh prints
```

**The kit is no release**: it is the artifact `large-<session>` of the run, deleted after 7 days. Beside the programs it has their source: `SOURCE` names the CPPMPAS commit, and `cppmpas.bundle`, whose SHA-256 is in
`SOURCE` and `SHA256SUMS`, holds what GitHub's main lacks. `source.sh DIR COMMIT cppmpas.bundle SHA256` checks it out. A commit on main needs no bundle, and the kit has none.
`run.sh` checks both files with the others and copies `SOURCE` to the results.

**The commit need not be on GitHub**, where only main is. `submit.sh` sends what main lacks as a git bundle to the release `jobs`, starts the workflow with its name and SHA-256, and deletes it
once the run has fetched it (it looks every 5 minutes). `source.sh` clones main, checks the SHA-256, takes the commit from the bundle and stops when it holds another one. By hand: `kit.sh SESSION COMMIT OUT BUNDLE SHA256`.

The kit holds the image as a file, both programs, the inputs and the partition. The commit must accept the mesh (1.3.0 refuses more than 163,842 cells)
and gather in pieces. `kit.sh` builds it with `CPPMPAS_PENDING_RUNS=ON`, which accepts the sessions' own configurations before they have matched.

`x15` needs its static file in `ci/upstream.sha256` first (1,396,860,114 bytes; not downloaded here, so its SHA-256 is not known). In an empty directory, `$DATA` this repository:

```bash
curl -fL --retry 20 --retry-all-errors -C - -O https://www2.mmm.ucar.edu/projects/mpas/atmosphere_meshes/x1.2621442_static.tar.gz
sha256sum x1.2621442_static.tar.gz >> "$DATA/ci/upstream.sha256"     # then commit it
gh release upload inputs x1.2621442_static.tar.gz -R Xassemblianist/cppmpas-data
```

On the rented machine (Ubuntu 24.04, x86 with AVX2 and FMA, root), in the directory with the artifact's files (`kit-x30` above; downloading an artifact needs a GitHub login, so fetch it elsewhere and copy it):

```bash
LIMIT_SECONDS=18000 SAVE_COMMAND='<copy "$RESULTS" away>' STOP_COMMAND='<delete this machine>' nohup bash run.sh x30 &
```

`run.sh` checks every SHA-256, prints the CPU's vendor, loads the image, runs the session and stops the machine: at the end, on an error, after `LIMIT_SECONDS`, and by a
second timer 15 minutes later. `REQUIRE_CPU_VENDOR=AuthenticAMD` or `GenuineIntel` stops before any work on the other vendor. `NO_STOP=1` is for a rehearsal.
