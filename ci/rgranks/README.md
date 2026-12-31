# Restart runs on other blocks than the forecast

Definitions: `RESTART_STEPS` and `RESTART_BLOCKS` in `ci/cases.py`. RGR5P12, RGR5P21, RGR5P41, RGR5P42 and RGR5P24 have not run yet. Each case is RG's mesh and init, 12 steps with a checkpoint, and a restart run from it to the end of the 12 steps.

| Case | Suite | config_dt, s | Checkpoint after step | Ranks before | Ranks after |
| --- | --- | --- | --- | --- | --- |
| RGR5P14 | `mesoscale_reference` | 600 | 5 | 1 | 4 |
| RGR5P12 | `mesoscale_reference` | 600 | 5 | 1 | 2 |
| RGR5P21 | `mesoscale_reference` | 600 | 5 | 2 | 1 |
| RGR5P41 | `mesoscale_reference` | 600 | 5 | 4 | 1 |
| RGR5P42 | `mesoscale_reference` | 600 | 5 | 4 | 2 |
| RGR5P24 | `mesoscale_reference` | 600 | 5 | 2 | 4 |
| RGCPR5P42 | `convection_permitting` | 600 | 5 | 4 | 2 |
| RGMETP4 | `mesoscale_reference` | 180 | 6 | 4 | 4, METIS's blocks |
| RGCPMETP4 | `convection_permitting` | 660 | 6 | 4 | 4, METIS's blocks |

The blocks are sectors of longitude (`rg_partition`) where the table does not say METIS. Step 5 of 600 s is between two calls of the radiation (every 30 minutes). A run that starts again counts its alarms from the checkpoint, so
its end is not the forecast's: `continuity.txt` records the differences.

`x1.10242.graph.info.part.4` is METIS 5.1.0's partition of the graph file in `x1.10242_static.tar.gz` (SHA-256 of `x1.10242.graph.info`: `9a7fe6833408b6170df0357efc497256d9755117711e93b160cc2016b592d6ef`):
`gpmetis x1.10242.graph.info 4` of Debian's `metis` 5.1.0.dfsg-7+b2, 663 edges cut. `METIS_PartGraphKway` with the default options gives the same file. It is kept here because the result depends on METIS's version.

The job fails if a run finds the blocks of another number of ranks, or if MPAS's log says another number (`check_blocks`). In the package the restart run's blocks are `x1.10242.graph.info.part.4.restart` or `....part.2`; `plan.json` has
`phase_ranks` and `restart_partition_file`. A run on one rank finds no blocks. `mpi_ranks` and `partition_file` are the forecast's, or the restart run's if the forecast is on one rank.

The owned cells of `rg_partition`'s blocks: 5121 and 5121 on 2 ranks (remainder 1 by 4), 2561, 2561, 2560 and 2560 on 4 (remainders 1, 1, 0, 0), 10242 on one rank (remainder 2).
