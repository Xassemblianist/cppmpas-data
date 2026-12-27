# RGCPT06P4, RGCPT03P4, RGCPVLP4, RGCPVLP8, RGLT15P3, RGLT15P4, RGLT15P16, RGLTVLP4, RGLTVLP3

The regional meshes with their tool's own `meshDensity` (`ci/rgcpt/README.md`) on several MPI ranks. Each case is its one-rank
case (the same package, inputs, init, lbc and tables phases, all on one rank) with every `atmosphere_model` run (steps,
forecast, restart) on the number of ranks after the P. Only the partition file is new. RGLTVL is RGCPVL's mesh, boundaries and
`config_dt` with `mesoscale_reference`; only its cases on several ranks are references.

## What depends on the ranks

MPAS computes two things from `meshDensity` in loops that gfortran vectorises, with libmvec's `pow` in the lanes and glibc's in the
cells left over at the end; the two differ in the last bit for some densities:

- `dx_p = config_len_disp / meshDensity**0.25` of New Tiedtke (`mpas_atmphys_driver_convection.F:838-841`), over a rank's owned
  cells in ascending order. The cells left over (`n % 2` in double, `n % 4` in single precision) are the owned ones with the largest IDs.
- `meshScalingRegionalCell` (`mpas_atm_core.F:1176-1178`), over a rank's owned and halo cells. The cells left over lie in the outer
  halo layer, and the relaxation zone reads owned cells only.

METIS's blocks happen to end in cells where both `pow` agree. So the other partitions were chosen by where a rank ends.

## The partitions

| File | Blocks | Owned cells by rank |
| --- | --- | --- |
| `rgcpt06.part.4` | METIS | 1127, 1111, 1088, 1116 |
| `rgcpt03.part.4` | METIS | 1101, 1082, 1065, 1068 |
| `rgcpvl.part.4` | METIS | 1426, 1448, 1452, 1417 |
| `rgcpvl.part.8` | one zone only on six ranks | 430 (interior), 1 (ring 7), 2304, 157 (relaxation zone), 7 (rings 6 and 7), 30 (relaxation zone), 2792, 22 (rings 6 and 7) |
| `rglt15.part.3` | grown (`graph_partition`) | 1518, 1474, 1383 |
| `rglt15.part.4` | ranges of cell IDs, but for four cells of rank 2's that rank 3 has | 1198, 419, 1661, 1097 |
| `rglt15m4.part.4` | `rglt15.part.4`, five cells moved (RGLT15M4, below) | 1196, 420, 1660, 1099 |
| `rglt15.part.16` | grown | 7, 18, 3, 465, 6, 5, 753, 2, 1, 553, 801, 43, 781, 99, 827, 11 |
| `rgltvl.part.4` | METIS, 176 cells moved | 1602, 1379, 1369, 1393 |
| `rgltvl.part.3` | METIS, 137 cells moved | 2105, 1887, 1751 |

METIS: `METIS_PartGraphKway` of METIS 5.1.0 (64-bit indices), default options, on the mesh's own `rgcpf.graph.info`.

Cells left over where the two `pow` give another scale factor of New Tiedtke, with convective rain in the one-rank reference
(`rainc` at 10:00 of RGLT15; of RGCPVL for RGLTVL):

| Case | Double | Single |
| --- | --- | --- |
| RGLT15P3 | none | 4226 |
| RGLT15P4 | none | 1198, 1617, 3282 |
| RGLT15P16 | none | 2, 4236 |
| RGLTVLP4 | 5510, 5695 | 5459, 5461 |
| RGLTVLP3 | 5497, 5639 | none |

RGLTVLP4's two cells of the double column turned out to have next to no convection with `mesoscale_reference` (0.000 and 0.048 mm by 10:00), so in double
precision it does not tell the two `pow` apart. RGLTVLP3's were chosen from its forecast: 7.00 and 9.36 mm.

In double precision both `pow` agree in every cell of the meshes of `project_hexes` (densities of 0.95 to 1). In RGCPVLP8 the last cells of
two blocks of the relaxation zone, 5681 (double) and 4238, 4239 (single), have a `meshScalingRegionalCell` whose relaxation
coefficients differ between the two: a scalar end at the owned cells instead of the halo's would show there.

## RGLT15M4: blocks of a multiple of 4 cells (has not run)

No partition of RGLT15 or RGLTVL above has a block that is a multiple of 4 cells. In single precision the loops over a rank's owned cells
take 4 at a time, so with `mesoscale_reference` none ever ended without cells left over. RGLT15M4 is RGLT15P4 with five cells moved
between neighbouring blocks (1145 and 1146 from rank 0 to 1, 1217 from 1 to 2, 3051 and 3052 from 2 to 3). Ranks 0, 1 and 2 then
hold 1196, 420 and 1660 cells, a multiple of 4; rank 3 has 1099, with 3 left over. The three blocks still end in 1198, 1617 and 3282,
where the scalar and the vector `pow` differ in single precision: a wrong scalar end shows there. As in RGLT15P4, every rank owns
edges that another needs, so the abort below is not expected.

It is needed in single precision only (`flavour` single, `-001` and `-002` on the two CPU vendors): in double precision even and odd
blocks have both run. It covers RGLT15's mesh and step. RGLTVL (48-241 km, 240 s) has the same gap and would need a run of its own.

## Partitions on which MPAS aborts

With the pure ID ranges (1198, 419, 1665, 1093) MPAS 8.4.2 stops in the first time step with `MPI_ERR_TRUNCATE` in `MPI_Waitany` (runs
51491963896, 51491985498). `mpas_halo_exch_group_full_halo_exch` returns when a rank has no neighbour to send to (`mpas_halo.F:625-628`), also when it
has one to receive from. An edge belongs to the rank of its first cell, the one with the lower ID, so the rank with the highest IDs owned
no edge that rank 2 needs in the group `dynamics:tend_u` (halo layer 1 only), but needed 446 edges of rank 2. The message
stayed unread and the next receive took it. The four cells give rank 3 edges to send.
JWIDR2 shows the same abort without physics, on NCAR's Jablonowski-Williamson archive: its 40,962 cells in two ranges of IDs.
