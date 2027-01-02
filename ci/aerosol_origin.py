# SPDX-License-Identifier: GPL-3.0-or-later
"""The aerosol numbers of MPAS's restart files above 20 km, over MPAS's own profiles (mpas_atmphys_init_microphysics.F:160-230).

aerosol_origin.py FILE...: one line per file: precision, levels above 20 km, and for nwfa and nifa the lowest and the highest
ratio to the profile as the file's precision computes it. Read-only; 20 km is the height of a level's middle above the sea."""
import sys
import netCDF4
import numpy as np

NA = {"nwfa": (300.0e6, 50.0e6), "nifa": (1.5e6, 0.5e6)}


def ratios(path):
    with netCDF4.Dataset(path) as d:
        d.set_auto_mask(False)
        r = d["nwfa"].dtype.type
        z = d["zgrid"][:].astype(r)
        h = r(0.5) * (z[:, :-1] + z[:, 1:])
        h1 = h[:, 0]
        h01 = np.where(h1 <= 1000, r(0.8), np.where(h1 >= 2500, r(0.01), r(0.8) * np.cos(h1 * r(0.001) - r(1))))
        high = h > 20000
        out = [path, "FP32" if r is np.float32 else "FP64", str(int(high.sum(axis=1).min())) + "-" + str(int(high.sum(axis=1).max()))]
        for name, (na0, na1) in NA.items():
            c = -np.log(r(na1) / r(na0))
            with np.errstate(under="ignore"):
                p = r(na1) + r(na0) * np.exp(-((h - h1[:, None]) / r(1000)) * (c / h01)[:, None])
            q = d[name][0].astype("f8")[high] / p[high].astype("f8")
            out += [name, f"{q.min():.9g}", f"{q.max():.9g}", "nan" if np.isnan(q).any() else "-"]
        return "\t".join(out)


if __name__ == "__main__":
    for p in sys.argv[1:]:
        print(ratios(p), flush=True)
