#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""The tests of ci/forced/README.md: run.py GROUP DRIVERS WORK. FLAVOUR is double or single; SCALE divides every edge count (a try-out on a
workstation; limits are then not reached and the mutants may live). Writes WORK/result.tsv; exit status 1 if a step did not end as expected."""
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import threading
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
DOUBLE = os.environ["FLAVOUR"] == "double"
SCALE = int(os.environ.get("SCALE", "1"))
WIDTH = 8 if DOUBLE else 4
EDGES = {"24km": 3072000, "15km": 7864320, "12km": 12288000}
VALUES = {"u": 55, "zb": 112}  # of an edge
GIB = 1024 ** 3
MPI = {"OMPI_MCA_pml": "ob1", "OMPI_MCA_btl": "self,sm", "OMP_NUM_THREADS": "1"}
LAUNCH = os.environ.get("LAUNCH", "mpiexec --allow-run-as-root --oversubscribe --bind-to none").split()
rows, failed = [], []
WRONG = r"\b[1-9]\d* wrong"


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


def step(name, args, ranks=1, expect="0", seconds=3000, says=None):
    """Run one command. expect: "0", "not 0" (a mutant), "1" (wrong values seen), or "?" (recorded only: its verdict is never "ok").
    says: a regular expression that the output must hold too, so that a mutant's exception does not pass for a wrong value.
    Returns its exit status, None if stopped."""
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
    good = {"0": status == 0, "1": status == 1, "not 0": status not in (0, None), "?": True}[expect] and (says is None or re.search(says, text) is not None)
    lines = [line for line in text.splitlines() if line.strip()]
    said = [line for line in lines if any(w in line for w in ("wrong", "failed", "differ", "ERROR", "MPI_ERR", "stray", "largest list"))] or lines[-3:]
    rows.append((name, "stopped by the clock" if status is None else status, expect, "NOT AS EXPECTED" if not good else "recorded" if expect == "?" else "ok",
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


def verify(path, field, edges, **kw):
    """NetCDF-C reads u or zb of `edges` edges; the shape, the precision and the length of the integers are those asked for, not the file's."""
    shape = f"1r,{edges},55" if field == "u" else f"{edges},2,56"
    return step(kw.pop("name", f"NetCDF-C checks {path.name}"), [BIN / "verify", path, WIDTH, edges, f"{field}:{shape}"], 0, **kw)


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
        verify(path, field, edges)
        bigio("read", path, field, edges, 4, 1, order="block")
        bigio("read", path, field, edges, 48, 1)
        port("read", path, field, edges, 1, "all")
        port("read", path, field, edges, 1, "some")
        path.unlink()
        if port_writes:
            path = WORK / f"port_{field}_{size}.nc"
            port("write", path, field, edges, 4)  # rank 0 gathers the other ranks' edges
            verify(path, field, edges)
            bigio("read", path, field, edges, 4, 1, behind="indexToEdgeID")
            path.unlink(missing_ok=True)


def limits():
    """IO2 at its limits (IO1, a run of the published atmosphere_model with one enormous field, is not here): the edge counts at which SMIOL's pieces of INT_MAX bytes and its buffer end, and the mutant that does not move on between pieces."""
    for field in ("u", "zb"):
        most = 2147483647 // (VALUES[field] * WIDTH) // SCALE
        for edges in (most - 1, most, most + 1, 2 * most + 1):
            path = WORK / f"limit_{field}_{edges}.nc"
            bigio("write", path, field, edges, 1, 1)
            verify(path, field, edges)
            bigio("read", path, field, edges, 2, 1)
            if edges == most:
                bigio("write", path, field, edges, 1, 1, program="bigio_mutant")
                verify(path, field, edges, name="the mutant's file of one piece is right")
            if edges == most + 1 and SCALE == 1:
                bigio("read", path, field, edges, 1, 1, program="bigio_mutant", expect="1", says=WRONG)
                bigio("write", path, field, edges, 1, 1, program="bigio_mutant")
                verify(path, field, edges, name="the mutant's file of two pieces is wrong", expect="1", says=WRONG)
            path.unlink()


def tasks():
    """Which numbers of I/O tasks stock MPAS can write and read zb with when every rank is one. SMIOL gathers a node's data on one rank and sends
    each I/O task its part in one message of n * (int)element_size bytes (smiol_utils.c:212-222, 239-263). Expected good where that fits an int."""
    for size in ("15km", "12km"):
        edges = EDGES[size] // SCALE
        good = WORK / f"good_{size}.nc"
        bigio("write", good, "zb", edges, 1, 1)
        verify(good, "zb", edges)
        for ranks in (2, 3, 4, 5, 6, 8) if DOUBLE else (2, 3, 4):
            part = -(-edges // ranks) * VALUES["zb"] * WIDTH
            expect = "0" if part < 2 ** 31 else "?"
            note = f"zb of {size}, {ranks} ranks all I/O tasks, {part} bytes each ({'fits' if expect == '0' else 'does not fit'} an int)"
            path = WORK / "tasks.nc"
            status = bigio("write", path, "zb", edges, ranks, 0, name=f"MPAS writes {note}", expect=expect, seconds=900)
            if path.exists():
                if status == 0:
                    verify(path, "zb", edges, name=f"that file: {note}", expect=expect)
                path.unlink()
            bigio("read", good, "zb", edges, ranks, 0, name=f"MPAS reads {note}", expect=expect, seconds=900)
        good.unlink()


def smiol_fix():
    """smiol_fix.patch: transfer_field with one element as its MPI datatype. Where stock MPAS stops or writes wrong values (group tasks), it must be
    right; the unchanged SMIOL with 2 I/O tasks is the control."""
    for size, counts in (("12km", (2, 3, 4, 5)), ("15km", (2, 3))):
        edges = EDGES[size] // SCALE
        good, path = WORK / f"good_{size}.nc", WORK / "tasks.nc"
        bigio("write", good, "zb", edges, 1, 1)
        verify(good, "zb", edges)
        if size == "12km" and SCALE == 1:
            step("control: the unchanged SMIOL reads zb with 2 I/O tasks", [BIN / "bigio", "read", good, "zb", edges, 0, 1, "round"], 2, expect="not 0",
                 says=WRONG if DOUBLE else "MPI_ERR_COUNT")
        for ranks in counts:
            note = f"zb of {size}, {ranks} ranks all I/O tasks, transfer_field corrected"
            bigio("write", path, "zb", edges, ranks, 0, program="bigio_fixed", name=f"MPAS writes {note}")
            if path.exists():
                verify(path, "zb", edges, name=f"that file: {note}")
                path.unlink()
            bigio("read", good, "zb", edges, ranks, 0, program="bigio_fixed", name=f"MPAS reads {note}")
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
    step("no value of the pattern comes twice in a field", [BIN / "pattern_test", 1376256000 if SCALE == 1 else 1000000], 0)
    wide = 512 // WIDTH
    sizes = {"b1": 262144, "b5": 262145}
    for what, fields in (("buffers", [f"b{i}:{sizes.get(f'b{i}', 100000)},{wide}" for i in range(1, 7)]),
                         ("records", [f"r1:140r,131072,{wide}", f"r2:140r,1000,{wide}"])):
        path = WORK / f"{what}.nc"
        bigio("write", path, what, 0, 4, 1)
        step(f"NetCDF-C checks {path.name}", [BIN / "verify", path, WIDTH, 0, *fields], 0)
        bigio("read", path, what, 0, 4, 0)
        path.unlink()
    step("CPPMPAS gathers 2^31 + 17 bytes from one rank", [BIN / "test_forced_io", "gather"], 2)


def decomposition():
    """D1, D2 and D3."""
    out = WORK / "lists.bin"
    step("MPAS's lists of colliding IDs", [BIN / "decomp", "lists", out], 0)
    step("CPPMPAS's against them", [BIN / "test_forced_decomp", "lists", out], 0)
    step("mutant: an ID taken for another one of its bucket", [BIN / "test_forced_decomp_bucket", "lists", out], 0, expect="1", says=r": [1-9]\d* differ from MPAS")
    plane = WORK / "plane.nc"

    def both(name, path, prefix, ranks, mutant=False, values=True):
        lists = WORK / "blocks"
        values &= ranks > 1  # D3; not at 2 million cells: every rank of CPPMPAS's test holds the lists of all blocks
        step(f"MPAS's blocks of {name} on {ranks} ranks{', its halo exchanges' * values}", [BIN / "decomp", "halo" if values else "mesh", path, prefix, lists],
             ranks, says=r"values: 0 wrong" if values else None)
        if values:
            step(f"CPPMPAS's halo exchanges, {name} on {ranks} ranks", [BIN / "test_forced_halo", path, f"{prefix}{ranks}"], ranks, says=r"values: 0 wrong")
        if mutant:
            step("mutant: a layer sent in the opposite order", [BIN / "test_forced_halo_mutant", path, f"{prefix}{ranks}"], ranks, expect="not 0",
                 says=r"values: [1-9]\d* wrong")
        args = ["mesh", path, ranks, f"{prefix}{ranks}", lists]
        step(f"CPPMPAS's against them, {name} on {ranks} ranks", [BIN / "test_forced_decomp", *args], 0)
        if mutant:
            step("mutant: halo cells not sorted", [BIN / "test_forced_decomp_mutant", *args], 0, expect="1", says=r": [1-9]\d* differ from MPAS")
        for rank in range(ranks):
            Path(f"{lists}.{rank}").unlink(missing_ok=True)

    make = [sys.executable, HERE / "plane.py"]
    step("a plane of 9,600 cells", [*make, 120, 80, plane, 2, 4, 48, "s4", "s48"], 0)
    for ranks in (1, 2, 4, 48):
        both("a small plane", plane, f"{plane}.part.", ranks, ranks == 4)
    for ranks in (4, 48):
        both("a small plane, every cell on a random rank,", plane, f"{plane}.part.s{ranks}.", ranks)
    if SCALE == 1:
        # one rank or a few of this size take hours: every search walks a bucket of up to 453 entries, and mpas_block_decomp.F:275 sorts equal keys
        step("the plane of 12,288,000 edges", [*make, 2048, 2000, plane, 48], 0)
        both("the plane of 12,288,000 edges", plane, f"{plane}.part.", 48, values=False)
    meshes = sorted((WORK / "meshes").glob("*.nc"))
    if SCALE == 1 and [m.name.split(".")[1] for m in meshes] != ["10242", "163842", "2621442"]:
        failed.append("the meshes of 240, 60 and 15 km are not all there")
    for mesh in meshes:
        import cases
        cells = int(mesh.name.split(".")[1])
        for ranks in (1, 4, 48) if cells < 50000 else (48,):
            prefix = f"{mesh}.part."
            if ranks > 1:
                Path(f"{prefix}{ranks}").write_text(cases.rg_partition(mesh, ranks))
            both(f"{mesh.name}, longitude sectors,", mesh, prefix, ranks, values=cells < 1000000)


def levels():
    """P1 to P3: MPAS's interpolation between pressure levels where its counts are unusual, one mutant for each."""
    out = WORK / "levels.bin"
    step("MPAS's interp_tofixed_pressure, compute_slp and vinterp_ozn", [BIN / "levels", out], 1)
    step("CPPMPAS's against them", [BIN / "test_forced_levels", out], 0)
    for name, routine, said in (("count", "interp_tofixed_pressure", "no early end of the search"), ("slp", "compute_slp", "only the bad column gets no pressure"),
                                ("ozone", "vinterp_ozn", "an exact match missed")):
        step(f"mutant: {said}", [BIN / f"test_forced_levels_mutant_{name}", out], 0, expect="1", says=rf"{routine}, .* [1-9]\d* differ from MPAS")


GROUPS = {
    "levels": levels,
    "decomp": decomposition,
    "small": small, "limits": limits, "tasks": tasks, "smiol_fix": smiol_fix,
    "u": lambda: field_group("u", EDGES),
    "zb": lambda: field_group("zb", ("24km", "15km")),
    # the port's writer holds about four copies of the field on rank 0: 41 GiB were measured for zb at 12 km in double precision
    "zb12": lambda: field_group("zb", ("12km",)),
}

if __name__ == "__main__":
    group, BIN, WORK = sys.argv[1], Path(sys.argv[2]).resolve(), Path(sys.argv[3]).resolve()
    GROUPS[group]()
    print(f"{group}: {len(rows)} steps, {len(failed)} not as expected", *failed, sep="\n  ")
    sys.exit(bool(failed))
