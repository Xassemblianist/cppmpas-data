# RGLF30, RGLF30I, RGLF15, RGLF15I and their RGCPLF* twins: limited areas around a five-sided cell (none has run)

A global icosahedral mesh has 12 five-sided cells. Each region here is a circle cut out of one of
NCAR's uniform meshes, with exactly one five-sided cell, in the interior. Definitions: `FIVE_MESHES` and `FIVE_SUMS` in `ci/cases.py`. `RG*` is
`mesoscale_reference`, `RGCP*` `convection_permitting`, on the same files.

| Cases | Parent, step | Five-sided cell | Cells (interior) | To the relaxation zone | To the specified zone | Edge lengths `dcEdge` | Why there |
| --- | --- | --- | --- | --- | --- | --- | --- |
| RGLF30, RGCPLF30 | x1.655362, 180 s | 26.565 N, 102.953 W, Mexico | 4,711 (3,237) | 33 rings, 842 km | 38 rings, 971 km | 22.8 to 31.4 km | unstable air: K index above 32 on 58 % of the area at 00 UTC |
| RGLF30I, RGCPLF30I | x1.655362, 180 s | the north pole | 4,704 (3,234) | 33 rings, 842 km | 38 rings, 971 km | 22.8 to 31.4 km | sea ice on 81 %; polar night, no shortwave |
| RGLF15, RGCPLF15 | x1.2621442, 90 s | 0 N, 58.283 E, Indian Ocean | 4,948 (3,457) | 34 rings, 415 km | 39 rings, 480 km | 11.0 to 15.2 km | K index above 32 everywhere; sunrise during the run |
| RGLF15I, RGCPLF15I | x1.2621442, 90 s | 58.283 S, 90 E | 4,956 (3,456) | 34 rings, 417 km | 39 rings, 480 km | 11.0 to 15.2 km | sea ice on 19 %; daylight |

The numbers of the mesh are read from the cut static files (`nEdgesOnCell`, `bdyMaskCell`, `cellsOnCell`, `dcEdge`); all other cells have six sides. The
weather is that of the first guess, 2026-10-12_00.

- **Latitudes on offer:** x1.655362 has its five-sided cells at 90, 26.565, -26.565 and -90 degrees; x1.2621442 is turned and has them at 0, 31.717 and
  58.283 degrees north and south.
- **From the parent:** coordinates, areas, the order of the neighbours, `meshDensity` 1 and `nominalMinDc` (30,000 and 15,000 m), from which the model takes
  `config_len_disp`, as in RGL.
- **Runs:** steps 0-10; 6 h with history every hour and a checkpoint at 3 h; a restart run from there to 6 h. Boundaries at 00 and 06 UTC. The restart run reads them from the forecast's start on (`check_boundaries`). One rank, two
  trials a job.
- **RGLF30IP4:** RGLF30I with every model run on 4 ranks, on the longitude sectors of `rg_partition` (1,176 cells each), which meet at the pole. The
  five-sided cell is rank 1's; its neighbours are on ranks 0, 1, 2, 2 and 3, so the transport's limiter and the mixing there use halo values from every
  rank. Its five edges are rank 1's, and every rank sends and receives edges (read from the cut static file).
- **Inputs:** the job takes the parent (`x1.655362_static.tar.gz`, 387 MB, or `x1.2621442_static.tar.gz`, 1.4 GB) from the release `inputs`, checks its
  SHA-256 and cuts it with the unmodified MPAS-Limited-Area tool; the cut files must have the SHA-256 in `ci/cases.py`. The archives hold the cut files, not
  the parents.
- **The centres on x1.2621442** are a few km beside the cell: with the centre exactly on 0 N, 58.283 E the tool's search for the nearest cell never ends,
  because two cells are equally near.
- **New Tiedtke at exactly 15,000 m:** MPAS takes its fine formula for `dx < 15000` only, so RGLF15 and RGLF15I run the coarse one. RGLT15 (14,835 to
  15,034 m) has cells on both sides.

## Expected minutes and archive size

Estimates for a job of two trials on the slower CPU, scaled by cells and steps from RGLT15 (61 and 69 min in FP64, 37 and 59 in FP32) and RGCPF10 (79 and 119,
77 and 84), with 10 to 20 minutes for the inputs and the two cuts. The time of a cut on a runner has not been measured.

| Cases | Minutes FP64 / FP32 | Archive GB FP64 / FP32 |
| --- | --- | --- |
| RGLF30, RGLF30I, RGLF30IP4 | 35 / 30 | 1.1 / 0.5 |
| RGLF15, RGLF15I | 50 / 45 | 1.1 / 0.5 |
| RGCPLF30, RGCPLF30I | 45 / 40 | 1.3 / 0.7 |
| RGCPLF15, RGCPLF15I | 60 / 55 | 1.3 / 0.7 |
