# RGCPLP4, RGCPLP8, RGCPLRP4, RGCPLRP8, RGCPF10P4, RGCPF06P3, RGCPF06P4, RGCPF06P16, RGCPF03P4, RGCPF03P8

`convection_permitting` on a limited area on several MPI ranks. Each case is its one-rank case (`ci/rgcpl/README.md`,
`ci/rgcpf/README.md`: the same package, inputs, init, lbc and tables phases, all on one rank) with every
`atmosphere_model` run (steps, forecast, restart) on the number of ranks after the P. Only the partition file is new.

## METIS partitions

The P3, P4 and P16 cases read METIS's blocks of the mesh's own graph file (`rgl.graph.info`; `rgcpf.graph.info`, the same
file for every RGCPF* mesh). They are kept here as files because METIS's result depends on its version:
`METIS_PartGraphKway` of METIS 5.1.0 (64-bit indices) with `METIS_SetDefaultOptions`, the defaults `gpmetis` uses, no
weights.

| File | Owned cells by rank | Remainders by 4 |
| --- | --- | --- |
| `rgl.graph.info.part.4` | 888, 900, 932, 901 | 0, 0, 0, 1 |
| `rgcpf.graph.info.part.3` | 1478, 1456, 1441 | 2, 0, 1 |
| `rgcpf.graph.info.part.4` | 1089, 1120, 1080, 1086 | 1, 0, 0, 2 |
| `rgcpf.graph.info.part.16` | 265 to 281; ranks 2, 11 and 15 own interior cells only | 0 to 3 |

## Zoned partitions

The P8 cases have blocks that a graph partitioner does not make (`graph_partition` with `ZONED_PARTITIONS`): each rank's
cells lie in a range of `bdyMaskCell` (0 interior, 1 to 5 relaxation zone, 6 and 7 specified zone).

| Rank | Cells of | Owned cells, RGL's mesh | Owned cells, RGCPF03's mesh |
| --- | --- | --- | --- |
| 0 | the interior only | 301 | 415 |
| 1 | the outermost ring only (7) | 1 | 1 |
| 2 | any zone | 1475 | 1980 |
| 3 | the relaxation zone only | 58 | 58 |
| 4 | the specified zone only | 7 | 7 |
| 5 | the relaxation zone only | 2 | 2 |
| 6 | any zone | 1755 | 1890 |
| 7 | the specified zone only | 22 | 22 |
