#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""The results of the workflow pair, and a reference of digests from two runs, one on each CPU vendor.

    accept.py collect JOBS DIR        DIR holds the artifacts pair-* of the jobs JOBS (JSON of plan.py): every planned case has a result of its own run.
                                      Exit status 0 only if all are SAME, or, with PLANT, if exactly the planted case is PLANTED there and only there
    accept.py both ROOT OUT INTEL AMD CASES    requires INTEL_ATTEMPT, AMD_ATTEMPT, CPPMPAS_COMMIT and DATA_COMMIT
    accept.py make OUT INTEL AMD      INTEL, AMD: result directories of one case (an artifact pair-*, its directory CASE); writes OUT/PRECISION/CASE
    accept.py archive MANIFEST DIR    an unpacked reference of mpasref (its directory CASE) has the digests of MANIFEST (mpas.json.gz)
    accept.py check DIR               an accepted reference still passes everything that `make` asks for

What is kept: mpas.json.gz (the digests, equal on both), acceptance.json, and for each vendor result.json, provenance.json, recipe.tar.gz and job.log.
A value that is missing is a refusal, on one side or on both."""
from datetime import datetime, timedelta
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import sys
import tarfile

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import audit
import cases
import digest
import receipt
from receipt import Refused

VENDORS = {"GenuineIntel": "intel", "AuthenticAMD": "amd"}
FLAVOURS = {"dbl": "double", "sgl": "single"}
KEPT = ("result.json", "provenance.json", "recipe.tar.gz", "job.log")
# What ci/ref.py records of a case's inputs, and which cases must have it: missing on both sides is not equal
base_of = lambda case: cases.PARALLEL_CASES.get(b := cases.STREAMS_CASES.get(case, case), (b, 1))[0]
INPUTS = {
    "input_asset": lambda case, plan: True, "input_sha256": lambda case, plan: True, "mesh": lambda case, plan: True, "mesh_sha256": lambda case, plan: True,
    "partition": lambda case, plan: True, "package_files_sha256": lambda case, plan: True, "plan": lambda case, plan: True, "trials": lambda case, plan: True,
    "lbc_first_guess_sha256": lambda case, plan: base_of(case) in cases.LBC_CASES,
    "region_tool_sha256": lambda case, plan: base_of(case) in cases.LBC_CASES or base_of(case) in cases.make_mesh.ROTATED,
    "grid_source_sha256": lambda case, plan: base_of(case) in cases.JW_GRIDS, "sfc_first_guess_sha256": lambda case, plan: base_of(case) in cases.SFC_CASES,
    "iau_first_guess_sha256": lambda case, plan: base_of(case) in cases.IAU_CASES, "geog_sha256": lambda case, plan: bool(plan.get("geog_datasets")),
    "ugwp_inputs_sha256": lambda case, plan: bool(plan.get("ugwp")), "gocart_sha256": lambda case, plan: bool(plan.get("gocart")),
    "thompson_tables_sha256": lambda case, plan: bool(plan.get("thompson_tables")),
    "level_init": lambda case, plan: "layers" in plan}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def need(value, what, pattern=None):
    """value, unless it is missing or empty (or not of the pattern)"""
    if value in (None, "", {}, [], ()) or pattern and not (isinstance(value, str) and re.fullmatch(pattern, value)):
        raise Refused(f"{what} is missing or no proper value: {value!r}")
    return value


HASH, COMMIT = "(sha256:)?[0-9a-f]{64}", "[0-9a-f]{40}"


def plant_at(result, manifest, request):
    """The planted change is the requested one, and the only difference (pair.py plant compared all files again)"""
    match = re.fullmatch(r"(\w+):(\w+)/([^:]+):(\w+):(\d+)(?::(\d+))?", request)
    if not match or match[1] != result["case"] or request != result.get("planted") or result.get("differed"):
        raise Refused("wrong plant")
    _, phase, name, var, record, element = match.groups()
    field, = [v for f in manifest["files"] if (f["phase"], f["path"]) == (phase, name) for v in f["variables"] if v["name"] == var]
    position, index = int(element) if element else math.prod(field["shape"][1:]) - 1, []
    for size in reversed(field["shape"][1:]):
        position, i = divmod(position, size)
        index.insert(0, i)
    change = dict(result["change"])
    left, right = change.pop("bits")
    if change != dict(count=1, phase=phase, file=name, variable=var, index=[int(record), *index]) or int(left, 16) ^ int(right, 16) != 1:
        raise Refused("wrong plant location or bits")


def side(directory, manifest=None, plant=""):
    """(result, provenance, manifest, texts) of one job, complete and consistent in itself"""
    result, made = (json.loads((directory / name).read_text()) for name in ("result.json", "provenance.json"))
    manifest = digest.check(digest.load(manifest or directory / "mpas.json.gz"))
    case = result["case"]
    if plant and result["verdict"] == "PLANTED":
        plant_at(result, manifest, plant)
    elif result["verdict"] != "SAME" or "planted" in result or "spoiled" in result or result.get("differed"):
        raise Refused(f"{case}: {result['verdict']}{' with a planted difference' if 'planted' in result or 'spoiled' in result else ''}")
    if (manifest["case"], manifest["precision"], manifest["sha256"], manifest["counts"]) != (case, result["precision"], result["manifest_sha256"], result["counts"]):
        raise Refused(f"{case}: the digests are not those of the result")
    for key, pattern in (("GITHUB_REPOSITORY", ".+/.+"), ("GITHUB_SHA", COMMIT), ("GITHUB_RUN_ID", r"\d+"), ("GITHUB_RUN_ATTEMPT", r"\d+")):
        need(result["workflow"].get(key), f"{case}: {key}", pattern)
    need(result["attempt"], f"{case}: attempt", "[0-9a-f]{32}")
    if list(made["cases"]) != [case] or made["workflow"] != result["workflow"] or made["environment"]["cpu"]["vendor_id"] != result["cpu"]["vendor_id"]:
        raise Refused(f"{case}: provenance.json is that of another run")
    if made["mpas"]["precision"] != FLAVOURS[result["precision"]] or made["mpas"]["version"] != "8.4.2":
        raise Refused(f"{case}: another precision or version")
    env, run, build, port_ = made["environment"], made["run"], made["build"], result["cppmpas"]
    for what, value, pattern in (("MPAS commit", made["mpas"].get("commit"), COMMIT), ("MPAS build", build.get("asset_sha256"), HASH),
                                 ("build recipe", build.get("recipe_sha256"), HASH), ("container", env.get("container_image_id"), HASH),
                                 ("container base", env.get("container_base"), ".+@sha256:[0-9a-f]{64}"), ("packages", env.get("package_versions"), None),
                                 ("CPU model", result["cpu"].get("model name"), ".+"), ("preload library", run["ld_preload"].get("sha256"), HASH),
                                 ("CPPMPAS commit", port_.get("commit"), COMMIT), ("CPPMPAS executables", port_.get("executables_sha256"), None)):
        need(value, f"{case}: {what}", pattern)
    if result.get("preload_sha256") != run["ld_preload"]["sha256"]:
        raise Refused(f"{case}: CPPMPAS ran with another preload library than MPAS")
    if port_.get("said") != {"precision": result["precision"], "pending_runs": True} or port_.get("isolated") is not True:
        raise Refused(f"{case}: not the build for pending comparisons, or not in a container of its own")
    receipt.environment(made, result)
    held = made["cases"][case]
    plan = need(held.get("plan"), f"{case}: plan")
    for key, wanted in INPUTS.items():
        if wanted(case, plan):
            for name, value in (need(held.get(key), f"{case}: {key}").items() if key.endswith("sha256") and isinstance(held.get(key), dict) else [(key, held.get(key))]):
                need(value, f"{case}: {key} {name}", HASH if key.endswith("sha256") else None)
        elif held.get(key):
            raise Refused(f"{case}: {key}, which the case should not have")
    # the phases follow from the plan, not from what the result says of itself
    phases = list(plan.get("phases", ("init", "steps", "forecast")))
    inputs = [p for p in phases if p in (*cases.INIT_CORE_PHASES, "tables")]
    models = [p for p in phases if p not in inputs]
    if "forecast" not in models or len(set(phases)) != len(phases):
        raise Refused("invalid phases")
    if plan["case"] != case or plan.get("mpi_ranks", 1) != manifest["ranks"]:
        raise Refused(f"{case}: the plan is another case's")
    trials = 1 if case in cases.ONE_TRIAL_CASES else 2
    if result["trials"] != trials or held["trials"] != trials:
        raise Refused(f"{case}: {result['trials']} trials, not {trials}")
    net = {phase: sum(f["kind"] == "netcdf" and f["phase"] == phase for f in manifest["files"]) for phase in models}
    if not all(net.values()) or {f["phase"] for f in manifest["files"]} != {*inputs, *models}:
        raise Refused(f"{case}: the manifest does not hold files of all phases {[*inputs, *models]}")
    if result["compared"] != {"phases": models, "inputs": inputs, "netcdf_files": sum(net.values()), "by_phase": net}:
        raise Refused(f"{case}: compared was {result['compared']}, not all of the manifest")
    if set(result["inputs"]) != set(models) or not all(result["inputs"].values()):
        raise Refused(f"{case}: the inputs of the runs are not recorded")
    paths = {f"trial:{f['phase']}/{f['path']}" for f in manifest["files"]}
    for phase, names in result["inputs"].items():
        for name, value in names.items():
            need(value, f"{case}: input {phase}/{name}", "[0-9a-f]{64}|trial:.+")
            if value.startswith("trial:") and value not in paths:
                raise Refused(f"{case}: missing input {value}")
    if set(port_["commands"]) != set(models) or set(port_["seconds"]) != set(models):
        raise Refused(f"{case}: not every phase has a command")
    texts = receipt.recipe(directory / "recipe.tar.gz", plan, phases, models, result, made, manifest)
    last = (directory / "job.log").read_text(errors="replace").splitlines()[-1:]
    verdict = f"VERDICT {case} {FLAVOURS[result['precision']]} {result['verdict']} {manifest['sha256']}"
    if last != [(verdict + " " + result.get("reason", "")[:500]).rstrip()]:
        raise Refused(f"{case}: the log ends with {last}")
    if case in port_archived() or result.get("archive_required"):
        archive = result.get("archive") or {}
        need(archive.get("sha256"), f"{case}: its archive must be published (keep.tsv, differed.tsv); its sum", HASH)
        need(archive.get("tag"), f"{case}: tag of the archive", f"mpas842-{result['precision']}-{case.lower()}-[0-9]{{3}}")
    return result, made, manifest, texts


def port_archived():
    return {line.split()[0] for name in ("keep.tsv", "differed.tsv") for line in (HERE / name).read_text().splitlines()
            if line.strip() and not line.startswith("#")}


def judge(directories, manifest=None):
    sides = [side(d, manifest) for d in directories]
    (r, p, m, t), (s, q, n, u) = sides
    if r.get("replay") or s.get("replay"):
        raise Refused("replay cannot qualify")
    if [x["cpu"]["vendor_id"] for x in (r, s)] != list(VENDORS):
        raise Refused(f"the CPU vendors are {r['cpu']['vendor_id']} and {s['cpu']['vendor_id']}")
    if r["workflow"]["GITHUB_RUN_ID"] == s["workflow"]["GITHUB_RUN_ID"] or r["attempt"] == s["attempt"]:
        raise Refused("the two results are not from two workflow runs")
    if lines := digest.compare(m, n):
        raise Refused("Intel and AMD differ: " + "; ".join(lines[:10]))
    case = r["case"]
    same_env = ("container_base", "apt", "package_versions")  # not the image id: every docker build makes a new one
    for what, a, b in (("repository", r["workflow"]["GITHUB_REPOSITORY"], s["workflow"]["GITHUB_REPOSITORY"]),
                       ("data commit", r["workflow"]["GITHUB_SHA"], s["workflow"]["GITHUB_SHA"]), ("MPAS", p["mpas"], q["mpas"]), ("MPAS build", p["build"], q["build"]),
                       ("run of MPAS", p["run"], q["run"]), ("container", *([x["environment"].get(k) for k in same_env] for x in (p, q))),
                       ("CPPMPAS commit", r["cppmpas"]["commit"], s["cppmpas"]["commit"]),
                       ("CPPMPAS executables", r["cppmpas"]["executables_sha256"], s["cppmpas"]["executables_sha256"]),
                       ("RRTMG", r["rrtmg"], s["rrtmg"]),
                       ("command of CPPMPAS", r["cppmpas"]["commands"], s["cppmpas"]["commands"]), ("compared files", r["compared"], s["compared"]),
                       ("inputs", r["inputs"], s["inputs"]), ("texts", t, u), *((key, p["cases"][case].get(key), q["cases"][case].get(key)) for key in INPUTS)):
        if a != b:
            raise Refused(f"{case}: another {what}")
    return {"schema": "cppmpas-digest-acceptance/2", "case": case, "precision": r["precision"], "ranks": m["ranks"], "manifest_sha256": m["sha256"],
            "counts": m["counts"], "trials": r["trials"], "data_commit": r["workflow"]["GITHUB_SHA"], "mpas": p["mpas"], "build_sha256": p["build"]["asset_sha256"],
            "cppmpas_commit": r["cppmpas"]["commit"], "compared": r["compared"], "inputs": r["inputs"], "texts": t, "preload_sha256": r["preload_sha256"],
            "plan": p["cases"][case]["plan"], "rrtmg": r["rrtmg"], "archives": [x.get("archive") for x in (r, s)],
            "runs": [{"cpu": x["cpu"], "workflow": x["workflow"], "attempt": x["attempt"]} for x in (r, s)]}


def files_of(target):
    return {name: sha(target / name) for name in ["mpas.json.gz", *(f"{n}/{f}" for n in VENDORS.values() for f in KEPT)]}


def make(out, directories):
    record = judge(directories)
    target = out / record["precision"] / record["case"]
    target.mkdir(parents=True)  # an accepted reference is never written over
    for name, directory in zip(VENDORS.values(), directories, strict=True):
        (target / name).mkdir()
        for file in KEPT:
            shutil.copyfile(directory / file, target / name / file)
    shutil.copyfile(directories[0] / "mpas.json.gz", target / "mpas.json.gz")
    (target / "acceptance.json").write_text(json.dumps({**record, "files": files_of(target)}, indent=1, sort_keys=True) + "\n")
    check(target)
    return target


def check(target):
    """The kept files are the accepted ones, and all that `make` asked for still holds"""
    record = json.loads((target / "acceptance.json").read_text())
    if record["files"] != files_of(target):
        raise Refused("a kept file is not the accepted one")
    again = judge([target / n for n in VENDORS.values()], target / "mpas.json.gz")
    if {k: v for k, v in record.items() if k != "files"} != again:
        raise Refused("the record is not what the kept files say")
    return record


def accepted_part(directory, port_commit, data_commit):
    """(case, flavour, vendor) if this result needs no other run: complete in itself, of these two commits, and SAME for the parent process too"""
    try:
        result, _, _, _ = side(directory)
        summary = json.loads((directory.parent / "summary.json").read_text())
        mine = [r for r in summary if r["case"] == result["case"]]
        if len(mine) != 1 or not agrees(mine[0], result) or result.get("replay"):
            return None
        if (result["cppmpas"]["commit"], result["workflow"]["GITHUB_SHA"]) != (port_commit, data_commit):
            return None
        return result["case"], FLAVOURS[result["precision"]], result["cpu"]["vendor_id"]
    except (OSError, ValueError, KeyError, TypeError, IndexError, EOFError, receipt.ET.ParseError, tarfile.TarError):
        return None


def agrees(summary, result):
    return summary == {k: v for k, v in result.items() if k != "archive"}


def collect(jobs, directory, plant="", differed=None, run_id=None, commits=None, run_attempt=None):
    """(lines, good). jobs: plan.py's list. Every planned case has one result, from the parent process of its own job, of the planned vendor and flavour"""
    lines, good, planted, new = [], bool(jobs), 0, []
    if len({j["id"] for j in jobs}) != len(jobs):
        good = False
    for job in jobs:
        try:
            summary = json.loads((directory / f"pair-{job['id']}" / "summary.json").read_text())
        except (OSError, ValueError) as error:
            lines.append(f"{job['id']}: NO RESULT ({type(error).__name__})")
            good = False
            continue
        if [r["case"] for r in summary] != job["cases"].split():
            lines.append(f"{job['id']}: results of {[r['case'] for r in summary]}, planned {job['cases']}")
            good = False
        for r in summary:
            lines.append(f"{job['id']} {r['case']} {r['verdict']} {r.get('wall_seconds')} s {r.get('reason', '')[:300]}".rstrip())
            if r["verdict"] not in ("NOT_RUN", "INCOMPLETE") and (r.get("precision"), r.get("cpu", {}).get("vendor_id")) != ({v: k for k, v in FLAVOURS.items()}[job["flavour"]], job["vendor"]):
                lines.append(f"{job['id']} {r['case']}: of another precision or vendor")
                good = False
            if run_id and r.get("workflow") and r["workflow"]["GITHUB_RUN_ID"] != run_id:
                lines.append(f"{job['id']} {r['case']}: of another run")
                good = False
            try:
                root = directory / f"pair-{job['id']}" / r["case"]
                record, _, _, _ = side(root, plant=plant if "planted" in r else "")
                if not agrees(r, record):
                    raise Refused("summary differs from the case")
                if run_attempt is not None and record["workflow"]["GITHUB_RUN_ATTEMPT"] != run_attempt:
                    raise Refused("wrong run attempt")
                if commits and (record["cppmpas"]["commit"], record["workflow"]["GITHUB_SHA"]) != commits:
                    raise Refused("wrong commits")
            except (OSError, ValueError, KeyError, TypeError, IndexError, EOFError, tarfile.TarError, receipt.ET.ParseError) as e:
                lines.append(f"{job['id']} {r['case']}: {e}")
                good = False
            if (r.get("differed") or r["verdict"] == "DIFFERENT") and "spoiled" not in r:
                new.append(f"{r['case']}\t{r['precision']}\t{r['cpu']['vendor_id']}\t{r['workflow']['GITHUB_RUN_ID']}")
            if "planted" in r:
                planted += 1
                if r["verdict"] != "PLANTED":
                    good = False
            elif r["verdict"] != "SAME":
                good = False
    if planted != int(bool(plant)):
        lines.append(f"PLANT {plant!r}: {planted} planted differences")
        good = False
    if new and differed:
        held = differed.read_text().splitlines()
        with differed.open("a") as file:
            file.writelines(x + "\n" for x in new if x not in held)
        lines.append(f"{differed.name} has the cases that differ: commit it")
    return lines, good


def both(root, out, intel, amd, requested, intel_attempt, amd_attempt, port_commit, data_commit):
    wanted = [tuple(key.split(":")) for key in requested.split()]
    if not wanted or len(set(wanted)) != len(wanted) or intel == amd:
        raise Refused("missing cases or duplicate requests")
    groups = {key: {} for key in wanted}
    for vendor, run, attempt in zip(VENDORS, (intel, amd), (intel_attempt, amd_attempt)):
        for path in (root / run).glob("pair-*/summary.json"):
            for item in json.loads(path.read_text()):
                key = item["case"], item.get("precision")
                if key not in groups:
                    continue
                directory = path.parent / item["case"]
                result, _, _, _ = side(directory)
                if result["workflow"]["GITHUB_RUN_ATTEMPT"] != attempt:
                    raise Refused(f"{run}: wrong run attempt")
                if (result["cppmpas"]["commit"], result["workflow"]["GITHUB_SHA"]) != (port_commit, data_commit):
                    raise Refused(f"{run}: wrong commits")
                sides = groups[key]
                if (not agrees(item, result) or result["workflow"]["GITHUB_RUN_ID"] != run or
                        result["cpu"]["vendor_id"] != vendor or vendor in sides or result.get("replay")):
                    raise Refused(f"{run}: duplicate or wrong receipt")
                sides[vendor] = directory
    if not groups or any(set(sides) != set(VENDORS) for sides in groups.values()):
        raise Refused("missing vendor results")
    for sides in groups.values():
        target = make(out, [sides[v] for v in VENDORS])
        print(target.name, target.parent.name, sha(target / "acceptance.json"))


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
    known = audit.parents(directory, plan)
    for entry in manifest["files"]:
        key = entry["phase"], entry["path"]
        if key in held:
            for line in audit.file_values(directory.joinpath(*key), entry, known):
                raise Refused(f"{'/'.join(key)}: {line}")
    return len(held), len(dropped)


if __name__ == "__main__":
    try:
        if len(sys.argv) == 7 and sys.argv[1] == "both":
            both(Path(sys.argv[2]), Path(sys.argv[3]), *sys.argv[4:], os.environ["INTEL_ATTEMPT"], os.environ["AMD_ATTEMPT"],
                 os.environ["CPPMPAS_COMMIT"], os.environ["DATA_COMMIT"])
        elif len(sys.argv) == 5 and sys.argv[1] == "make":
            print(made := make(Path(sys.argv[2]), [Path(sys.argv[3]), Path(sys.argv[4])]))
            record = json.loads((made / "acceptance.json").read_text())
            print("The line for tests/digests/accepted.tsv of CPPMPAS:", record["case"], record["precision"], sha(made / "acceptance.json"))
        elif len(sys.argv) == 4 and sys.argv[1] == "archive":
            print("%d files have the digests of the manifest; %d states are not in the archive by plan" % archive(digest.load(Path(sys.argv[2])), Path(sys.argv[3])))
        elif len(sys.argv) == 4 and sys.argv[1] == "collect":
            text, ok = collect(json.loads(sys.argv[2]), Path(sys.argv[3]), os.environ.get("PLANT", ""), HERE / "differed.tsv", os.environ["RUN_ID"],
                               (os.environ["CPPMPAS_COMMIT"], os.environ["DATA_COMMIT"]), os.environ["GITHUB_RUN_ATTEMPT"])
            print(*text, sep="\n")
            sys.exit(0 if ok else 1)
        elif len(sys.argv) == 3 and sys.argv[1] == "check":
            print(f"accepted {check(Path(sys.argv[2]))['manifest_sha256']}")
        else:
            sys.exit(__doc__)
    except (OSError, ValueError, KeyError, tarfile.TarError) as error:
        sys.exit(f"accept.py: {type(error).__name__}: {error}")
