#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""The acceptance record of a reference made with one trial a job (ci/cases.py ONE_TRIAL_CASES).

Such a release was compared with nothing. It becomes a reference when a second release of the same case exists that another workflow
run made on the other CPU vendor, and ci/compare.py found no difference between the two. The workflow refcompare then writes this
record (artifact `acceptance`). CPPMPAS keeps it in ci/acceptance/ and refuses the archive without it.

    acceptance.py check RECORD TAG SHA256   the record is complete and names this release with this archive
"""
import json
from pathlib import Path
import sys

VENDORS = {"GenuineIntel", "AuthenticAMD"}
SAME_INPUTS = ("input_sha256", "mesh_sha256", "partition", "package_files_sha256", "lbc_first_guess_sha256", "geog_sha256",
               "region_tool_sha256")


class Refused(ValueError):
    pass


def make(receipts, archives, files, nc_files, environ=None):
    """The record of two releases that ci/compare.py found equal: their provenance.json, the SHA-256 of their archives, what was compared."""
    import os

    environ = os.environ if environ is None else environ
    left, right = receipts
    if left["cases"].keys() != right["cases"].keys() or not left["cases"]:
        raise Refused(f"the releases hold different cases: {sorted(left['cases'])} and {sorted(right['cases'])}")
    for case in left["cases"]:
        for key in SAME_INPUTS:
            if left["cases"][case].get(key) != right["cases"][case].get(key):
                raise Refused(f"{case}: another {key}")
    record = {
        "cases": sorted(left["cases"]), "precision": left["mpas"]["precision"], "mpas_commit": left["mpas"]["commit"],
        "build_sha256": left["build"]["asset_sha256"],
        "inputs": {case: {key: c[key] for key in ("input_asset", "input_sha256", "mesh", "mesh_sha256")} for case, c in left["cases"].items()},
        "releases": [{
            "tag": r["tag"], "archive_sha256": archive, "repository": r["workflow"]["GITHUB_REPOSITORY"],
            "run_id": r["workflow"]["GITHUB_RUN_ID"], "run_attempt": r["workflow"]["GITHUB_RUN_ATTEMPT"],
            "commit": r["workflow"]["GITHUB_SHA"], "cpu_vendor": r["environment"]["cpu"]["vendor_id"],
            "cpu_model": r["environment"]["cpu"]["model name"], "trials": {case: c["trials"] for case, c in r["cases"].items()},
        } for r, archive in zip(receipts, archives, strict=True)],
        "comparison": {"run_id": environ.get("GITHUB_RUN_ID", ""), "run_attempt": environ.get("GITHUB_RUN_ATTEMPT", ""),
                       "commit": environ.get("GITHUB_SHA", ""), "files": files, "netcdf_files": nc_files, "differences": 0},
    }
    if any(r["mpas"] != left["mpas"] or r["build"]["asset_sha256"] != record["build_sha256"] for r in receipts):
        raise Refused("another MPAS build or precision")
    check(record)
    return record


def check(record, tag=None, archive=None):
    """Raises Refused unless the record is one of two different runs on the two vendors without a difference (and names the release)."""
    try:
        a, b = record["releases"]
        comparison = record["comparison"]
        if a["tag"] == b["tag"] or a["run_id"] == b["run_id"]:
            raise Refused("the two releases are not from two workflow runs")
        if a["archive_sha256"] == b["archive_sha256"]:
            raise Refused("the two releases are the same archive")
        if {a["cpu_vendor"], b["cpu_vendor"]} != VENDORS:
            raise Refused(f"the CPU vendors are {a['cpu_vendor']} and {b['cpu_vendor']}, not one of each")
        if comparison["differences"] != 0 or isinstance(comparison["differences"], bool) or comparison["netcdf_files"] < 1:
            raise Refused("the comparison found differences or compared nothing")
        if comparison["run_id"] in ("", a["run_id"], b["run_id"]):
            raise Refused("the comparison has no workflow run of its own")
        for text in (a["archive_sha256"], b["archive_sha256"], record["build_sha256"], *(c[k] for c in record["inputs"].values() for k in ("input_sha256", "mesh_sha256"))):
            if len(text) != 64 or set(text) - set("0123456789abcdef"):
                raise Refused(f"{text!r} is no SHA-256")
        if not record["cases"] or set(record["cases"]) != set(record["inputs"]) or record["precision"] not in ("double", "single"):
            raise Refused("the cases, their inputs or the precision are missing")
        if tag is not None and not any(r["tag"] == tag and r["archive_sha256"] == archive for r in (a, b)):
            raise Refused(f"the record does not name {tag} with the archive {archive}")
    except (KeyError, TypeError, ValueError) as error:
        if isinstance(error, Refused):
            raise
        raise Refused(f"the record is incomplete: {error!r}") from error


if __name__ == "__main__":
    if len(sys.argv) != 5 or sys.argv[1] != "check":
        sys.exit(__doc__)
    try:
        check(json.loads(Path(sys.argv[2]).read_text()), sys.argv[3], sys.argv[4])
    except (OSError, ValueError) as error:
        sys.exit(f"acceptance.py: {sys.argv[3]}: {error}")
    print(f"{sys.argv[3]}: accepted by {sys.argv[2]}")
