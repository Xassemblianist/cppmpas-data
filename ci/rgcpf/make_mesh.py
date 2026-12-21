#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Make a fine regional MPAS mesh of the RGCPF cases (ci/rgcpf/README.md) from pinned inputs.

    make_mesh.py MPAS-TOOLS-ARCHIVE CASE OUTPUT-DIRECTORY [--print]

Builds MPAS-Tools' mesh_tools/hex_projection (project_hexes) unmodified from the pinned archive with its own Makefile, runs
it for the case's spacing, then finishes the file (finish) and checks both files against ci/rgcpf/mesh.sha256. --print
prints the checksums instead of checking them. Needs gfortran, make and netCDF-Fortran: the reference image has them.
"""
import argparse
import hashlib
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile

# case: spacing in m. The extent keeps the same number of cells at every spacing: 46 x 53 spacings give 53 x 53 interior cells
# (project_hexes adds the seven boundary rows outside), 4375 cells in all.
SPACING = {"RGCPF10": 10000, "RGCPF08": 8000, "RGCPF06": 6000, "RGCPF05": 5000, "RGCPF03": 3000}
CENTRE = (17.0, 94.6)  # degrees north, degrees east: the Irrawaddy delta and the Arakan coast
SPHERE_RADIUS = 6371229.0
TOOL = "mesh_tools/hex_projection"
GRID, GRAPH = "rgcpf.grid.nc", "rgcpf.graph.info"
NAMELIST = """&mesh
  cell_spacing_km = {km:.1f}
  mesh_length_x_km = {x:.1f}
  mesh_length_y_km = {y:.1f}
  earth_radius_km = 6371.229
/
&projection
  projection_type = "lambert_conformal"
/
&lambert_conformal
  reference_longitude_degrees = {lon}
  standard_longitude_degrees = {lon}
  reference_latitude_degrees = {lat}
  standard_parallel_1_degrees = {lat}
  standard_parallel_2_degrees = {lat}
/
"""


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def finish(path, spacing):
    """What project_hexes leaves open, set to defined values, and the uniform-mesh description."""
    import netCDF4 as nc
    import numpy as np

    with nc.Dataset(path, "r+") as data:
        data.set_auto_mask(False)
        # project_hexes allocates maxEdges = 10 columns, fills the first nEdgesOnCell = 6 and writes the others
        # uninitialised; 0 is MPAS's "no element".
        edges = data["nEdgesOnCell"][:]
        beyond = np.arange(data.dimensions["maxEdges"].size)[None, :] >= edges[:, None]
        for name in ("cellsOnCell", "edgesOnCell", "verticesOnCell"):
            values = data[name][:]
            values[beyond] = 0
            data[name][:] = values
        # The kites of the cells missing at the outermost vertices are uninitialised too, and areaTriangle is the sum
        # of the three kites: the missing ones become 0 and the area the sum of the others.
        missing = data["cellsOnVertex"][:] == 0
        kites = data["kiteAreasOnVertex"][:]
        kites[missing] = 0.0
        data["kiteAreasOnVertex"][:] = kites
        area = data["areaTriangle"][:]
        rows = missing.any(axis=1)
        area[rows] = kites[rows, 0] + kites[rows, 1] + kites[rows, 2]
        if not (np.isfinite(area).all() and (area > 0.0).all()):
            raise ValueError("areaTriangle is not positive everywhere")
        data["areaTriangle"][:] = area
        # A uniform mesh: density 1 and the nominal spacing. project_hexes writes the map factor's variation over the
        # region, (m / max m)**4, as the density and the smallest dcEdge as nominalMinDc.
        density = data["meshDensity"][:]
        dc = data["dcEdge"][:] * SPHERE_RADIUS / spacing
        if density.min() < 0.99 or dc.min() < 0.997 or dc.max() > 1.0001:
            raise ValueError(f"not a uniform mesh: density {density.min()}, dcEdge / spacing {dc.min()} {dc.max()}")
        data["meshDensity"][:] = 1.0
        data["nominalMinDc"][...] = spacing / SPHERE_RADIUS
        print(f"{path.name}: {edges.size} cells, dcEdge {dc.min() * spacing:.2f} to {dc.max() * spacing:.2f} m, tool density "
              f"{density.min():.6f} to {density.max():.6f}, bdyMaskCell {np.bincount(data['bdyMaskCell'][:]).tolist()}")


def make_mesh(archive, case, out, check=True):
    """Write rgcpf.grid.nc and rgcpf.graph.info of `case` in `out` and return {name: SHA-256}."""
    spacing = SPACING[case]
    out = Path(out)
    with tempfile.TemporaryDirectory() as work:
        work = Path(work)
        with tarfile.open(archive, "r:gz") as source:
            for member in source.getmembers():
                parts = Path(member.name).parts
                if member.isfile() and "/".join(parts[1:-1]) == TOOL:
                    with source.extractfile(member) as data:
                        (work / parts[-1]).write_bytes(data.read())
        subprocess.run(["make"], cwd=work, check=True, stdout=subprocess.DEVNULL)
        (work / "namelist.projections").write_text(NAMELIST.format(
            km=spacing / 1000, x=46 * spacing / 1000 + 0.5, y=53 * spacing / 1000 + 0.5, lat=CENTRE[0], lon=CENTRE[1]))
        subprocess.run(["./project_hexes"], cwd=work, check=True, stdout=subprocess.DEVNULL)
        finish(work / "mpas_hex_mesh.nc", spacing)
        (out / GRID).write_bytes((work / "mpas_hex_mesh.nc").read_bytes())
        (out / GRAPH).write_bytes((work / "graph.info").read_bytes())
    sums = {name: sha256(out / name) for name in (GRID, GRAPH)}
    if check:
        pinned = {}
        for line in (Path(__file__).parent / "mesh.sha256").read_text().splitlines():
            digest, name = line.split()
            pinned[name] = digest
        for name, digest in sums.items():
            if pinned.get(f"{case}/{name}") != digest:
                raise ValueError(f"{case}/{name} has SHA-256 {digest}, pinned {pinned.get(f'{case}/{name}')}")
    return sums


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("archive", type=Path)
    parser.add_argument("case", choices=sorted(SPACING))
    parser.add_argument("out", type=Path)
    parser.add_argument("--print", action="store_true", dest="show")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    for file, digest in make_mesh(args.archive, args.case, args.out, check=not args.show).items():
        print(f"{digest}  {args.case}/{file}", file=sys.stdout)
