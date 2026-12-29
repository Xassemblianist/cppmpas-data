#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""What one side of an acceptance must hold beside its digests: the build and the environment (environment), and the texts, inputs and commands of its runs
against the plan (recipe). A value that is missing is a refusal."""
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


def needed(plan, phase, case):
    """{name: what the ledger must say} of the files that a model run cannot do without, from the plan and MPAS's own provenance"""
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
    out.update({name: case["thompson_tables_sha256"].get(name) for name in plan.get("thompson_tables", [])})
    if plan.get("partition_file"):
        out[plan["partition_file"]] = case["partition"]["sha256"]
    return out


def recipe(path, plan, phases, models, result, made):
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
    texts = {}
    for phase in phases:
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
    mpiexec = lambda ranks: [] if ranks == 1 else ["mpiexec", "--allow-run-as-root", "--oversubscribe", "-n", str(ranks)]
    for phase in models:
        for name, value in needed(plan, phase, made["cases"][result["case"]]).items():
            if value is None or result["inputs"][phase].get(name) != value:
                raise Refused(f"{phase}/{name}: missing, or not the input that the plan names")
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "namelist.atmosphere").write_bytes(held[f"mpas/{phase}/namelist.atmosphere"])
            line = port.command(port.box.KIT / made["mpas"]["precision"], port.box.RUN, port.box.OUT, plan, phase, port.box.KIT / "rrtmg", mpiexec, Path(tmp))
        if result["cppmpas"]["commands"][phase] != line:
            raise Refused(f"{phase}: wrong command")
        if f"cppmpas/{phase}/cppmpas.log" not in held:
            raise Refused(f"{phase}: missing port log")
    return texts
