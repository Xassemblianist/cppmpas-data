#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""The tests of ci/forced/README.md: run.py GROUP DRIVERS WORK. FLAVOUR is double or single; SCALE divides every edge count (a try-out on a
workstation; limits are then not reached and the mutants may live). Writes WORK/result.tsv; exit status 1 if a step did not end as expected."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading
import time

DOUBLE = os.environ["FLAVOUR"] == "double"
SCALE = int(os.environ.get("SCALE", "1"))
WIDTH = 8 if DOUBLE else 4
EDGES = {"24km": 3072000, "15km": 7864320, "12km": 12288000}
VALUES = {"u": 55, "zb": 112}  # of an edge
GIB = 1024 ** 3
MPI = {"OMPI_MCA_pml": "ob1", "OMPI_MCA_btl": "self,sm", "OMP_NUM_THREADS": "1"}
LAUNCH = os.environ.get("LAUNCH", "mpiexec --allow-run-as-root --oversubscribe --bind-to none").split()
rows, failed = [], []


def tree(root):
    """The processes below `root`."""
    children = {}
    for stat in Path("/proc").glob("[0-9]*/stat"):
        try:
            children.setdefault(int(stat.read_text().rsplit(")", 1)[1].split()[1]), []).append(int(stat.parent.name))
        except (OSError, IndexError):
            pass
    found, todo = [], [root]
    while todo:
        found.append(todo.pop())
        todo += children.get(found[-1], [])
    return found


def memory(pids):
    """Resident and swapped private memory of the processes, in bytes; shared pages are not counted."""
    total = 0
    for pid in pids:
        try:
            fields = dict(line.split(":", 1) for line in Path(f"/proc/{pid}/status").read_text().splitlines() if ":" in line)
            total += sum(int(fields[k].split()[0]) for k in ("RssAnon", "VmSwap") if k in fields)
        except (OSError, ValueError):
            pass
    return total * 1024


def step(name, args, ranks=1, expect="0", seconds=3000):
    """Run one command. expect: "0", "not 0" (a mutant), "1" (wrong values seen), or "?" (recorded only). Returns its exit status, None if stopped."""
    command = ([*LAUNCH, "-n", str(ranks)] if ranks else []) + [str(x) for x in args]
    began, peak, done = time.monotonic(), [0], threading.Event()
    process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                               errors="replace", env={**os.environ, **MPI}, cwd=WORK, start_new_session=True)

    def sample():
        while not done.wait(0.5):
            peak[0] = max(peak[0], memory(tree(process.pid)))
    sampler = threading.Thread(target=sample, daemon=True)
    sampler.start()
    try:
        text, _ = process.communicate(timeout=seconds)
        status = process.returncode
    except subprocess.TimeoutExpired:
        for pid in reversed(tree(process.pid)):
            try:
                os.kill(pid, 9)
            except ProcessLookupError:
                pass
        text, _ = process.communicate()
        status = None
    done.set()
    sampler.join()
    good = {"0": status == 0, "1": status == 1, "not 0": status not in (0, None), "?": True}[expect]
    lines = [line for line in text.splitlines() if line.strip()]
    said = [line for line in lines if any(w in line for w in ("wrong", "failed", "differ", "ERROR", "MPI_ERR", "stray"))] or lines[-3:]
    rows.append((name, "stopped by the clock" if status is None else status, expect, "ok" if good else "NOT AS EXPECTED",
                 f"{time.monotonic() - began:.0f}", f"{peak[0] / GIB:.1f}", " / ".join(said[:4])[:600]))
    if not good:
        failed.append(name)
        print("\n".join(lines[-40:]))
    print("\t".join(map(str, rows[-1])), f"| disk {shutil.disk_usage(WORK).free // GIB} GiB free", flush=True)
    (WORK / "result.tsv").write_text("step\tstatus\texpected\tverdict\tseconds\tGiB\tsaid\n" + "".join("\t".join(map(str, r)) + "\n" for r in rows))
    return status


def bigio(mode, path, field, edges, ranks, tasks, order="round", behind=None, program="bigio", **kw):
    """MPAS's I/O objects. tasks 0: every rank is an I/O task, as MPAS's default."""
    stride = 1 if tasks == 0 else ranks // tasks
    said = f"MPAS{'' if program == 'bigio' else ' (mutant)'} {mode}s {field} of {edges} edges on {ranks} ranks, {tasks or ranks} I/O tasks"
    return step(kw.pop("name", said), [BIN / program, mode, path, field, edges, tasks, stride, order, *([behind] if behind else [])], ranks, **kw)


def verify(path, *fields, **kw):
    return step(kw.pop("name", f"NetCDF-C checks {path.name}"), [BIN / "verify", path, *fields], 0, **kw)


def port(mode, path, field, edges, ranks, how=None):
    return step(f"CPPMPAS {mode}s {field} of {edges} edges{f' ({how})' if how else ''} on {ranks} ranks",
                [BIN / "test_forced_io", mode, path, field, edges, *([how] if how else [])], ranks)


def field_group(field, sizes, port_writes=True):
    """IO2 and IO6: written and read by both sides, each file checked with NetCDF-C."""
    for size in sizes:
        edges = EDGES[size] // SCALE
        path = WORK / f"mpas_{field}_{size}.nc"
        # one writer with 1 and 4 ranks; the read on many ranks: 48 share one I/O task
        bigio("write", path, field, edges, 1 if size == "24km" else 4, 1)
        verify(path, field)
        bigio("read", path, field, edges, 4, 1, order="block")
        bigio("read", path, field, edges, 48, 1)
        port("read", path, field, edges, 1, "all")
        port("read", path, field, edges, 1, "some")
        path.unlink()
        if port_writes:
            path = WORK / f"port_{field}_{size}.nc"
            port("write", path, field, edges, 4 if size == "24km" else 1)
            verify(path, field)
            bigio("read", path, field, edges, 4, 1, behind="indexToEdgeID")
            path.unlink(missing_ok=True)


def limits():
    """IO1: the edge counts at which SMIOL's pieces of INT_MAX bytes and its buffer end, and the mutant that does not move on between pieces."""
    for field in ("u", "zb"):
        most = 2147483647 // (VALUES[field] * WIDTH) // SCALE
        for edges in (most - 1, most, most + 1, 2 * most + 1):
            path = WORK / f"limit_{field}_{edges}.nc"
            bigio("write", path, field, edges, 1, 1)
            verify(path, field)
            bigio("read", path, field, edges, 2, 1)
            if edges == most:
                bigio("write", path, field, edges, 1, 1, program="bigio_mutant")
                verify(path, field, name="the mutant's file of one piece is right")
            if edges == most + 1 and SCALE == 1:
                bigio("read", path, field, edges, 1, 1, program="bigio_mutant", expect="1")
                bigio("write", path, field, edges, 1, 1, program="bigio_mutant")
                verify(path, field, name="the mutant's file of two pieces is wrong", expect="1")
            path.unlink()


def tasks():
    """Which numbers of I/O tasks stock MPAS can write and read zb with when every rank is one. SMIOL gathers a node's data on one rank and sends
    each I/O task its part in one message of n * (int)element_size bytes (smiol_utils.c:212-222, 239-263). Expected good where that fits an int."""
    for size in ("15km", "12km"):
        edges = EDGES[size] // SCALE
        good = WORK / f"good_{size}.nc"
        bigio("write", good, "zb", edges, 1, 1)
        verify(good, "zb")
        for ranks in (2, 3, 4, 6, 8) if DOUBLE else (2, 3, 4):
            part = -(-edges // ranks) * VALUES["zb"] * WIDTH
            expect = "0" if part < 2 ** 31 else "?"
            note = f"zb of {size}, {ranks} ranks all I/O tasks, {part} bytes each ({'fits' if expect == '0' else 'does not fit'} an int)"
            path = WORK / "tasks.nc"
            status = bigio("write", path, "zb", edges, ranks, 0, name=f"MPAS writes {note}", expect=expect, seconds=900)
            if path.exists():
                if status == 0:
                    verify(path, "zb", name=f"that file: {note}", expect=expect)
                path.unlink()
            bigio("read", good, "zb", edges, ranks, 0, name=f"MPAS reads {note}", expect=expect, seconds=900)
        good.unlink()


def small():
    """A1, IO3, IO4 and the port's gather."""
    for scalars in (6, 8):
        for size in ("15km", "12km"):
            out = WORK / f"advance_{scalars}_{size}.bin"
            step(f"MPAS's atm_advance_scalars_work, {scalars} scalars, {size}", [BIN / "advance", scalars, EDGES[size], out], 0)
            step(f"CPPMPAS's against it, {scalars} scalars, {size}", [BIN / "test_forced_advance", scalars, EDGES[size], out], 0)
            if scalars == 8 and size == "12km":
                step("mutant: 32-bit offsets", [BIN / "test_forced_advance_narrow", scalars, EDGES[size], out], 0, expect="not 0")
    for what, fields in (("buffers", [f"b{i}" for i in range(1, 7)]), ("records", ["r1", "r2"])):
        path = WORK / f"{what}.nc"
        bigio("write", path, what, 0, 4, 1)
        verify(path, *fields)
        bigio("read", path, what, 0, 4, 0)
        path.unlink()
    step("CPPMPAS gathers 2^31 + 17 bytes from one rank", [BIN / "test_forced_io", "gather"], 2)


GROUPS = {
    "small": small, "limits": limits, "tasks": tasks,
    "u": lambda: field_group("u", EDGES),
    "zb": lambda: field_group("zb", ("24km", "15km")),
    # the port's writer holds about four copies of the field on rank 0: 44 GB for zb at 12 km in double precision
    "zb12": lambda: field_group("zb", ("12km",)),
}

if __name__ == "__main__":
    group, BIN, WORK = sys.argv[1], Path(sys.argv[2]).resolve(), Path(sys.argv[3]).resolve()
    GROUPS[group]()
    print(f"{group}: {len(rows)} steps, {len(failed)} not as expected", *failed, sep="\n  ")
    sys.exit(bool(failed))
