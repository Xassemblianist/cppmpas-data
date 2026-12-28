#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""The large runs (README.md): MPAS and CPPMPAS side by side on one machine, compared there.
    large.py session NAME KIT WORK RESULTS     the runs of SESSIONS[NAME], or the parts of PARTS[NAME] one after another
    large.py again NAME KIT WORK RESULTS       no program runs: what the comparisons of an earlier `session` lack, from the files in WORK
    large.py partition STATIC RANKS OUT        the partition file (longitude sectors)
    large.py preload KIT                       checks the preloaded libraries against the programs of MPAS
    large.py acted OUT FILE...                 what each scheme did in files of a published reference
KIT holds mpas/{double,single}/{bin,tables}, cppmpas/{double,single}/{cppmpas,cppmpas_mpi}, thompson/{double,single}/ (convection_permitting), rrtmg/, libmvec_{double,single}.so, inputs/."""
from collections import deque
import hashlib
import json
import os
from pathlib import Path
import queue
import re
import resource
import shutil
import signal
import subprocess
import sys
import threading
import time
import uuid
import xml.etree.ElementTree as ET

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parent.parent)]
import cases  # noqa: E402
import inventory  # noqa: E402
import nc_same  # noqa: E402

# (mesh, config_dt, config_len_disp, steps on one rank and on several, ranks of the latter, plan, GiB in use above which the guard strikes)
SESSIONS = {
    "x480": ("x1.2562", "1800.0", "480000.0", (1, 2), 4, "series", None),  # x15's plan
    "x480b": ("x1.2562", "1800.0", "480000.0", (3, 3), 4, "beside", None),  # two programs of one run side by side, for the guard
    "x480i": ("x1.2562", "1800.0", "480000.0", (3, 3), 4, "lanes", None),  # x30i's
    "x480d90": ("x1.2562", "90.0", "480000.0", (3, 3), 4, "one", None),  # x15's time step: which schemes act in 3 steps of it
    "x30": ("x1.655362", "180.0", "30000.0", (3, 3), 48, "lanes", 420),
    "x30i": ("x1.655362", "180.0", "30000.0", (3, 3), 48, "lanes", 210),
    "x15": ("x1.2621442", "90.0", "15000.0", (1, 2), 48, "series", 760),
    # the parts of x442a and x442b
    "x15s": ("x1.2621442", "90.0", "15000.0", (1, 2), 48, "several32", 415),
    "x15s1": ("x1.2621442", "90.0", "15000.0", (1, 2), 48, "one32", 415),
    "x30cp": ("x1.655362", "180.0", "30000.0", (3, 12), 48, "lanes", 415),
    "x30ml": ("x1.655362", "180.0", "30000.0", (3, 12), 48, "several", 415),
    "x480s": ("x1.2562", "1800.0", "480000.0", (1, 2), 4, "several32", None),
    "x480s1": ("x1.2562", "1800.0", "480000.0", (1, 2), 4, "one32", None),
    "x480cp": ("x1.2562", "1800.0", "480000.0", (3, 12), 4, "lanes", None),
    "x480ml": ("x1.2562", "1800.0", "480000.0", (3, 12), 4, "several", None)}
CONVECTION_PERMITTING = ("x30cp", "x480cp")  # the others: mesoscale_reference
# Sessions of several parts on one machine: each part has its own directory of results with its digests, and its verdict stands in verdicts.txt before
# the next one begins. The guard stops a part, never the session. The parts share the initial files (mesh and precision). One kit, x442, holds what
# x442a and x442b need; x480pa and x480pb are their rehearsals, from the kit x480p.
PARTS = {"x442a": ("x15s", "x15s1"), "x442b": ("x30cp", "x30ml"), "x480pa": ("x480s", "x480s1"), "x480pb": ("x480cp", "x480ml")}
# The programs of a plan, the most valuable first: (program, what it waits for, what the guard may do to it). N: the ranks above.
# "a:first" waits for a's first state file, "a" for a's end. The guard: None never stops it; "next" stops it, and it runs again alone
# before those that wait for it; "last" the same, but after all others.
PLANS = {
    "one": (("init_double", (), None), ("mpas_double1", ("init_double",), None), ("cppmpas_double1", ("mpas_double1",), None)),
    "series": (("init_double", (), None), ("mpas_double1", ("init_double",), None), ("cppmpas_double1", ("mpas_double1",), "next"),
               ("mpas_doubleN", ("cppmpas_double1",), None), ("cppmpas_doubleN", ("mpas_doubleN",), "next")),
    "beside": (("init_double", (), None), ("mpas_double1", ("init_double",), None), ("cppmpas_double1", ("mpas_double1:first",), "next"),
               ("mpas_doubleN", ("mpas_double1", "cppmpas_double1"), None), ("cppmpas_doubleN", ("mpas_doubleN",), "next")),
    "lanes": (("init_double", (), None), ("mpas_double1", ("init_double",), None), ("cppmpas_double1", ("mpas_double1",), None),
              ("mpas_doubleN", ("cppmpas_double1", "cppmpas_single1"), None), ("cppmpas_doubleN", ("mpas_doubleN",), None),
              ("init_single", (), None), ("mpas_single1", ("init_single",), "last"), ("cppmpas_single1", ("mpas_single1",), "last"),
              ("mpas_singleN", ("cppmpas_doubleN", "cppmpas_single1"), "last"), ("cppmpas_singleN", ("mpas_singleN",), "last")),
    "several": (("init_double", (), None), ("init_single", (), None), ("mpas_doubleN", ("init_double", "init_single"), None),
                ("cppmpas_doubleN", ("mpas_doubleN",), None), ("mpas_singleN", ("cppmpas_doubleN",), None), ("cppmpas_singleN", ("mpas_singleN",), None)),
    "several32": (("init_single", (), None), ("mpas_singleN", ("init_single",), None), ("cppmpas_singleN", ("mpas_singleN",), None)),
    "one32": (("init_single", (), None), ("mpas_single1", ("init_single",), None), ("cppmpas_single1", ("mpas_single1",), None))}
# Measured at 30 km on an AMD EPYC 7H12 with 60 CPUs, 28 December 2026: peak GiB (resident, the sum over the ranks), seconds to the first
# state file, of steps 1, 2 and 3, and after the last file. Other meshes: in proportion to the cells.
CELLS = 655362
MEASURED = {
    "init_double": (23.9, 1233, (), 0), "init_single": (12.5, 1147, (), 0),
    "mpas_double1": (129.7, 232, (1364, 855, 1003), 61), "cppmpas_double1": (87.2, 92, (920, 539, 542), 29),
    "mpas_double48": (170.8, 44, (74, 65, 65), 43), "cppmpas_double48": (108.4, 60, (77, 63, 62), 30),
    "mpas_single1": (65.3, 228, (1070, 628, 530), 18), "cppmpas_single1": (43.9, 54, (779, 418, 419), 15),
    # CPPMPAS in FP32 on 48 ranks: an Intel Xeon 8480+ with 26 CPUs
    "mpas_single48": (90.5, 22, (41, 31, 31), 20), "cppmpas_single48": (55.9, 51, (67, 41, 40), 10)}
# Seconds of MPAS's start on one rank at 30 km (of the 231 of its timer `initialize`, without read_ICs) that grow with the square of the cells: it keeps
# its cells, edges and vertices in a hash table of 27,183 lists whatever the mesh (src/framework/mpas_hash.F). 198 at 30 km; 231 is what the 3,700 s
# to the first file at 15 km give (FP64, an AMD EPYC 7H12, beside other programs, 28 December 2026).
LISTS = 231
# What the same day measured at 15 km against 4 times 30 km, in FP64: init 5,149 s, CPPMPAS's first file on one rank 416 s. Used where it is slower.
AT_15_KM = {"init": 5149 / 4932, "cppmpas1": 416 / 368}
# convection_permitting against mesoscale_reference: memory (FP64, FP32) and time, and GiB a process of the Thompson scheme's tables (README.md)
CP_MEMORY, CP_TABLES, CP_TIME = (1.18, 1.15), 0.35, 1.2
FIRST_GUESS = "rg-gfs-20261012T00.wps"
# The state after every step, and what each scheme of the suite leaves
NETCDF = threading.Lock()  # the library is not safe with threads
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
SCHEMES_CP = {
    "Thompson microphysics": ("rainnc", "qc", "qr", "qi", "qs", "qg", "ni", "nr"),
    "Grell-Freitas convection": ("rainc", "rthcuten"),
    "MYNN boundary layer": ("rublten", "rthblten", "rqvblten"),
    "MYNN surface layer": ("hfx", "qfx", "ust"),
    **{k: v for k, v in SCHEMES.items() if k.startswith(("GWDO", "RRTMG", "cloud", "Noah"))}}
CHANGES = ("smois", "tslb")  # non-zero from the start: a change since the start counts
MIXING = ("qc", "qr", "qi", "qs", "qg", "ni", "nr")  # in scalars


def say(results, text):
    """A line in the log. A log that cannot be written stops nothing (evidence is what EVIDENCE keeps, not this)."""
    line = f"{time.strftime('%H:%M:%S', time.gmtime())} {text}"
    for put in (lambda: print(line, flush=True), lambda: add(results / "session.log", line + "\n")):
        try:
            put()
        except (OSError, ValueError):
            pass


def add(path, text):
    with path.open("a") as log:
        log.write(text)


def publish(path, text):
    """A small file whole or not at all, and on the disk when this returns."""
    new = path.with_name(path.name + ".new")
    with new.open("w") as out:
        out.write(text)
        out.flush()
        os.fsync(out.fileno())
    new.rename(path)
    directory = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


class Evidence:
    """Everything that is written about the runs of a part: digests, records, comparisons, copies of logs. No run waits for it or fails with it.
    What fails is tried again TRIES times, every RETRY seconds, once more at the end of the part and of the session, and stands in the last line."""
    TRIES, RETRY = 3, float(os.environ.get("EVIDENCE_RETRY_SECONDS") or 20)

    def __init__(self, results):
        self.results, self.failed, self.repeated, self.queue, self.lock = results, {}, 0, queue.Queue(), threading.Lock()
        threading.Thread(target=self.follow, daemon=True).start()  # one after another: the NetCDF library is not safe with threads

    def do(self, key, what):
        """Now, in this thread."""
        try:
            what()
        except Exception as error:
            with self.lock:
                tries = self.failed[key][1] + 1 if key in self.failed else 1
                self.failed[key] = (what, tries, time.monotonic(), str(error))
            say(self.results, f"EVIDENCE {key}: failed ({tries}): {error}")
        else:
            with self.lock:
                again = self.failed.pop(key, None)
                self.repeated += again is not None
            if again:
                say(self.results, f"EVIDENCE {key}: worked now")

    def later(self, key, what):
        self.queue.put((key, what))

    def follow(self):
        while True:
            self.do(*self.queue.get())
            self.queue.task_done()

    def busy(self):
        return self.queue.unfinished_tasks > 0

    def retry(self, last=False):
        """What has failed, again; True while there is something to wait for."""
        if self.busy():
            return True
        with self.lock:
            left = {k: v for k, v in self.failed.items() if last or v[1] < self.TRIES}
        if not left:
            return False
        if last or all(time.monotonic() - v[2] >= self.RETRY for v in left.values()):
            for key, row in left.items():
                self.later(key, row[0])
        return True

    def finish(self):
        self.retry(last=True)
        self.queue.join()


def schemes_of(session):
    return SCHEMES_CP if session in CONVECTION_PERMITTING else SCHEMES


def steps_of(session, ranks):
    return SESSIONS[session][3][ranks > 1]


def plan(session):
    """{program: [what it waits for, what the guard may do]}, in the order of their value."""
    *_, ranks, name, _ = SESSIONS[session]
    return {p.replace("N", str(ranks)): [tuple(d.replace("N", str(ranks)) for d in after), guard] for p, after, guard in PLANS[name]}


def expected(session, program, cpus=None):
    """(peak GiB, seconds to the first file, seconds of each step, seconds after the last file) of a program."""
    mesh, dt, _, _, ranks, *_ = SESSIONS[session]
    several = not program.startswith("init") and not program.endswith(("double1", "single1"))
    row = MEASURED[re.sub(r"\d+$", "48", program) if several else program]
    size = int(mesh.split(".")[1]) / CELLS
    slow = size * (max(1, ranks / (cpus or ranks)) if several else 1)  # more ranks than CPUs
    steps = row[2]
    if steps:  # from the fourth step on the third's time, with a radiation call (every 30 minutes) the first's
        steps = [steps[i] if i < 3 else steps[0] if i * float(dt) % 1800 == 0 else steps[2] for i in range(steps_of(session, ranks if several else 1))]
    memory = row[0] * size
    if session in CONVECTION_PERMITTING and steps:
        single = "single" in program
        memory = memory * CP_MEMORY[single] + CP_TABLES * (ranks if several else 1)
        slow *= CP_TIME
    first = row[1] * slow
    if mesh == "x1.2621442" and not several:
        first *= AT_15_KM.get("init" if program.startswith("init") else "cppmpas1" if program.startswith("cppmpas") else "", 1)
    if program.startswith("mpas") and not several:
        first += LISTS * (size - 1) * slow
    return max(memory, 0.3 * (ranks if several else 1)), first, [x * slow for x in steps], row[3] * slow


def forecast(session, cpus, struck=False, there=()):
    """Expected seconds from the start to the end of each program, without unpacking and comparisons; struck: the guard has stopped what it may;
    there: the precisions whose initial file is made already."""
    ends, firsts = {}, {}
    order = plan(session)
    todo = list(order)
    while todo:
        for program in todo:
            after, guard = order[program]
            if struck and guard == "last":  # after all that the guard leaves alone
                after = tuple(p for p in order if order[p][1] != "last") + after
            elif struck and guard:
                after = tuple(d.split(":")[0] for d in after)
            elif struck:
                after = tuple(d for d in after if order[d.split(":")[0]][1] != "last")
            if all(d.split(":")[0] in ends for d in after):
                begin = max((firsts[d[:-6]] if d.endswith(":first") else ends[d] for d in after), default=0)
                _, first, steps, rest = (0, 0, (), 0) if program in {f"init_{x}" for x in there} else expected(session, program, cpus)
                firsts[program], ends[program] = begin + first, begin + first + sum(steps) + rest
                todo.remove(program)
                break
    return ends


# Seconds beside the programs, for a file in FP64 at 15 km (x15 on 28 December 2026: 306 s for three comparisons, 67 s between a program and the next):
# to compare a pair of files (and CPPMPAS's digest, estimated at 60 more), and after a program. PREPARE: from run.sh's start to the first program (37 there).
COMPARE, BETWEEN, PREPARE = 160, 67, 60


def beside(session):
    """Seconds of a part that no program accounts for: after each program, and the comparison of the last pair, which nothing overlaps."""
    size = int(SESSIONS[session][0].split(".")[1]) / 2621442
    order = plan(session)
    half = lambda p: size * (0.5 if "single" in p else 1)
    last = list(order)[-1]
    ranks = split(last.partition("_")[2])[1]
    return sum(BETWEEN * half(p) for p in order) + COMPARE * half(last) * (steps_of(session, ranks) + 1)


def forecast_parts(name, cpus):
    """{part: expected seconds from the start of run.sh to its end}, with preparation, digests and comparisons."""
    ends, now, made = {}, float(PREPARE), set()
    for part in PARTS[name]:
        inits = {(SESSIONS[part][0], p[5:]) for p in plan(part) if p.startswith("init_")}
        now += max(forecast(part, cpus, there=[f for _, f in inits & made]).values()) + beside(part)
        made |= inits
        ends[part] = now
    return ends


def stage(kit, work, session, flavour, ranks):
    """The run directory shared by MPAS and CPPMPAS: ci/rg60's namelist and streams for this mesh, and one stream `state`."""
    mesh, dt, len_disp, *_ = SESSIONS[session]
    steps = steps_of(session, ranks)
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
    if session in CONVECTION_PERMITTING:
        for key, value in cases.CP_NAMELIST.items():
            text = cases.set_nml(text, key, value)
    (run / "namelist.atmosphere").write_text(text)
    path = run / "streams.atmosphere"
    tree = ET.parse(path)
    root = tree.getroot()
    for name in ("output", "diagnostics", "restart"):
        cases.stream(root, name).set("output_interval", "none")
    state = ET.SubElement(root, "stream", name="state", type="output", filename_template="state.$Y-$M-$D_$h.$m.$s.nc",
                          filename_interval="output_interval", output_interval=cases.duration(int(float(dt))))
    for name in dict.fromkeys(STATE + tuple(n for names in schemes_of(session).values() for n in names if n not in MIXING)):
        ET.SubElement(state, "var_array" if name == "scalars" else "var", name=name)
    tree.write(path, encoding="unicode")
    if ranks > 1:
        name = f"{mesh}.graph.info.part.{ranks}"
        (run / name).symlink_to(kit / "inputs" / name)
    return run


def limits():
    """Once, before any thread: the children inherit the limits (preexec_fn is not safe beside threads). In words, for the log."""
    soft, hard = resource.getrlimit(resource.RLIMIT_STACK)
    resource.setrlimit(resource.RLIMIT_STACK, (hard, hard))
    word = lambda x: "unlimited" if x == resource.RLIM_INFINITY else str(x)
    return f"stack {word(hard)}, file size {word(resource.getrlimit(resource.RLIMIT_FSIZE)[0])}"


def tree(pid):
    """The process and its descendants: [pid], resident KiB (shared pages counted once for each), the sum of their peaks, CPU seconds."""
    rows, children = {}, {}
    for directory in Path("/proc").glob("[0-9]*"):
        try:
            fields = dict(line.split(":", 1) for line in (directory / "status").read_text().splitlines() if ":" in line)
            times = (directory / "stat").read_text().rpartition(")")[2].split()
        except OSError:
            continue
        number = int(fields["Pid"])
        rows[number] = (int(fields.get("VmRSS", "0 kB").split()[0]), int(fields.get("VmHWM", "0 kB").split()[0]),
                        (int(times[11]) + int(times[12])) / os.sysconf("SC_CLK_TCK"))
        children.setdefault(int(fields["PPid"]), []).append(number)
    pids = [pid] if pid in rows else []
    for number in pids:
        pids += children.get(number, [])
    return pids, *(sum(rows[n][i] for n in pids) for i in range(3))


MARK = "CPPMPAS_LARGE_RUN"  # in the environment of every process of a run, also of a rank whose launcher is gone


def marked(value):
    found = []
    for directory in Path("/proc").glob("[0-9]*"):
        if carries(directory.name, value):
            found.append(int(directory.name))
    return found


def carries(pid, value):
    try:
        return f"{MARK}={value}".encode() in Path(f"/proc/{pid}/environ").read_bytes().split(b"\0")
    except OSError:  # gone, or another user's
        return False


def group(pid):
    """The processes of a process group: a rank whose environment cannot be read is still in it, unless the launcher gave it another."""
    found = []
    for path in Path("/proc").glob("[0-9]*/stat"):
        try:
            state, _, its = path.read_text().rpartition(")")[2].split()[:3]
        except (OSError, ValueError):
            continue
        if its == str(pid) and state != "Z":
            found.append(int(path.parent.name))
    return found


LEFT = {}  # {process group: (mark, label)} of the runs that had processes left after kill(): nothing starts beside them


def alive(pid, value):
    return set(marked(value)) | set(group(pid))


def survivors():
    for pid, (value, _) in list(LEFT.items()):
        if not alive(pid, value):
            del LEFT[pid]
    return [label for _, label in LEFT.values()]


def kill(pid, value, seconds=30):
    """Every process of a run, until none is left. What is left after the time is returned."""
    end = time.monotonic() + seconds
    while (left := alive(pid, value)) and time.monotonic() < end:
        for number in left:
            try:
                if carries(number, value) or number in group(pid):  # still the same process
                    os.kill(number, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
        time.sleep(0.1)
    return left


def ranks_of(program, value):
    """The processes of a run that execute the program."""
    found = []
    for pid in marked(value):
        try:
            if os.path.samefile(f"/proc/{pid}/exe", program):
                found.append(pid)
        except OSError:
            pass
    return found


def in_use():
    """GiB in use on the machine, as in memory.log: MemTotal less MemAvailable."""
    fields = dict(line.split(":", 1) for line in Path("/proc/meminfo").read_text().splitlines())
    return (int(fields["MemTotal"].split()[0]) - int(fields["MemAvailable"].split()[0])) / 2 ** 20


class Stopped(Exception):
    """By the memory guard."""


# What stops a program that hangs. SILENT: no new state file for the longer of STALL_SECONDS and STALL_FACTOR times the expected time (the start has its
# own), and in the last STALL_SECONDS less than half of one CPU: a program that keeps a core busy goes on, however long it is silent, until the session's
# limit. IDLE: less than 5 % of one CPU for STALL_SECONDS. A hung rank of MPI spins: only the session's limit, or a hand (README.md), ends that.
STALL_SECONDS, STALL_FACTOR = 600, 3
BUSY, IDLE = 0.5, 0.05


def execute(command, directory, env, results, label, progress, times=(0, 0), stop=None, ranks=None):
    """Run a program; one line for each new file `progress` counts: seconds since the last one, memory. between_files: those seconds from
    the first file on, for a file a step the step and the writing of one file (looked at every half second). times: the expected seconds to
    the first file and between two. stop: an event of the guard. ranks: (program, their number): each must have the preloaded library in its memory,
    or the run ends at once. An error of this watching ends no run, and no run outlives this function unwatched."""
    began = last = time.monotonic()
    seen, highest, between, reason, checked, full = 0, (0, 0), [], None, 0, 0
    mark_of_run, cancel = uuid.uuid4().hex, results / f"CANCEL_{label}"
    looks, told, blind = deque([(began, 0)]), False, None  # CPU seconds in the last STALL_SECONDS

    def look():
        nonlocal seen, last, highest, between, told, checked, full
        _, now_kib, peak_kib, used = tree(process.pid)
        highest = tuple(map(max, highest, (now_kib, peak_kib)))
        count, now = progress(), time.monotonic()
        if count > seen:
            say(results, f"{label}: {count} of the marks, {(now - last) / (count - seen):.1f} s each, {now_kib / 2 ** 20:.2f} GiB resident")
            between += [round((now - last) / (count - seen), 1)] * (count - max(seen, 1))
            seen, last, told = count, now, False
        if ranks and not checked and len(pids := ranks_of(ranks[0], mark_of_run)) == ranks[1]:
            without = [pid for pid in pids if env["LD_PRELOAD"] not in Path(f"/proc/{pid}/maps").read_text()]
            if not without:
                checked = len(pids)
                say(results, f"{label}: {checked} ranks, each with {Path(env['LD_PRELOAD']).name}")
            elif now - (full := full or now) > 5:  # the loader maps it just after the program appears
                return f"{len(without)} of {len(pids)} ranks run without {env['LD_PRELOAD']}"
        allowed = max(STALL_SECONDS, STALL_FACTOR * times[seen > 0])
        if used < looks[-1][1]:  # a process has ended, and its seconds are gone from the sum
            looks.clear()
        looks.append((now, used))
        while now - looks[1 if len(looks) > 1 else 0][0] >= STALL_SECONDS:
            looks.popleft()
        span = now - looks[0][0]
        cpu = (used - looks[0][1]) / span if span else 1
        if span >= STALL_SECONDS and cpu < IDLE:
            return f"stalled: under {IDLE * STALL_SECONDS:.0f} s of CPU time in {STALL_SECONDS} s"
        if now - last > allowed and span >= STALL_SECONDS and cpu < BUSY:
            return f"stalled: no new file for {allowed:.0f} s, and {cpu:.2f} CPUs busy"
        if now - last > allowed and span >= STALL_SECONDS and not told:
            told = True
            say(results, f"WARNING {label}: no new file for {allowed:.0f} s, longer than expected, but {cpu:.1f} CPUs busy: it goes on")
        return None

    with (directory / f"{label}.out").open("wb") as out:
        # never the caller's stdin: mpiexec reads it, and with it the rest of a `while read` loop or of a script that is piped to a shell
        process = subprocess.Popen(command, cwd=directory, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, start_new_session=True,
                                   env={**os.environ, **env, MARK: mark_of_run})
    try:
        while process.poll() is None and not reason:
            time.sleep(0.5)
            if stop is not None and stop.is_set():
                reason = "stopped by the memory guard"
            elif os.path.exists(cancel):
                reason = f"stopped by hand ({cancel.name})"
            else:
                try:
                    reason = look()
                except Exception as error:
                    if str(error) != blind:
                        blind = str(error)
                        say(results, f"WARNING {label}: not watched for a moment: {error}")
    finally:
        # also when the launcher has ended by itself: no rank may be left beside the next program
        left = kill(process.pid, mark_of_run)
        if left:
            LEFT[process.pid] = (mark_of_run, label)
            say(results, f"WARNING {label}: processes that did not end: {sorted(left)}; nothing starts beside them")
        try:
            process.wait(60)
        except subprocess.TimeoutExpired:
            pass
    try:
        cancel.unlink(missing_ok=True)
    except OSError:
        pass
    seconds = time.monotonic() - began
    if ranks and not checked and not reason:
        say(results, f"WARNING {label}: the library was not seen in its {ranks[1]} ranks")
    say(results, f"{label}: " + (reason or f"ended with {process.returncode}") + f" after {seconds:.1f} s, peak {highest[1] / 2 ** 20:.2f} GiB")
    if stop is not None and stop.is_set() and reason:
        raise Stopped(label)
    if process.returncode or reason:
        try:
            tail = (directory / f"{label}.out").read_text(errors="replace").splitlines()[-30:]
        except OSError as error:
            tail = [str(error)]
        say(results, "\n".join([f"{label} failed", *tail]))
        raise RuntimeError(f"{label}: " + (reason or f"exit status {process.returncode}"))
    return {"seconds": round(seconds, 1), "peak_gib": round(highest[1] / 2 ** 20, 3), "between_files": between, "ranks_with_library": checked}


def mpi(ranks):
    # --bind-to none: Open MPI would bind the rank of each of two mpiexec side by side to the same core
    if ranks == 1:
        return ["mpiexec", "--allow-run-as-root", "--bind-to", "none", "-n", "1"], {"OMPI_MCA_pml": "ob1", "OMPI_MCA_btl": "self"}
    return (["mpiexec", "--allow-run-as-root", "--bind-to", "none", "--oversubscribe", "-n", str(ranks)],
            {"OMPI_MCA_pml": "ob1", "OMPI_MCA_btl": "self,sm"})


def preload(kit, flavour):
    """The library for LD_PRELOAD, for init_atmosphere_model as for the model: ci/ref.py's of this precision (kit.sh)."""
    return str(kit / f"libmvec_{flavour}.so")


# The SSE vector functions of glibc 2.41 that take rcpps or rsqrtps, whose results AMD and Intel define differently (read from the code of
# libmvec.a); the others (exp, pow, sin, cos, atan, expf, logf, sinf, cosf, atanf, ...) take neither.
HARDWARE = {f"_ZGVb{name}" for name in (
    *(f"N2v_{f}" for f in ("acos", "acosh", "asin", "asinh", "atanh", "log", "log10", "log1p", "log2", "tan")), "N2vv_hypot",
    *(f"N4v_{f}" for f in ("acosf", "acoshf", "asinf", "asinhf", "atanhf", "tanf")), "N4vv_hypotf", "N4vv_powf")}
# Called by a program but not in its library, as in ci/ref.py: init_atmosphere_model in FP64 takes acos for first guesses on Gaussian grids
# only (init_atm_llxy: gausll, lggaus) and asin in the static stage only (sphere_distance); a session has neither.
NOT_REACHED = {("double", "init_atmosphere_model"): {"_ZGVbN2v_acos", "_ZGVbN2v_asin"}}


def vector_functions(path, which):
    done = subprocess.run(["nm", "-D", which, str(path)], stdin=subprocess.DEVNULL, capture_output=True, text=True, check=True)
    return set(re.findall(r"\b_ZGV\w+", done.stdout))


def check_loaded(kit):
    """The loader really maps each library into a program (it only warns when it cannot); its SHA-256, for the log."""
    lines = []
    for flavour in ("double", "single"):
        path = preload(kit, flavour)
        maps = subprocess.run(["cat", "/proc/self/maps"], stdin=subprocess.DEVNULL, capture_output=True, text=True, env={**os.environ, "LD_PRELOAD": path})
        if path not in maps.stdout or maps.stderr:
            raise SystemExit(f"{path} is not loaded: {maps.stderr}")
        lines.append(f"{Path(path).name} is loaded, SHA-256 {hashlib.sha256(Path(path).read_bytes()).hexdigest()}")
    return lines


def cgroup_gib():
    """What the container may use, inf without a limit, None when that cannot be read."""
    for name in ("memory.max", "memory/memory.limit_in_bytes"):  # cgroup v2, v1
        path = Path("/sys/fs/cgroup") / name
        if path.is_file():
            text = path.read_text().strip()
            return float("inf") if text == "max" or int(text) > 2 ** 60 else int(text) / 2 ** 30
    return None


def cpus_here():
    """CPUs that this container may use: its affinity, and its quota."""
    count = len(os.sched_getaffinity(0))
    try:
        quota, period = Path("/sys/fs/cgroup/cpu.max").read_text().split()
        return count if quota == "max" else min(count, max(1, int(quota) // int(period)))
    except (OSError, ValueError):
        return count


def check_preload(kit):
    """Every function of HARDWARE that a program of MPAS calls must be defined by the library its precision gets."""
    bad = []
    for flavour in ("double", "single"):
        held = vector_functions(preload(kit, flavour), "--defined-only")
        programs = [kit / "mpas" / flavour / "bin" / p for p in ("init_atmosphere_model", "atmosphere_model", "build_tables")]
        programs += [kit / "cppmpas" / flavour / p for p in ("cppmpas", "cppmpas_mpi")]
        bad += [f"{flavour} {p.name}: not in the kit" for p in programs if not p.is_file()]
        for path in (p for p in programs if p.is_file()):
            program = path.name
            called = vector_functions(path, "--undefined-only")
            missing = (called & HARDWARE) - held
            allowed = missing & NOT_REACHED.get((flavour, program), set())
            other = {name for name in called if not name.startswith("_ZGVb")}  # AVX variants: not looked at
            print(f"{flavour} {program}: calls {' '.join(sorted(called)) or 'none'}; from the library: {' '.join(sorted(called & held)) or 'none'}"
                  + (f"; not reached: {' '.join(sorted(allowed))}" if allowed else ""))
            if not called and program in ("init_atmosphere_model", "atmosphere_model"):
                bad.append(f"{flavour} {program}: no vector function found")
            bad += [f"{flavour} {program}: {Path(preload(kit, flavour)).name} does not define {name}" for name in sorted(missing - allowed | other)]
    print(*bad, sep="\n")
    return bool(bad)


UNION = threading.Lock()


def digest(root, results, name, files):
    """The digests of the files of a program that has ended, in results/digests/NAME.txt, and all of the part in results/digests.txt.
    By a program of its own. An error if a file could not be read; the others are there then."""
    pieces = results / "digests"
    pieces.mkdir(exist_ok=True)
    done = subprocess.run([sys.executable, str(Path(__file__).resolve().parent / "digests.py"), "write", str(root), str(pieces / f"{name}.txt"),
                           *map(str, files)], stdin=subprocess.DEVNULL, capture_output=True, text=True)
    with UNION:
        publish(results / "digests.txt", "".join(p.read_text() for p in sorted(pieces.glob("*.txt"))))
    if done.returncode:
        raise RuntimeError(f"digests of {name}: {done.stderr.strip()[-500:]}")


INITIAL, INITIAL_LOCKS = threading.Lock(), {}


def initial(kit, inits, session, flavour, results, times, stop, evidence):
    """The initial file in inits/MESH/init_FLAVOUR, made once: by an earlier part, or by another thread that this one waits for."""
    mesh = SESSIONS[session][0]
    run = inits / mesh / f"init_{flavour}"
    with INITIAL:
        lock = INITIAL_LOCKS.setdefault(run, threading.Lock())
    with lock:
        if not (run / "DONE").is_file():
            shutil.rmtree(run, ignore_errors=True)  # one that was cut off
            run.mkdir(parents=True)
            make_initial(kit, run, mesh, flavour, results, times, stop, evidence)
            (run / "DONE").touch()
        else:
            say(results, f"init_{flavour}: made before, {run / f'{mesh}.init.nc'}")
    return run / f"{mesh}.init.nc"


def make_initial(kit, run, mesh, flavour, results, times, stop, evidence):
    """INIT_RANKS (one rank without it): init_atmosphere_model on so many ranks, for which the kit must have the partition. Not before it is known
    that the file is the same (README.md)."""
    source = Path(__file__).resolve().parent.parent / "rg60"
    ranks = int(os.environ.get("INIT_RANKS") or 1)
    for name in ("namelist.init_atmosphere", "streams.init_atmosphere"):
        (run / name).write_text((source / name).read_text().replace("x1.163842", mesh))
    (run / f"{mesh}.static.nc").symlink_to(kit / "inputs" / f"{mesh}.static.nc")
    (run / "FILE:2026-10-12_00").symlink_to(kit / "inputs" / FIRST_GUESS)
    if ranks > 1:
        partition = kit / "inputs" / f"{mesh}.graph.info.part.{ranks}"
        if not partition.is_file():
            raise RuntimeError(f"INIT_RANKS={ranks}: the kit has no {partition.name}")
        (run / partition.name).symlink_to(partition)
        say(results, f"init_{flavour}: on {ranks} ranks (INIT_RANKS)")
    launcher, env = mpi(ranks)
    program = kit / "mpas" / flavour / "bin" / "init_atmosphere_model"
    try:
        execute([*launcher, str(program)], run, {**env, "LD_PRELOAD": preload(kit, flavour)}, results, f"init_{flavour}", lambda: 0, times, stop,
                loaded(kit, flavour, program, ranks))
    finally:
        evidence.do(f"logs of init_{flavour}", lambda: keep(run, results / f"init_{flavour}.log", "log.init_atmosphere.0000.out"))
    path = run / f"{mesh}.init.nc"
    if not path.is_file() or list(run.glob("log.*.err")):
        raise RuntimeError(f"init_atmosphere_model failed in {run}")


def loaded(kit, flavour, program, ranks):
    """What execute() looks for in each rank; nothing in a kit without the libraries (the stand-ins of ci/test_scripts.py)."""
    return (program, ranks) if Path(preload(kit, flavour)).is_file() else None


def values(data, name):
    import numpy as np

    return np.asarray(data.variables[name][-1])


def acted(files, results, label, schemes=SCHEMES):
    """For every scheme and file after the first: the columns in which one of its fields is not zero (smois, tslb: has changed since the
    first file that has it). None, printed as -: not in this file; files of different streams do not hold the same fields."""
    import netCDF4 as nc

    table, first = {}, {}
    for step, path in enumerate(files):
        with nc.Dataset(path) as data:
            data.set_auto_maskandscale(False)
            for scheme, names in schemes.items():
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


def settled(path, seconds=2):
    """A file whose size has not changed for some seconds."""
    try:
        return time.time() - path.stat().st_mtime > seconds
    except OSError:
        return False


def keep(run, target, *names):
    """The logs of a run in the results: names, one behind the other in target, and what the program printed, its error logs and settings beside it."""
    texts = [run / n for n in names if (run / n).is_file()]
    if texts:
        shutil.copy(texts[0], target)
    beside = target.with_suffix("")
    beside.mkdir(exist_ok=True)
    for path in (*run.glob("log.*.err"), *run.glob("*.out"), *run.glob("namelist.*"), *run.glob("streams.*")):
        if path not in texts:
            shutil.copy(path, beside)


def names_of(session, flavour, ranks):
    """{file: its variables} that a run must leave, from the plan (inventory.py)."""
    mesh, dt, *_ = SESSIONS[session]
    return inventory.states(mesh, flavour, dt, steps_of(session, ranks), session in CONVECTION_PERMITTING)


def finished(run, label, record, evidence):
    """The record of a program that has ended well, beside its files: `again` compares from it."""
    evidence.do(f"record of {label}", lambda: publish(run / f"{label}.done.json", json.dumps(record, indent=1) + "\n"))
    return record


def room(directory, files, results, label, evidence):
    """Waits for the free space that the files of a program need: earlier ones go after their comparison."""
    need = 1.02 * sum(map(inventory.size_of, files.values()))
    while (free := shutil.disk_usage(directory).free) < need:
        if not evidence.busy():
            raise RuntimeError(f"{label}: needs {need / 2 ** 30:.1f} GiB of disk, {free / 2 ** 30:.1f} are free: not started")
        time.sleep(1)


def mpas(kit, work, inits, session, flavour, ranks, results, times, stop, evidence):
    """MPAS's run. The digests of its files are taken when it has ended, beside the next program."""
    mesh, want = SESSIONS[session][0], names_of(session, flavour, ranks)
    label = f"{flavour}{ranks}"
    run = work / label
    room(run, want, results, f"mpas_{label}", evidence)
    (run / f"{mesh}.init.nc").symlink_to(inits / mesh / f"init_{flavour}" / f"{mesh}.init.nc")
    for directory in (kit / "mpas" / flavour / "tables", *((kit / "thompson" / flavour,) if session in CONVECTION_PERMITTING else ())):
        for path in directory.iterdir():
            (run / path.name).symlink_to(path)
    launcher, env = mpi(ranks)
    log = run / "log.atmosphere.0000.out"
    states = lambda: sorted(run.glob("state.*.nc"))
    program = kit / "mpas" / flavour / "bin" / "atmosphere_model"
    good = False
    try:
        record = execute([*launcher, str(program)], run, {**env, "LD_PRELOAD": preload(kit, flavour)}, results, f"mpas_{label}",
                         lambda: len(states()), times, stop, loaded(kit, flavour, program, ranks))
        found = [p.name for p in states()]
        if list(run.glob("log.*.err")) or found != sorted(want):
            raise RuntimeError(f"mpas_{label}: error messages, or not the files of the plan: {' '.join(found)}")
        good = True
    finally:
        evidence.do(f"logs of mpas_{label}", lambda: keep(run, results / f"mpas_{label}.log", log.name))
        whole = states() if good else states()[:-1]  # of a run that was cut off the last file may be: no digest
        if whole:
            evidence.later(f"digests of mpas_{label}", lambda: digest(work, results, f"mpas_{label}", whole))
    try:
        record["step_seconds"] = [float(x) for x in re.findall(r"Timing for integration step:\s*([0-9.]+)", log.read_text(errors="replace"))]
    except OSError as error:
        record["step_seconds"] = []
        say(results, f"mpas_{label}: {error}")
    return finished(run, f"mpas_{label}", record, evidence)


def cppmpas(kit, work, inits, session, flavour, ranks, results, times, stop, evidence):
    mesh, steps, want = SESSIONS[session][0], steps_of(session, ranks), names_of(session, flavour, ranks)
    label = f"{flavour}{ranks}"
    run = work / label
    out = run / "cppmpas"
    out.mkdir()
    room(out, want, results, f"cppmpas_{label}", evidence)
    launcher, env = mpi(ranks)
    cp = session in CONVECTION_PERMITTING
    program = kit / "cppmpas" / flavour / ("cppmpas" if ranks == 1 else "cppmpas_mpi")
    command = [str(program), "run", str(inits / mesh / f"init_{flavour}" / f"{mesh}.init.nc"), str(out), "--namelist", str(run / "namelist.atmosphere"),
               "--scalars", "qv,qc,qr,qi,qs,qg" + (",ni,nr" if cp else ""), "--streams", str(run / "streams.atmosphere"), "--tables", str(kit / "mpas" / flavour / "tables"),
               "--rrtmg", str(kit / "rrtmg"), "--steps", str(steps)]
    if cp:
        command += ["--thompson", str(kit / "thompson" / flavour)]
    if ranks > 1:
        command = [*launcher, *command, "--partition", str(run / f"{mesh}.graph.info.part.{ranks}")]
    try:
        record = execute(command, run, {**env, "LD_PRELOAD": preload(kit, flavour)}, results, f"cppmpas_{label}",
                         lambda: len(list(out.glob("state.*.nc"))), times, stop, loaded(kit, flavour, program, ranks))
    finally:
        evidence.do(f"logs of cppmpas_{label}", lambda: shutil.copy(run / f"cppmpas_{label}.out", results / f"cppmpas_{label}.log"))
    return finished(run, f"cppmpas_{label}", record, evidence)


def initial_digest(path, session, flavour, results):
    """The digests of the initial file, held against the inventory."""
    digest(path.parent.parent, results, f"init_{flavour}", [path])
    wrong = inventory.check({path.name: inventory.read(results / "digests" / f"init_{flavour}.txt")[f"init_{flavour}/{path.name}"]},
                            {path.name: inventory.initial(SESSIONS[session][0], flavour)}, f"init_{flavour}")
    publish(results / f"init_{flavour}.json", json.dumps({"digests": len(inventory.initial(SESSIONS[session][0], flavour)), "problems": wrong}) + "\n")
    if wrong:
        say(results, "\n".join([f"init_{flavour}: NOT THE INVENTORY", *wrong]))


def same_values(path, other):
    """(True, []) or (False, every difference) by ci/nc_same.py; an error when it could not compare."""
    done = subprocess.run([sys.executable, str(Path(nc_same.__file__).resolve()), str(path), str(other)], stdin=subprocess.DEVNULL, capture_output=True, text=True)
    if done.returncode == 0 and done.stdout.strip() == "DATA-SAME":
        return True, []
    if done.returncode == 1 and done.stdout.startswith("DATA-DIFF "):
        return False, done.stdout.strip().splitlines()
    raise RuntimeError(f"{path.name}: not compared: {(done.stdout + done.stderr).strip()[-500:]}")


def status_of(results, label):
    """same, different, incomplete (something could not be read or written) or, without a record, missing."""
    try:
        return json.loads((results / f"{label}.json").read_text())["status"]
    except (OSError, ValueError, KeyError):
        return "missing"


def together(work, session, label, results):
    """The verdict of a pair, from the files of both programs, which have ended, against the inventory: every file, time, variable, type, shape and
    digest of the plan on both sides, and every comparison the same. It can be repeated at any time. The files are deleted only when all of this is
    so and its record is on the disk."""
    run, (flavour, ranks) = work / label, split(label)
    want, sides = names_of(session, flavour, ranks), {"mpas": run, "cppmpas": run / "cppmpas"}
    remove = lambda: [path.unlink() for directory in sides.values() for path in directory.glob("state.*.nc")]
    if status_of(results, label) == "same":
        remove()
        return
    record = {"run": label, "steps": steps_of(session, ranks), **{p: json.loads((run / f"{p}_{label}.done.json").read_text()) for p in sides}}
    problems, errors, tables, equal, texts = [], [], {}, {}, []
    if len(record["mpas"]["step_seconds"]) != record["steps"]:
        problems.append(f"MPAS's log has {len(record['mpas']['step_seconds'])} steps, the plan {record['steps']}")
    for program, directory in sides.items():
        files = sorted(directory.glob("state.*.nc"))
        prefix = f"{directory.relative_to(work)}/"
        piece = results / "digests" / f"{program}_{label}.txt"
        try:
            try:
                there = {name.removeprefix(prefix) for name in inventory.read(piece)}
            except (OSError, ValueError):
                there = set()
            if there != {p.name for p in files}:
                digest(work, results, f"{program}_{label}", files)
            tables[program] = {name.removeprefix(prefix): row for name, row in inventory.read(piece).items()}
            problems += inventory.check(tables[program], want, program)
        except Exception as error:
            errors.append(str(error))
    for name in want:
        try:
            pair = [directory / name for directory in sides.values()]
            missing = [str(p.relative_to(work)) for p in pair if not p.is_file()]
            equal[name], found = (False, [f"not there: {x}" for x in missing]) if missing else same_values(*pair)
        except Exception as error:
            errors.append(str(error))
            continue
        if len(tables) == 2 and equal[name] != (tables["mpas"].get(name) == tables["cppmpas"].get(name)) and all("value bytes" in x for x in found):
            errors.append(f"{name}: the comparison and the digests contradict each other")
        texts += [f"{name}: {x}" for x in found]
        say(results, f"{label} {name}: " + ("the same" if equal[name] else "DIFFERENT " + "; ".join(found[:20])))
    try:
        record["acted"] = acted([run / name for name in want], results, f"mpas_{label}", schemes_of(session))
    except Exception as error:
        errors.append(f"the table of schemes: {error}")
    record["files"], record["compared"], record["different"] = len(want), len(equal), sum(not x for x in equal.values())
    record["digests"], record["digests_expected"] = sum(len(v) for t in tables.values() for v in t.values()), 2 * sum(map(len, want.values()))
    record["problems"], record["errors"] = problems, errors
    record["status"] = "different" if problems or record["different"] else "incomplete" if errors else "same"
    if problems:
        say(results, "\n".join([f"{label}: NOT THE INVENTORY", *problems[:20]]))
    if texts or problems:
        publish(results / f"{label}.differences.txt", "\n".join([*problems, *texts]) + "\n")
    publish(results / f"{label}.json", json.dumps(record, indent=1) + "\n")
    if status_of(results, label) == "same":  # only now, with the record on the disk
        remove()
    if errors:
        raise RuntimeError("; ".join(errors))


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


TOP = [None, None]  # work and results of the whole session


def runs_of(name):
    return [p.partition("_")[2] for p in plan(name) if p.startswith("mpas_")]


def wanted(name):
    """(comparisons, digests) that a part or session must have."""
    comparisons = digests = 0
    for label in runs_of(name):
        files = names_of(name, *split(label))
        comparisons, digests = comparisons + len(files), digests + 2 * sum(map(len, files.values()))
    return comparisons, digests + sum(len(inventory.initial(SESSIONS[name][0], p[5:])) for p in plan(name) if p.startswith("init_"))


def kept(over=False):
    """Every directory with state files of a pair that is not `the same`, its GiB, and how to copy them: in results/KEPT. over: no program runs any
    more, so what a program that failed has left counts too."""
    work, results = TOP
    lines, total = [], 0
    for run in sorted({p.parent for p in work.glob("**/state.*.nc")}):
        pair = run.parent if run.name == "cppmpas" else run
        if not over and status_of(results / pair.relative_to(work).parent, pair.name) == "missing":
            continue
        size = sum(p.stat().st_size for p in run.glob("state.*.nc"))
        total += size
        lines.append(f"{size / 2 ** 30:8.2f} GiB {run.relative_to(work)}")
    if lines:
        lines += [f"{total / 2 ** 30:8.2f} GiB in all, kept until you delete them. To copy them: bash ci/large/fetch.sh kept HOST DIRECTORY [RUN]",
                  "or on the machine: sudo tar -C kit/work -cf - RUN --exclude='*.init.nc'"]
    publish(results / "KEPT", "\n".join(lines) + "\n")
    return lines


def verdict(name, results, evidence=None):
    """(what is wrong, the line) of a part or session, from what is in its results, held against the plan."""
    bad, compared, digests = set(), 0, 0
    for label in runs_of(name):
        status = status_of(results, label)
        if status == "missing":
            bad.add(f"{label} has no comparison")
        else:
            record = json.loads((results / f"{label}.json").read_text())
            compared, digests = compared + record["compared"] - record["different"], digests + record["digests"]
            if status != "same":
                bad.add(f"{label} {status}")
    for p in (p for p in plan(name) if p.startswith("init_")):
        try:
            record = json.loads((results / f"{p}.json").read_text())
            digests += record["digests"]
            if record["problems"]:
                bad.add(f"{p} different from the inventory")
        except (OSError, ValueError):
            bad.add(f"{p} has no digests")
    comparisons, all_digests = wanted(name)
    if (compared, digests) != (comparisons, all_digests):
        bad.add("not the numbers of the plan")
    if (results / "GUARD").exists() and name in {p for x in PARTS.values() for p in x}:
        bad.add("memory guard")
    if evidence:
        bad |= {f"EVIDENCE MISSING {key} ({row[3][:80]})" for key, row in evidence.failed.items()}
    return bad, (f"session {name}: " + ("every file the same" if not bad else "not complete or different: " + ", ".join(sorted(bad)))
                 + f" ({compared} of {comparisons} comparisons the same, {digests} of {all_digests} digests)")


def conclude(name, rows, results):
    """verdicts.txt and the last line of a session of parts. rows: {part: (what is wrong, the line)}, as far as they are over."""
    publish(results / "verdicts.txt", "".join(line + "\n" for _, line in rows.values()))
    if len(rows) < len(PARTS[name]):
        return
    done = sum(not bad for bad, _ in rows.values())
    lines = kept(over=True)
    say(results, f"ALL OF {name}: {done} of {len(rows)} parts with every file the same" + (", COMPLETE" if done == len(rows) else ", NOT COMPLETE OR DIFFERENT")
        + "".join(f"; {part}: {', '.join(sorted(bad))}" for part, (bad, _) in rows.items() if bad)
        + (f"; files kept in work: {', '.join(' '.join(x.split()) for x in lines[:-2])}" if lines else ""))


def parts(name, kit, work, results):
    """The parts of PARTS[name], each a session of its own; a part that fails or is stopped does not keep the next one from running."""
    cpus = cpus_here()
    ends = forecast_parts(name, cpus)
    say(results, f"session {name}: " + ", ".join(f"{part} expected to end at {end / 60:.0f} min" for part, end in ends.items()))
    rows, books = {}, {}
    summary = Evidence(results)
    for part in PARTS[name]:
        for directory in (work / part, results / part):
            directory.mkdir()
        books[part] = Evidence(results / part)
        end = time.monotonic() + 300  # what the guard has stopped may take a moment to give its memory back
        while (survivors() or in_use() > float(SESSIONS[part][6] or "inf") / 2) and time.monotonic() < end:
            time.sleep(1)
        try:
            session(part, kit, work / part, results / part, work / "inits", books[part])
        except Exception as error:
            say(results / part, f"{part}: FAILED: {error}")
        rows[part] = verdict(part, results / part, books[part])
        summary.do("verdicts", lambda: publish(results / "verdicts.txt", "".join(line + "\n" for _, line in rows.values())))
        say(results, f"part {part} is over: {rows[part][1]}")
    for part, book in books.items():  # what could not be written before, once more
        if book.failed:
            book.finish()
            rows[part] = verdict(part, results / part, book)
    summary.do("last line", lambda: conclude(name, rows, results))
    repeated = sum(book.repeated for book in books.values())
    if repeated:
        say(results, f"{repeated} pieces of evidence failed at first and were written later")
    return sum(bool(bad) for bad, _ in rows.values()) + len(summary.failed)


def again(name, work, results):
    """After a session that was cut off, or whose evidence failed: the comparisons that are missing, from the files; no program runs."""
    rows = {}
    for part in PARTS.get(name, (name,)):
        a, b = (work / part, results / part) if name in PARTS else (work, results)
        inits = (work if name in PARTS else a) / "inits" / SESSIONS[part][0]
        b.mkdir(exist_ok=True)
        book = Evidence(b)
        for p in (p for p in plan(part) if p.startswith("init_")):
            path = inits / p / f"{SESSIONS[part][0]}.init.nc"
            if not (b / f"{p}.json").is_file() and (inits / p / "DONE").is_file():
                book.later(f"digests of {p}", lambda path=path, p=p: initial_digest(path, part, p[5:], b))
        for label in runs_of(part):
            if status_of(b, label) not in ("missing", "incomplete"):
                continue
            if without := [f"{p}_{label}" for p in ("mpas", "cppmpas") if not (a / label / f"{p}_{label}.done.json").is_file()]:
                say(b, f"{label}: not compared, there is no record that these ended well: {', '.join(without)}; what they wrote stays")
            else:
                book.later(f"comparison of {label}", lambda label=label: together(a, part, label, b))
        book.queue.join()
        write_table(runs_of(part), b)
        rows[part] = verdict(part, b, book)
        say(b, rows[part][1])
    if name in PARTS:
        conclude(name, rows, results)
    return sum(bool(bad) for bad, _ in rows.values())


def guard_on(state):
    """GUARD_FROM=PROGRAM (a rehearsal): the guard looks only once this program of the part has begun, for a strike late in a part."""
    program = os.environ.get("GUARD_FROM")
    return not program or state.get(program, "waits") != "waits"


def session(name, kit, work, results, inits=None, evidence=None):
    """One session, or with inits (the directory of the initial files that the parts share) one part: then the guard ends the part."""
    part, inits = inits is not None, inits or work / "inits"
    evidence = evidence or Evidence(results)
    cpus = cpus_here()
    try:
        cpu = Path("/proc/cpuinfo").read_text()
        say(results, "CPU: " + ", ".join(dict.fromkeys(re.findall(r"(?:vendor_id|model name)\s*: (.*)", cpu))) + f", {cpus} CPUs")
        say(results, Path("/proc/meminfo").read_text().splitlines()[0])
    except OSError as error:
        say(results, str(error))
    guard = float(os.environ.get("GUARD_GIB") or SESSIONS[name][6] or "inf")
    order = plan(name)
    made = [p[5:] for p in order if p.startswith("init_") and (inits / SESSIONS[name][0] / p / "DONE").is_file()]
    ends, struck = forecast(name, cpus, there=made), forecast(name, cpus, True, made)
    say(results, "\n".join([f"expected, in proportion to 30 km; the guard strikes above {guard:g} GiB in use",
                            f"{'program':18} {'peak GiB':>8} {'minutes':>8} {'ends at':>8}  after the guard  silent and not busy: stopped after min",
                            *(f"{p:18} {e[0]:8.1f} {(e[1] + sum(e[2]) + e[3]) / 60:8.1f} {ends[p] / 60:8.1f} {struck[p] / 60:16.1f}  "
                              f"{max(STALL_SECONDS, STALL_FACTOR * max(e[1], *e[2], 0)) / 60:.0f}" for p in order for e in [expected(name, p, cpus)])]))
    runs = runs_of(name)
    comparisons, digests = wanted(name)
    say(results, f"the plan: {comparisons} comparisons, {digests} digests\n" + "\n".join(
        f"  {label}: {len(files)} files of {len(next(iter(files.values())))} variables in {inventory.real(split(label)[0])}: {' '.join(files)}"
        for label in runs for files in [names_of(name, *split(label))]))
    for label in runs:
        stage(kit, work, name, *split(label))
    state = dict.fromkeys(order, "waits")  # waits, runs, stopped, done, failed
    stops, threads, alone, compared, above = {}, {}, set(), set(), set()
    given_up, told = False, None

    def work_on(program):
        kind, _, label = program.partition("_")
        _, first, steps, rest = expected(name, program, cpus)
        times = (first, max([*steps, rest]))
        try:
            if kind == "init":
                path = initial(kit, inits, name, label, results, times, stops[program], evidence)
                evidence.later(f"digests of {program}", lambda: initial_digest(path, name, label, results))
            else:
                {"mpas": mpas, "cppmpas": cppmpas}[kind](kit, work, inits, name, *split(label), results, times, stops[program], evidence)
            state[program] = "done"
        except Stopped:
            state[program] = "stopped"
        except Exception as error:
            say(results, f"{program}: FAILED: {error}")
            state[program] = "failed"

    def compare(label):
        try:
            together(work, name, label, results)
        finally:
            write_table(runs, results)
            if status_of(results, label) != "same":
                kept()

    def ready(program):
        running = [p for p in order if state[p] == "runs"]
        if running and (program in alone or alone.intersection(running)):
            return False
        for need in order[program][0]:
            other = need.split(":")[0]
            files = sorted((work / other.partition("_")[2]).glob("state.*.nc")) if need.endswith(":first") else []
            if state[other] not in ("done", "failed") and not (state[other] == "runs" and files and (len(files) > 1 or settled(files[0]))):
                return False
        return True

    while {"waits", "runs", "stopped"} & set(state.values()):
        for program in order:
            if state[program] == "stopped":  # clean up; it waits again
                threads[program].join()
                if given_up:
                    state[program] = "failed"
                    continue
                kind, _, label = program.partition("_")
                shutil.rmtree(work / label / "cppmpas", ignore_errors=True)
                if kind == "mpas":
                    evidence.queue.join()  # the digests of its first files are being read
                    shutil.rmtree(work / label)
                    stage(kit, work, name, *split(label))
                alone.add(program)
                after, what = order[program]
                if what == "last":
                    for other in order.values():
                        if other[1] != "last":
                            other[0] = tuple(p for p in other[0] if order[p.split(":")[0]][1] != "last")
                    after += tuple(p for p in order if order[p][1] != "last")
                order[program][0] = tuple(p.split(":")[0] for p in after)
                state[program] = "waits"
            if state[program] == "waits" and given_up:
                state[program] = "failed"
            if state[program] == "waits" and ready(program):
                kind, _, label = program.partition("_")
                needs = () if kind == "init" else (f"init_{split(label)[0]}", *((f"mpas_{label}",) if kind == "cppmpas" else ()))
                if any(state[p] == "failed" for p in needs):
                    say(results, f"{program}: not run, what it needs has failed")
                    state[program] = "failed"
                    continue
                if left := survivors():
                    if left != told:
                        told = left
                        say(results, f"WARNING {program} waits: processes of {', '.join(left)} are still there")
                    continue
                stops[program], state[program] = threading.Event(), "runs"
                threads[program] = threading.Thread(target=work_on, args=(program,), daemon=True)
                say(results, f"{program}: starts, {in_use():.1f} GiB in use, {expected(name, program, cpus)[0]:.1f} expected"
                             + (", alone" if program in alone else ""))
                threads[program].start()
        for label in runs:
            if label not in compared and all(state[f"{p}_{label}"] == "done" for p in ("mpas", "cppmpas")):
                compared.add(label)
                evidence.later(f"comparison of {label}", lambda label=label: compare(label))
        running = [p for p in order if state[p] == "runs"]
        stoppable = [p for p in running if order[p][1]]
        if not guard_on(state):
            pass
        elif part:
            if running and not given_up and (used := in_use()) > guard:
                given_up = True
                evidence.do("guard", (results / "GUARD").touch)
                say(results, f"memory guard: {used:.1f} GiB in use, more than {guard:g}: {', '.join(running)} stopped, the rest of {name} is not run")
                for program in running:
                    stops[program].set()
        elif len(running) > 1 and stoppable and not any(stops[p].is_set() for p in running) and (used := in_use()) > guard:
            program = stoppable[-1]  # the least valuable
            evidence.do("guard", (results / "GUARD").touch)
            say(results, f"memory guard: {used:.1f} GiB in use, more than {guard:g}: {program} is stopped and runs again alone")
            stops[program].set()
        elif len(running) == 1 and running[0] not in above and (used := in_use()) > guard:
            above.add(running[0])
            say(results, f"memory guard: {used:.1f} GiB in use, more than {guard:g}, but {running[0]} runs alone: it goes on")
        evidence.retry()
        time.sleep(0.5)
    for label in runs:  # pairs that ended after the last look
        if label not in compared and all(state[f"{p}_{label}"] == "done" for p in ("mpas", "cppmpas")):
            evidence.later(f"comparison of {label}", lambda label=label: compare(label))
    while evidence.retry():
        time.sleep(0.5)
    text = write_table(runs, results)
    if text:
        say(results, "seconds a step (the step and one state file) and peak memory (resident, the sum over the ranks)\n" + text)
    try:
        killed = re.search(r"^oom_kill (\d+)", Path("/sys/fs/cgroup/memory.events").read_text(), re.M)
        say(results, f"processes that the kernel ended for memory: {killed[1] if killed else 'not known'}")
    except OSError:
        pass
    bad, line = verdict(name, results, evidence)
    programs = [p for p in order if state[p] != "done"]
    say(results, line + (f"; not ended well: {', '.join(programs)}" if programs else ""))
    return len(bad)


def split(label):
    """double48: double, 48. The label of an initial file has no ranks."""
    flavour, ranks = re.fullmatch(r"(double|single)(\d*)", label).groups()
    return flavour, int(ranks or 1)


def write_table(runs, results):
    """table.txt after each run, so that a session that is cut off has it."""
    try:
        rows = [json.loads(path.read_text()) for r in runs if (path := results / f"{r}.json").is_file()]
        text = table(rows) if rows else ""
        if text:
            publish(results / "table.txt", text + "\n")
        return text
    except (OSError, ValueError, KeyError) as error:
        say(results, f"table.txt: {error}")
        return ""


if __name__ == "__main__":
    mode, *rest = sys.argv[1:] or [""]
    if mode in ("session", "again"):
        name, kit, work, results = rest
        for directory in (work, results):
            Path(directory).mkdir(parents=True, exist_ok=True)
        text = [limits(), f"memory of the container: {cgroup_gib()} GiB, {cpus_here()} CPUs; in use before the start: {in_use():.1f} GiB"]
        if (Path(kit) / "libmvec_double.so").is_file():  # the stand-ins of ci/test_scripts.py have none
            text += check_loaded(Path(kit).resolve())
        say(Path(results), "; ".join(text))
        need = max(SESSIONS[p][6] or 0 for p in PARTS.get(name, (name,)))
        if mode == "session" and need and (cgroup_gib() or 0) < need + 10:  # not known: no start either
            sys.exit(f"The container has less than {need + 10} GiB, or its limit cannot be read")
        if name in PARTS and mode == "session" and need and cpus_here() < SESSIONS[PARTS[name][0]][4]:
            sys.exit(f"The container has {cpus_here()} CPUs, fewer than the ranks")
        TOP[:] = [Path(work).resolve(), Path(results).resolve()]
        if mode == "again":
            sys.exit(again(name, *TOP) > 0)
        sys.exit((parts if name in PARTS else session)(name, Path(kit).resolve(), *TOP) > 0)
    elif mode == "partition":
        static, ranks, out = rest
        Path(out).write_text(cases.rg_partition(static, int(ranks)))
    elif mode == "preload":
        sys.exit(check_preload(Path(rest[0])))
    elif mode == "acted":
        out = Path(rest[0])
        out.mkdir(parents=True, exist_ok=True)
        acted([Path(p) for p in rest[1:]], out, "reference")
    else:
        sys.exit(__doc__)
