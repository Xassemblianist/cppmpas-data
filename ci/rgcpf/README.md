# RGCPF10, RGCPF08, RGCPF06, RGCPF05, RGCPF03: convection_permitting on uniform regional meshes of 10 to 3 km

RGCPF*NN* runs MPAS-Atmosphere 8.4.2 with `config_physics_suite = 'convection_permitting'` on a limited area whose cells are
NN km apart, everywhere the same nominal spacing (`meshDensity` 1). At these spacings the suite's scale-dependent branches
are taken: MYNN's mass flux below 12 km, Grell-Freitas's cap of the updraft area at 0.7 below about 6 km, and the MYNN
surface layer's subgrid wind `vsgd = 0.32 * max(dx / 5000 - 1, 0)**0.33`, zero from 5 km down.

## The mesh

`make_mesh.py` makes each mesh, in every trial, from one pinned input, MPAS-Tools at commit
a722955ee18aaf8899d34df9bff3b3cdcb876f2c (`mpas-tools-a722955.tar.gz` in the `inputs` release, BSD licence). It builds
`mesh_tools/hex_projection` (`project_hexes`, NCAR's tool for regional MPAS-Atmosphere meshes: perfect hexagons on a Lambert
conformal plane, projected to the sphere) unmodified with its own Makefile and runs it for the spacing. The files must have
the SHA-256 in `mesh.sha256`, so both CPU vendors' runs prove that the mesh is reproducible.

    python3 ci/rgcpf/make_mesh.py mpas-tools-a722955.tar.gz RGCPF10 OUT

NCAR's published meshes were not cut because they do not come at 8 or 6 km, and at 5 and 3 km the downloads are 15 and
40 GB. The projection's centre is 17.0 N, 94.6 E (the tangent latitude), the Arakan coast and the Irrawaddy delta. Every mesh
has 4375 cells, 13374 edges and 9000 vertices: 2779 interior cells, the relaxation zone (`bdyMaskCell` 1 to 5) and the
specified zone (6 and 7), which the tool marks itself.

`make_mesh.py` changes these things in the tool's file (`finish`):

- `project_hexes` never sets the unused columns of `cellsOnCell`, `edgesOnCell` and `verticesOnCell` (beyond
  `nEdgesOnCell` = 6) nor the kite areas of the missing cells at the outermost vertices, whose sum it writes as
  `areaTriangle`. The file then holds whatever the memory held. They become 0, and `areaTriangle` the sum of the kites that
  exist.
- `meshDensity` becomes 1 and `nominalMinDc` the nominal spacing. The tool writes the map factor's variation over the region
  (0.995 to 1 at 10 km) and the smallest `dcEdge`.

## The runs

The files are RGL's (`ci/rgl/README.md`: MPAS's generated defaults, limited area, `lbc_in` every 6 h) and, for the static
phase, RGV48's (`ci/rgv48/README.md`: the static and GWDO stages from the WPS geographic data), with these changes:

- every mesh file name is `rgcpf`;
- `namelist.atmosphere`: `config_dt` and `config_run_duration` of the table, `config_len_disp` the spacing in metres
  (generated: left out), and the suite (`CP_NAMELIST`);
- `namelist.init_atmosphere` and `.lbc`: `config_blend_bdy_terrain = true` (generated: false), the terrain of the boundary
  zone blended with the first guess's;
- `streams.atmosphere`: history and diagnostics every hour.

| Case | Spacing | `config_dt` | Forecast from 2026-10-12 00 UTC | Checkpoints | Restart run |
| --- | --- | --- | --- | --- | --- |
| RGCPF10 | 10 km | 60 s | 12 h | every 5 h | 05:00 to 12:00, output every hour |
| RGCPF08 | 8 km | 45 s | 12 h | every 5 h | 05:00 to 12:00, output every hour |
| RGCPF06 | 6 km | 36 s | 12 h | every 5 h | 05:00 to 12:00, output every hour |
| RGCPF05 | 5 km | 30 s | 12 h | every 5 h | 05:00 to 12:00, output every hour |
| RGCPF03 | 3 km | 18 s | 6 h | every 2.5 h | 02:30 to 06:00, output every 30 min |

Phases of a trial: `tables`, `static`, `init` (case 7), `lbc` (case 9), `steps` (0 to 10), `forecast`, `restart` (with
`lbc_in`'s `reference_time` at the forecast's start, as RGCPLR).

The region and the time were chosen from the GFS fields: 00 UTC is 06:20 local time, so the forecast covers the day, over
land and sea, with 700 and 500 hPa relative humidity near 90 % and a conditionally unstable column all day.

## RGLT075, RGLT0375, RGCPF075, RGCPF0375, RGCPF15, RGCPF30, RGLT0375N, RGCPF0375N (not run yet)

Cell sizes that a suite has not run, on the same kind of mesh (`meshDensity` 1, 4375 cells) with the same phases.
RGLT*: `mesoscale_reference`; RGCPF*: `convection_permitting`.

| Case | Spacing | `config_dt` | Forecast | Checkpoints | Restart run | What only it shows |
| --- | --- | --- | --- | --- | --- | --- |
| RGLT075 | 7.5 km | 45 s | 12 h | every 5 h | 05:00 to 12:00, output every hour | `mesoscale_reference` between 15 and 5 km |
| RGLT0375 | 3.75 km | 20 s | 6 h | every 2.5 h | 02:30 to 06:00, output every 30 min | the same below RGLT05's 4,987 m |
| RGCPF075 | 7.5 km | 45 s | 12 h | every 5 h | as RGLT075 | `convection_permitting` between 8 and 6 km |
| RGCPF0375 | 3.75 km | 20 s | 6 h | every 2.5 h | as RGLT0375 | the same between 5 and 3 km |
| RGCPF15 | 15 km | 90 s | 12 h | every 5 h | as RGLT075 | the same between 48 and 10 km, one call of the Thompson scheme a step |
| RGCPF30 | 30 km | 180 s | 12 h | every 5 h | as RGLT075 | the same, two calls a step |
| RGLT0375N, RGCPF0375N | 3.75 km | 20 s | 6 h | every 2.5 h | as RGLT0375 | sea ice, snow and mountains with cells below 5 km |

- **3.75 km runs 6 h**, as RGCPF03 does: RGCPF05's 2,290 steps a trial took 2 h 42 min for both trials and the rest of the job (run 50964544170), and 12 h
  with 20 s would be 3,430. 22.5 s, six seconds a km, is no whole number of seconds.
- **The N cases** are centred at 70 N, 140 W: the coast of the Beaufort Sea and the Brooks Range. In the first guess of 2026-10-12 00 UTC (0.25 degrees) 31 % of the
  points there have sea ice above 0.5, 24 % less, 23 % are open water and 22 % land, up to 1,178 m high. All other uniform regional meshes lie at 17 N. Whether convection starts there is not known.
- **15 and 30 km:** the region spans more of the sphere, so the projection's `dcEdge` falls to 0.997 and 0.988 of the spacing at the edge (`LEAST` in `make_mesh.py`);
  `meshDensity` and `nominalMinDc` are set as on the other meshes.
