# The ends of the suites' ranges that no run had reached (none of these cases has run)

Definitions: `END_CASES` and `FINE_CASES` in `ci/cases.py`. `<suite>` is `RG` (`mesoscale_reference`) or `RGCP` (`convection_permitting`). Two trials a
job, both precisions.

| Cases | Mesh | `config_dt` | End |
| --- | --- | --- | --- |
| `<suite>LS`, `<suite>LSS15`, each also `P4` | a circle of 1,200 km cut from x1.10242: 515 cells of 240 km, 109 of them in the interior | 720 s, 15 s | uniform limited area: fewest cells, largest cells, shortest and longest step; one and 4 ranks |
| `<suite>120R`, also `P2` and `P4` | x1.40962, 120 km | 720 s | a restart at 40,962 cells; the most cells on 2 and 4 GPUs of `convection_permitting` and of FP32, 20,481 and 10,241 on each |
| RGL60P2, RGCPL60P2 | RGL60's 74,554 cells on ranks of 74,553 and 1 | 360 s | the largest limited area on several ranks, the largest block |
| RGLT0375P4 | RGLT0375's 4,375 cells of 3.75 km, `rgcplp`'s 4 METIS blocks | 20 s | `mesoscale_reference` on fine cells on several ranks |
| RGCPF0276 | 4,375 cells of 2,756 m, `meshDensity` 1 | 15 s | `convection_permitting`: smallest cells and shortest step of a uniform limited area |
| `<suite>V48S15`, `<suite>V48S720` | x5.30210 (240-48 km) | 15 s, 720 s | global mesh with another `meshDensity`: the step |
| `<suite>VS`, `<suite>VSS15`, each also `P4` | x1.10242 stretched (below) | 720 s, 15 s | the same with fewer cells; one and 4 ranks |
| RGLTC, RGCPTC, RGLTCS15, RGCPTCS15 | a circle of 1,300 km cut from x5.30210 at 10 N, 90 E: 568 cells of 169 to 269 km | 720 s, 15 s | limited area with another `meshDensity`: fewest cells, shortest and longest step |
| RGLTW, RGCPTW | a circle of 9,000 km cut from x5.30210 at 10 N, 40 E: 24,773 cells of 39 to 285 km | 240 s | the same with more cells |

- **Runs:** steps 0-10, a forecast and a restart run: 720 s: 6 h, restarted at 3 h; 15 s: 1 h, restarted after 25 minutes, so that the second radiation call (step 121) is
  in both; RGLTW and RGCPTW: 2 h, restarted at 1 h. x5.30210: steps 0-10 and one forecast with the checkpoint at its end: 140 steps of 15 s, 12 of 720 s;
  their static file is that of RGV48's first release (`ci/rgmesh/README.md`).
- **x5.30210 at 720 s may not be stable:** that is 15 s per km of its smallest cells; MPAS recommends 6. If MPAS stops or ends in NaN, there is no reference,
  and the step has to be limited on this mesh.
- **The stretched mesh** (`icosahedron.py grid ... 1.1`): the cells of x1.10242 after a conformal map of the sphere that shrinks the south and widens the
  north, 182 to 279 km. The map keeps circles, so the triangles stay the same. `meshDensity` is (smallest scale / scale)^4, from 0.467 to 1: the spacing
  times the fourth root of the density varies by 1.8 % (standard deviation), as against 5.8 % for the spacing. The surface is that of the nearest cells
  of x1.10242. `s11.10242.part.4`: 4 longitude sectors of 2,560 and 2,561 cells.
- **The checksums** of the cut and projected meshes were made on a workstation with the pinned tools. The same commands there give RGL's published files
  (`rgl.static.nc`, `rgl.graph.info`) and RGCPVL's pinned ones byte for byte. Each job checks them again.
