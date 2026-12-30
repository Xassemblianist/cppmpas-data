#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""What one side of an acceptance must hold beside its digests: the build and the environment (environment), and the texts, inputs and commands of its runs
against the plan (recipe). A value that is missing is a refusal."""
from datetime import timedelta
import hashlib
import json
from pathlib import Path
import re
import tarfile
import tempfile
import xml.etree.ElementTree as ET

import port


class Refused(ValueError):
    pass


def hashes(values, names, label):
    if not isinstance(values, dict) or set(values) != set(names) or not all(
            isinstance(h, str) and re.fullmatch("[0-9a-f]{64}", h) for h in values.values()):
        raise Refused(f"missing or invalid {label} hashes")


def environment(made, result):
    env, build = made["environment"], made["build"]
    hashes(build.get("executables_sha256"), ("init_atmosphere", "atmosphere", "build_tables"), "MPAS")
    hashes(result["cppmpas"].get("executables_sha256"), ("cppmpas", "cppmpas_mpi"), "CPPMPAS")
    hashes(result.get("rrtmg"), [f"rrtmg_{k}_tables{s}.bin" for k in ("lw", "sw") for s in ("", "_r4")], "RRTMG")
    for key, pattern in (("snapshot", r"\d{8}T\d{6}Z"), ("inrelease_sha256", "[0-9a-f]{64}")):
        if not re.fullmatch(pattern, (env.get("apt") or {}).get(key, "")):
            raise Refused(f"apt {key}")
    if env["cpu"].get("model name") != result["cpu"]["model name"]:
        raise Refused("CPU model")
    for key in ("make_commands", "make_options", "link_commands"):
        if not all(build.get(key, {}).get(core) for core in ("atmosphere", "init_atmosphere")):
            raise Refused(f"MPAS build {key}")
    for key in ("launcher", "mpi_environment", "mpi_version", "glibc", "io", "stack_limit", "environment"):
        if not made["run"].get(key):
            raise Refused(f"MPAS run {key}")


def trial_inputs(plan, phase):
    out = {plan["init_file"]: "trial:init/" + plan["init_file"]}
    if phase == "restart":
        out[plan["restart_run"]["input_restart"]] = "trial:forecast/" + plan["restart_run"]["input_restart"]
    out.update({name: "trial:lbc/" + name for name in plan.get("lbc", {}).get("files", [])})
    if plan.get("sfc"):
        out[plan["sfc"]["file"]] = "trial:sfc/" + plan["sfc"]["file"]
    if plan.get("iau"):
        out[plan["iau"]["restart_name" if phase == "restart" else "name"]] = "trial:iau/" + plan["iau"]["file"]
    if plan.get("ugwp"):
        out[plan["ugwp"]["oro_file"]] = "trial:init/" + plan["ugwp"]["oro_file"]
    return out


def needed(plan, phase, case):
    """{name: what the ledger must say} of the files that a model run cannot do without, from the plan and MPAS's own provenance"""
    out = trial_inputs(plan, phase)
    out.update({name: case["thompson_tables_sha256"].get(name) for name in plan.get("thompson_tables", [])})
    if plan.get("partition_file"):
        out[plan["partition_file"]] = case["partition"]["sha256"]
    return out


def process(plan, phase):
    if phase == "tables":
        return "build_tables", 0
    if phase in port.INPUT_PHASES:
        return "init_atmosphere_model", 1
    return "atmosphere_model", plan.get("phase_ranks", {}).get(phase, plan.get("mpi_ranks", 1))


def extra_inputs(plan, phase, package):
    # cases.prepare also copies unused stream lists and local table overrides.
    names = {n for n in package if "/" not in n and (n.endswith(".TBL") or n.startswith("stream_list.atmosphere."))}
    if plan.get("soundings"):
        names.add(plan["soundings"]["locations"])
    if plan.get("ugwp", {}).get("ngw_file"):
        names.add(plan["ugwp"]["ngw_file"])
    if phase == "restart" and plan.get("clock"):
        names.add(plan["restart_timestamp_file"])
    return names


def staged(trial, phase, plan, saved, build):
    run, package = trial / phase, trial / "package"
    links = {name: trial / value[6:] for name, value in trial_inputs(plan, phase).items()}
    links.update({name: trial / "tables" / name for name in plan.get("thompson_tables", [])})
    for name in (plan.get("partition_file"), plan.get("ugwp", {}).get("ngw_file")):
        if name:
            links[name] = package / name
    copies = extra_inputs(plan, phase, (p.name for p in package.glob("*")))
    copies.update(("namelist.atmosphere", "streams.atmosphere"))
    copies.update(x.attrib["name"] for x in ET.parse(run / "streams.atmosphere").iter("file"))
    links.update({p.name: p for p in (build / "tables").glob("*") if p.name not in copies})
    if wrong := saved.keys() ^ (copies | links.keys()):
        raise port.Failed("MPAS_INVALID", f"{phase}: unexpected or missing inputs {sorted(wrong)}")
    for name, (_, target, _) in saved.items():
        if Path(target) != links.get(name, run / name) or (run / name).is_symlink() != (name in links):
            raise port.Failed("MPAS_INVALID", f"{phase}/{name}: wrong staged input")


def inventory(plan, phase, held, files):
    read = lambda name: held[f"mpas/{phase}/{name}"].decode()
    nml, streams = read("namelist.atmosphere"), read("streams.atmosphere")
    begin = port.begin_of(plan, phase)
    options = port.inventory.options(nml)
    wanted = port.inventory.owned(nml, streams, begin)
    names = set(wanted)
    if any(stream == "restart" for stream, times in wanted.values()):
        names.add(plan["restart_timestamp_file"])
    if sound := plan.get("soundings"):
        start, length, _ = port.inventory.clock(options, begin)
        names.update(f"{station}.{start + timedelta(seconds=s):%Y%m%d%H%M}.snd"
                     for station in sound["stations"] for s in range(0, length + 1, sound["interval_seconds"]))
    if files.keys() != names:
        raise Refused(f"{phase}: wrong output files {sorted(files.keys() ^ names)}")
    if {name for name, f in files.items() if f["kind"] == "netcdf"} != wanted.keys():
        raise Refused(f"{phase}: wrong output file types")
    fields = {}
    for name, (stream, times) in wanted.items():
        if stream not in fields:
            fields[stream] = port.registry.contents(stream, options, streams, read)
        entry = files[name]
        if entry.get("numrecs") != len(times):
            raise Refused(f"{phase}/{name}: wrong record count")
        if sorted(v["name"] for v in entry["variables"]) != sorted(fields[stream]):
            raise Refused(f"{phase}/{name}: wrong variables")
    return port.inventory.steps(nml, begin)


def proof(held, result, plan, phases):
    log = lambda name: held.get("cppmpas/" + name, b"").decode(errors="replace")
    try:
        if port.probes(log("program/log0"), log("program/log1"), port.box.PRELOAD) != result["cppmpas"]["said"]:
            raise Refused("wrong device answer")
        for trial in "AB"[:result["trials"]]:
            for phase in phases:
                lines = result.get("mpas_preload", {}).get(trial, {}).get(phase, [])
                exe, ranks = process(plan, phase)
                port.preload(lines, exe, ranks)
                if trial == "A":
                    name = "build_tables.log" if phase == "tables" else "mpiexec.log"
                    raw = held.get(f"mpas/{phase}/{name}", b"").decode(errors="replace")
                    port.preload(raw.splitlines(), exe, ranks)
    except port.Failed as error:
        raise Refused(error.reason) from error


def recipe(path, plan, phases, models, result, made, manifest):
    """{name: SHA-256} of the namelists, streams and stream lists of all phases, each the recorded input of its run and the same for both programs"""
    held = {}
    with tarfile.open(path) as tar:
        for m in tar:
            if not m.isfile() or m.name in held:
                raise Refused(f"bad recipe member {m.name}")
            held[m.name] = tar.extractfile(m).read()
    if json.loads(held.get("mpas/plan.json", b"null")) != plan:
        raise Refused("recipe.tar.gz: another plan")
    packages = dict(line.split("\t", 1) for line in held.get("build/packages.tsv", b"").decode().splitlines())
    if packages != made["environment"]["package_versions"]:
        raise Refused("package list differs from the build")
    if json.loads(held.get("mpas/inputs.json", b"null")) != result["inputs"]:
        raise Refused("another inputs list than staged")
    if set(result.get("preparation", {})) != set(phases) - set(models):
        raise Refused("missing preparation inputs")
    proof(held, result, plan, phases)
    tables = {name[9:]: value for value, name in (line.split(maxsplit=1) for line in held["build/build-SHA256SUMS"].decode().splitlines())
              if name.startswith("./tables/")}
    case = made["cases"][result["case"]]
    package = case["package_files_sha256"]
    mpiexec = lambda ranks: [] if ranks == 1 else ["mpiexec", "--allow-run-as-root", "--oversubscribe", "-n", str(ranks)]
    texts = {}
    for phase in phases:
        files = {f["path"]: f for f in manifest["files"] if f["phase"] == phase}
        if phase not in models:
            expected = {"init": [plan["init_file"]], "tables": plan.get("thompson_tables"), "lbc": plan.get("lbc", {}).get("files"),
                        "static": [plan.get("static_file")], "operators": [plan.get("operators", {}).get("output")],
                        "sfc": [plan.get("sfc", {}).get("file")], "iau": [plan["init_file"], plan.get("iau", {}).get("file")]}
            if plan.get("ugwp"):
                expected["init"].append(plan["ugwp"]["oro_file"])
            if files.keys() != set(expected[phase]):
                raise Refused(f"{phase}: wrong preparation files")
        if phase == "tables":
            continue
        prefix = f"mpas/{phase}/"
        core = "atmosphere" if phase in models else "init_atmosphere"
        streams = "streams." + core
        if not held.get(prefix + "log." + core + ".0000.out"):
            raise Refused(f"missing {phase} log")
        names = {"namelist." + core, streams}
        if prefix + streams in held:
            names.update(x.attrib["name"] for x in ET.fromstring(held[prefix + streams]).iter("file"))
        for name in names:
            data = held.get(prefix + name, b"")
            if not data.strip():
                raise Refused(f"no {prefix}{name}")
            value = texts[prefix + name] = hashlib.sha256(data).hexdigest()
            if phase in models and held.get(f"cppmpas/{phase}/run/{name}") != data:
                raise Refused(f"{phase}/{name}: not the text MPAS ran with")
            if (result["inputs"] if phase in models else result["preparation"])[phase].get(name) != value:
                raise Refused(f"{phase}/{name}: not the recorded input")
        if phase not in models:
            continue
        required = needed(plan, phase, case)
        for name, value in required.items():
            if value is None or result["inputs"][phase].get(name) != value:
                raise Refused(f"{phase}/{name}: missing, or not the input that the plan names")
        extra = extra_inputs(plan, phase, package)
        if result["inputs"][phase].keys() != names | required.keys() | extra | tables.keys():
            raise Refused(f"{phase}: wrong staged names")
        for name, value in tables.items():
            if result["inputs"][phase][name] != package.get(name, value):
                raise Refused(f"{phase}/{name}: wrong table")
        steps, end = inventory(plan, phase, held, files)
        if held.get(f"cppmpas/{phase}/end/result") != f"complete steps {steps} end {end}\n".encode():
            raise Refused(f"{phase}: wrong completion")
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "namelist.atmosphere").write_bytes(held[f"mpas/{phase}/namelist.atmosphere"])
            line = port.command(port.box.KIT / made["mpas"]["precision"], port.box.RUN, port.box.OUT, plan, phase, port.box.KIT / "rrtmg", mpiexec, Path(tmp))
        if result["cppmpas"]["commands"][phase] != line:
            raise Refused(f"{phase}: wrong command")
        lines = held.get(f"cppmpas/{phase}/cppmpas.log", b"").decode(errors="replace").splitlines()
        ranks = plan.get("mpi_ranks", 1)
        try:
            port.preload(lines, "cppmpas" if ranks == 1 else "cppmpas_mpi", 0 if ranks == 1 else ranks)
        except port.Failed as error:
            raise Refused(error.reason) from error
        if result["cppmpas"].get("run_lines", {}).get(phase) != port.run_lines(lines):
            raise Refused(f"{phase}: wrong run lines")
    # ref.compare_trials sees the states left after cases.after_phase.
    note = held.get("mpas/determinism.txt", b"").decode()
    if result["trials"] == 1:
        import cases
        if note != cases.ONE_TRIAL_NOTE:
            raise Refused("missing one-trial note")
    else:
        same = {f"DATA-SAME {f['phase']}/{f['path']}" for f in manifest["files"] if f["kind"] == "netcdf"}
        if "state_steps" in plan:
            nml = port.inventory.options(held["mpas/forecast/namelist.atmosphere"].decode())
            start = port.inventory.moment(nml["config_start_time"])
            for step in set(range(plan["forecast_steps"] + 1)) - set(plan["state_steps"]):
                when = start + timedelta(seconds=step * plan["dt_seconds"])
                same.remove("DATA-SAME forecast/" + port.inventory.expand(plan["bisection_template"], when))
        lines = note.splitlines()
        if sorted(lines[:-1]) != sorted(same) or lines[-1:] != [f"{len(same)} NetCDF files compared, 0 differences"]:
            raise Refused("wrong trial comparison")
    return texts
