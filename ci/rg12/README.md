# Real-data cases on 642, 252, 162, 92, 42 and 12 cells, and other steps at 480 km

RG60's package (`ci/rg60`) on the coarse end of MPAS's icosahedral meshes. **None has run on GitHub yet.** Definitions: `COARSE_CASES` in `ci/cases.py`.

| Cells, nominalMinDc | `mesoscale_reference` | `convection_permitting` | `config_dt` |
| --- | --- | --- | --- |
| 2562 (NCAR's x1.2562), 480 km | RG480S15, RG480S1200 | RGCP480S15, RGCP480S1200 | 15 s, 1200 s; 1800 s: RG480, RGCP480 (`ci/ulift`) |
| 642, 838 km | RG642 | RGCP642 | 1800 s |
| 252, 1265 km | RG252S15, RG252 | RGCP252S15, RGCP252 | 15 s, 1800 s |
| 162, 1718 km | RG162 | RGCP162 | 1800 s |
| 92, 2233 km | RG92 | RGCP92 | 1800 s |
| 42, 3527 km | RG42S15, RG42 | RGCP42S15, RGCP42 | 15 s, 1800 s |
| 12, 7054 km | RG12S15, RG12S300, RG12 | RGCP12S15, RGCP12S300, RGCP12 | 15 s, 300 s, 1800 s |
| 12 | RGRE12C: `config_microp_re = true` | | 1200 s |

Between NCAR's meshes (`BETWEEN_MESHES`; 12 steps, states after steps 1, 2 and 10, no restart run, the surface of x1.10242's nearest cells):

| Cells | Case | `config_dt`, `config_len_disp` | Mesh |
| --- | --- | --- | --- |
| 4002 | RG384 | 600 s, 384 km | the icosahedron's edges cut into 20 parts |
| 368642 | RG40 | 240 s, 40 km | into 192 parts; one trial a job, 76 GiB of swap; the states that are not kept are deleted while the model runs (`drop_states`) |
| 23042 | RGCP160D11 | 660 s, 160 km | into 48 parts |
| 10243 | RGN10243 | 480 s, 240 km | into 32 parts and one cell more; the 283 cells around it moved to the centres of their areas (`x1.10243.points`): 15 cells with 5, 3 with 7 neighbours; 181 to 283 km between cells; the number of cells leaves 3 when divided by 4 |

The others: one rank, both precisions, each with steps 0-10, a forecast and a restart run:

| `config_dt` | Forecast | Restart run |
| --- | --- | --- |
| 15 s | 1 h, 240 steps; the second radiation call is in step 121 | from 00:25, 140 steps |
| 300 s | 6 h, 72 steps, radiation in every sixth | from 03:05, 35 steps |
| 1200 s | 6 h, 18 steps | from 03:20, 8 steps |
| 1800 s | 6 h, 12 steps, radiation in every one | from 03:30, 5 steps |

**12 cells at 15 s: the flow is not physical.** MPAS runs to the end with finite numbers, so RG12S15 and RGCP12S15 are references like the others, but the run is not stable. The largest |u|, in m/s, with MPAS in FP64 on a workstation:

| Cells, `config_dt` | `mesoscale_reference` | `convection_permitting` |
| --- | --- | --- |
| 12, 15 s | 84 after 30 min, up to 512 within 1 h | 84 after 30 min, up to 439 within 1 h |
| 12, 60 s | below 80 for 4 h | 141 after 2 h, 402 after 4 h |
| 12, 120 s | below 80 for 6 h | 71 after 3 h, 193 after 6 h |
| 12, 300 s and 600 s | below 80 for 12 h | below 80 for 12 h |
| 12, 1200 s and 1800 s | below 80 for 24 h | below 80 for 24 h |
| 42, 162, 642; 15 s | below 100 for 1 h | below 100 for 1 h |

300 s is the shortest step tried on 12 cells that is stable with both suites, so there are cases with it as well. 252 and 92 cells were not in this table's runs.

MPAS 8.4.2 asks for no smallest number of cells. A limited area cannot be this small: MPAS-Limited-Area puts 8 layers of boundary cells
around the region (`limited_area.py:15,105`), and MPAS's boundary code assumes 2 + 5 (`mpas_atm_boundaries.F:35-38`).

## The mesh files

NCAR's coarsest mesh in `ci/upstream.tsv` is x1.2562. It numbers its cells by refinement: its first 12, 42, 162 and 642 cells form the coarser icosahedral meshes, so
every cell of these is one of NCAR's. 252 and 92 cells are no such part of it: they are the icosahedron of its first 12 cells with every edge cut into 5 and 3 parts.

1. `icosahedron.py grid STATIC GRID CELLS`: the first CELLS cells of x1.2562.static.nc are the cell centres; for 252 and 92 the 12 corners, the points on the edges
   and those in the faces, equally spaced on the flat triangles and projected on the sphere. Their Voronoi mesh on the unit sphere is
   written as a grid file. It stops unless the mesh is closed, with 12 cells of 5 edges and the others of 6.
2. Phase `operators`: MPAS's init_atmosphere, case 2 (Jablonowski-Williamson), reads the grid file, scales it to the Earth and computes
   `deriv_two`, `cell_gradient_coef_x`, `cell_gradient_coef_y` and the other mesh fields (`mpas_init_atm_cases.F:664-665`). Its atmosphere is not used.
3. `icosahedron.py static`: the static file, with those mesh fields and, for terrain, land use, soil and the orographic statistics, the values
   x1.2562.static.nc has at the same cells, or for 252 and 92 cells at the nearest ones (at most 238 and 280 km away). They are the statistics of 480-km cells, not of larger ones. `defc_a` and `defc_b` are left out:
   no source file of MPAS 8.4.2 names them.

Then `init` (case 7, the GFS file of RG) and the model runs, as for RG480. `config_len_disp` is the mesh's `nominalMinDc`, its smallest `dcEdge`.
The jobs make all of this from the pinned x1.2562_static.tar.gz; nothing is uploaded.

`icosahedron.py check x1.2562.static.nc` builds NCAR's own mesh from its cell centres: `dcEdge`, `dvEdge` and `areaCell`
agree to 3e-6 of their value and `weightsOnEdge` to 5e-7 (NCAR's file is in single precision).

**252 and 92 cells** have no file of NCAR's to compare with. Checked instead (`ci/test_scripts.py`, and on the real grid files): closed, 12 cells of 5 edges and the others
of 6; the cells and the triangles each cover the sphere to 1e-11; every vertex lies inside its triangle (smallest kite 0.31 of it); the tangential weights are
antisymmetric to 1e-14, as energy conservation asks. Largest to smallest `dcEdge`: 1.32 and 1.19 (1.21 on 642 cells). The tangential wind rebuilt from a solid rotation
is off by at most 0.07 and 0.14 of its largest speed; 0.22, 0.07, 0.04 and 0.02 on 12, 42, 162 and 642 cells, so they fit into that row.

numpy takes other sines and tangents on a CPU with AVX-512. `cases.py` switches them off for this script, so that the runners write the same mesh file.

## What the runs show, and what they do not

- **Vector remainders of the cells.** Icosahedral meshes made by cutting each edge into m parts have 10 m^2 + 2 cells. FP32 loops have four lanes: the
  remainder by 4 is 2 for every even m (42, 162, 642, 2562, 10242, and NCAR's others) and **0 for odd m**: 12, and 92, 252, 492, ... FP64 loops have two lanes, remainder always 0.
  252 and 92 cells are here for the remainder 0 on a whole mesh of 18 or more cells in FP32. Before them such counts had run only as blocks of
  RGNP3 to RGNP48 and RGCPNP2 to RGCPNP48 with the suites' defaults.
- **Fewer than 18 cells**: one loop of `mpas_to_physics` has another form there. Only 12 is below 18.
- **Steps**: no case has 92, 162 or 642 cells with another step than 1800 s, or 1200 s on fewer than 2562 cells with the suites' own options
  (RGRE12C has one other).
- **Cell size**: a search of CPPMPAS's port of the physics for comparisons with the cell size found none above 240 km, so 480 to 7054 km take the same paths.
- A forecast on these meshes says nothing about weather.
