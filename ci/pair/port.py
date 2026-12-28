#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""CPPMPAS on the inputs of a trial of ci/cases.py, and its outputs against MPAS's: files (compare_files) or digests (regress).

    port.py regress --trial DIR --manifest FILE --exe-dir DIR --rrtmg DIR --preload LIB --work DIR [--timeout S]

regress is the later test. DIR of --trial is prepared (ci/cases.py) with init_atmosphere_model and build_tables run, MPAS's model not. The inputs must
have the digests of the manifest, then every phase of the port; a restart starts from the port's own checkpoint, whose digest has just been checked.
Exit status 0 only for SAME. The results are those of ci/pair/README.md."""
import argparse
import filecmp
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import digest
import inventory

INPUT_PHASES = ("operators", "static", "init", "lbc", "sfc", "iau", "tables")
MODEL_PHASES = ("steps", "suite", "forecast", "restart")
# What a run directory holds beside outputs: the logs of the run
LOGS = re.compile(r"(log\..*|mpiexec\.log|build_tables\.log)")


class Unsupported(ValueError):
    """The comparison cannot cover this case: known before any model runs."""


class Failed(Exception):
    def __init__(self, verdict, reason):
        super().__init__(reason)
        self.verdict, self.reason = verdict, reason


def phases_of(plan):
    """(phases that make inputs, phases both models run)"""
    phases = plan.get("phases", ("init", "steps", "forecast"))
    if other := [p for p in phases if p not in INPUT_PHASES + MODEL_PHASES]:
        raise Unsupported(f"{plan['case']}: phase {' '.join(other)} is not covered yet (README.md, What it cannot do)")
    models = [p for p in phases if p in MODEL_PHASES]
    if "steps" in models and plan.get("initdump_template"):
        raise Unsupported(f"{plan['case']}: steps/{plan['initdump_template']}: CPPMPAS has no such stream (README.md, What it cannot do)")
    if "forecast" not in models:
        raise Unsupported(f"{plan['case']}: no forecast")
    return [p for p in phases if p in INPUT_PHASES], models


def scalars(nml):
    """The constituents the microphysics scheme activates (CPPMPAS core/namelist.cpp active_scalars), for --scalars"""
    suite, scheme = nml.get("config_physics_suite"), nml.get("config_microp_scheme", "suite")
    if suite not in ("mesoscale_reference", "convection_permitting"):
        raise Unsupported(f"physics suite {suite!r}: CPPMPAS writes MPAS's streams with a physics suite only")
    cp = suite == "convection_permitting"
    if scheme == "suite":
        scheme = "mp_thompson" if cp else "mp_wsm6"
    more = {"off": None, "mp_wsm6": "", "mp_thompson": ",ni,nr", "mp_thompson_aerosols": ",ni,nr,nc,nifa,nwfa"}
    if scheme not in more:
        raise Unsupported(f"microphysics {scheme!r}")
    if scheme == "off":
        return "qv,qc,qi,qs,ni" if cp else "qv,qc,qi"
    return "qv,qc,qr,qi,qs,qg" + more[scheme]


def start_file(plan, phase):
    if phase == "restart":
        return plan["restart_run"]["input_restart"]
    return plan["init_file"]


def begin_of(plan, phase):
    return plan.get("clock", {}).get(phase, {}).get("start_time")


def expected(directory, plan, phase):
    return inventory.expected((directory / "namelist.atmosphere").read_text(), (directory / "streams.atmosphere").read_text(), begin_of(plan, phase))


def command(exe_dir, run, out, plan, phase, rrtmg, launcher):
    """The command line of one phase. run: a directory with what MPAS's run directory held before MPAS ran, and nothing it wrote."""
    ranks = plan.get("mpi_ranks", 1)
    streams = run / "streams.atmosphere"
    line = [exe_dir / ("cppmpas" if ranks == 1 else "cppmpas_mpi"), "run", run / start_file(plan, phase), out,
            "--namelist", run / "namelist.atmosphere", "--scalars", scalars(inventory.options((run / "namelist.atmosphere").read_text())),
            "--streams", streams, "--every", 0, "--tables", run, "--rrtmg", rrtmg]
    if plan.get("thompson_tables"):
        line += ["--thompson", run]
    if ranks > 1:
        line += ["--partition", run / plan["partition_file"]]
    return [*launcher(ranks), *map(str, line)]


def written(directory, before=()):
    """{relative name: path} of the regular files in a run directory that were not there before the run, without the logs"""
    return {name: path for path in sorted(directory.rglob("*")) if path.is_file() and not path.is_symlink()
            and (name := path.relative_to(directory).as_posix()) not in before and not LOGS.fullmatch(path.name)}


def check_inventory(files, wanted, plan, phase, streams):
    """What the run wrote is what its namelist and streams say: names, numbers of records, times, the other files"""
    net = {name: path for name, path in files.items() if name.endswith(".nc")}
    found = {name: digest.records(path) for name, path in net.items()}
    out = inventory.problems(wanted, found, {name: digest.times(path) for name, path in net.items()})
    others = {name for name in files if name not in net}
    restarts = any(inventory.is_restart(streams, name) for name in wanted)
    stamp = plan["restart_timestamp_file"]
    if restarts != (stamp in others):
        out.append(f"{stamp}: {'not ' * restarts}written")
    sounds = {name for name in others if name.endswith(".snd")}
    if bool(sounds) != bool(plan.get("soundings")):
        out.append(f"{len(sounds)} sounding files")
    elif sounds and phase == "forecast" and len(sounds) != (n := len(plan["soundings"]["stations"]) * (
            plan["forecast_seconds"] // plan["soundings"]["interval_seconds"] + 1)):
        out.append(f"{len(sounds)} sounding files, expected {n}")
    if rest := sorted(others - sounds - {stamp}):
        out.append(f"unexpected files {rest}")
    return [f"{phase}/{line}" for line in out]


def ancestors(trial, plan):
    """{file_id: name} of the files of this trial that a model run starts from"""
    found = {}
    names = [("static", plan.get("static_file")), ("init", plan["init_file"])]
    if plan.get("iau"):
        names.append(("iau", plan["init_file"]))
    if plan.get("restart_run"):
        names.append(("forecast", plan["restart_run"]["input_restart"]))
    for phase, name in names:
        path = trial / phase / name if name else None
        if path and path.is_file() and not path.is_symlink() and (key := digest.random_id(path)):
            if key in found:
                raise digest.Bad(f"{found[key]} and {phase}/{name} have the same file_id")
            found[key] = f"{phase}/{name}"
    return found


def entries(phase, files, known):
    return [(phase, name, digest.entry(path, known)) for name, path in sorted(files.items())]


def execute(line, cwd, log, env, timeout, limit=None):
    """(exit status or None after the timeout, seconds). The whole process group ends with it."""
    began = time.monotonic()
    with log.open("wb") as file:
        process = subprocess.Popen(line, cwd=cwd, stdin=subprocess.DEVNULL, stdout=file, stderr=subprocess.STDOUT, env=env, start_new_session=True,
                                   preexec_fn=limit)
        try:
            status = process.wait(timeout)
        except subprocess.TimeoutExpired:
            status = None
            os.killpg(process.pid, signal.SIGTERM)
            try:
                process.wait(20)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait()
    return status, round(time.monotonic() - began, 1)


def failure(status, log, ranks):
    """(verdict, reason) of a run that did not end well. A refusal is CPPMPAS's own message for a configuration it has not proven."""
    if status is None:
        return "TIMEOUT", "stopped: no time left"
    text = log.read_text(errors="replace").splitlines()
    errors = [x.strip() for x in text if x.startswith("ERROR")]
    reason = errors[-1] if errors else (text[-1].strip() if text else "no output")
    refused = "no verified port" in reason and (status == 1 or ranks > 1 and status > 0)
    return ("REFUSED" if refused else "CRASH"), f"exit status {status}: {reason}"[:2000]


def run_directory(source, names, target, replace=None):
    """A copy of a run directory as it was before the run: links to the inputs, copies of the small files. replace: {name: other file}"""
    target.mkdir(parents=True)
    for name in names:
        path, to = source / name, target / name
        to.parent.mkdir(parents=True, exist_ok=True)
        if replace and name in replace:
            to.symlink_to(replace[name].resolve(strict=True))
        elif path.is_symlink():
            to.symlink_to(path.resolve(strict=True))
        elif path.is_file():
            shutil.copyfile(path, to)
    return target


def run_phase(port, plan, phase, source, names, work, replace=None):
    """Runs one phase of the port in work/<phase>; {name: path} of its files. port: exe_dir, rrtmg, launcher, env, deadline, limit"""
    run = run_directory(source, names, work / phase / "run", replace)
    out, log = work / phase / "out", work / phase / "cppmpas.log"
    out.mkdir()
    line = command(port["exe_dir"], run, out, plan, phase, port["rrtmg"], port["launcher"])
    print(f"cppmpas {phase}: {' '.join(line)}", flush=True)
    ranks = plan.get("mpi_ranks", 1)
    status, seconds = execute(line, run, log, port["env"](ranks), max(1, port["deadline"] - time.time()), port.get("limit"))
    print(f"cppmpas {phase}: exit status {status}, {seconds} s", flush=True)
    port.setdefault("seconds", {})[phase] = seconds
    port.setdefault("commands", {})[phase] = line
    if status != 0:
        verdict, reason = failure(status, log, ranks)
        raise Failed(verdict, f"{phase}: {reason}")
    return written(out)


def detail(left, right, limit=20):
    """First differing value of each variable that differs, for the log"""
    import netCDF4 as nc
    import numpy as np

    out = []
    with nc.Dataset(left) as a, nc.Dataset(right) as b:
        for data in (a, b):
            data.set_auto_maskandscale(False)
            data.set_auto_chartostring(False)
        for name in a.variables:
            if name not in b.variables or len(out) == limit:
                continue
            x, y = a.variables[name], b.variables[name]
            if x.shape != y.shape or x.dtype != y.dtype or not x.size:
                continue
            for r in range(x.shape[0]) if x.ndim else (None,):
                p, q = (np.atleast_1d(np.asarray(v[...] if r is None else v[r])) for v in (x, y))
                size = p.dtype.itemsize
                differ = (np.frombuffer(p.tobytes(), "u1").reshape(-1, size) != np.frombuffer(q.tobytes(), "u1").reshape(-1, size)).any(axis=1)
                if differ.any():
                    i = int(np.flatnonzero(differ)[0])
                    at = [int(k) for k in np.unravel_index(i, p.shape)]
                    u, v = p.reshape(-1)[i], q.reshape(-1)[i]
                    out.append(f"{name}{at if r is None else [r, *at] if x.ndim > 1 else [r]}: MPAS {u!r} ({u.tobytes()[::-1].hex()}), CPPMPAS {v!r} "
                               f"({v.tobytes()[::-1].hex()}); {int(differ.sum())} of {differ.size} values" + ("" if r is None else " of this record"))
                    break
    return out


def compare_files(phase, reference, candidate, same):
    """Every file of MPAS against CPPMPAS's, directly. same: ci/nc_same.py's compare. A file is never compared with itself or a copy of itself."""
    out, count = [f"{phase}/{name}: {'missing' if name in reference else 'not in the reference'}" for name in sorted(reference.keys() ^ candidate.keys())], 0
    for name in sorted(reference.keys() & candidate.keys()):
        a, b = reference[name], candidate[name]
        if os.path.samefile(a, b) or b.is_symlink():
            raise digest.Bad(f"{phase}/{name}: MPAS's file compared with itself")
        if name.endswith(".nc"):
            if (one := digest.random_id(a)) and one == digest.random_id(b):
                raise digest.Bad(f"{phase}/{name}: both have the file_id {one}: one is a copy of the other")
            found = list(same(a, b))
            out += [f"{phase}/{name}: {line}" for line in found]
            if found:
                out += [f"{phase}/{name}: {line}" for line in detail(a, b)]
            count += 1
        elif not filecmp.cmp(a, b, shallow=False):
            out.append(f"{phase}/{name}: bytes")
    if not count:
        out.append(f"{phase}: no NetCDF file was compared")
    return out, count


def regress(trial, manifest, port, work, listing):
    """(verdict, lines). listing: {phase: names in its run directory before the model}"""
    plan = json.loads((trial / "plan.json").read_text())
    inputs, models = phases_of(plan)
    digest.check(manifest)
    precision, ranks = manifest["precision"], manifest["ranks"]
    if (plan["case"], port["precision"], plan.get("mpi_ranks", 1)) != (manifest["case"], precision, ranks):
        raise digest.Bad(f"the manifest is that of {manifest['case']}, {precision}, {ranks} ranks")
    if {f["phase"] for f in manifest["files"]} != {*inputs, *models}:
        raise digest.Bad("the manifest has other phases than the case")
    known = ancestors(trial, plan)
    listed = [item for phase in inputs for item in entries(phase, written(trial / phase, listing[phase]), known)]
    found = digest.compare(manifest, digest.manifest(plan["case"], precision, ranks, listed), inputs)
    if found:
        return "INPUTS_DIFFER", found
    replace = {}
    for phase in models:
        files = run_phase(port, plan, phase, trial / phase, listing[phase], work, replace if phase == "restart" else None)
        lines = check_inventory(files, expected(trial / phase, plan, phase), plan, phase, (trial / phase / "streams.atmosphere").read_text())
        items = entries(phase, files, known)
        if any(name.endswith(".nc") for name in files):
            lines += digest.compare(manifest, digest.manifest(plan["case"], precision, ranks, items), [phase])
        else:
            lines.append(f"{phase}: no NetCDF file")
        if lines:
            return "DIFFERENT", lines
        listed += items
        if phase == "forecast" and plan.get("restart_run"):
            name = plan["restart_run"]["input_restart"]
            replace[name], known[digest.random_id(files[name])] = files[name], f"forecast/{name}"
    found = digest.compare(manifest, digest.manifest(plan["case"], precision, ranks, listed))
    return ("DIFFERENT", found) if found else ("SAME", [])


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    cli.add_argument("mode", choices=("regress",))
    for name in ("trial", "manifest", "exe-dir", "rrtmg", "preload", "work"):
        cli.add_argument(f"--{name}", type=lambda p: Path(p).resolve(), required=True)
    cli.add_argument("--timeout", type=int, default=7200)
    args = cli.parse_args(argv)
    manifest = digest.load(args.manifest)
    mpi = lambda ranks: [] if ranks == 1 else ["mpiexec", "--allow-run-as-root", "--oversubscribe", "-n", str(ranks)]
    port = {"exe_dir": args.exe_dir, "rrtmg": args.rrtmg, "launcher": mpi, "deadline": time.time() + args.timeout, "precision": manifest["precision"],
            "env": lambda ranks: {**os.environ, "LD_PRELOAD": str(args.preload), "OMPI_MCA_pml": "ob1", "OMPI_MCA_btl": "self,sm" if ranks > 1 else "self"}}
    if args.work.exists():
        raise digest.Bad(f"{args.work} exists: a result must be this run's")
    args.work.mkdir(parents=True)
    listing = json.loads((args.trial / "listing.json").read_text())
    try:
        verdict, lines = regress(args.trial, manifest, port, args.work, listing)
    except Failed as error:
        verdict, lines = error.verdict, [error.reason]
    print(*lines[:200], f"{verdict} {manifest['case']} {manifest['precision']} {manifest['sha256']}", sep="\n")
    return 0 if verdict == "SAME" else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError) as error:
        sys.exit(f"INCOMPLETE {error}")
