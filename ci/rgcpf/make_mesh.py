#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Make a regional MPAS mesh of the RGCPF cases (ci/rgcpf/README.md) or of the RGCPT, RGLT and RGCPVL cases
(ci/rgcpt/README.md) from pinned inputs.

    make_mesh.py MPAS-TOOLS-ARCHIVE CASE OUTPUT-DIRECTORY [--print]

Builds MPAS-Tools' mesh_tools/hex_projection (project_hexes) unmodified from the pinned archive with its own Makefile, runs
it for the case's spacing, then finishes the file (finish) and checks both files against ci/rgcpf/mesh.sha256. RGCPVL: cuts
a circle out of the global mesh with MPAS-Limited-Area; MPAS-TOOLS-ARCHIVE is the directory of both archives. --print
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
SPACING = {"RGCPF10": 10000, "RGCPF08": 8000, "RGCPF06": 6000, "RGCPF06L80": 6000, "RGCPF05": 5000, "RGCPF03": 3000,
           "RGCPIVF": 10000}  # RGCPIVF: RGCPF10's mesh (ci/rgiv/README.md)
# RGLT*: mesoscale_reference on uniform meshes too, unlike RGLT15 and RGLT05 below; RGCPF15 and RGCPF30: between 10 and 48 km
SPACING.update({"RGLT075": 7500, "RGLT0375": 3750, "RGCPF075": 7500, "RGCPF0375": 3750, "RGCPF15": 15000, "RGCPF30": 30000,
                "RGLT0375N": 3750, "RGCPF0375N": 3750})  # N: CENTRES
# The same number of cells spans a larger part of the sphere there: the smallest density of the tool's file and the smallest dcEdge / spacing
LEAST = {"RGCPF15": (0.987, 0.996), "RGCPF30": (0.952, 0.987)}
# RGCPT*, RGLT*: the tool's file with its own meshDensity and nominalMinDc (ci/rgcpt/README.md). case: spacing in m, the
# extent in spacings, the standard parallels in degrees north. The extents give 4442, 4316, 4375 and 4316 cells.
TOOL_MESHES = {"RGCPT06": (6055, 46, 54, 17.0, 27.0), "RGCPT03": (3000, 45, 53, 30.0, 60.0),
               "RGLT15": (15000, 46, 53, 18.0, 26.0), "RGLT05": (5000, 45, 53, 17.0, 27.0)}
TOOL_MESHES["RGLTKF15"] = TOOL_MESHES["RGLT15"]  # the same mesh with Kain-Fritsch (ci/ulift/README.md)
# RGCPVL: the circle cut out of x5.30210 (NCAR's 240-48 km mesh): the archives, the points file
# Cases that differ from a case above in config_dt alone (ci/rgbetween/README.md): its mesh, its pinned sums
SAME_MESH = {"RGCPF03S15": "RGCPF03", "RGCPF03S12": "RGCPF03", "RGCPF15S60": "RGCPF15", "RGCPF30S150": "RGCPF30", "RGLT15S60": "RGLT15"}
SPACING.update({case: SPACING[base] for case, base in SAME_MESH.items() if base in SPACING})
CUT_ARCHIVES = ("mpas-limited-area-657d897.tar.gz", "x5.30210.tar.gz")
CUT_POINTS = {"RGCPVL": "Name: rgcpf\nType: circle\nPoint: 10.0, 40.0\nradius: 2500000.0\n"}
CUT_POINTS["RGLTVL"] = CUT_POINTS["RGCPVL"]  # the same mesh with mesoscale_reference (ci/rgltp/README.md)
# ci/rgend/README.md: RGLTC, RGCPTC: the smallest region, where x5.30210 is coarse (169 to 269 km); RGLTW, RGCPTW: nearly all of its northern part
for _suite in ("RGLT", "RGCPT"):
    for _case in (f"{_suite}C", f"{_suite}CS15"):
        CUT_POINTS[_case] = "Name: rgcpf\nType: circle\nPoint: 10.0, 90.0\nradius: 1300000.0\n"
    CUT_POINTS[f"{_suite}W"] = "Name: rgcpf\nType: circle\nPoint: 10.0, 40.0\nradius: 9000000.0\n"
CUT_POINTS["RGLUSC"] = CUT_POINTS["RGLTC"]  # ci/rgone/README.md
# RGCPF0276: the spacing of RGCPT03's smallest cells on a uniform mesh, at 15 s
SPACING["RGCPF0276"] = 2756
# RGKFR48 (ci/rgkf/README.md): x5.30210 turned by MPAS-Tools' grid_rotate, its refinement from 0 N, 0 E to 45 S, 115 W
ROTATED = {"RGKFR48": (-45.0, -115.0)}
TOOLS_ARCHIVE = "mpas-tools-a722955.tar.gz"
ROTATE_NAMELIST = """&input
   config_original_latitude_degrees = 0
   config_original_longitude_degrees = 0

   config_new_latitude_degrees = {lat}
   config_new_longitude_degrees = {lon}
   config_birdseye_rotation_counter_clockwise_degrees = 0
/
"""
CENTRE = (17.0, 94.6)  # degrees north, degrees east: the Irrawaddy delta and the Arakan coast
# the Beaufort Sea's coast and the Brooks Range: sea ice, open water, snow and mountains in one region
CENTRES = {case: (70.0, 220.0) for case in ("RGLT0375N", "RGCPF0375N")}
SPHERE_RADIUS = 6371229.0
TOOL = "mesh_tools/hex_projection"
GRID, GRAPH = "rgcpf.grid.nc", "rgcpf.graph.info"
NAMELIST = """&mesh
  cell_spacing_km = {km}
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
  standard_parallel_1_degrees = {parallel1}
  standard_parallel_2_degrees = {parallel2}
/
"""


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def finish(path, spacing, uniform, least=(0.99, 0.997)):
    """What project_hexes leaves open, set to defined values, and with `uniform` the uniform-mesh description."""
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
        if not uniform:
            dx = float(data["nominalMinDc"][...]) * SPHERE_RADIUS / density**0.25
            print(f"{path.name}: {edges.size} cells, dcEdge {dc.min() * spacing:.2f} to {dc.max() * spacing:.2f} m, density "
                  f"{density.min():.6f} to {density.max():.6f}, nominalMinDc / density**0.25 {dx.min():.2f} to {dx.max():.2f} m, "
                  f"bdyMaskCell {np.bincount(data['bdyMaskCell'][:]).tolist()}")
            return
        if density.min() < least[0] or dc.min() < least[1] or dc.max() > 1.0001:
            raise ValueError(f"not a uniform mesh: density {density.min()}, dcEdge / spacing {dc.min()} {dc.max()}")
        data["meshDensity"][:] = 1.0
        data["nominalMinDc"][...] = spacing / SPHERE_RADIUS
        print(f"{path.name}: {edges.size} cells, dcEdge {dc.min() * spacing:.2f} to {dc.max() * spacing:.2f} m, tool density "
              f"{density.min():.6f} to {density.max():.6f}, bdyMaskCell {np.bincount(data['bdyMaskCell'][:]).tolist()}")


def cut_mesh(archives, case, out):
    """MPAS-Limited-Area's create_region, unmodified, on the global grid file."""
    with tempfile.TemporaryDirectory() as work:
        work = Path(work)
        with tarfile.open(archives / CUT_ARCHIVES[0], "r:gz") as source:
            source.extractall(work / "tool", filter="data")
        tool, = (work / "tool").iterdir()
        grid = CUT_ARCHIVES[1].replace(".tar.gz", ".grid.nc")
        with tarfile.open(archives / CUT_ARCHIVES[1], "r:gz") as source:
            for member in source.getmembers():
                if member.isfile() and Path(member.name).name == grid:
                    with source.extractfile(member) as data:
                        (work / grid).write_bytes(data.read())
        (work / "region.pts").write_text(CUT_POINTS[case])
        subprocess.run([sys.executable, tool / "create_region", "region.pts", grid], cwd=work, check=True,
                       stdout=subprocess.DEVNULL)
        for name in (GRID, GRAPH):
            (out / name).write_bytes((work / name).read_bytes())


def rotate_mesh(archive, case, path, check=True):
    """Turn the global grid file `path` in place with MPAS-Tools' mesh_tools/grid_rotate, built unmodified from the pinned
    archive, check it against ci/rgcpf/mesh.sha256 and return its SHA-256."""
    path = Path(path)
    lat, lon = ROTATED[case]
    with tempfile.TemporaryDirectory() as work:
        work = Path(work)
        with tarfile.open(archive, "r:gz") as source:
            for member in source.getmembers():
                parts = Path(member.name).parts
                if member.isfile() and "/".join(parts[1:-1]) == "mesh_tools/grid_rotate":
                    with source.extractfile(member) as data:
                        (work / parts[-1]).write_bytes(data.read())
        subprocess.run(["make"], cwd=work, check=True, stdout=subprocess.DEVNULL)
        (work / "namelist.input").write_text(ROTATE_NAMELIST.format(lat=lat, lon=lon))
        (work / "in.nc").write_bytes(path.read_bytes())
        subprocess.run(["./grid_rotate", "in.nc", "out.nc"], cwd=work, check=True, stdout=subprocess.DEVNULL)
        if (work / "out.nc").read_bytes() == (work / "in.nc").read_bytes():
            raise ValueError("grid_rotate left the mesh as it was")
        path.write_bytes((work / "out.nc").read_bytes())
    digest = sha256(path)
    name = f"{case}/{path.name}"
    if check and f"{digest}  {name}" not in (Path(__file__).parent / "mesh.sha256").read_text().splitlines():
        raise ValueError(f"{name} has SHA-256 {digest}, not the one in mesh.sha256")
    return digest


def make_mesh(archive, case, out, check=True):
    """Write rgcpf.grid.nc and rgcpf.graph.info of `case` in `out` and return {name: SHA-256}."""
    case = SAME_MESH.get(case, case)
    out = Path(out)
    if case in CUT_POINTS:
        cut_mesh(Path(archive), case, out)
    else:
        project_mesh(archive, case, out)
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


def project_mesh(archive, case, out):
    """project_hexes for the case, finished (finish)."""
    uniform = case in SPACING
    lat, lon = CENTRES.get(case, CENTRE)
    spacing, x, y, parallel1, parallel2 = (SPACING[case], 46, 53, lat, lat) if uniform else TOOL_MESHES[case]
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
            km=spacing / 1000, x=x * spacing / 1000 + 0.5, y=y * spacing / 1000 + 0.5, lat=lat, lon=lon,
            parallel1=parallel1, parallel2=parallel2))
        subprocess.run(["./project_hexes"], cwd=work, check=True, stdout=subprocess.DEVNULL)
        finish(work / "mpas_hex_mesh.nc", spacing, uniform, LEAST.get(case, (0.99, 0.997)))
        (out / GRID).write_bytes((work / "mpas_hex_mesh.nc").read_bytes())
        (out / GRAPH).write_bytes((work / "graph.info").read_bytes())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("archive", type=Path)
    parser.add_argument("case", choices=sorted([*SPACING, *TOOL_MESHES, *CUT_POINTS]))
    parser.add_argument("out", type=Path)
    parser.add_argument("--print", action="store_true", dest="show")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    for file, digest in make_mesh(args.archive, args.case, args.out, check=not args.show).items():
        print(f"{digest}  {args.case}/{file}", file=sys.stdout)
