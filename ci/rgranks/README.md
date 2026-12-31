# Restart runs on other blocks than the forecast

Definitions: `RESTART_STEPS` and `RESTART_BLOCKS` in `ci/cases.py`. Only RGR5P14, RGCPR5P42, RGMETP4 and RGCPMETP4 have run. Each case is RG's mesh and init, 12 steps with a checkpoint, and a restart run from it to the end of the 12 steps.

| Case | Suite | config_dt, s | Checkpoint after step | Ranks before | Ranks after |
| --- | --- | --- | --- | --- | --- |
| RGR5P14 | `mesoscale_reference` | 600 | 5 | 1 | 4 |
| RGR5P12 | `mesoscale_reference` | 600 | 5 | 1 | 2 |
| RGR5P21 | `mesoscale_reference` | 600 | 5 | 2 | 1 |
| RGR5P41 | `mesoscale_reference` | 600 | 5 | 4 | 1 |
| RGR5P42 | `mesoscale_reference` | 600 | 5 | 4 | 2 |
| RGR5P24 | `mesoscale_reference` | 600 | 5 | 2 | 4 |
| RGCPR5P42 | `convection_permitting` | 600 | 5 | 4 | 2 |
| RGCPR5P14, RGCPR5P41 | `convection_permitting` | 600 | 5 | 1, 4 | 4, 1 |
| RGLR5P14, RGLR5P41 | `mesoscale_reference`, limited area | 720 | 5 | 1, 4 | 4, 1 |
| RGBLKP4 | `mesoscale_reference` | 600 | 5 | 4 | 4, METIS's blocks with cells moved |
| RGCPBLKP4 | `convection_permitting` | 600 | 5 | 4 | 4, the same blocks |
| RGBLKP2 | `mesoscale_reference` | 600 | 5 | 2 | 2, the same blocks in pairs |
| RGLRBLKP4 | `mesoscale_reference`, limited area | 720 | 5 | 4 | 4, METIS's blocks with cells moved |
| RGMETP4 | `mesoscale_reference` | 180 | 6 | 4 | 4, METIS's blocks |
| RGCPMETP4 | `convection_permitting` | 660 | 6 | 4 | 4, METIS's blocks |

The option sets that have a reference on 4 ranks (`RESTART_SETS`), each at the `config_dt` of its own namelist, from 1 rank to 4 (`P14`) and from 4 to 1 (`P41`). None has run.

| Cases | config_dt, s | Steps | Checkpoint after step |
| --- | --- | --- | --- |
| RGKFR6, RGNMPR6, RGCFTR6, RGSFCR6, RGTDKR6, RGTHAR6, RGTHAGR6, RGRER6, RGOVR6, RGOFFR6, RGCPOVR6, RGCPOFFR6 | 720 | 12 | 6 |
| RGCAMR5, RGOMLR5, RGIAUR5, RGCPRER5 | 600 | 12 | 5 |
| RGSSTR30, RGCPSSTR30 | 720 | 36 | 30 (06:00): the restart run reads the surface stream's second record |

RGKFR6's forecast also writes `nca` every hour, and the job fails without active convection. RGIAUR5 lies inside the 6 h window of the increments, checkpoint included.

The blocks are sectors of longitude (`rg_partition`) where the table does not say METIS. Step 5 of 600 s is between two calls of the radiation (every 30 minutes). A run that starts again counts its alarms from the checkpoint, so
its end is not the forecast's: `continuity.txt` records the differences.

`x1.10242.graph.info.part.4` is METIS 5.1.0's partition of the graph file in `x1.10242_static.tar.gz` (SHA-256 of `x1.10242.graph.info`: `9a7fe6833408b6170df0357efc497256d9755117711e93b160cc2016b592d6ef`):
`gpmetis x1.10242.graph.info 4` of Debian's `metis` 5.1.0.dfsg-7+b2, 663 edges cut. `METIS_PartGraphKway` with the default options gives the same file. It is kept here because the result depends on METIS's version.

The job fails if a run finds the blocks of another number of ranks, or if MPAS's log says another number (`check_blocks`). In the package the restart run's blocks are `x1.10242.graph.info.part.4.restart` or `....part.2`; `plan.json` has
`phase_ranks` and `restart_partition_file`. A run on one rank finds no blocks. `mpi_ranks` and `partition_file` are the forecast's, or the restart run's if the forecast is on one rank.

The owned cells of `rg_partition`'s blocks: 5121 and 5121 on 2 ranks (remainder 1 by 4), 2561, 2561, 2560 and 2560 on 4 (remainders 1, 1, 0, 0), 10242 on one rank (remainder 2).

The `.moved` files are METIS's blocks with one or two cells given to a neighbouring block. The last columns of a rank's vector loops go through the scalar functions, so the remainder of a block's size by 4 matters; METIS's blocks on x1.10242 (2568, 2566,
2559, 2549) leave 0, 2, 3 and 1. The moved ones leave what the sectors leave: 2565, 2549, 2568 and 2560 cells (cell 383 moved from block 0 to 3), 5117 and 5125 (the four in pairs), and 886, 901, 933 and 901 on the limited area's 3621 cells
(from `ci/rgcplp/rgl.graph.info.part.4`). Each block is one connected piece. The limited area is RGL's with the boundaries of 00 and 06 UTC.

MWR5P12, MWR5P14, MWR5P21, MWR5P41, MWR5P24, MWR5P42 (`IDEAL_RESTARTS`): the mountain wave, 10 steps of 6 s, checkpoint after step 5, from the first number of ranks to the second. SCR5P41: the supercell, 300 steps of 3 s, checkpoint after step 200, from 4 ranks to one; cloud
water must be there at the end. The blocks are the ones in NCAR's archives; no physics suite.
