# RGLSND, RGCPLSND, RGLSNDP4, RGCPLSNDP4: soundings on a limited area; RGLED, RGCPLED: the edge tendencies there

All on RGL's region (`ci/rgl/README.md`: 3,621 cells of 120 km around 40 N, 20 E, boundaries every 6 h).

## Soundings

RGL's package (RGCPL's: `convection_permitting`, with the tables phase) with `config_sounding_interval = '01:00:00'` and
`sounding_locations.txt` of this directory; phases `init`, `lbc` (00 and 06 UTC) and `forecast` (6 h, history every 3 h, one
checkpoint at 03:12). Seven files per station, 00:00 to 06:00.

| Station | Where |
| --- | --- |
| CENTRE, LONDON | inside the region |
| EDGE | RGSND's, on an edge between two cells |
| BORDER | next to a block border of both partitions |
| RELAX, EAST | in the relaxation zone (`bdyMaskCell` 3 and 5) |
| RIM | in a cell of the outermost row (7) |
| BOULDER | outside the region |

The nearest-cell search (`mpas_soundings.F:364-403`) walks over `cellsOnCell` and skips missing neighbours. On several ranks
each rank walks its own block and writes the station when the walk ends on a cell it owns (`:195-203`):

- For a station outside, a walk stops at one of several outer cells, by its start: BOULDER is written from another cell on one
  rank than on the sectors of RGLSNDP4. Other places outside the region end on owned cells of two ranks, which then open the same
  file with `status='replace'` (`:277`): MPAS has no defined result there, and no such station is in the file.
- RGLSNDP4 (`rg_partition`'s sectors; the last block has two parts, west and east of the region) writes no file for EAST: the
  walk of the rank that owns its cell ends in the halo of the other part (`SOUNDINGS_UNWRITTEN`).
- RGCPLSNDP4 reads METIS's blocks (`ci/rgcplp/rgl.graph.info.part.4`) and writes all eight.

## Edge tendencies

RGLR's and RGCPLR's runs (24 h with checkpoints at 09:00 and 18:00, the restart run from 09:00) with `rublten_Edge` and
`rucuten_Edge` in the history stream. An outer edge has one cell; for the missing one `tend_toEdges`
(`mpas_atmphys_todynamics.F:534-550`) reads element nCells + 1, which holds the registry's default 0 from the allocation
(`mpas_block_creator.F:1649-1713`) and which nothing writes.
