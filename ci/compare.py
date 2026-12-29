#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare two extracted reference archives file by file: ci/compare.py LEFT RIGHT.

Every file of every case directory must be on both sides and the same: NetCDF files by ci/nc_same.py (format,
dimensions, attributes and raw value bytes; only MPAS's random file_id characters are not compared), every
other file byte for byte. MPAS's own logs (log.*, mpiexec.log) hold timings and are not compared. The two
archives must come from the same build asset; provenance.json is not compared (it records the runner), but
the runner CPU, commit and build of each side are printed. recipe/ (the ci/ scripts and workflows of the
commit that made the reference) is compared too, but a difference there is only reported: two references
dispatched from different commits with the same build may differ in it. Exits 1 on any other difference.

With --map LEFTCASE=RIGHTCASE[,...] only those case directories are compared, each left case with its right case
(a multi-rank case of ci/cases.py PARALLEL_CASES with its one-rank case): the same rules, except that the expected
differences are reported and not counted: plan.json (case name, ranks, partition), the partition file in the left
package/, and the global attribute `history` of the model outputs ('mpirun -n N ./atmosphere_model',
mpas_subdriver.F:499-511). Every NetCDF file is listed as VALUES-SAME (every variable's bytes equal) or VALUES-DIFF
with the variables that differ.
"""
import argparse
import json
from pathlib import Path

import acceptance
import nc_same

SKIPPED_TOP = {"provenance.json", "SHA256SUMS"}


def compared(path):
    return not (path.name.startswith("log.") or path.name == "mpiexec.log")


def files(root):
    return {path.relative_to(root).as_posix(): path for path in root.rglob("*")
            if path.is_file() and compared(path)}


def compare_mapped(left_root, right_root, pairs):
    """--map: each left case directory against its right case directory."""
    failures = nc_files = value_diffs = 0
    for left_case, right_case in pairs:
        left, right = files(left_root / left_case), files(right_root / right_case)
        plan = json.loads((left_root / left_case / "plan.json").read_text())
        partition = f"package/{plan.get('partition_file')}"
        print(f"== {left_case} ({plan.get('mpi_ranks', 1)} ranks, {plan.get('partition_file')}) vs {right_case}")
        for name in sorted(left.keys() | right.keys()):
            if name == "plan.json":
                print(f"EXPECTED plan.json differs: case, base_case, mpi_ranks, partition_file, partition_cells")
            elif name not in left or name not in right:
                if name == partition and name in left:
                    print(f"EXPECTED {name} only in {left_case}")
                else:
                    print(f"MISSING {name} only in {left_case if name in left else right_case}")
                    failures += 1
            elif nc_same.is_netcdf(left[name]):
                nc_files += 1
                differences = list(nc_same.compare(left[name], right[name]))
                values = [d for d in differences if " value bytes differ " in d]
                other = [d for d in differences if d not in values]
                history = "global attributes ['history']"
                for difference in other:
                    print(f"{'EXPECTED' if difference == history else 'DATA-DIFF'} {name} {difference}")
                failures += sum(d != history for d in other) + bool(values)
                value_diffs += bool(values)
                print(f"VALUES-{'DIFF' if values else 'SAME'} {name}"
                      + (": " + ", ".join(d.split(" value bytes")[0] for d in values) if values else ""))
            elif left[name].read_bytes() != right[name].read_bytes():
                print(f"FILE-DIFF {name}")
                failures += 1
    print(f"{nc_files} NetCDF files compared, {value_diffs} with different values, {failures} differences")
    return 1 if failures or not nc_files else 0


def main():
    cli = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    cli.add_argument("left", type=Path)
    cli.add_argument("right", type=Path)
    cli.add_argument("--map", default="", help="LEFTCASE=RIGHTCASE[,...]: compare only these case directories")
    cli.add_argument("--record", type=Path, help="write the acceptance record of ci/acceptance.py here (with --sha256)")
    cli.add_argument("--sha256", nargs=2, metavar=("LEFT", "RIGHT"), help="the SHA-256 of the two joined archives")
    args = cli.parse_args()
    if args.record and (args.map or not args.sha256):
        cli.error("--record needs --sha256 and goes without --map")
    receipts = [json.loads((side / "provenance.json").read_text()) for side in (args.left, args.right)]
    for side, receipt in zip((args.left, args.right), receipts):
        cpu = receipt["environment"]["cpu"]
        print(f"{side.name}: {receipt['tag']}, run {receipt['workflow']['GITHUB_RUN_ID']}, "
              f"{cpu.get('vendor_id')} {cpu.get('model name')}, commit {receipt['workflow'].get('GITHUB_SHA')}, "
              f"build {receipt['build']['asset_sha256']}")
    failures = 0
    if receipts[0]["build"]["asset_sha256"] != receipts[1]["build"]["asset_sha256"]:
        print("BUILD-DIFF the two references come from different build assets")
        failures += 1
    if args.map:
        pairs = [tuple(item.split("=")) for item in args.map.split(",") if item]
        if not pairs or any(len(pair) != 2 or not all(pair) for pair in pairs):
            raise SystemExit(f"--map expects LEFTCASE=RIGHTCASE[,...], got {args.map!r}")
        return 1 if compare_mapped(args.left, args.right, pairs) or failures else 0
    left, right = files(args.left), files(args.right)
    names = sorted((left.keys() | right.keys()) - SKIPPED_TOP)
    nc_files = 0
    for name in names:
        if name not in left or name not in right:
            side = "left" if name in left else "right"
            if name.startswith("recipe/"):  # another case's recipe added between the two runs, as RECIPE-DIFF
                print(f"RECIPE-MISSING {name} only in {side} (reported, not a failure)")
            else:
                print(f"MISSING {name} only in {side}")
                failures += 1
        elif nc_same.is_netcdf(left[name]):
            differences = list(nc_same.compare(left[name], right[name]))
            for difference in differences:
                print(f"DATA-DIFF {name} {difference}")
            failures += bool(differences)
            nc_files += 1
        elif left[name].read_bytes() != right[name].read_bytes():
            if name.startswith("recipe/"):
                print(f"RECIPE-DIFF {name} (reported, not a failure)")
            else:
                print(f"FILE-DIFF {name}")
                failures += 1
    print(f"{len(names)} files compared ({nc_files} NetCDF), "
          f"{failures} differences")
    if failures or not nc_files:
        return 1
    if args.record:
        needed = [case for r in receipts for case, c in r["cases"].items() if c["trials"] < 2]
        try:
            record = acceptance.make(receipts, args.sha256, len(names), nc_files)
        except acceptance.Refused as error:
            print(f"No acceptance record: {error}")
            return 1 if needed else 0  # two releases of two trials each may be compared for other reasons
        args.record.write_text(json.dumps(record, indent=2) + "\n")
        print(f"Acceptance record: {', '.join(record['cases'])}, {record['releases'][0]['tag']} and {record['releases'][1]['tag']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
