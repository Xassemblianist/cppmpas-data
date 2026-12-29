#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Does MPAS read memory that it never set (ci/unset/README.md)? Runs in the container started by ci/unset/unset.sh.

run.py malloc:   the published atmosphere_model, each case and phase under every malloc setting, every NetCDF file against the published one.
run.py dirty:    the same with dirty.c preloaded, which gives the unset stack or heap a chosen content.
run.py heap:     NaN in every new block of the heap again, for the build with the one array set that memcheck named; the published one must still fail.
run.py memcheck: the same source built with -g, under valgrind memcheck; run.py set: with the one array set that memcheck named.
/work/source/CASE holds the published reference, /work/build the published build, /work/debug/build the one with -g.
"""
import collections
import concurrent.futures
import os
from pathlib import Path
import re
import subprocess
import sys
import time

import netCDF4 as nc
import numpy as np

import nc_same
import ref

HERE = Path(__file__).resolve().parent
WORK = Path("/work")
OUT = WORK / "result"
PHASES = ("steps", "forecast", "restart")
CHANGED_BY_US = ("MALLOC_", "GLIBC_TUNABLES", "DIRTY_")
# No block mapped on its own and no memory given back, so that freed memory is used again; or every block of a page or more mapped fresh
REUSE = {"MALLOC_MMAP_THRESHOLD_": "4294967296", "MALLOC_MMAP_MAX_": "0", "MALLOC_TRIM_THRESHOLD_": "17179869184"}
FRESH = {"MALLOC_MMAP_THRESHOLD_": "4096", "MALLOC_MMAP_MAX_": "1000000"}
SETTINGS = {"none": {}}
for _heap, _env in (("fresh", FRESH), ("reuse", REUSE)):
    for _byte in ("unset", "85", "170"):
        SETTINGS[f"{_heap}-{_byte}"] = {**_env, **({} if _byte == "unset" else {"MALLOC_PERTURB_": _byte})}
# dirty.c: a stride of 1, a finite number, NaN in both precisions; and NaN in every new block of the heap
DIRTY = {"none": {}, **{name: {f"DIRTY_{where}": word, "DIRTY_PROGRAM": "atmosphere_model", "DIRTY_REPORT": "1"} for name, where, word in (
    ("stack-one", "STACK", "0000000000000001"), ("stack-finite", "STACK", "c0a1b2c3d4e5f607"),
    ("stack-nan", "STACK", "ffffffffffffffff"), ("heap-nan", "HEAP", "ffffffffffffffff"))}}
DIRTY_PRELOAD = WORK / "dirty.so"
MEMCHECK = ("valgrind", "--tool=memcheck", "--track-origins=yes", "--leak-check=no", "--error-limit=no", "--num-callers=30", "-s",
            "--expensive-definedness-checks=yes", "--main-stacksize=1073741824", "--max-stackframe=500000000")
MEMCHECK_SECONDS = 9000  # each run; two rounds of three runs and the build fit in the job


def environment(extra=()):
    env = {k: v for k, v in os.environ.items() if not k.startswith(CHANGED_BY_US)}
    env.update(ref.MPI_ENV)
    env.update(extra)
    return env


def stage(case, phase, target):
    """The run directory of a published phase again: its namelist, streams and lists, and links to what it read."""
    source = WORK / "source" / case
    target.mkdir(parents=True)
    for path in sorted((source / phase).iterdir()):
        if path.name.startswith(("namelist.", "streams.", "stream_list.")):
            (target / path.name).write_bytes(path.read_bytes())
    links = [*(WORK / "build" / "tables").iterdir(), *(source / "init").glob("*.nc"), *source.glob("tables/MP_THOMPSON_*_DATA.DBL")]
    if phase == "restart":  # from the published checkpoint, so that a difference of the forecast is not counted twice
        links += (source / "forecast").glob("restart.*.nc")
    for path in links:
        (target / path.name).symlink_to(path)


def model(directory, binary, env, before=(), seconds=3600, preload=()):
    """Exit status of the model on one rank (None: stopped by the clock), and the seconds it took."""
    started = time.monotonic()
    with (directory / "mpiexec.log").open("wb") as log:
        process = subprocess.Popen([*ref.MPIEXEC, "--bind-to", "none", *before, str(binary)], cwd=directory, stdout=log,
                                   stderr=subprocess.STDOUT, preexec_fn=ref.raise_stack_limit,
                                   env={**env, "LD_PRELOAD": ":".join(map(str, (ref.MVEC_PRELOAD, *preload)))})
        try:
            status = process.wait(seconds)
        except subprocess.TimeoutExpired:
            status = None
            process.terminate()  # mpiexec ends the model, and valgrind then writes its summary
            try:
                process.wait(120)
            except subprocess.TimeoutExpired:
                process.kill()
    return status, time.monotonic() - started


def detail(left, right, name):
    """How many values of a variable differ, and the first of them."""
    with nc.Dataset(left) as a, nc.Dataset(right) as b:
        for data in (a, b):
            data.set_auto_maskandscale(False)
            data.set_auto_chartostring(False)
        x, y = np.atleast_1d(a[name][...]), np.atleast_1d(b[name][...])
        if x.shape != y.shape or x.dtype != y.dtype or x.dtype.kind != "f":
            return "not a real array of the same shape"
        bits = f"u{x.dtype.itemsize}"
        places = np.argwhere(x.view(bits) != y.view(bits))
        first = tuple(int(i) for i in places[0])
        return f"{len(places)} of {x.size} values, first at {a[name].dimensions} = {first}: published {x[first]!r}, here {y[first]!r}"


def against_published(case, phase, directory):
    """Every difference between the run's NetCDF files and the published ones, in the order of the files' times."""
    left, right = ref.outputs(WORK / "source" / case / phase), ref.outputs(directory)
    lines = [f"{name}: written by one side only" for name in sorted(left.keys() ^ right.keys())]
    same = 0
    for name in sorted(left.keys() & right.keys()):
        try:
            found = list(nc_same.compare(left[name], right[name]))
        except (OSError, ValueError) as error:
            found = [f"cannot be compared: {error}"]
        same += not found
        for text in found:
            if " value bytes differ in " in text:
                variable = text.split(" value bytes differ in ")[0]
                text = f"{variable}: {detail(left[name], right[name], variable)}"
            lines.append(f"{name}: {text}")
    if not same and not lines:
        lines.append("no NetCDF file on either side")
    return same, lines


def controls(memcheck):
    """The planted read must be seen, and the malloc settings must act."""
    where = WORK / "controls"
    where.mkdir()
    subprocess.run(["gfortran", "-O1", "-g", "-o", str(where / "planted"), str(HERE / "planted.f90")], check=True)
    subprocess.run(["gcc", "-O1", "-o", str(where / "heap"), str(HERE / "heap.c")], check=True)
    if memcheck:
        log = where / "planted.log"
        subprocess.run([*MEMCHECK, f"--log-file={log}", str(where / "planted"), "100000"], env=environment(), check=True, capture_output=True, cwd=where)
        text = log.read_text()
        found = summarise(log, {"planted.f90"})
        assert any("depends on uninitialised value" in line and "planted.f90:14" in line for line in found), text
        assert any("write(buf) points to uninitialised byte" in line and "planted.f90:16" in line for line in found), text
        print("control: memcheck names the planted read, the planted output and their lines")
        return
    seen = {}
    for size in ("100000", "8000000"):  # below and above the 32 MiB of glibc's moving threshold
        for name, extra in SETTINGS.items():
            seen[size, name] = subprocess.run([str(where / "planted"), size], env=environment(extra), check=True, capture_output=True,
                                              text=True, cwd=where).stdout.split()[-1]
        print(f"control: planted read, {size} values:", {name: seen[size, name] for name in SETTINGS})
        for heap in ("fresh", "reuse"):
            values = {seen[size, f"{heap}-{byte}"] for byte in ("unset", "85", "170")}
            assert len(values) == 3, f"the planted read is not seen with {heap}: {values}"
    for name, extra in SETTINGS.items():
        line = subprocess.run([str(where / "heap")], env=environment(extra), check=True, capture_output=True, text=True).stdout.strip()
        print(f"control: {name}: {line}")
        assert not name.startswith("reuse") or line.endswith("mmapped 0"), line
        assert not name.startswith("fresh") or not line.endswith("mmapped 0"), line


def dirty_controls():
    """The preload must reach an unset variable on the stack and an unset block of the heap."""
    where = WORK / "controls"
    where.mkdir()
    subprocess.run(["gcc", "-O2", "-fPIC", "-shared", "-o", str(DIRTY_PRELOAD), str(HERE / "dirty.c")], check=True)
    subprocess.run(["gfortran", "-O1", "-fno-inline", "-o", str(where / "stack"), str(HERE / "stack.f90")], check=True)
    for name, extra in DIRTY.items():
        extra = {k: v for k, v in extra.items() if k != "DIRTY_PROGRAM"}
        line = subprocess.run([str(where / "stack")], env={**environment(extra), "LD_PRELOAD": str(DIRTY_PRELOAD)}, check=True,
                              capture_output=True, text=True).stdout.split()
        print(f"control: {name}: unset on the stack {line[0]}, on the heap {line[1]}")
        for place, key in enumerate(("DIRTY_STACK", "DIRTY_HEAP")):
            assert key not in extra or line[place].lower() == extra[key], line


def malloc_runs(selected, settings=SETTINGS, preload=(), binary=WORK / "build" / "bin" / "atmosphere_model", kept="runs"):
    def one(job):
        case, phase, name = job
        directory = WORK / kept / case / phase / name
        stage(case, phase, directory)
        status, seconds = model(directory, binary, environment(settings[name]),
                                preload=preload if settings[name] else ())
        same, lines = against_published(case, phase, directory)
        errors = [p.name for p in directory.glob("log.*.err")]
        filled = re.findall(r"dirty: stack filled \d+ times", (directory / "mpiexec.log").read_text(errors="replace"))
        if preload and settings[name] and status == 0 and (len(filled) != 1 or "DIRTY_STACK" in settings[name] and " 0 times" in filled[0]):
            lines.insert(0, f"NO ANSWER: the preload did not act: {filled}")
        if status != 0 or errors:
            lines.insert(0, f"the run failed: exit status {status}, {errors}")
            keep = OUT / ("failed" if kept == "runs" else f"failed-{kept}") / f"{case}-{phase}-{name}"
            keep.mkdir(parents=True)
            for path in [directory / "mpiexec.log", *directory.glob("log.*")]:
                (keep / path.name).write_bytes(path.read_bytes())
        for path in ref.outputs(directory).values():
            path.unlink()
        return job, seconds, same, lines

    jobs = [(case, phase, name) for case in selected for phase in PHASES for name in settings]
    changed, control_failed = [], []
    with concurrent.futures.ThreadPoolExecutor(3) as pool:
        for (case, phase, name), seconds, same, lines in pool.map(one, jobs):
            print(f"{'DIFFERS' if lines else 'SAME'} {case} {phase} {name}: {same} files the same, {len(lines)} differences, {seconds:.0f} s", flush=True)
            print(*[f"    {line}" for line in lines], sep="\n" if lines else "", end="\n" if lines else "", flush=True)
            if lines:
                (control_failed if name == "none" else changed).append(f"{case} {phase} {name}")
    if control_failed:
        # without any setting the published files must come back; if not, the rest says nothing about unset memory
        print("NO ANSWER: runs without any setting differ from the published reference:", *control_failed, sep="\n    ")
        return 1
    print(f"RESULT: {len(jobs)} runs, {len(changed)} changed by the content of unset memory", *changed, sep="\n    ")
    return 0


def heap_runs(selected):
    """With qco set, NaN on the heap must change nothing; the published executable is the control and must fail as it did."""
    settings = {name: DIRTY[name] for name in ("none", "heap-nan")}
    case, phase = "RGCP252", "steps"
    directory = WORK / "published" / case / phase
    stage(case, phase, directory)
    status, seconds = model(directory, WORK / "build" / "bin" / "atmosphere_model", environment(settings["heap-nan"]), preload=(DIRTY_PRELOAD,))
    logs = "".join(p.read_text(errors="replace") for p in directory.glob("log.*.out"))
    nan = bool(re.search(r"\bnan\b", logs, re.I))
    seen = status not in (0, None) and nan
    print(f"control: the published executable, {case} {phase}, heap-nan: exit status {status}, NaN in its log: {nan}, {seconds:.0f} s", flush=True)
    failed = malloc_runs(selected, settings, (DIRTY_PRELOAD,), WORK / "debug" / "build" / "bin" / "atmosphere_model", "qco-set")
    if not seen:
        print("NO ANSWER: the published executable did not fail with NaN on the heap")
    return 1 if failed or not seen else 0


FRAME = re.compile(r"^==\d+==\s+(?:at|by) 0x[0-9A-F]+: (\S.*?) \((.*)\)$")
KINDS = ("depends on uninitialised value", "Use of uninitialised value", "points to uninitialised byte", "contains uninitialised byte")


def errors_of(text):
    """The errors of a memcheck log: (kind, frames, where the value came from, its frames). valgrind prints each stack once as it
    meets it; the list that -s adds at the end repeats them with a count and is left out."""
    found, block = [], []
    for line in [*text.partition("HEAP SUMMARY:")[0].splitlines(), ""]:
        content = re.sub(r"^==\d+==\s?", "", line).strip()
        if content:
            block.append((content, FRAME.match(line)))
            continue
        # the headings of a block (error, address, origin), each with the frames under it
        parts = []
        for content, frame in block:
            if frame:
                if parts:
                    parts[-1][1].append((frame[1], frame[2]))
            else:
                parts.append((content, []))
        block = []
        while parts and not parts[0][1]:
            del parts[0]  # "Thread 1:" and "More than 100 errors detected" stand above an error without an empty line between
        if parts and parts[0][1]:
            origin = next((part for part in parts if "ninitialised value was created" in part[0]), ("", []))
            found.append((*parts[0], *origin))
    return found


def mpas_frame(frames, sources):
    return next((f"{where} ({name})" for name, where in frames if where.split(":")[0] in sources), None)


def summarise(log, sources):
    """The errors of one log by place in MPAS, those of the libraries apart."""
    groups = collections.Counter()
    for kind, frames, origin, made in errors_of(log.read_text(errors="replace")):
        unset = any(k in kind for k in KINDS)
        place = mpas_frame(frames, sources)
        top = f"{frames[0][0]} ({frames[0][1]})" if frames else "?"
        born = mpas_frame(made, sources) or (f"{made[0][0]} ({made[0][1]})" if made else "")
        groups["UNSET" if unset else "OTHER", "MPAS" if place else "LIBRARY ONLY", kind, place or top, top, origin, born] += 1
    lines = []
    for (sort, owner, kind, place, top, origin, born), count in sorted(groups.items()):
        lines.append(f"{sort} | {owner} | {kind} | at {place} | innermost {top} | {origin} {born} | {count} stacks")
    return lines


def memcheck_runs(selected):
    sources = set((WORK / "source-names.txt").read_text().split())  # every source file of MPAS, with the generated ones

    def one(job):
        case, phase = job
        directory = WORK / "runs" / case / phase
        stage(case, phase, directory)
        log = OUT / f"memcheck-{case}-{phase}.log"
        status, seconds = model(directory, WORK / "debug" / "build" / "bin" / "atmosphere_model", environment(),
                                (*MEMCHECK, f"--log-file={log}"), MEMCHECK_SECONDS)
        same, lines = against_published(case, phase, directory)
        for path in directory.glob("log.*"):
            (OUT / f"{case}-{phase}-{path.name}").write_bytes(path.read_bytes())
        steps = sum(p.read_text(errors="replace").count("Timing for integration step") for p in directory.glob("log.*.out"))
        return job, status, seconds, steps, log, same, lines

    unfinished = []
    with concurrent.futures.ThreadPoolExecutor(3) as pool:
        for (case, phase), status, seconds, steps, log, same, lines in pool.map(one, [(c, p) for c in selected for p in PHASES]):
            print(f"\n== {case} {phase}: exit status {status}, {steps} steps, {seconds:.0f} s; NetCDF files {same} as published, "
                  f"{len(lines)} differences")
            print(*[f"    {line}" for line in lines[:40]], sep="\n")
            if not log.is_file() or "ERROR SUMMARY" not in log.read_text(errors="replace"):
                print("    valgrind did not finish: the errors up to there")
            if status != 0:
                unfinished.append(f"{case} {phase}")
            if log.is_file():
                print(*[f"    {line}" for line in summarise(log, sources)], sep="\n", flush=True)
    print("RESULT: memcheck", "UNFINISHED: " + ", ".join(unfinished) if unfinished else "finished every run")
    return 1 if unfinished else 0


def main():
    mode, selected = sys.argv[1], sys.argv[2:]
    OUT.mkdir(exist_ok=True)
    ref.build_preload()
    if mode in ("dirty", "heap"):
        dirty_controls()
        if mode == "heap":
            return heap_runs(selected)
        return malloc_runs(selected, DIRTY, (DIRTY_PRELOAD,))
    controls(mode != "malloc")
    return {"malloc": malloc_runs, "memcheck": memcheck_runs, "set": memcheck_runs}[mode](selected)


if __name__ == "__main__":
    raise SystemExit(main())
