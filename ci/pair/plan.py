#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""The jobs of a batch: which cases share a runner. Nothing is split by hand.

    plan.py --vendor GenuineIntel|AuthenticAMD [--flavours double,single] [--minutes FILE] [--number N] [--done DIR ... --commits PORT DATA] CASE...

Prints the JSON list that the workflow pair takes as `jobs`. minutes.tsv holds the time of one case in a job without the job's own start (START): MPAS's
trials and CPPMPAS; a case without a row is an error, not a guess. A job is filled up to TARGET minutes, the longest cases first, and only with cases that may
share one (ci/cases.py check_job: none of DISK_GIB; the same swap file). One vendor a run: an acceptance needs two
workflow runs. --done: result directories (artifacts pair-*). A case is left out only if its result there is of these commits of CPPMPAS and of this repository
and passes everything that accept.py asks of one side; every other one is planned again."""
import argparse
import csv
import json
import os
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import cases

START, TARGET, LONGEST = 8, 100, 355  # minutes: the job's own start (images, inputs), a full job, GitHub's limit
COLUMNS = {("double", "GenuineIntel"): "dbl_intel", ("double", "AuthenticAMD"): "dbl_amd", ("single", "GenuineIntel"): "sgl_intel", ("single", "AuthenticAMD"): "sgl_amd"}
NUMBERS = {"GenuineIntel": 1, "AuthenticAMD": 2}


def table(path):
    with Path(path).open(newline="") as file:
        rows = list(csv.DictReader((line for line in file if not line.startswith("#")), delimiter="\t"))
    out = {row["case"]: {key: float(row[key]) for key in COLUMNS.values()} for row in rows}
    if len(out) != len(rows):
        raise ValueError(f"{path}: a case twice")
    return out


def finished(directories, port_commit, data_commit):
    """{(case, flavour, vendor)} that need no other run (accept.py accepted_part)"""
    import accept

    return {done for directory in directories for path in Path(directory).rglob("result.json")
            if (done := accept.accepted_part(path.parent, port_commit, data_commit))}


def pack(selected, flavours, vendors, minutes, done=(), number=1):
    if not selected or len(selected) != len(set(selected)):
        raise ValueError("no case, or one twice")
    if unknown := [c for c in selected if c not in cases.CASES]:
        raise ValueError(f"unknown cases {' '.join(unknown)}")
    if missing := [c for c in selected if c not in minutes]:
        raise ValueError(f"no time in minutes.tsv for {' '.join(missing)}")
    jobs = []
    for flavour in flavours:
        for vendor in vendors:
            groups = []  # [minutes, swap, alone, cases]
            left = [c for c in selected if (c, flavour, vendor) not in done and not (flavour == "double" and c in cases.SINGLE_ONLY)]
            for case in sorted(left, key=lambda c: (-minutes[c][COLUMNS[flavour, vendor]], c)):
                need, swap, alone = minutes[case][COLUMNS[flavour, vendor]], cases.SWAP_GIB.get(case, 0), case in cases.DISK_GIB
                if need <= 0 or need + START > LONGEST - 30:
                    raise ValueError(f"{case} {flavour} {vendor}: {need} minutes do not fit a job")
                place = next((g for g in groups if not alone and not g[2] and g[1] == swap and g[0] + need <= TARGET), None)
                if place:
                    place[0] += need
                    place[3].append(case)
                else:
                    groups.append([START + need, swap, alone, [case]])
            for i, (total, _, _, names) in enumerate(groups, 1):
                cases.check_job(names)
                jobs.append({"id": f"{'dbl' if flavour == 'double' else 'sgl'}-{'intel' if vendor == 'GenuineIntel' else 'amd'}-{i:02d}", "flavour": flavour,
                             "vendor": vendor, "cases": " ".join(names), "number": f"{number + NUMBERS[vendor] - 1:03d}",
                             # half as long again, and the quarter of an hour that host.sh keeps for the end
                             "minutes": min(LONGEST, max(60, round(total * 1.5) + 15))})
    if len(jobs) > 256:
        raise ValueError(f"{len(jobs)} jobs: GitHub takes 256")
    return jobs


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    cli.add_argument("--flavours", default="double,single")
    cli.add_argument("--vendor", required=True, choices=list(NUMBERS))
    cli.add_argument("--commits", nargs=2, metavar=("PORT", "DATA"))
    cli.add_argument("--minutes", type=Path, default=HERE / "minutes.tsv")
    cli.add_argument("--number", type=int, default=1, help="of the first archive (archive_cases)")
    cli.add_argument("--done", type=Path, action="append", default=[])
    cli.add_argument("cases", nargs="+")
    args = cli.parse_args(argv)
    flavours, vendors = args.flavours.split(","), [args.vendor]
    if os.environ.get("REPLAY") and (args.done or args.commits):
        raise ValueError("replay uses the recorded commits, without --done or --commits")
    if args.done and not (args.commits and all(re.fullmatch("[0-9a-f]{40}", c) for c in args.commits)):
        raise ValueError("--done needs --commits: the full hashes of CPPMPAS and of this repository")
    if args.commits and args.commits != [os.environ.get("CPPMPAS_COMMIT"), os.environ.get("DATA_COMMIT")]:
        raise ValueError("--commits differs from the requested commits")
    if len(set(flavours)) != len(flavours):
        raise ValueError("duplicate flavour")
    if os.environ.get("PLANT") and (len(flavours) != 1 or os.environ["PLANT"].split(":")[0] not in args.cases or args.done):
        raise ValueError("plant needs its case and one precision, without --done")
    if any((f, v) not in COLUMNS for f in flavours for v in vendors):
        raise ValueError("unknown flavour or vendor")
    spoiled = {word.split("@")[-1].split(":")[0] for word in os.environ.get("SPOIL", "").split()}
    if spoiled and (args.done or spoiled != set(args.cases)):
        raise ValueError(f"a batch with SPOIL has the cases that it names, {' '.join(sorted(spoiled))}, and no other, without --done")
    done = finished(args.done, *args.commits) if args.done else ()
    jobs = pack(args.cases, flavours, vendors, table(args.minutes), done, args.number)
    if plant := os.environ.get("PLANT"):
        if sum(plant.split(":")[0] in j["cases"].split() for j in jobs) != 1:
            raise ValueError("plant needs exactly one scheduled case")
    if not {(c, f) for c in spoiled for f in flavours} <= {(c, j["flavour"]) for j in jobs for c in j["cases"].split()}:
        raise ValueError("SPOIL: a case has no job in one of the precisions")
    print(json.dumps(jobs))


if __name__ == "__main__":
    try:
        main()
    except ValueError as error:
        sys.exit(f"plan.py: {error}")
