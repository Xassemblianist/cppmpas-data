# RG60, RG60L, RG60H, RGCP60, RGCP60H: the RG case on the 60-km quasi-uniform mesh x1.163842

RG60 and RG60L are RG's recipe (`ci/rg/README.md`) on NCAR's 60-km quasi-uniform mesh (163842 cells, 491520 edges,
327680 vertices), with the same GFS first-guess file (`rg-gfs-20261012T00.wps`, 2026-10-12 00 UTC) and the same
`mesoscale_reference` physics suite.

- RG60, like RG: steps 0-10 with the bisection and initdump streams, then a 2 h forecast with hourly history and one
  restart one step after 1 h.
- RG60L: a longer forecast (`ci/cases.py` `LONG_CASES`), history and diag every 3 h, one restart one step after the
  midpoint. It has no steps phase (`NO_STEPS_CASES`): RG60 has the bisection files, and leaving them out lets both
  trials' forecasts fit in one runner job.
- RG60H: RG60L's first 16 steps, to 01:36, for a runner on which RG60L's two trials do not fit in one job. Its history is at
  00:00 only and its checkpoint is at the time of RG60L's, so the two files can be compared with RG60L's of the same times;
  only `config_run_duration` differs.
- RGCP60, RGCP60H: RG60L and RG60H with `config_physics_suite = 'convection_permitting'` (`CP_NAMELIST`) and the phase `tables`. See
  the last section. **They have not run yet.**

## Inputs

- `x1.163842_static.tar.gz`, NCAR's archive (`x1.163842.static.nc`, `x1.163842.graph.info`), from the `inputs`
  release, pinned in `ci/upstream.tsv` and `ci/upstream.sha256`. Like `x1.10242.static.nc`, the static file already
  holds the subgrid-orography fields `var2d`, `con`, `oa1`-`oa4`, `ol1`-`ol4`, and its `nominalMinDc` is 60000 m.
- `rg-gfs-20261012T00.wps`, RG's first-guess file.

## Changes from ci/rg

The files here are ci/rg's, with these changes only:

- Every `x1.10242` file name in the streams and in `config_block_decomp_file_prefix` is `x1.163842` (unused on one
  rank).
- `namelist.atmosphere`: `config_dt = 360.0` (RG: 600.0) and `config_len_disp = 60000.0` (RG: 240000.0).
  The time step follows NCAR's rule of thumb, "roughly six times the minimum grid distance in km" (MPAS tutorial,
  regional exercise, which uses `config_dt = 360.0` on a subset of this mesh); the length scale is the mesh's grid
  distance, which is also the static file's `nominalMinDc`. 360 s divides the 30-min radiation interval (5 steps),
  the 1-h history interval of RG60 and the 3-h one of RG60L.

`ci/cases.py` changes only `config_run_duration` and the stream intervals, as for RG.

## Memory and time

One-rank `atmosphere_model` on this mesh needs more than the 16 GB of a standard GitHub runner: the first attempt
(run 46066643405, Intel Xeon 6975P-C, MemTotal 16078396 kB, no swap) was killed by the kernel at a peak resident set
of 15251176 KiB, 8 s into the steps run, before its first time step (`init_atmosphere_model` peaked at 6404936 KiB).
`ci/host.sh` therefore adds a swap file (`ci/cases.py` `SWAP_GIB`, 40 GiB) on the runner disk for RG60, RG60L, RGVR
and RGVRL, caps the container's memory 3 GiB below the runner's so that the model's pages, not the runner agent's,
go to swap (without the cap the runner lost contact with GitHub: runs 46070002759, 46070005979), and prints the
peak of used memory plus swap. Swap moves pages, not values: the run is the same one-rank run.

With the swap file, RG60's two trials ran in run 46076631636 (Intel Xeon 6975P-C, 4 CPUs) and matched in all 18
NetCDF files:

| Phase | Trial A | Trial B | Peak resident set |
| --- | --- | --- | --- |
| init | 53.1 s | 54.7 s | 6405040 KiB |
| steps (10 steps) | 1999.7 s | 2157.0 s | 12929188 KiB |
| forecast (2 h, 20 steps) | 4210.4 s | 4051.6 s | 12916172 KiB |

Used memory plus swap peaked at 39102264 KiB (14872336 KiB of memory, 24229928 KiB of swap). About 200 s per step,
paging included, sets RG60L's length: a 3 h forecast (30 steps, about 6300 s per trial) is the longest whose two
trials and packing fit in the job's 355-min limit with room for a slower runner; 6 h would need about 7 h.

## RGCP60 and RGCP60H: the same mesh with `convection_permitting`

The largest global mesh that ran this suite is x1.40962 (RGCP120). A suite is a choice of its own, so RG60L shows nothing of it at 60 km.

| Precision | Intel | AMD |
| --- | --- | --- |
| double | RGCP60 (30 steps) | RGCP60H (16 steps) |
| single | RGCP60 | RGCP60 |

The double-precision pair is RG60L's: on AMD RG60H's two trials took 5955 and 5742 s for 16 steps (run 51907439527), so 30 steps do not fit
in the job twice. The files of 00:00 and the checkpoint of 01:36 are then compared: `refcompare` with `map` = `RGCP60H=RGCP60`. That job ends
as failed, because RGCP60 has files of 03:00 that RGCP60H has not and `config_run_duration` differs; its log must show `VALUES-SAME` for every file and
no other difference. RG60L's times and memory (single: 2600 s a trial, 21.7 GiB) are for the other suite: this
one costs more a step, how much was not measured at this size. Swap: 44 GiB. The watchdog of `ci/ref.py` stops a run that cannot end in time; then
RGCP60H is the case for that vendor too.

**One trial a job since 28 December 2026.** In double the first trial took 10,937 s of forecast on Intel and the second was stopped by the watchdog
(run 52252282698). RGCP60 now runs once a job, on one runner of each CPU vendor, all 30 steps on both; `refcompare` without `map` takes the place of the
second trial. The two single-precision releases of the same day have two trials each. RGCP60H's AMD release (16 steps) stays as a further run.

## RG60LP2, RGCP60P2, RG480S15P4, RGCP480S15P4: several ranks (not run yet)

RG60L and RGCP60 on 2 ranks (81921 cells each; the largest block that ran is RG30P48's 13654), and `ci/rg12`'s RG480S15 and RGCP480S15 (15 s) on 4 ranks
of 640 and 641 cells. The shortest step `mesoscale_reference` has run on several ranks is RGLT15P4's 90 s. Same inputs and lengths as their one-rank cases.
