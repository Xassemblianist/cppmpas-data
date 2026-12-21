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
