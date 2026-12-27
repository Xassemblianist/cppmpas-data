#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""The large runs (README.md): MPAS and CPPMPAS side by side on one machine, compared there.
    large.py session NAME KIT WORK RESULTS     the runs of SESSIONS[NAME]
    large.py partition STATIC RANKS OUT        the partition file (longitude sectors)
    large.py acted OUT FILE...                 what each scheme did in files of a published reference
KIT holds mpas/{double,single}/{bin,tables}, cppmpas/{double,single}/{cppmpas,cppmpas_mpi}, rrtmg/, libmvec_intel.so, inputs/."""
import json
import os
from pathlib import Path
import re
import resource
import shutil
import subprocess
import sys
import threading
import time
import xml.etree.ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import cases  # noqa: E402
import nc_same  # noqa: E402

# (mesh, config_dt, config_len_disp, steps, ranks of the runs on several ranks, the runs in order). A run: precision, ranks. The last
# runs of a list are dropped first when the time ends
SESSIONS = {
    "x480": ("x1.2562", "1800.0", "480000.0", 3, 4, (("double", 1), ("double", 4), ("single", 1))),
    "x480d90": ("x1.2562", "90.0", "480000.0", 3, 4, (("double", 1),)),  # x15's time step: which schemes act in 3 steps of it
    # FP32 before the 48 ranks: the times and the memory of both precisions on one rank are wanted first
    "x30": ("x1.655362", "180.0", "30000.0", 3, 48, (("double", 1), ("single", 1), ("double", 48))),
    "x15": ("x1.2621442", "90.0", "15000.0", 2, 48, (("double", 1), ("double", 48), ("single", 1)))}
FIRST_GUESS = "rg-gfs-20261012T00.wps"
# The state after every step, and what each scheme of the suite leaves
STATE = ("xtime", "u", "w", "theta", "rho", "scalars")
SCHEMES = {
    "WSM6 microphysics": ("rainnc", "qc", "qr", "qi", "qs", "qg"),
    "new Tiedtke convection": ("rainc", "rthcuten"),
    "YSU boundary layer": ("rublten", "rthblten", "rqvblten"),
    "GWDO gravity-wave drag": ("dusfcg", "dvsfcg"),
    "RRTMG longwave": ("rthratenlw",),
    "RRTMG shortwave": ("rthratensw",),
    "cloud fraction": ("cldfrac",),
    "Monin-Obukhov surface layer": ("hfx", "qfx", "ust"),
    "Noah land surface": ("smois", "tslb")}
CHANGES = ("smois", "tslb")  # non-zero from the start: a change since the start counts
MIXING = ("qc", "qr", "qi", "qs", "qg")


def say(results, text):
    line = f"{time.strftime('%H:%M:%S', time.gmtime())} {text}"
    print(line, flush=True)
    with (results / "session.log").open("a") as log:
        log.write(line + "\n")



def stage(kit, work, session, flavour, ranks):
    """The run directory shared by MPAS and CPPMPAS: ci/rg60's namelist and streams for this mesh, and one stream `state`."""
    mesh, dt, len_disp, steps, _, _ = SESSIONS[session]
    run = work / f"{flavour}{ranks}"
    run.mkdir()
    source = Path(__file__).resolve().parent.parent / "rg60"
    for path in source.iterdir():
        if path.name != "README.md":
            (run / path.name).write_text(path.read_text().replace("x1.163842", mesh))
    text = (run / "namelist.atmosphere").read_text()
    text = cases.set_nml(text, "config_dt", dt)
    text = cases.set_nml(text, "config_len_disp", len_disp)
    text = cases.set_nml(text, "config_run_duration", f"'{cases.duration(int(float(dt)) * steps)}'")
    (run / "namelist.atmosphere").write_text(text)
    path = run / "streams.atmosphere"
    tree = ET.parse(path)
    root = tree.getroot()
    for name in ("output", "diagnostics", "restart"):
        cases.stream(root, name).set("output_interval", "none")
    state = ET.SubElement(root, "stream", name="state", type="output", filename_template="state.$Y-$M-$D_$h.$m.$s.nc",
                          filename_interval="output_interval", output_interval=cases.duration(int(float(dt))))
    for name in dict.fromkeys(STATE + tuple(n for names in SCHEMES.values() for n in names if n not in MIXING)):
        ET.SubElement(state, "var_array" if name == "scalars" else "var", name=name)
    tree.write(path, encoding="unicode")
    if ranks > 1:
        name = f"{mesh}.graph.info.part.{ranks}"
        (run / name).symlink_to(kit / "inputs" / name)
    return run


def limits():
    soft, hard = resource.getrlimit(resource.RLIMIT_STACK)
    resource.setrlimit(resource.RLIMIT_STACK, (hard, hard))


def tree_memory(pid):
    """Resident KiB of a process and its descendants (shared pages counted once for each), and the sum of their peaks."""
    children = {}
    for status in Path("/proc").glob("[0-9]*/status"):
        try:
            fields = dict(line.split(":", 1) for line in status.read_text().splitlines() if ":" in line)
        except OSError:
            continue
        children.setdefault(int(fields["PPid"]), []).append(
            (int(fields["Pid"]), int(fields.get("VmRSS", "0 kB").split()[0]), int(fields.get("VmHWM", "0 kB").split()[0])))
    now = peak = 0
    todo = [pid]
    for row in (r for rows in children.values() for r in rows):
        if row[0] == pid:
            now, peak = row[1:]
    while todo:
        for child, rss, high in children.get(todo.pop(), []):
            now, peak = now + rss, peak + high
            todo.append(child)
    return now, peak


def execute(command, directory, env, results, label, progress):
    """Run a program; one line for each new file `progress` counts: seconds since the last one, memory. between_files: those seconds from
    the first file on, for a file a step the step and the writing of one file (looked at every half second)."""
    began = last = time.monotonic()
    seen, highest, between = 0, (0, 0), []
    with (directory / f"{label}.out").open("wb") as out:
        process = subprocess.Popen(command, cwd=directory, stdout=out, stderr=subprocess.STDOUT, env={**os.environ, **env},
                                   preexec_fn=limits)
        while process.poll() is None:
            time.sleep(0.5)
            memory = tree_memory(process.pid)
            highest = tuple(map(max, highest, memory))
            count = progress()
            if count > seen:
                now = time.monotonic()
                say(results, f"{label}: {count} of the marks, {(now - last) / (count - seen):.1f} s each, "
                             f"{memory[0] / 2 ** 20:.2f} GiB resident")
                between += [round((now - last) / (count - seen), 1)] * (count - max(seen, 1))
                seen, last = count, now
    seconds = time.monotonic() - began
    say(results, f"{label}: ended with {process.returncode} after {seconds:.1f} s, peak {highest[1] / 2 ** 20:.2f} GiB")
    if process.returncode:
        tail = (directory / f"{label}.out").read_text(errors="replace").splitlines()[-30:]
        say(results, "\n".join([f"{label} failed", *tail]))
        raise RuntimeError(f"{label}: exit status {process.returncode}")
    return {"seconds": round(seconds, 1), "peak_gib": round(highest[1] / 2 ** 20, 3), "between_files": between}


def mpi(ranks):
    if ranks == 1:
        return ["mpiexec", "--allow-run-as-root", "-n", "1"], {"OMPI_MCA_pml": "ob1", "OMPI_MCA_btl": "self"}
    return (["mpiexec", "--allow-run-as-root", "--oversubscribe", "-n", str(ranks)],
            {"OMPI_MCA_pml": "ob1", "OMPI_MCA_btl": "self,sm"})


def initial(kit, work, session, flavour, results):
    mesh = SESSIONS[session][0]
    run = work / f"init_{flavour}"
    run.mkdir()
    source = Path(__file__).resolve().parent.parent / "rg60"
    for name in ("namelist.init_atmosphere", "streams.init_atmosphere"):
        (run / name).write_text((source / name).read_text().replace("x1.163842", mesh))
    (run / f"{mesh}.static.nc").symlink_to(kit / "inputs" / f"{mesh}.static.nc")
    (run / "FILE:2026-10-12_00").symlink_to(kit / "inputs" / FIRST_GUESS)
    launcher, env = mpi(1)
    seconds = execute([*launcher, str(kit / "mpas" / flavour / "bin" / "init_atmosphere_model")], run,
                      {**env, "LD_PRELOAD": str(kit / "libmvec_intel.so")}, results, f"init_{flavour}", lambda: 0)
    path = run / f"{mesh}.init.nc"
    if not path.is_file() or list(run.glob("log.*.err")):
        raise RuntimeError(f"init_atmosphere_model failed in {run}")
    return path, seconds


def values(data, name):
    import numpy as np

    return np.asarray(data.variables[name][-1])


def acted(files, results, label):
    """For every scheme and file after the first: the columns in which one of its fields is not zero (smois, tslb: has changed since the
    first file that has it). None, printed as -: not in this file; files of different streams do not hold the same fields."""
    import netCDF4 as nc

    table, first = {}, {}
    for step, path in enumerate(files):
        with nc.Dataset(path) as data:
            data.set_auto_maskandscale(False)
            for scheme, names in SCHEMES.items():
                for name in (n for n in names if n in data.variables):
                    field = values(data, name)
                    if name in CHANGES and name not in first:
                        first[name] = field
                        continue
                    if step == 0:
                        continue
                    hit = field != first[name] if name in CHANGES else field != 0
                    columns = int((hit.any(axis=tuple(range(1, hit.ndim))) if hit.ndim > 1 else hit).sum())
                    table.setdefault(scheme, {}).setdefault(name, [None] * (len(files) - 1))[step - 1] = columns
    lines = [f"{label}: columns in which a field of the scheme is not zero (smois, tslb: has changed), after steps 1 to {len(files) - 1}"]
    for scheme, fields in table.items():
        steps = [i + 1 for i in range(len(files) - 1) if any(c[i] for c in fields.values())]
        lines.append(f"  {scheme}: " + (f"acted first in step {steps[0]}" if steps else "DID NOT ACT") + "; "
                     + ", ".join(f"{name} {' '.join('-' if x is None else str(x) for x in c)}" for name, c in fields.items()))
    if label == "reference":  # not one file a step
        lines[1:1] = ["  the files 0, 1, ...: " + " ".join(path.name for path in files)]
    say(results, "\n".join(lines))
    return table


def one(kit, work, session, flavour, ranks, init, results):
    """MPAS, then CPPMPAS, then the comparison of every file; the large files are deleted after it."""
    mesh, dt, _, steps, _, _ = SESSIONS[session]
    label = f"{flavour}{ranks}"
    run = stage(kit, work, session, flavour, ranks)
    tables = kit / "mpas" / flavour / "tables"
    (run / f"{mesh}.init.nc").symlink_to(init)
    for path in tables.iterdir():
        (run / path.name).symlink_to(path)
    launcher, env = mpi(ranks)
    log = run / "log.atmosphere.0000.out"
    record = {"run": label, "steps": steps}
    record["mpas"] = execute([*launcher, str(kit / "mpas" / flavour / "bin" / "atmosphere_model")], run,
                             {**env, "LD_PRELOAD": str(kit / "libmvec_intel.so")}, results, f"mpas_{label}",
                             lambda: len(list(run.glob("state.*.nc"))))
    text = log.read_text(errors="replace")
    record["mpas"]["step_seconds"] = [float(x) for x in re.findall(r"Timing for integration step:\s*([0-9.]+)", text)]
    shutil.copy(log, results / f"mpas_{label}.log")
    files = sorted(run.glob("state.*.nc"))
    if list(run.glob("log.*.err")) or len(files) != steps + 1:
        raise RuntimeError(f"mpas_{label}: {len(files)} state files, or error messages")
    record["acted"] = acted(files, results, f"mpas_{label}")
    out = run / "cppmpas"
    out.mkdir()
    program = kit / "cppmpas" / flavour / ("cppmpas" if ranks == 1 else "cppmpas_mpi")
    command = [str(program), "run", str(init), str(out), "--namelist", str(run / "namelist.atmosphere"), "--scalars",
               "qv,qc,qr,qi,qs,qg", "--streams", str(run / "streams.atmosphere"), "--tables", str(tables), "--rrtmg",
               str(kit / "rrtmg"), "--steps", str(steps)]
    if ranks > 1:
        command = [*launcher, *command, "--partition", str(run / f"{mesh}.graph.info.part.{ranks}")]
    record["cppmpas"] = execute(command, run, {**env, "LD_PRELOAD": str(kit / "libmvec_intel.so")}, results, f"cppmpas_{label}",
                                lambda: len(list(out.glob("state.*.nc"))))
    shutil.copy(run / f"cppmpas_{label}.out", results / f"cppmpas_{label}.log")
    failures = 0
    for path in files:
        other = out / path.name
        found = list(nc_same.compare(path, other)) if other.is_file() else ["not written by CPPMPAS"]
        failures += bool(found)
        say(results, f"{label} {path.name}: " + ("the same" if not found else "DIFFERENT " + "; ".join(map(str, found[:20]))))
    record["files"], record["different"] = len(files), failures
    if failures == 0:
        for path in (*files, *out.glob("state.*.nc")):
            path.unlink()
    (results / f"{label}.json").write_text(json.dumps(record, indent=1) + "\n")
    return failures


def table(records):
    """Seconds a step and peak memory of both programs, one line a run."""
    lines = [f"{'run':10} {'program':8} {'s between files, by step':34} {'mean':>7} {'whole run s':>12} {'peak GiB':>9}"]
    for record in records:
        for program in ("mpas", "cppmpas"):
            if program not in record:
                continue
            row = record[program]
            steps = row["between_files"]
            mean = f"{sum(steps) / len(steps):.1f}" if steps else "-"
            lines.append(f"{record['run']:10} {program:8} {' '.join(map(str, steps)):34} {mean:>7} {row['seconds']:>12} {row['peak_gib']:>9}")
        lines.append(f"{record['run']:10} MPAS's own timer, without output: " + " ".join(f"{x:.1f}" for x in record["mpas"]["step_seconds"]))
    return "\n".join(lines)


def session(name, kit, work, results):
    end = time.monotonic() + float(os.environ.get("SESSION_SECONDS") or "inf")
    cpu = Path("/proc/cpuinfo").read_text()
    say(results, "CPU: " + ", ".join(dict.fromkeys(re.findall(r"(?:vendor_id|model name)\s*: (.*)", cpu))) + f", {os.cpu_count()} CPUs")
    say(results, Path("/proc/meminfo").read_text().splitlines()[0])
    runs = SESSIONS[name][5]
    inits, longest, bad = {}, {}, 0
    # both initial files at once: one process each
    made = {}

    def make(flavour):
        try:
            made[flavour] = initial(kit, work, name, flavour, results)
        except Exception as error:  # reported below, by the runs that need the file
            made[flavour] = error

    threads = [threading.Thread(target=make, args=(f,)) for f in dict.fromkeys(f for f, _ in runs)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    for flavour, ranks in runs:
        began = time.monotonic()
        need = longest.get(flavour, max(longest.values(), default=0)) * (0.5 if ranks > 1 else 1)
        if began + need > end:
            say(results, f"{flavour}{ranks}: not run, {end - began:.0f} s left, about {need:.0f} s needed")
            bad += 1
            continue
        try:
            if isinstance(made[flavour], Exception):
                raise made[flavour]
            inits[flavour] = made[flavour][0]
            bad += one(kit, work, name, flavour, ranks, inits[flavour], results) > 0
            longest[flavour] = max(longest.get(flavour, 0), time.monotonic() - began)
        except Exception as error:
            say(results, f"{flavour}{ranks}: FAILED: {error}")
            bad += 1
    records = [json.loads(path.read_text()) for f, r in runs if (path := results / f"{f}{r}.json").is_file()]
    if records:
        text = table(records)
        (results / "table.txt").write_text(text + "\n")
        say(results, "seconds a step (the step and one state file) and peak memory (resident, the sum over the ranks)\n" + text)
    say(results, f"session {name}: " + ("every file the same" if not bad else f"{bad} of {len(runs)} runs not complete or different"))
    return bad


if __name__ == "__main__":
    mode, *rest = sys.argv[1:] or [""]
    if mode == "session":
        name, kit, work, results = rest
        for directory in (work, results):
            Path(directory).mkdir(parents=True, exist_ok=True)
        sys.exit(session(name, Path(kit).resolve(), Path(work).resolve(), Path(results).resolve()) > 0)
    elif mode == "partition":
        static, ranks, out = rest
        Path(out).write_text(cases.rg_partition(static, int(ranks)))
    elif mode == "acted":
        out = Path(rest[0])
        out.mkdir(parents=True, exist_ok=True)
        acted([Path(p) for p in rest[1:]], out, "reference")
    else:
        sys.exit(__doc__)
