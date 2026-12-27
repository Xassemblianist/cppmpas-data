#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""count.py COUNTED PUBLISHED: two directories of the same case, one run with kessler_count.patch, one published.
Every NetCDF file must be the same on both sides (ci/nc_same.py); then the sub-steps of every phase are summed up."""
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
LINE = re.compile(r"call (\d+) max_passes (\d+) column (\d+) grew (\d+) passes((?: \d+){33}) first((?: \d+){33})")


def read_counts(path):
    calls = []
    for number, text in enumerate(path.read_text().splitlines(), 1):
        match = LINE.fullmatch(text)
        if not match or int(match[1]) != number:
            raise ValueError(f"{path}, line {number}: not call {number}'s counts")
        passes, first = ([int(x) for x in match[i].split()] for i in (5, 6))
        if sum(passes) != sum(first) or not sum(passes) or (int(match[2]) < 32 and max(n for n in range(33) if passes[n]) != int(match[2])):
            raise ValueError(f"{path}, line {number}: the counts do not add up")
        calls.append((int(match[2]), int(match[3]), int(match[4]), passes, first))
    if not calls:
        raise ValueError(f"{path} is empty")
    return calls


def histogram(rows):
    return ", ".join(f"{n if n < 32 else '32 or more'}: {sum(r[n] for r in rows)}" for n in range(33) if any(r[n] for r in rows))


def summary(phase, calls):
    most = max(c[0] for c in calls)
    at = next(i for i, c in enumerate(calls) if c[0] == most)
    started = max(n for c in calls for n in range(33) if c[4][n])
    return [f"{phase}: {len(calls)} calls of {sum(calls[0][3])} columns; most sub-steps {most} (first in call {at + 1}, column {calls[at][1]}); "
            f"largest first count {started}; the count grew within a fall {sum(c[2] for c in calls)} times",
            f"  columns by sub-steps done: {histogram([c[3] for c in calls])}",
            f"  columns by first count:    {histogram([c[4] for c in calls])}",
            f"  most sub-steps by call:    {' '.join(str(c[0]) for c in calls)}"]


def main():
    import nc_same

    counted, published = Path(sys.argv[1]), Path(sys.argv[2])
    sides = [{p.relative_to(root).as_posix(): p for p in root.rglob("*.nc")} for root in (counted, published)]
    different = sorted(sides[0].keys() ^ sides[1].keys())
    for name in sorted(sides[0].keys() & sides[1].keys()):
        lines = list(nc_same.compare(sides[0][name], sides[1][name]))
        print(*(f"DATA-DIFF {name} {line}" for line in lines), sep="\n", end="\n" if lines else "")
        different += [name] if lines else []
    print(f"{len(sides[0])} NetCDF files against the published reference, {len(different)} differences {different or ''}")
    files = sorted(counted.glob("*/kessler_count.txt"))
    for path in files:
        print(*summary(path.parent.name, read_counts(path)), sep="\n")
    if different or not sides[0] or not files:
        sys.exit("The counts are not usable: the counting run is not the published one, or nothing was counted")


if __name__ == "__main__":
    main()
