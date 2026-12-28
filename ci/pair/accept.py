#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""A reference of digests from two jobs, one on each CPU vendor.

    accept.py make OUT INTEL AMD      INTEL, AMD: result directories of one case (an artifact pair-*, its directory CASE); writes OUT/PRECISION/CASE
    accept.py archive MANIFEST DIR    an unpacked reference of mpasref (its directory CASE) has the digests of MANIFEST (mpas.json.gz)
    accept.py check DIR               the directory is complete and its two results still say what the acceptance says

What is kept: mpas.json.gz (the digests, equal on both), acceptance.json, and for each vendor result.json, provenance.json, recipe.tar.gz and job.log.
Refused: any verdict but SAME, a planted difference, two results of one run or one vendor, another recipe, commit or input, trials the rules do not allow."""
from datetime import datetime, timedelta
import hashlib
import json
from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import cases
import digest
import port
from acceptance import SAME_INPUTS

VENDORS = {"GenuineIntel": "intel", "AuthenticAMD": "amd"}
KEPT = ("result.json", "provenance.json", "recipe.tar.gz", "job.log")
INPUTS = (*SAME_INPUTS, "mesh", "input_asset", "grid_source_sha256", "sfc_first_guess_sha256", "iau_first_guess_sha256", "ugwp_inputs_sha256", "gocart_sha256",
          "thompson_tables_sha256", "plan", "trials")


class Refused(ValueError):
    pass


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def side(directory):
    """(result, provenance, manifest) of one job, each checked against the others"""
    result, made = (json.loads((directory / name).read_text()) for name in ("result.json", "provenance.json"))
    manifest = digest.check(digest.load(directory / "mpas.json.gz"))
    case = result["case"]
    if result["verdict"] != "SAME" or "planted" in result:
        raise Refused(f"{case}: {result['verdict']}{' with a planted difference' if 'planted' in result else ''}")
    if (manifest["case"], manifest["precision"], manifest["sha256"]) != (case, result["precision"], result["manifest_sha256"]):
        raise Refused(f"{case}: the digests are not those of the result")
    if list(made["cases"]) != [case] or made["workflow"] != result["workflow"] or made["environment"]["cpu"]["vendor_id"] != result["cpu"]["vendor_id"]:
        raise Refused(f"{case}: provenance.json is that of another run")
    if made["mpas"]["precision"] != {"dbl": "double", "sgl": "single"}[result["precision"]]:
        raise Refused(f"{case}: another precision")
    if result["trials"] != (1 if case in cases.ONE_TRIAL_CASES else 2) or made["cases"][case]["trials"] != result["trials"]:
        raise Refused(f"{case}: {result['trials']} trials")
    net = sum(f["kind"] == "netcdf" and f["phase"] in result["compared"]["phases"] for f in manifest["files"])
    if not net or result["compared"]["netcdf_files"] != net or {f["phase"] for f in manifest["files"]} != {*result["compared"]["phases"], *result["compared"]["inputs"]}:
        raise Refused(f"{case}: {result['compared']} is not all of the manifest")
    last = (directory / "job.log").read_text(errors="replace").splitlines()[-1:]
    if not last or not last[0].startswith(f"VERDICT {case} ") or last[0].split()[3:5] != ["SAME", manifest["sha256"]]:
        raise Refused(f"{case}: the log ends with {last}")
    return result, made, manifest


def judge(directories):
    sides = [side(d) for d in directories]
    (r, p, m), (s, q, n) = sides
    if [x["cpu"]["vendor_id"] for x in (r, s)] != list(VENDORS):
        raise Refused(f"the CPU vendors are {r['cpu']['vendor_id']} and {s['cpu']['vendor_id']}")
    # one workflow run holds both vendors' jobs, so the job is told by run, attempt of the case and vendor
    if not r["workflow"]["GITHUB_RUN_ID"] or not s["workflow"]["GITHUB_RUN_ID"] or r["attempt"] == s["attempt"]:
        raise Refused("the two results are of one job or have no run")
    if lines := digest.compare(m, n):
        raise Refused("Intel and AMD differ: " + "; ".join(lines[:10]))
    case = r["case"]
    for what, a, b in (("data commit", r["workflow"]["GITHUB_SHA"], s["workflow"]["GITHUB_SHA"]), ("MPAS", p["mpas"], q["mpas"]),
                       ("CPPMPAS commit", r["cppmpas"]["commit"], s["cppmpas"]["commit"]), ("MPAS build", p["build"], q["build"]),
                       ("CPPMPAS build", r["cppmpas"]["executables_sha256"], s["cppmpas"]["executables_sha256"]), ("preload", p["run"]["ld_preload"], q["run"]["ld_preload"]),
                       ("compared files", r["compared"], s["compared"]), ("packages", p["environment"]["package_versions"], q["environment"]["package_versions"]),
                       *((key, p["cases"][case].get(key), q["cases"][case].get(key)) for key in INPUTS)):
        if a != b:
            raise Refused(f"{case}: another {what}")
    return {"schema": "cppmpas-digest-acceptance/1", "case": case, "precision": r["precision"], "ranks": m["ranks"], "manifest_sha256": m["sha256"],
            "counts": m["counts"], "trials": r["trials"], "data_commit": r["workflow"]["GITHUB_SHA"], "mpas": p["mpas"], "build_sha256": p["build"]["asset_sha256"],
            "cppmpas": {"commit": r["cppmpas"]["commit"], "pending_runs": r["cppmpas"]["pending_runs"]}, "compared": r["compared"],
            "runs": [{"cpu": x["cpu"], "workflow": x["workflow"], "attempt": x["attempt"]} for x in (r, s)],
            "files": {f"{name}/{f}": sha(d / f) for name, d in zip(VENDORS.values(), directories, strict=True) for f in KEPT}}


def make(out, directories):
    record = judge(directories)
    target = out / record["precision"] / record["case"]
    target.mkdir(parents=True)  # an accepted reference is never written over
    for name, directory in zip(VENDORS.values(), directories, strict=True):
        (target / name).mkdir()
        for file in KEPT:
            shutil.copyfile(directory / file, target / name / file)
    shutil.copyfile(directories[0] / "mpas.json.gz", target / "mpas.json.gz")
    (target / "acceptance.json").write_text(json.dumps(record, indent=1, sort_keys=True) + "\n")
    check(target)
    return target


def check(target):
    record = json.loads((target / "acceptance.json").read_text())
    if record["files"] != {f"{n}/{f}": sha(target / n / f) for n in VENDORS.values() for f in KEPT}:
        raise Refused("a kept file is not the accepted one")
    results = [json.loads((target / n / "result.json").read_text()) for n in VENDORS.values()]
    if [r["cpu"]["vendor_id"] for r in results] != list(VENDORS) or any(r["verdict"] != "SAME" or r["manifest_sha256"] != record["manifest_sha256"] for r in results):
        raise Refused("the results are not two of SAME")
    manifest = digest.check(digest.load(target / "mpas.json.gz"))
    if manifest["sha256"] != record["manifest_sha256"] or (manifest["precision"], manifest["case"]) != (record["precision"], record["case"]):
        raise Refused("the digests are not the accepted ones")
    return record


def archive(manifest, directory):
    """(files compared, states the archive does not hold by plan): every other file of the manifest is there, and no other NetCDF file"""
    digest.check(manifest)
    plan = json.loads((directory / "plan.json").read_text())
    if plan["case"] != manifest["case"]:
        raise Refused(f"the archive is of {plan['case']}")
    dropped = set()  # as cases.after_phase
    if "state_steps" in plan:
        start = datetime.strptime(cases.nml_value((directory / "forecast" / "namelist.atmosphere").read_text(), "config_start_time"), "%Y-%m-%d_%H:%M:%S")
        dropped = {("forecast", cases.expand(plan["bisection_template"], start + timedelta(seconds=n * plan["dt_seconds"])))
                   for n in range(plan["forecast_steps"] + 1) if n not in plan["state_steps"]}
    listed = {(f["phase"], f["path"]) for f in manifest["files"]}
    held = {(phase, name) for phase, name in listed if (directory / phase / name).is_file() and not (directory / phase / name).is_symlink()}
    more = {(phase, p.relative_to(directory / phase).as_posix()) for phase in {f["phase"] for f in manifest["files"]} for p in (directory / phase).rglob("*.nc") if not p.is_symlink()}
    if listed - held != dropped & listed or not dropped <= listed or more - listed:
        raise Refused(f"other files: missing {sorted(listed - held - dropped)}, more {sorted(more - listed)}")
    known = port.ancestors(directory, plan)
    bare = lambda item: {k: v for k, v in item.items() if k not in ("phase", "path")}
    sides = [[(f["phase"], f["path"], make(f)) for f in manifest["files"] if (f["phase"], f["path"]) in held]
             for make in (bare, lambda f: digest.entry(directory / f["phase"] / f["path"], known))]
    if lines := digest.compare(*(digest.manifest(manifest["case"], manifest["precision"], manifest["ranks"], side) for side in sides)):
        raise Refused("; ".join(lines[:20]))
    return len(held), len(dropped)


if __name__ == "__main__":
    try:
        if len(sys.argv) == 5 and sys.argv[1] == "make":
            print(make(Path(sys.argv[2]), [Path(sys.argv[3]), Path(sys.argv[4])]))
        elif len(sys.argv) == 4 and sys.argv[1] == "archive":
            print("%d files have the digests of the manifest; %d states are not in the archive by plan" % archive(digest.load(Path(sys.argv[2])), Path(sys.argv[3])))
        elif len(sys.argv) == 3 and sys.argv[1] == "check":
            print(f"accepted {check(Path(sys.argv[2]))['manifest_sha256']}")
        else:
            sys.exit(__doc__)
    except (OSError, ValueError, KeyError) as error:
        sys.exit(f"accept.py: {type(error).__name__}: {error}")
