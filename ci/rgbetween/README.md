# Runs between two references

Definitions: `NEW_STEPS` (one rank) and `BETWEEN_RANKS` (several ranks) in `ci/cases.py`. Each case lies between two references of the same set-up: in `config_dt`, or in the
number of ranks and the sizes of their blocks. None has run.

## Steps, one rank

Form as in `ci/rgstep/README.md`: one forecast without a restart, 12 steps unless the table says otherwise.

| Case | Base | `config_dt` (s) | Steps | Between |
| --- | --- | --- | --- | --- |
| RGD12, RGCPD12 | RGN, RGCPN | 720 | 12 | 600 and 1200 |
| RGCPD15 | RGCPN | 900 | 12 | 600 and 1200 |
| RGKFD15 | RGKF | 900 | 12 | 720 and 1200; `nca` every 30 minutes, and the job fails without active convection |
| RGSSTD11 | RGSST | 660 | 36 | 595 and 720; the surface file has 00 and 06 UTC, and the second is read in the 34th step, the first that starts at or after 06:00 |
| RGCPTHAD30 | RGCPTHA | 30 | 62 | 15 and 60 |
| RGCPTHAD12 | RGCPTHA | 720 | 12 | 600 and 1200: 8 calls of the Thompson scheme a step |
| RG120D10 | RG120 | 600 | 12 | 480 and 720 |
| RG480S600, RGCP480S600 | RG480, RGCP480 | 600 | 12 | 15 and 1200 |
| RGCP480S130 | RGCP480 | 130 | 60 | the Thompson scheme's branch `dt > 120` (`module_mp_thompson.F:2558`) on x1.2562: steps of 121 to 134 s alone have one call longer than 120 s. The state of every step stays, and the job fails if the branch had no cell to work in (`WARM_CASES`) |

## Ranks and blocks

The phases are the base's. `graph_partition` grows the blocks; RGD12P4, RGCPD12P4 and RG60LP4 have
`rg_partition`'s longitude sectors: the partition of RGP4 and RGCPP4, and RG60LP2's rule on 4 ranks.

| Case | Base | Owned cells of the ranks | Remainders by 4 |
| --- | --- | --- | --- |
| RGD12P4, RGCPD12P4 | RGD12, RGCPD12 | 2561 (2), 2560 (2) | 0 1 |
| RGNP6, RGCPNP6 | RGN, RGCPN | 41, 1546, 1547, 1549, 1551, 4008 | 0 1 2 3 |
| RGNP12, RGCPNP12, RGIVP12, RGCPIVP12 | RGN, RGCPN, RGIV, RGCPIV | 41, 617 (2), 618 (2), 619 (2), 620, 621, 622, 623, 4007 | 0 1 2 3 |
| RGNP32, RGCPNP32 | RGN, RGCPN | 1, 208 (24), 207 (6), 4007 | 0 1 3 |
| RGV48RP3, RGCPV48P3 | RGV48R, RGCPV48 | 7552, 7553, 15105 | 0 1 |
| RGV48RP6, RGCPV48P6 | RGV48R, RGCPV48 | 3762, 4720, 4721, 4723, 4731, 7553 | 0 1 2 3 |
| RGLP3, RGCPLP3 | RGL, RGCPL | 905 (2), 1811 | 1 3 |
| RGLP6 | RGL | 5, 598, 599 (3), 1221 | 1 2 3 |
| RGCPLP6 | RGCPL | 1, 466 (3), 467, 1755 | 1 2 3 |
| RGCPF03P6 | RGCPF03 | 1, 598 (2), 599 (2), 1980 | 0 1 2 3 |
| RGCPF06P10 | RGCPF06 | 265, 373 (2), 374 (6), 1120 | 0 1 2 |
| RGLT15B4 | RGLT15 | 419, 1147, 1148, 1661 | 0 1 3 |
| RGLT15P10 | RGLT15 | 1, 336, 339 (6), 343, 1661 | 0 1 3 |
| RGCPVLP6 | RGCPVL | 1, 737 (2), 738 (2), 2792 | 0 1 2 |
| RG60LP4 | RG60L | 40961 (2), 40960 (2) | 0 1 |

3762 is the smallest block of NCAR's METIS partition of x5.30210 for 8 ranks, which RGV48RP8 and RGCPV48P8 read.

**Partitions on which MPAS aborts.** `mpas_halo_exch_group_full_halo_exch` returns when a rank has no neighbour to send to (`mpas_halo.F:625-628`), also when it has one to receive from
(`ci/rgltp/README.md`). For each partition above the owners of the cells, edges and vertices of both halo layers were worked out from the mesh, an edge or a vertex belonging to its first cell's rank:
no rank receives without sending. The same calculation finds the rank on which MPAS stopped with RGLT15's ranges of cell IDs (1198, 419, 1665, 1093).
Most blocks are connected. The largest block of RGLP3, RGLP6 and RGCPVLP6 has two pieces, RGLT15P10's three, and RGCPF06P10's last two (374 and 1120 cells) have two and four.

**Checks.** `ci/test_scripts.py` `test_new_steps`, `test_between_ranks`.
