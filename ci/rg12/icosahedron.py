#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""A spherical Voronoi mesh in MPAS's grid format (unit sphere) from cell centres.
    icosahedron.py grid STATIC GRID CELLS   12, 42, 162, 642: the first CELLS cells of an NCAR icosahedral mesh, a coarser mesh it was refined from.
                                            10 m^2 + 2 with another m than 1, 2, 4, 8, ... (92, 252, 4002, ...): the edges between its first 12 cells cut into m
                                            parts. 10243: 32 parts and one cell more, the cells around it moved (x1.10243.points)
    icosahedron.py grid STATIC GRID CELLS C the same cells drawn towards the south pole by the conformal map of the sphere whose scale at the two poles
                                            differs by C^2, with the meshDensity (smallest scale / scale)^4
    icosahedron.py static STATIC JW OUT     the static file: geometry and operators from init_atmosphere's JW output on GRID, the surface from the nearest
                                            cells of STATIC (the same cells where the mesh is made of them)
    icosahedron.py check STATIC             the construction against NCAR's own geometry on all its cells"""
import sys
from pathlib import Path

import netCDF4 as nc
import numpy as np


def unit(v):
    return v / np.linalg.norm(v, axis=-1, keepdims=True)


def arc(a, b):
    return 2 * np.arcsin(np.linalg.norm(a - b, axis=-1) / 2)


def tri(a, b, c):  # spherical triangle, L'Huilier
    x, y, z = arc(b, c), arc(a, c), arc(a, b)
    s = (x + y + z) / 2
    t = np.tan(s / 2) * np.tan((s - x) / 2) * np.tan((s - y) / 2) * np.tan((s - z) / 2)
    return 4 * np.arctan(np.sqrt(np.maximum(t, 0)))


def lonlat(p):
    return np.mod(np.arctan2(p[:, 1], p[:, 0]), 2 * np.pi), np.arcsin(np.clip(p[:, 2], -1, 1))


def hull(p, reach=None):
    """The triangles with every other point on one side; the corners of one are among the 12 points nearest to each other. The side is looked at for the 60
    points nearest to the first corner; build() counts the triangles, and one too many or too few is no closed mesh."""
    found, order, reach = set(), np.argsort(p[:, 2], kind="stable"), reach or 64 / len(p) ** 0.5
    height = p[order, 2]
    for i in range(len(p)):
        for slab in (order[np.searchsorted(height, p[i, 2] - reach):np.searchsorted(height, p[i, 2] + reach)], order):
            dots = p[slab, 0] * p[i, 0] + p[slab, 1] * p[i, 1] + p[slab, 2] * p[i, 2]
            few = np.argpartition(-dots, 60)[:61] if len(slab) > 61 else np.arange(len(slab))
            if len(few) == 61 and 2 - 2 * dots[few].min() < reach ** 2:
                break  # the 60th is nearer than any point outside the slab can be
        few = few[np.lexsort((slab[few], -dots[few]))]  # the first is the point itself
        few = slab[few]
        q = p[few]
        j, k = (x + 1 for x in np.triu_indices(min(12, len(few) - 1), 1))
        side = np.cross(q[j] - q[0], q[k] - q[0]) @ (q - q[0]).T
        rows = np.arange(len(j))
        for sign in (1, -1):
            other = sign * side
            other[rows, 0] = other[rows, j] = other[rows, k] = 1
            found.update(tuple(sorted((i, int(few[j[r]]), int(few[k[r]])))) for r in np.flatnonzero((other > 0).all(axis=1)))
    return sorted(found)


def build(cells):
    n = len(cells)
    faces = []
    for a, b, c in hull(cells):
        if np.dot(np.cross(cells[b] - cells[a], cells[c] - cells[a]), cells[a]) < 0:
            b, c = c, b
        faces.append((int(a), int(b), int(c)))  # counter-clockwise from outside
    vert = np.array([unit(np.cross(cells[b] - cells[a], cells[c] - cells[a])) for a, b, c in faces])
    left = {}  # the triangle left of the directed line a -> b
    for v, (a, b, c) in enumerate(faces):
        left[a, b] = left[b, c] = left[c, a] = v
    pairs = sorted(p for p in left if p[0] < p[1])
    edge = {p: e for e, p in enumerate(pairs)}
    nb = [[] for _ in range(n)]
    for a, b in left:
        nb[a].append(b)
    third, around = {}, []  # around: the neighbours of each cell, counter-clockwise
    for a, b, c in faces:
        third[a, b], third[b, c], third[c, a] = c, a, b
    for i in range(n):
        ring = [min(nb[i])]
        while len(ring) < len(nb[i]):
            ring.append(third[i, ring[-1]])
        around.append(ring)
    maxe = max(map(len, around))
    ne, nv = len(pairs), len(faces)
    if nv != 2 * n - 4 or ne != 3 * n - 6:
        raise ValueError(f"{n} cells, {ne} edges, {nv} vertices are not a closed mesh of triangles")
    m = {k: np.zeros(s, "i4") for k, s in (("nEdgesOnCell", n), ("cellsOnCell", (n, maxe)), ("edgesOnCell", (n, maxe)), ("verticesOnCell", (n, maxe)),
                                           ("cellsOnEdge", (ne, 2)), ("verticesOnEdge", (ne, 2)), ("nEdgesOnEdge", ne), ("edgesOnEdge", (ne, 2 * maxe)),
                                           ("cellsOnVertex", (nv, 3)), ("edgesOnVertex", (nv, 3)))}
    w, kites = np.zeros((ne, 2 * maxe)), np.zeros((nv, 3))
    coe = np.array(pairs)
    # the edge point is the middle of the two cells; vertex 1 to vertex 2 is the normal (cell 1 to cell 2) turned to the left
    voe = np.array([(left[b, a], left[a, b]) for a, b in pairs])
    ep = unit(cells[coe[:, 0]] + cells[coe[:, 1]])
    dc, dv = arc(cells[coe[:, 0]], cells[coe[:, 1]]), arc(vert[voe[:, 0]], vert[voe[:, 1]])
    m["cellsOnEdge"][:], m["verticesOnEdge"][:] = coe + 1, voe + 1
    eoc = [[edge[min(i, j), max(i, j)] for j in ring] for i, ring in enumerate(around)]
    voc = [[left[i, ring[j - 1]] for j in range(len(ring))] for i, ring in enumerate(around)]  # vertex j is before edge j
    for v, f in enumerate(faces):
        for k, c in enumerate(f):
            a, b = f[(k + 1) % 3], f[(k + 2) % 3]
            ea, eb = edge[min(c, a), max(c, a)], edge[min(c, b), max(c, b)]
            kites[v, k] = tri(cells[c], ep[ea], vert[v]) + tri(cells[c], vert[v], ep[eb])
            m["cellsOnVertex"][v, k], m["edgesOnVertex"][v, k] = c + 1, ea + 1
    kite = {(int(c) - 1, v): kites[v, k] for v in range(nv) for k, c in enumerate(m["cellsOnVertex"][v])}
    area = np.array([sum(kite[i, v] for v in vs) for i, vs in enumerate(voc)])
    for i in range(n):
        k = len(around[i])
        m["nEdgesOnCell"][i] = k
        m["cellsOnCell"][i, :k], m["edgesOnCell"][i, :k], m["verticesOnCell"][i, :k] = np.array(around[i]) + 1, np.array(eoc[i]) + 1, np.array(voc[i]) + 1
    for e in range(ne):  # Thuburn et al. 2009, Ringler et al. 2010: the tangential velocity from the normal ones of both cells
        k = 0
        for side in (0, 1):
            c = coe[e, side]
            es, start, r = eoc[c], eoc[c].index(e), 0.0
            for s in range(1, len(es)):
                j = (start + s) % len(es)
                r += kite[c, voc[c][j]] / area[c]
                x = es[j]
                sign = (1 if side == 0 else -1) * (1 if coe[x, 0] == c else -1)
                w[e, k], m["edgesOnEdge"][e, k] = sign * (0.5 - r) * dv[x] / dc[e], x + 1
                k += 1
        m["nEdgesOnEdge"][e] = k
    normal = unit(cells[coe[:, 1]] - cells[coe[:, 0]])
    lon, lat = lonlat(ep)
    east = np.stack([-np.sin(lon), np.cos(lon), 0 * lon], 1)
    north = np.stack([-np.sin(lat) * np.cos(lon), -np.sin(lat) * np.sin(lon), np.cos(lat)], 1)
    angle = np.arctan2((normal * north).sum(1), (normal * east).sum(1))
    m.update(weightsOnEdge=w, kiteAreasOnVertex=kites, areaCell=area, areaTriangle=kites.sum(1), dcEdge=dc, dvEdge=dv, angleEdge=angle,
             meshDensity=np.ones(n), nominalMinDc=np.array(dc.min()))
    for name, p in (("Cell", cells), ("Edge", ep), ("Vertex", vert)):
        m["x" + name], m["y" + name], m["z" + name] = p.T
        m["lon" + name], m["lat" + name] = lonlat(p)
        m["indexTo" + name + "ID"] = np.arange(1, len(p) + 1, dtype="i4")
    return m


def cut(corners, m):
    """The 10 m^2 + 2 points of the icosahedron with every edge cut into m equal parts, on the sphere: the corners, the edges' points, the faces'."""
    faces = hull(corners)
    edges = sorted({pair for a, b, c in faces for pair in ((a, b), (a, c), (b, c))})
    points = [corners]
    points += [(corners[a] * (m - i) + corners[b] * i)[None] for a, b in edges for i in range(1, m)]
    points += [(corners[a] * (m - i - j) + corners[b] * i + corners[c] * j)[None] for a, b, c in faces for i in range(1, m) for j in range(1, m - i)]
    return unit(np.concatenate(points))


def nearest(points, cells):
    """The number of the nearest cell to each point, the lowest of equal ones. Without a matrix product, whose last digits depend on the CPU."""
    return np.array([np.argmax(cells[:, 0] * p[0] + cells[:, 1] * p[1] + cells[:, 2] * p[2]) for p in points])


def centres(data):
    return unit(np.stack([np.asarray(data[x][:], "f8") for x in ("xCell", "yCell", "zCell")], 1))


SURFACE = ("ter landmask ivgtyp isltyp snoalb soiltemp greenfrac shdmin shdmax albedo12m soilcomp soilcl1 soilcl2 soilcl3 soilcl4 var2d con "
           "oa1 oa2 oa3 oa4 ol1 ol2 ol3 ol4").split()


def stretch(points, c):
    """The points after the map that multiplies the distance from the south pole in the stereographic plane by 1 / c, and its scale there. Circles stay
    circles, so the triangles of the mesh stay those of its cells."""
    k = (c * c - 1) / (c * c + 1)
    under = 1 - k * points[:, 2]
    scale = np.sqrt(1 - k * k) / under
    return unit(np.stack([points[:, 0] * scale, points[:, 1] * scale, (points[:, 2] - k) / under], 1)), scale


def one_more(corners, path=Path(__file__).with_name("x1.10243.points")):
    """10,243 cells: the icosahedron cut into 32 parts, one point more in the middle of a face, and the cells within 20 degrees of it moved until each was the
    centre of its own area (Lloyd's iteration). The file has their numbers and places, so that no job has to repeat the iteration, after those of the
    12 corners it was made from."""
    points = np.concatenate([cut(corners, 32), np.zeros((1, 3))])
    for line in path.read_text().splitlines():
        number, *place = line.split()
        place = np.array([float(x) for x in place])
        if int(number) < 12 and np.abs(place - corners[int(number)]).max() > 1e-12:
            raise ValueError(f"{path.name} was made from other corners")
        points[int(number)] = place
    return unit(points)


def write_grid(static, out, count, factor=None):
    count = int(count)
    with nc.Dataset(static) as s:
        parts = round(((count - 2) / 10) ** 0.5)
        between = parts & (parts - 1) != 0 and 10 * parts ** 2 + 2 == count  # not one of the meshes that NCAR's was refined from
        cells = one_more(centres(s)[:12]) if count == 10243 else cut(centres(s)[:12], parts) if between else centres(s)[:count]
        if factor:
            cells, scale = stretch(cells, float(factor))
        m = build(cells)
        if factor:
            m["meshDensity"] = (scale.min() / scale) ** 4
        if len(m["areaCell"]) != count or sorted(m["nEdgesOnCell"]) != ([5] * 15 + [6] * 10225 + [7] * 3 if count == 10243 else [5] * 12 + [6] * (count - 12)):
            raise ValueError(f"{count} cells from {static} are not an icosahedral mesh")
        with nc.Dataset(out, "w", format="NETCDF3_64BIT_OFFSET") as g:
            g.setncatts({"on_a_sphere": "YES", "sphere_radius": 1.0, "is_periodic": "NO", "mesh_spec": "1.0", "Conventions": "MPAS", "file_id": "icosahedron"})
            most = int(m["nEdgesOnCell"].max())
            sizes = {"nCells": count, "nEdges": 3 * count - 6, "nVertices": 2 * count - 4, "maxEdges": most, "maxEdges2": 2 * most, "TWO": 2,
                     "vertexDegree": 3}
            for d, k in sizes.items():
                g.createDimension(d, k)
            g.createDimension("Time", None)
            for name, v in m.items():
                g.createVariable(name, "i4" if v.dtype.kind == "i" else "f8", s[name].dimensions)[...] = v


def write_static(static, jw, out):
    with nc.Dataset(static) as s, nc.Dataset(jw) as j, nc.Dataset(out, "w", format="NETCDF3_64BIT_DATA") as g:
        for x in (s, j, g):
            x.set_auto_maskandscale(False)
        pick = nearest(centres(j), centres(s))
        g.setncatts({k: s.getncattr(k) for k in s.ncattrs() if not k.startswith("config_") and k not in ("file_id", "parent_id", "history", "git_version")})
        g.sphere_radius = j.sphere_radius
        for d, dim in s.dimensions.items():
            g.createDimension(d, None if dim.isunlimited() else len(j.dimensions[d]) if d in j.dimensions else len(dim))
        for name, v in s.variables.items():
            kind = "f8" if v.dtype.kind == "f" else v.dtype
            surface = name in SURFACE
            of_mesh = not surface and v.dimensions not in ((), ("StrLen",), ("Time",), ("Time", "StrLen")) or name == "nominalMinDc"
            if of_mesh and name not in j.variables:
                print(name, "left out: not in", jw)
                continue
            t = g.createVariable(name, kind, v.dimensions)
            t.setncatts({k: v.getncattr(k) for k in v.ncattrs()})
            value = j[name][...] if of_mesh else v[...][pick] if surface else v[...]
            t[...] = value
            print(name, "JW" if of_mesh else "surface" if surface else "global")


def check(static):
    with nc.Dataset(static) as s:
        m, radius = build(centres(s)), s.sphere_radius
        get = lambda n: np.asarray(s[n][:], "f8")
        key = lambda c: [tuple(sorted(x)) for x in c]
        mine, theirs = {k: i for i, k in enumerate(key(m["cellsOnEdge"].tolist()))}, key(s["cellsOnEdge"][:].tolist())
        at = np.array([mine[k] for k in theirs])
        flip = np.where(m["cellsOnEdge"][at, 0] == s["cellsOnEdge"][:, 0], 1, -1)
        for name, p in (("dcEdge", 1), ("dvEdge", 1)):
            print(name, np.abs(m[name][at] * radius ** p / get(name) - 1).max())
        print("areaCell", np.abs(m["areaCell"] * radius ** 2 / get("areaCell") - 1).max())
        print("angleEdge", np.abs(np.sin((m["angleEdge"][at] - get("angleEdge") - np.where(flip < 0, np.pi, 0)))).max())
        print("angle sign", np.cos(m["angleEdge"][at] - get("angleEdge") - np.where(flip < 0, np.pi, 0)).min())
        eoe, w = np.asarray(s["edgesOnEdge"][:]), get("weightsOnEdge")
        worst = 0.0
        for e in range(0, len(at), 7):
            a = {int(x) - 1: v for x, v in zip(m["edgesOnEdge"][at[e]], m["weightsOnEdge"][at[e]]) if x > 0}
            for x, v in list(zip(eoe[e], w[e]))[:int(s["nEdgesOnEdge"][e])]:
                worst = max(worst, abs(a[at[x - 1]] * flip[e] * flip[x - 1] - v))
        print("weightsOnEdge", worst)
        c = 17
        k = int(s["nEdgesOnCell"][c])
        print("order", [set(s["verticesOnEdge"][s["edgesOnCell"][c, j] - 1].tolist()) >= {int(s["verticesOnCell"][c, j]), int(s["verticesOnCell"][c, (j + 1) % k])} for j in range(k)],
              [set(m["verticesOnEdge"][m["edgesOnCell"][c, j] - 1].tolist()) >= {int(m["verticesOnCell"][c, j]), int(m["verticesOnCell"][c, (j + 1) % k])} for j in range(k)],
              [set(s["cellsOnEdge"][s["edgesOnCell"][c, j] - 1].tolist()) == {c + 1, int(s["cellsOnCell"][c, j])} for j in range(k)])
        v = 11
        print("vertex", s["cellsOnVertex"][v], [s["cellsOnEdge"][e - 1].tolist() for e in s["edgesOnVertex"][v]], "mine", m["cellsOnVertex"][v], [m["cellsOnEdge"][e - 1].tolist() for e in m["edgesOnVertex"][v]])


if __name__ == "__main__":
    {"grid": write_grid, "static": write_static, "check": check}[sys.argv[1]](*sys.argv[2:])
