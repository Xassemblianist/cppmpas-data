# Larger, coarser and variable meshes, longer and shorter steps

Defined and staged with stand-in inputs; **none of these cases has run yet**. Definitions: the block of this name in `ci/cases.py`.

| Case | What it is | Steps |
| --- | --- | --- |
| RG30, RG30P4 | RG60's package on NCAR's 30-km x1.655362 (655,362 cells), `config_dt` 180 s; on 4 ranks (longitude sectors). FP32 only | 12 |
| RGL30 | RGL60's circle cut out of the 30-km static file, `config_dt` 180 s | 12 |
| RGCPL30 | RGL30 with `convection_permitting`; the state after steps 1, 2 and 10 too | 12 |
| RGCPL30S3, RG40S3 | RGCPL30 and `ci/rg12`'s RG40 in double precision only, which needs swap for every step (3204 s a step in RGCPL30): a cold start; the state after steps 1, 2 and 3. The radiation runs in step 1 only | 3 |
| RGVRH, RGCPVRH | `ci/rgvr`'s package on x4.163842 (92-25 km), either suite, `config_dt` 150 s | 14 |
| RG480, RGCP480 | RG60's package on x1.2562 (480 km), either suite, `config_dt` 1800 s: steps 0-10, 6 h, a restart from 03:30 | 10, 12, 5 |
| RGDT20P4, RGCPDT20P4 | `config_dt` 1200 s on 4 ranks of x1.10242; RGCPDT20's phases | 10, 18, 8 |
| RGLTKF15 | RGLT15 (a limited area of 15 km, 90 s) with Kain-Fritsch | as RGLT15 |
| RGPOMP2, RGPOPP2, RGPOMP4 | `ci/rgpop4`'s streams with the suites' defaults on 2 ranks, with `mesoscale_reference`'s also on 4 | 24, 24 |
| JWDT5, JWDTP4 | JW with 300 s; with 720 s on 4 ranks | as JW |
| MWDT3 | MW with 3 s | as MW |

**The short runs.** RG30, RG30P4, RGL30, RGVRH and RGCPVRH end one step after the second radiation call (00:30): steps with and without radiation
have run, and one step has used the second call's result. The stream `fin` holds rainc, rainnc, hfx, qfx, gsw and glw at the start and the end,
the diagnostics are written at both, and the checkpoint at the end holds the whole state. These runs do not show a later hour of such a mesh. RGL30 is
driven by its first boundary interval only.

**What a run shows.** The suite, precision, number of ranks, kind of mesh, number of cells and `config_dt` that it ran. CPPMPAS keeps one row for
each run (`src/core/pending_runs.hpp`, `kLaterRuns`) and accepts nothing of it before the run has matched.

**RGLTKF15.** The stream `nca` holds Kain-Fritsch's remaining time at every step. The job fails when no column was ever convective, and prints
the columns by steps left: only those counts are shown by the run.

**One trial a job: the rule.** RG30, RG30P4, RGL30, RGVRH and RGCPVRH run one trial a job, not two: two do not fit in 355 minutes or on the disk
(`ONE_TRIAL_CASES`). Their release says PROVISIONAL and compares nothing. Such a case becomes a reference, in the precision concerned, by:

1. the release of the Intel run (`-001`) and that of the AMD run (`-002`), from two workflow runs;
2. a `refcompare` run of the two with 0 differences. It writes a record, artifact `acceptance` (`ci/acceptance.py`);
3. the record in CPPMPAS as `ci/acceptance/<tag>.json`. Without it CPPMPAS's CI refuses the archive.

After that CPPMPAS must match the reference bit for bit. Every other case keeps two trials a job.

**One such case a job.** `ci/cases.py` refuses a second case beside it. `ci/host.sh` stops before the swap file is made when the disk has less than
the swap and `DISK_GIB`, and the watchdog in `ci/ref.py` stops MPAS when the steps left cannot end in time at the pace of the steps done.

**Before the first run.** After 1.3.0 is out, the manager uploads the two static files to the `inputs` release. Sources: `ci/upstream.tsv`;
SHA-256: `ci/upstream.sha256`. In an empty directory, with this repository's root in `$DATA`:

```bash
set -euo pipefail
base=https://www2.mmm.ucar.edu/projects/mpas/atmosphere_meshes
for f in x1.2562_static.tar.gz x1.655362_static.tar.gz; do    # 1,387,702 and 387,133,129 bytes
  curl -fL --retry 20 --retry-all-errors -C - --speed-limit 20000 --speed-time 30 -O "$base/$f"
  grep "  $f\$" "$DATA/ci/upstream.sha256" | sha256sum -c -
done
gh release upload inputs x1.2562_static.tar.gz x1.655362_static.tar.gz --repo Xassemblianist/cppmpas-data
gh release view inputs --repo Xassemblianist/cppmpas-data --json assets \
  -q '.assets[] | select(.name | test("x1.(2562|655362)_static")) | [.name, .size, .digest] | @tsv'
```

The digests of the last command are the two SHA-256. NCAR's server is slow and stalls; the download resumes. RGL30's region was cut
by the workflow regioncut (run 52453239307), whose sums are in `REGION_CASES`: 287,047 cells, 862,615 edges, 575,569 vertices, `dcEdge` 22.8 to 31.8 km. The number of
cells goes into CPPMPAS as `kCellsOfRgl30`.

**RGCPL30 and RG40, from measured runs.** Neither RGL30 nor RGCPL30 has run yet. Peak memory of the model where nothing was swapped, in KiB: RGCPL60 in single precision
10,393,028 (74,554 cells); in double precision RGCP160D11 6,273,620 (23,042 cells) and RGCPF 1,744,792 (4,375 cells): 134 and 243 to 255 KiB a cell. RGCPL30's 287,047 cells
then need about 37 and 70 GiB, and 1.2 for the rest of the runner. A peak read with swap in use is too high by up to the runner's memory, because pages in both are counted
twice: RGCPL60 in double precision shows 28,893,824 KiB and needs about 20 million. RGCPL30 gets 64 GiB of swap and 51 of files, 115 of the 118 to 121 that are free. Its time in double
precision is not known: 2 to 3 hours by RGCPVRH's pace. RG40 in double precision needs 53 GiB of files and 75 to 78 of memory; both together do not fit, so it is
refused before the start. Its single precision ran (52616580846, peak 44,059,504 KiB).

**Memory and disk of the others (derived, not measured).** RG60L used 20.7 to 21.4 GiB in FP32 and RG60 36.5 to 37.7 GiB in FP64 on 163,842 cells. Four times
the cells need 83 to 86 GiB in FP32 and about 150 GiB in FP64; RGL30 needs about 85 GiB in FP64. A runner has 13 GiB for the model and room for
76 GiB of swap. RG30 in FP32 and RGL30 in FP64 are therefore tests of the runner's capacity first: they may fail or be too slow. RG30 also has little disk
to spare. FP64 at 30 km stays refused: it needs a machine with 192 GB, and there is none now.
