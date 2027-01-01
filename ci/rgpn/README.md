# References on other rank counts

`PARALLEL_CASES` of 2, 3, 8, 16, 32, 48 and 100 MPI ranks (`ci/cases.py` `RANK_CASES`, `SIZED_PARTITIONS`). What the number of
ranks changes in MPAS-Atmosphere 8.4.2 is the block of each rank: the local order of its elements, its halo lists, and
the number of columns its physics loops run over (`its..ite` = the owned cells), on which the vector and scalar parts of
the loops gfortran vectorises depend. There is no floating-point sum over the ranks. These cases choose the blocks for that.

| Case | One-rank case | Blocks |
| --- | --- | --- |
| RGNP3, RGNP8, RGCPNP3, RGCPNP8 | RGN / RGCPN | nearly equal sizes; the owned counts have every remainder by 4 |
| RGNP16, RGCPNP16 | RGN / RGCPN | 41, 42, 43, 44, 50, 59, 64, 77, 100, 131, 190, 333, 750, 1501, 2810 and 4007 cells |
| RGNP48, RGCPNP48 | RGN / RGCPN | one block of every size 1 .. 40, and eight of 1177 or 1178 |
| RGSNDP8 | RGSND | RGNP8's |
| RGKFP3, RGNMPP3, RGCFTP3, RGSFCP3, RGTDKP3, RGTHAP3, RGTHAGP3, RGREP3, RGCPREP3, RGSSTP3, RGOVP3, RGOFFP3, RGCPSSTP3, RGCPOVP3, RGCPOFFP3, RGCAMP3, RGOMLP3, RGIAUP3 | the configuration without P3 | 3415, 3414 and 3413 cells (remainders 3, 2 and 1 by 4), as RGNP3 |
| RGCPNP2 | RGCPN | 5123 and 5119 cells |
| RGLP8, RGLRP8 | RGL / RGLR | 5, 18, 43, 100, 333, 700, 1201 and 1221 cells of the limited-area mesh |
| RGLRP2 | RGLR | 1811 and 1810 cells |
| SCP48 | SC | one block of every size 1 .. 40, and eight of 3407 or 3408 |
| MWP100 | MW | 100 blocks of 16 cells |
| SCP16, MWP8, JWP16 | SC, MW, JW | NCAR's METIS partitions `graph.info.part.N` of the case archives |
| SCP32 | SC | the same: 16 blocks of 900 cells and 16 of 855; the supercell run of NCAR's tutorial (32 MPI tasks) |

RGN and RGCPN are RG24's and RGCP24's packages (`mesoscale_reference` and `convection_permitting` on x1.10242) with
steps 0-10, a 6 h forecast (history and diagnostics every 3 h, one restart at 03:10) and the restart phase from the 03:10
checkpoint to 06:00. The sized partitions come from `graph_partition` (deterministic greedy growth over the cell graph,
not METIS): connected blocks with irregular edges. The init, lbc and tables phases run on one rank, as in every
multi-rank case.
