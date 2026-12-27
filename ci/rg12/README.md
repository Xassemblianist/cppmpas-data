# RGRE12C: a real-data case on 12 cells

RG60's package (`mesoscale_reference`) with `config_dt` 1200 s and RGRE's `config_microp_re = true`: steps 0-10, 6 h, a restart from 03:20, on the 12 cells of the icosahedron, one rank. It is the smallest global mesh MPAS's mesh family has: the sizes
are 10 * 4^n + 2 (12, 42, 162, 642, 2562). **It has not run on GitHub yet.**

MPAS 8.4.2 asks for no smallest number of cells. A limited area cannot be this small: MPAS-Limited-Area puts 8 layers of boundary cells
around the region (`limited_area.py:15,105`), and MPAS's boundary code assumes 2 + 5 (`mpas_atm_boundaries.F:35-38`).

## The mesh file

1. `icosahedron.py grid`: the 12 cells with 5 edges of NCAR's x1.2562.static.nc are the corners of the icosahedron that mesh was refined
   from. Their Voronoi mesh on the unit sphere is written as a grid file (30 edges, 20 vertices, `dcEdge` 7054 km on the Earth).
2. Phase `operators`: MPAS's init_atmosphere, case 2 (Jablonowski-Williamson), reads the grid file, scales it to the Earth and computes
   `deriv_two`, `cell_gradient_coef_x`, `cell_gradient_coef_y` and the other mesh fields (`mpas_init_atm_cases.F:664-665`). Its atmosphere is not used.
3. `icosahedron.py static`: the static file, with those mesh fields and, for terrain, land use, soil and the orographic statistics, the values
   x1.2562.static.nc has at the same 12 cells. They are the statistics of 480-km cells, not of 7000-km ones. `defc_a` and `defc_b` are left out:
   no source file of MPAS 8.4.2 names them.

Then `init` (case 7, the GFS file of RG) and the model runs, as for RG480. `config_len_disp` is the mesh's `nominalMinDc`.

`icosahedron.py check x1.2562.static.nc` (needs scipy) builds NCAR's mesh from its cell centres: `dcEdge`, `dvEdge` and `areaCell`
agree to 3e-6 of their value and `weightsOnEdge` to 5e-7 (NCAR's file is in single precision).

## What it shows

The physics loops on fewer than 18 cells, with an option outside the suite's defaults. A forecast on 12 cells says nothing about weather.

Rehearsed on a workstation with MPAS 8.4.2 in FP64: the two trials are identical, and CPPMPAS 1.2.2 matches the forecast and the restart run in every variable.
MPAS's restart run does not equal its own unbroken forecast: with 1200 s the 30-minute radiation calls do not fall on the steps (with 1800 s the two are equal).
CPPMPAS 1.3.0 refuses the case twice: fewer than 18 cells with an option off the suite's defaults, and cells wider than 240 km.
