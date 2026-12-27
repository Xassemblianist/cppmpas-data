#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""warm.py COUNTED PUBLISHED: two directories of DT121, DT130 or DT134 (or the same with A), one run with thompson_count.patch, one published. Every NetCDF file must
be the same, every model run must have one line of counts for each call of the scheme, and in the forecast and the restarted run the branch
`dt > 120` must have moved cloud water that snow or graupel had collected."""
import json
from pathlib import Path
import re
import sys

LINE = re.compile(r"call (\d+) levels (\d+) snow (\d+) graupel (\d+)")


def read_warm(path, calls, moved=True):
    rows = []
    for number, text in enumerate(path.read_text().splitlines(), 1):
        match = LINE.fullmatch(text)
        if not match or int(match[1]) != number:
            raise ValueError(f"{path}, line {number}: not call {number}'s counts")
        levels, snow, graupel = (int(match[i]) for i in (2, 3, 4))
        if max(snow, graupel) > levels:
            raise ValueError(f"{path}, line {number}: more levels with a rate than levels in the branch")
        rows.append((levels, snow, graupel))
    if len(rows) != calls:
        raise ValueError(f"{path}: {len(rows)} calls, expected {calls}")
    if moved and not any(snow or graupel for _, snow, graupel in rows):
        raise ValueError(f"{path}: the branch moved nothing in any call")
    return rows


def main():
    import count

    counted, published = Path(sys.argv[1]), Path(sys.argv[2])
    plan = json.loads((counted / "plan.json").read_text())
    calls = max(round(plan["dt_seconds"] / 90), 1)  # of the scheme a step (mpas_atmphys_manager.F, n_microp)
    count.same_files(counted, published)
    for phase, steps in (("steps", plan["bisection_steps"]), ("forecast", plan["forecast_steps"]),
                         ("restart", plan["restart_run"]["run_seconds"] // plan["dt_seconds"])):
        rows = read_warm(counted / phase / "warm_count.txt", steps * calls, phase != "steps")  # snow first falls below 0 C after 43 min
        print(f"{phase}: {len(rows)} calls; levels in the branch, with cloud water collected by snow, by graupel, by call:",
              *("/".join(map(str, row)) for row in rows))
    print("THE BRANCH MOVED CLOUD WATER IN THE FORECAST AND THE RESTARTED RUN")


if __name__ == "__main__":
    main()
