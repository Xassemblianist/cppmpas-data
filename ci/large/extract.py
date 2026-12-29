# SPDX-License-Identifier: GPL-3.0-or-later
"""Optional evidence for the first differing state of a run. Run in a separate process."""
import gzip
import json
import os
from pathlib import Path
import sys

import netCDF4
import numpy as np

sys.path.append(str(Path(__file__).resolve().parent.parent))
from nc_same import attributes, blocks
from digests import publish
from inventory import EXTRACT_BYTES, SCALARS

PRIORITY = ("theta", "u", "w", "rho", *SCALARS, "ni", "nr")


def extract(left, right, summary, limit=EXTRACT_BYTES, fields=8):
    rows = {}
    payload = summary.with_suffix(".gz")
    new = payload.with_suffix(".gz.new")
    selected = 0
    with netCDF4.Dataset(left) as a, netCDF4.Dataset(right) as b, new.open("wb") as out:
        for data in (a, b):
            data.set_auto_maskandscale(False)
            data.set_auto_chartostring(False)
        names = a.variables.keys() | b.variables.keys()
        order = [name for name in PRIORITY if name in names] + sorted(names.difference(PRIORITY))
        for name in order:
            x, y = a.variables.get(name), b.variables.get(name)
            if x is None or y is None:
                rows[name] = {"missing": "mpas" if x is None else "cppmpas"}
                continue
            if (x.dtype, x.shape, x.dimensions, x.endian()) != (y.dtype, y.shape, y.dimensions, y.endian()):
                rows[name] = {"incompatible": "type, shape, dimensions or byte order"}
                continue
            row = {"dtype": x.dtype.str, "shape": x.shape}
            if attributes(x) != attributes(y):
                row["attributes_differ"] = True
            count = saved = offset = undefined = 0
            maximum = None
            cut = None
            # Allow 32 bytes per element for indices and paired values when sizing a block.
            for block in blocks(x.shape, 32):
                # blocks are consecutive in file order. Compare bits, including NaN payloads and zero signs.
                p, q = (np.asarray(v[block]).reshape(-1) for v in (x, y))
                row["dtype"] = p.dtype.str
                bits = f"u{p.itemsize}"
                indices = np.flatnonzero(p.view(bits) != q.view(bits))
                start, offset = offset, offset + p.size
                if not indices.size:
                    continue
                u, v = p[indices], q[indices]
                if not count:
                    first = start + int(indices[0])
                    row.update(first_index=list(map(int, np.unravel_index(first, x.shape))),
                               values=[repr(z.item()) for z in (u[0], v[0])],
                               hex=[z[:1].tobytes().hex() for z in (u, v)])
                    selected += 1
                    if selected > fields:
                        cut = "variable limit"
                count += indices.size
                if p.dtype.kind != "S":
                    with np.errstate(invalid="ignore", over="ignore"):
                        delta = np.abs(u.astype("f8") - v)
                    valid = ~np.isnan(delta)
                    undefined += int((~valid).sum())
                    if valid.any():
                        maximum = max(maximum or 0., float(delta[valid].max()))
                if cut:
                    continue
                records = np.empty(indices.size, dtype=[("index", "<u8"), ("mpas", p.dtype), ("cppmpas", p.dtype)])
                records["index"], records["mpas"], records["cppmpas"] = start + indices, u, v
                # Each block is a complete gzip member, including its trailer. Never write a partial record.
                piece = gzip.compress(records.tobytes(), compresslevel=1, mtime=0)
                if out.tell() + len(piece) > limit:
                    cut = "byte limit"
                else:
                    out.write(piece)
                    saved += indices.size
            if count or "attributes_differ" in row:
                row.update(count=count, saved=saved, max_abs="inf" if maximum == float("inf") else maximum, undefined=undefined)
                if cut:
                    row["cut"] = cut
                rows[name] = row
        size = out.tell()
        out.flush()
        os.fsync(out.fileno())
    new.replace(payload)
    publish(summary, json.dumps(dict(file=left.name, sides=["mpas", "cppmpas"], byte_limit=limit, bytes=size,
                                     variable_limit=fields, variables=rows), indent=2) + "\n")


if __name__ == "__main__":
    extract(*map(Path, sys.argv[1:]))
