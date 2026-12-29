# SPDX-License-Identifier: GPL-3.0-or-later
"""The supercell's initial file with level heights of our own (ci/sclev/README.md): init_atmosphere_model with ci/sclev/levels.patch, built in the
job by ci/build.sh's own commands, and its proof against the published init_atmosphere_model. No model run uses the patched build."""
from pathlib import Path
import shutil
import subprocess

HERE = Path(__file__).resolve().parent
PATCH = HERE / "levels.patch"
HEIGHTS = "init_levels.txt"  # read by the patched init case, in its run directory
TOP = 20000  # zt of init case 5


def interfaces(layers):
    """The heights of the interfaces from the thicknesses, from the surface up."""
    if len(layers) < 3 or min(layers) <= 0 or any(x != int(x) for x in layers) or sum(layers) != TOP:
        raise ValueError(f"{len(layers)} layers of {sum(layers)} m: they must be whole metres, positive and end at {TOP} m")
    heights = [0]
    for layer in layers:
        heights.append(heights[-1] + layer)
    return heights


def write_heights(path, layers):
    path.write_text("".join(f"{z}.0\n" for z in interfaces(layers)))


def build_script(text, out):
    """ci/build.sh for the patched init_atmosphere alone, into `out`; the other paths stay, they are in the link command. ci/build.sh itself
    stays as it is: its hash names the build asset."""
    end = "# The atmosphere build links the WRF physics"
    stage = 'test -s "$physics/physics_mmm/Makefile.mpas"\n'
    for old, new in ((stage, stage + f'patch -d "$source" -p1 --fuzz=0 < "{PATCH}"\n'), ("out=/work/build\n", f"out={out}\n"),
                     ("for core in init_atmosphere atmosphere; do\n", "for core in init_atmosphere; do\n"), (end, end)):
        if text.count(old) != 1:
            raise ValueError(f"ci/build.sh has {text.count(old)} times {old.strip()!r}")
        text = text.replace(old, new)
    return text[:text.index(end)]


def build(work, flavour, published):
    """The patched init_atmosphere_model; compiled and linked with the published build's commands and options."""
    work.mkdir()
    script = work / "build.sh"
    script.write_text(build_script((HERE.parent / "build.sh").read_text(), work / "build"))
    subprocess.run(["bash", str(script), flavour, "none"], check=True)
    for name in ("command.txt", "rebuild-options.txt", "link.txt"):
        ours, theirs = (path / f"init_atmosphere.{name}" for path in (work / "build" / "metadata", published))
        if ours.read_bytes() != theirs.read_bytes():
            raise ValueError(f"the patched init_atmosphere_model was not built as the published one: {name}")
    return work / "build" / "bin" / "init_atmosphere_model"


def prove(trial, init_file, layers, run, binaries, compare, work):
    """With as many even layers the patched build must write the published build's initial file, bit for bit, on the case's own mesh and
    namelist. `run(directory, binary)` runs one init, `compare(left, right)` gives the differences. Returns what goes into the receipt."""
    work.mkdir()
    (work / "package").symlink_to(trial / "package")
    even = [TOP // len(layers)] * len(layers)
    for name, binary in binaries.items():
        shutil.copytree(trial / "init", work / name, symlinks=True)
        (work / name / HEIGHTS).unlink()
        if name == "patched":
            write_heights(work / name / HEIGHTS, even)
        run(work / name, binary)
    differences = list(compare(work / "published" / init_file, work / "patched" / init_file))
    if differences:
        raise ValueError(f"{len(layers)} even layers: the patched init differs from the published one: {differences[:5]}")
    text = f"{len(layers)} even layers of {even[0]} m: {init_file} of the patched init_atmosphere_model is the published one's, bit for bit"
    print(text, flush=True)
    shutil.rmtree(work)
    return text


def check_file(path, layers):
    """The initial file must hold these heights in every column, and the metrics MPAS derives from them."""
    import netCDF4 as nc
    import numpy as np

    with nc.Dataset(path) as data:
        data.set_auto_maskandscale(False)
        zgrid, rdzw, rdzu = (data.variables[name][:] for name in ("zgrid", "rdzw", "rdzu"))
    layers = np.asarray(layers, "f8")
    if zgrid.shape[1] != len(layers) + 1 or not (zgrid == np.asarray(interfaces(layers), zgrid.dtype)).all():
        raise ValueError(f"{path}: zgrid is not the list of heights")
    middle = 0.5 * (layers[1:] + layers[:-1])
    for name, got, want in (("rdzw", rdzw, 1 / layers), ("rdzu", rdzu[1:], 1 / middle)):
        if not np.allclose(got, want, rtol=4 * np.finfo(got.dtype).eps, atol=0):
            raise ValueError(f"{path}: {name} does not belong to the heights")


def tile_plane(path, columns, rows):
    """Make the planar periodic hexagonal mesh of `path` again with other numbers of columns (in x, even) and of cells in a column.

    Every cell has the same six neighbours, three edges and two vertices, all numbered in its order; a mesh of another size is one inner cell
    of either kind of column, moved. With the file's own numbers of columns and rows
    the result is the file, the coordinates to 1e-10 m (NCAR's supercell_grid.nc: 180 columns of 156 cells)."""
    import netCDF4 as nc
    import numpy as np

    old = path.with_name(path.name + ".old")
    path.rename(old)
    per = {"nCells": 1, "nEdges": 3, "nVertices": 2}  # numbers for each cell
    names = {"cells": "nCells", "edges": "nEdges", "vertices": "nVertices"}
    with nc.Dataset(old) as one, nc.Dataset(path, "w", format=one.data_model) as two:
        one.set_auto_maskandscale(False)
        two.set_auto_maskandscale(False)
        x, y = one.variables["xCell"][:], one.variables["yCell"][:]
        old_rows = int(np.argmax(x != x[0]))
        old_columns, rest = divmod(len(x), old_rows)
        if one.on_a_sphere.strip() != "NO" or rest or old_columns % 2 or columns % 2 or min(columns, rows) < 6:
            raise ValueError(f"{path}: not a plane of whole columns, or {columns} columns of {rows} cells")
        dx, dy = x[old_rows] - x[0], y[1] - y[0]
        column, row = (a.ravel() for a in np.meshgrid(np.arange(columns), np.arange(rows), indexing="ij"))
        even = old_columns // 4 * 2  # an even column in the middle, the odd one after it
        source = (even + column % 2) * old_rows + old_rows // 2
        two.setncatts({name: one.getncattr(name) for name in one.ncattrs()})
        for name, size in one.dimensions.items():
            two.createDimension(name, None if size.isunlimited() else columns * rows * per[name] if name in per else len(size))
        for name, variable in one.variables.items():
            target = two.createVariable(name, variable.dtype, variable.dimensions)
            target.setncatts({key: variable.getncattr(key) for key in variable.ncattrs()})
            where = [i for i, d in enumerate(variable.dimensions) if d in per]
            if not where:
                target[...] = variable[...]
                continue
            axis = where[0]
            n = per[variable.dimensions[axis]]
            index = (source[:, None] * n + np.arange(n)).ravel()
            value = np.take(variable[...], index, axis=axis)
            if name.startswith("indexTo"):
                value = np.arange(1, len(index) + 1, dtype=value.dtype)
            elif "On" in name and name.split("On")[0] in names:
                m = per[names[name.split("On")[0]]]
                cell, part = np.divmod(value - 1, m)
                here = np.repeat(np.arange(columns * rows), n)[:, None]
                step_c = (cell // old_rows - source[here] // old_rows)
                step_r = (cell % old_rows - source[here] % old_rows)
                moved = ((column[here] + step_c) % columns * rows + (row[here] + step_r) % rows) * m + part + 1
                value = np.where(value > 0, moved, value).astype(value.dtype)
            elif name in ("xCell", "xEdge", "xVertex"):
                value = value + np.repeat(column - source // old_rows, n) * dx
            elif name in ("yCell", "yEdge", "yVertex"):
                value = value + np.repeat(row - source % old_rows, n) * dy
            target[...] = value
    old.unlink()
