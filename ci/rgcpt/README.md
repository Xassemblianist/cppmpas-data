# RGCPT06, RGCPT03, RGLT15, RGLT05, RGCPVL: regional meshes whose `meshDensity` varies

A user's regional mesh of MPAS-Atmosphere comes from one of NCAR's two tools, and both write a `meshDensity` that is not 1:

- MPAS-Tools' `project_hexes` (`mesh_tools/hex_projection`) writes `meshDensity = (m / max m)**4`, m the map factor of the Lambert
  projection, and `nominalMinDc = min(dcEdge)`;
- MPAS-Limited-Area cuts a region out of a global mesh and copies its density.

With `config_h_ScaleWithMesh = true` (generated: left out, the Registry's default) the relaxation zone's coefficients are then
divided by `meshScalingRegionalCell` and `meshScalingRegionalEdge` other than 1, and each cell has its own
`dx = nominalMinDc / meshDensity**0.25` in the physics. RGCPF* (`ci/rgcpf/README.md`) set the density to 1.

| Case | Mesh | `config_physics_suite` | Cells (interior) | `meshDensity` | dx | `config_dt` |
| --- | --- | --- | --- | --- | --- | --- |
| RGCPT06 | `project_hexes`, 6.055 km, parallels 17 and 27 N | `convection_permitting` | 4442 (2832) | 0.978 to 1 | 6035 to 6069 m | 36 s |
| RGCPT03 | `project_hexes`, 3 km, parallels 30 and 60 N | `convection_permitting` | 4316 (2727) | 0.950 to 1 | 2756 to 2791 m | 15 s |
| RGLT15 | `project_hexes`, 15 km, parallels 18 and 26 N | `mesoscale_reference` | 4375 (2779) | 0.948 to 1 | 14835 to 15034 m | 90 s |
| RGLT05 | `project_hexes`, 5 km, parallels 17 and 27 N | `mesoscale_reference` | 4316 (2727) | 0.982 to 1 | 4987 to 5009 m | 30 s |
| RGCPVL | MPAS-Limited-Area, a circle of 2500 km around 10 N, 40 E out of x5.30210 | `convection_permitting` | 5743 (4340) | 0.0016 to 0.9964 | 48 to 240 km | 240 s |

- RGCPT06 straddles two thresholds of Grell-Freitas: the cap of the updraft area at 0.7 below 6051 m, and the stop of saturated
  ascent where `(1 - frh)**2 < 0.091`, below 6059 m. 811 interior cells lie between the two, 1042 below, 979 above.
- RGCPT03 is what a user who asks for 3 km gets with the parallels 30 and 60 N at 17 N.
- RGLT15 straddles New Tiedtke's 15 km (its scale factor for finer cells); 1827 of the interior cells are below.
- RGLT05 straddles 5 km, where the revised MM5 surface layer's subgrid wind `0.32 * max(dx / 5000 - 1, 0)**0.33` ends; every cell takes
  New Tiedtke's scale factor.
- The cell counts have the remainders 2, 0, 3, 0 and 3 modulo 4 (the vector loops' scalar ends).
- In the last cell, a scalar cell after the vector loop of `meshScalingRegionalCell`, glibc's scalar and vector `pow(meshDensity,
  0.25)` differ: in double precision in RGCPVL, in single precision in RGLT15 (its third scalar cell).

`ci/rgcpf/make_mesh.py` makes the meshes in every trial from the pinned archives and checks them against `ci/rgcpf/mesh.sha256`.
The files of `project_hexes` are the tool's but for the entries it never sets (the unused columns of the connectivity and the kite
areas of missing cells, `ci/rgcpf/README.md`), which become 0. RGCPVL's grid file is the output of `create_region` on
`x5.30210.grid.nc`, unchanged.

Namelists, streams and phases are RGCPF's (`ci/rgcpf`), with `config_len_disp` left out as in MPAS's generated namelist, so that
the model takes `nominalMinDc`, and `mesoscale_reference` (no `tables` phase) in RGLT15 and RGLT05. Every forecast is 12 h (RGCPT03: 6 h) from
2026-10-12 00 UTC with hourly output, and the restart run starts from the checkpoint at 05:00 (02:30).
