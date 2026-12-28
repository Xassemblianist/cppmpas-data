#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""init_atmosphere_model on 1, 4 and 48 ranks (ci/forced/README.md): init.py CASE... Runs in the container of forced.sh. For every case the phases
of the init core, as ci/ref.py stages them, once for each number of ranks; every variable of every file against one rank's, bit for bit.
Attributes are not compared. Exit status 1 if a value differs or a run fails."""
import json
import os
from pathlib import Path
import re
import shutil
import sys

import netCDF4 as nc
import numpy as np

import cases
import ref

WORK = Path("/work")
RANKS = (1, 4, 48)


def values(path):
    """{variable: (dimensions, its array)} without masks or conversion."""
    with nc.Dataset(path) as data:
        data.set_auto_maskandscale(False)
        data.set_auto_chartostring(False)
        return {name: (v.dimensions, np.atleast_1d(np.asarray(v[...]))) for name, v in data.variables.items()}


def compare(one, many):
    """(number of variables, lines for those that differ)"""
    a, b = values(one), values(many)
    lines = [f"{name}: in one file only" for name in sorted(a.keys() ^ b.keys())]
    for name in sorted(a.keys() & b.keys()):
        (dims, x), (other, y) = a[name], b[name]
        if dims != other or x.shape != y.shape or x.dtype != y.dtype:
            lines.append(f"{name}: {dims} {x.dtype} against {other} {y.dtype}")
            continue
        kind = f"u{x.dtype.itemsize}"
        places = np.argwhere(x.view(kind) != y.view(kind))
        if len(places):
            first = tuple(int(i) for i in places[0])
            text = f"{name}: {len(places)} of {x.size} values, first at {dims} = {first} (from 0): one rank {x[first]!r}, here {y[first]!r}"
            if x.dtype.kind == "f":
                with np.errstate(all="ignore"):
                    text += f"; largest difference {np.nanmax(np.abs(x.astype('f8') - y.astype('f8'))):.3g}, largest value {np.nanmax(np.abs(x)):.3g}"
            lines.append(text)
    return len(a), lines


def partition(mesh, ranks):
    """Longitude sectors on 4 ranks; on 48 blocks of 1 to 40 cells and eight large ones (cases.every_size)."""
    with nc.Dataset(mesh) as data:
        cells = data.dimensions["nCells"].size
    return cases.graph_partition(mesh, cases.every_size(cells)) if ranks == 48 else cases.rg_partition(mesh, ranks)


def control(path):
    """One bit of one value changed must be seen."""
    copy = path.with_name("control.nc")
    shutil.copyfile(path, copy)
    with nc.Dataset(copy, "a") as data:
        data.set_auto_maskandscale(False)
        name = next(n for n, v in data.variables.items() if v.dtype.kind == "f" and v.ndim >= 2 and v.size > 100)
        place = tuple(n - 1 for n in data[name].shape)
        data[name][place] = np.nextafter(data[name][place], np.inf, dtype=data[name].dtype)
    _, lines = compare(path, copy)
    copy.unlink()
    assert len(lines) == 1 and lines[0].startswith(f"{name}: 1 of "), lines
    print(f"control: one changed bit is seen: {lines[0]}", flush=True)


def main(selected):
    ref.build_preload()
    result, failed, checked = [], False, False
    for case in selected:
        plans = {}
        for ranks in RANKS:
            trial = WORK / "trials" / case / str(ranks)
            trial.parent.mkdir(parents=True, exist_ok=True)
            cases.prepare(case, WORK / "downloads", WORK / "build", trial)
            plans[ranks] = plan = json.loads((trial / "plan.json").read_text())
            phases = [p for p in cases.plan_phases(plan) if p in cases.INIT_CORE_PHASES]
            block = partition(trial / "package" / plan["mesh"], ranks) if ranks > 1 else None
            for phase in phases:
                run = trial / phase
                if block:
                    prefix = cases.nml_value((run / "namelist.init_atmosphere").read_text(), "config_block_decomp_file_prefix")
                    (run / f"{prefix}{ranks}").unlink(missing_ok=True)
                    (run / f"{prefix}{ranks}").write_text(block)
                cases.before_phase(trial, phase)
                try:
                    seconds, peak = ref.launch(run, WORK / "build/bin/init_atmosphere_model", ranks)
                except RuntimeError as error:
                    result.append(f"{case}\t{phase}\t{ranks}\tFAILED\t{str(error)[:200]}")
                    failed = True
                    break
                log = next(run.glob("log.init_atmosphere.0000.out")).read_text(errors="replace")
                assert re.search(rf"MPI task count: *{ranks}$", log, re.M), "the log does not have the number of ranks"
                here = sorted(p.name for p in run.glob("*.nc") if not p.is_symlink())
                if ranks == 1:
                    result.append(f"{case}\t{phase}\t1\tran\t{len(here)} files, {seconds:.0f} s, {peak / 1048576:.1f} GiB")
                    if not checked:
                        control(run / plan["init_file"])
                        checked = True
                    continue
                base = WORK / "trials" / case / "1" / phase
                expected = sorted(p.name for p in base.glob("*.nc") if not p.is_symlink())
                if here != expected or not here:
                    result.append(f"{case}\t{phase}\t{ranks}\tFILES DIFFER\t{expected} against {here}")
                    failed = True
                    continue
                for name in here:
                    count, lines = compare(base / name, run / name)
                    failed |= bool(lines)
                    result.append(f"{case}\t{phase}\t{ranks}\t{'DIFFERENT' if lines else 'SAME'}\t{name}: {len(lines)} of {count} variables differ, "
                                  f"{seconds:.0f} s, {peak / 1048576:.1f} GiB the largest rank")
                    result += [f"\t\t\t\t{line}" for line in lines]
            print("\n".join(result), flush=True)
        shutil.rmtree(WORK / "trials" / case)
    (WORK / "result").mkdir(exist_ok=True)
    (WORK / "result" / "result.tsv").write_text("case\tphase\tranks\tverdict\tdetail\n" + "\n".join(result) + "\n")
    print("=" * 40, *result, sep="\n")
    return failed


if __name__ == "__main__":
    os.umask(0o022)
    sys.exit(main(sys.argv[1:]))
