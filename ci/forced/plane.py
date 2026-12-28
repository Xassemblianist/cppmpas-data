#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""plane.py NX NY FILE [RANKS...]: the connectivity of a doubly periodic plane of NX x NY hexagons as an MPAS mesh file (what
mpas_bootstrapping.F reads, coordinates 0), its cells, edges and vertices numbered at random, and for each RANKS the partition FILE.part.RANKS.
2048 x 2000 has the 12,288,000 edges of 12 km. RANKS 48: 8 x 6 ragged blocks; s4, s48, ...: every cell to a random rank (small planes only)."""
import sys

import netCDF4 as nc
import numpy as np

nx, ny, path = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3]
rng = np.random.default_rng(48)
n = nx * ny
i, j = (a.ravel() for a in np.meshgrid(np.arange(nx), np.arange(ny), indexing="xy"))
at = lambda a, b: (b % ny) * nx + a % nx
c, e, ne, nw, w, sw, se = (at(i + a, j + b) for a, b in ((0, 0), (1, 0), (0, 1), (-1, 1), (-1, 0), (0, -1), (1, -1)))
cell, edge, vertex = (rng.permutation(k * n).astype("i4") for k in (1, 3, 2))  # 0-based numbers of the regular places


def place(columns, number, own):
    """The rows in the order of the elements' own numbers, the entries as 1-based numbers."""
    table = np.empty((len(own), len(columns)), "i4")
    for k, column in enumerate(columns):
        table[own, k] = number[column] + 1
    return table


on_cell = place((e, ne, nw, w, sw, se), cell, cell)
edges = place((3 * c, 3 * c + 1, 3 * c + 2, 3 * w, 3 * sw + 1, 3 * se + 2), edge, cell)
vertices = place((2 * c, 2 * c + 1, 2 * w, 2 * sw + 1, 2 * sw, 2 * se + 1), vertex, cell)
# the first cell of an edge or a vertex decides who owns it: a random one
on_edge = place((np.repeat(c, 3), np.stack((e, ne, nw), 1).ravel()), cell, edge)
swap = rng.random(3 * n) < 0.5
on_edge[swap] = on_edge[swap][:, ::-1]
on_vertex = place((np.repeat(c, 2), np.stack((e, ne), 1).ravel(), np.stack((ne, nw), 1).ravel()), cell, vertex)
turn = rng.integers(0, 3, 2 * n)
on_vertex = np.take_along_axis(on_vertex, (np.arange(3)[None] + turn[:, None]) % 3, 1)
with nc.Dataset(path, "w", format="NETCDF3_64BIT_DATA") as data:
    for name, size in (("nCells", n), ("nEdges", 3 * n), ("nVertices", 2 * n), ("maxEdges", 6), ("TWO", 2), ("vertexDegree", 3)):
        data.createDimension(name, size)
    for name, dims, values in (
            ("indexToCellID", ("nCells",), np.arange(1, n + 1)), ("indexToEdgeID", ("nEdges",), np.arange(1, 3 * n + 1)),
            ("indexToVertexID", ("nVertices",), np.arange(1, 2 * n + 1)), ("nEdgesOnCell", ("nCells",), np.full(n, 6)),
            ("cellsOnCell", ("nCells", "maxEdges"), on_cell), ("edgesOnCell", ("nCells", "maxEdges"), edges),
            ("verticesOnCell", ("nCells", "maxEdges"), vertices), ("cellsOnEdge", ("nEdges", "TWO"), on_edge),
            ("cellsOnVertex", ("nVertices", "vertexDegree"), on_vertex)):
        data.createVariable(name, "i4", dims)[:] = values
for ranks in sys.argv[4:]:
    many = int(ranks.lstrip("s"))
    if ranks.startswith("s"):
        block = rng.integers(0, many, n)
        block[rng.permutation(n)[:many]] = np.arange(many)  # none without a cell
    else:
        across = {2: 1, 4: 2, 48: 8}[many]
        down = many // across
        a = (i + rng.integers(0, max(2, nx // across // 8), ny)[j]) % nx * across // nx
        block = (j * down // ny) * across + a
    out = np.empty(n, "i4")
    out[cell] = block
    np.savetxt(f"{path}.part.{ranks}.{many}" if ranks.startswith("s") else f"{path}.part.{many}", out, fmt="%d")
