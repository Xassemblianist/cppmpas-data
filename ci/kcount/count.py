#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""count.py COUNTED PUBLISHED RESTART: two directories of the same case, one run with kessler_count.patch, one published, and the
directory of ci/kcount/restart.py. Every NetCDF file of the first two must be the same (ci/nc_same.py), and every phase must have one
line of counts for each of its time steps over every column; then the sub-steps of every phase are summed up."""
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
LINE = re.compile(r"call (\d+) max_passes (\d+) column (\d+) max_first (\d+) grew (\d+) passes((?: \d+){33}) first((?: \d+){33})")


def read_counts(path, steps, columns):
    calls = []
    for number, text in enumerate(path.read_text().splitlines(), 1):
        match = LINE.fullmatch(text)
        if not match or int(match[1]) != number:
            raise ValueError(f"{path}, line {number}: not call {number}'s counts")
        passes, first = ([int(x) for x in match[i].split()] for i in (6, 7))
        if sum(passes) != columns or sum(first) != columns:
            raise ValueError(f"{path}, line {number}: {sum(passes)} and {sum(first)} columns, expected {columns}")
        if any(max(n for n in range(33) if row[n]) != min(most, 32) for row, most in ((passes, int(match[2])), (first, int(match[4])))):
            raise ValueError(f"{path}, line {number}: the counts do not add up")
        calls.append((int(match[2]), int(match[3]), int(match[5]), passes, first, int(match[4])))
    if len(calls) != steps:
        raise ValueError(f"{path}: {len(calls)} calls, expected {steps}")
    return calls


def histogram(rows):
    return ", ".join(f"{n if n < 32 else '32 or more'}: {sum(r[n] for r in rows)}" for n in range(33) if any(r[n] for r in rows))


def summary(phase, calls):
    most = max(c[0] for c in calls)
    at = next(i for i, c in enumerate(calls) if c[0] == most)
    started = max(c[5] for c in calls)
    return [f"{phase}: {len(calls)} calls of {sum(calls[0][3])} columns; most sub-steps {most} (first in call {at + 1}, column {calls[at][1]}); "
            f"largest first count {started}; the count grew within a fall {sum(c[2] for c in calls)} times",
            f"  columns by sub-steps done: {histogram([c[3] for c in calls])}",
            f"  columns by first count:    {histogram([c[4] for c in calls])}",
            f"  most sub-steps by call:    {' '.join(str(c[0]) for c in calls)}"]


def same_files(counted, published):
    """Every NetCDF file of the counting run is the published one, or the counts are not usable."""
    import nc_same

    sides = [{p.relative_to(root).as_posix(): p for p in root.rglob("*.nc")} for root in (counted, published)]
    different = sorted(sides[0].keys() ^ sides[1].keys())
    for name in sorted(sides[0].keys() & sides[1].keys()):
        lines = list(nc_same.compare(sides[0][name], sides[1][name]))
        print(*(f"DATA-DIFF {name} {line}" for line in lines), sep="\n", end="\n" if lines else "")
        different += [name] if lines else []
    print(f"{len(sides[0])} NetCDF files against the published reference, {len(different)} differences {different or ''}")
    if different or not sides[0]:
        sys.exit("The counts are not usable: the counting run is not the published one")


def main():
    import netCDF4 as nc

    counted, published, restart = (Path(x) for x in sys.argv[1:4])
    plan = json.loads((counted / "plan.json").read_text())
    with nc.Dataset(counted / "init" / plan["init_file"]) as data:
        columns = len(data.dimensions["nCells"])
    # the time steps of each phase: one call of kessler a step on one rank
    phases = {"steps": (counted / "steps", plan["bisection_steps"]), "forecast": (counted / "forecast", plan["forecast_steps"]),
              "restart": (restart, plan["forecast_steps"] - plan["restart_seconds"] // plan["dt_seconds"])}
    same_files(counted, published)
    most = 0
    for phase, (directory, steps) in phases.items():
        calls = read_counts(directory / "kessler_count.txt", steps, columns)
        most = max(most, *(c[0] for c in calls))
        print(*summary(phase, calls), sep="\n")
    print(f"ALL PHASES COUNTED: {sum(n for _, n in phases.values())} calls of {columns} columns, most sub-steps {most}")


if __name__ == "__main__":
    main()
