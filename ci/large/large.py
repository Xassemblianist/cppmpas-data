#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""The large runs (README.md): MPAS and CPPMPAS side by side on one machine, compared there.
    large.py session NAME KIT WORK RESULTS     the parts of PARTS[NAME] (inventory.py), one after another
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
from inventory import CONVECTION_PERMITTING, PARTS, SESSIONS, inits_of, names_of, plan, runs_of, split, steps_of, wanted  # noqa: E402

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
    What fails is tried again TRIES times, every RETRY seconds, once more at the end of the session. What is missing in the end is found by
    inventory.judge(), which looks at the results themselves."""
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


def forecast(session, cpus, there=()):
    """Expected seconds from the start to the end of each program, without unpacking and comparisons; there: the precisions whose initial file is
    made already."""
    ends, order = {}, plan(session)
    while len(ends) < len(order):
        for program, after in order.items():
            if program not in ends and all(d in ends for d in after):
                _, first, steps, rest = (0, 0, (), 0) if program in {f"init_{x}" for x in there} else expected(session, program, cpus)
                ends[program] = max((ends[d] for d in after), default=0) + first + sum(steps) + rest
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
    if process.returncode or reason:
        try:
            tail = (directory / f"{label}.out").read_text(errors="replace").splitlines()[-30:]
        except OSError as error:
            tail = [str(error)]
        say(results, "\n".join([f"{label} failed", *tail]))
        raise RuntimeError(f"{label}: " + (reason or f"exit status {process.returncode}"))
    return {"seconds": round(seconds, 1), "peak_gib": round(highest[1] / 2 ** 20, 3), "between_files": between, "ranks_with_library": checked if ranks else None}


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


SECONDS = 1800  # for the digests of a run or the comparison of two files: 96 s were the longest (15 km, FP64)


def digest(root, results, name, files):
    """The digests of the files of a program that has ended, in results/digests/NAME.txt. By a program of its own. An error if a file could not be
    read; the others are there then."""
    pieces = results / "digests"
    pieces.mkdir(exist_ok=True)
    if (pieces / f"{name}.txt").is_file() and not any(path.exists() for path in files):
        return  # a late repetition: the comparison has taken them itself, and the files were deleted after it
    done = subprocess.run([sys.executable, str(Path(__file__).resolve().parent / "digests.py"), "write", str(root), str(pieces / f"{name}.txt"),
                           *map(str, files)], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=SECONDS)
    if done.returncode:
        raise RuntimeError(f"digests of {name}: {done.stderr.strip()[-500:]}")


def initial(kit, inits, session, flavour, results, times, stop, evidence):
    """The initial file in inits/MESH/init_FLAVOUR, made once, by this part or an earlier one. What an attempt that failed has left is kept beside it."""
    mesh = SESSIONS[session][0]
    run = where = inits / mesh / f"init_{flavour}"
    if (run / "DONE").is_file():
        say(results, f"init_{flavour}: made before, {run / f'{mesh}.init.nc'}")
    else:
        run.mkdir(parents=True)
    try:
        if not (run / "DONE").is_file():
            publish(run / "DONE", json.dumps(make_initial(kit, run, mesh, flavour, results, times, stop)) + "\n")
    except Exception:
        where = run.with_name(f"{run.name}.failed.{session}")
        run.rename(where)
        raise
    finally:
        evidence.later(f"logs of init_{flavour}", lambda: keep(where, results, f"init_{flavour}"))
    return run / f"{mesh}.init.nc"


def make_initial(kit, run, mesh, flavour, results, times, stop):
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
    record = execute([*launcher, str(program)], run, {**env, "LD_PRELOAD": preload(kit, flavour)}, results, f"init_{flavour}", lambda: 0, times, stop,
                     loaded(kit, flavour, program, ranks))
    if not (run / f"{mesh}.init.nc").is_file() or list(run.glob("log.*.err")):
        raise RuntimeError(f"init_atmosphere_model failed in {run}")
    return {**record, "ranks": ranks}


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


def keep(run, results, program):
    """The log of a program in results/PROGRAM.log (what it printed, if it writes none), and all its logs and settings in results/PROGRAM."""
    printed = run / f"{program}.out"
    own = [] if program.startswith("cppmpas") else [run / f"log.{x}.0000.out" for x in ("atmosphere", "init_atmosphere") if (run / f"log.{x}.0000.out").is_file()]
    beside = results / program
    beside.mkdir(exist_ok=True)
    for path in {printed, *own, *run.glob("log.*.err"), *run.glob("namelist.*"), *run.glob("streams.*")}:
        shutil.copy(path, beside)
    shutil.copy((own or [printed])[0], results / f"{program}.log")


def finished(run, label, record, evidence):
    """The record of a program that has ended well, beside its files: `again` compares from it."""
    evidence.do(f"record of {label}", lambda: publish(run / f"{label}.done.json", json.dumps(record, indent=1) + "\n"))
    return record


def room(directory, files, label, evidence):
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
    room(run, want, f"mpas_{label}", evidence)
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
        evidence.later(f"logs of mpas_{label}", lambda: keep(run, results, f"mpas_{label}"))
        whole = states() if good else states()[:-1]  # of a run that was cut off the last file may be: no digest
        if whole:
            evidence.later(f"digests of mpas_{label}", lambda: digest(work, results, f"mpas_{label}", whole))
    try:
        record["step_seconds"] = [float(x) for x in re.findall(r"Timing for integration step:\s*([0-9.]+)", log.read_text(errors="replace"))]
    except (OSError, ValueError) as error:
        record["step_seconds"] = []
        say(results, f"mpas_{label}: {error}")
    return finished(run, f"mpas_{label}", record, evidence)


def cppmpas(kit, work, inits, session, flavour, ranks, results, times, stop, evidence):
    mesh, steps, want = SESSIONS[session][0], steps_of(session, ranks), names_of(session, flavour, ranks)
    label = f"{flavour}{ranks}"
    run = work / label
    out = run / "cppmpas"
    out.mkdir()
    room(out, want, f"cppmpas_{label}", evidence)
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
        evidence.later(f"logs of cppmpas_{label}", lambda: keep(run, results, f"cppmpas_{label}"))
    return finished(run, f"cppmpas_{label}", record, evidence)


def initial_digest(path, session, flavour, results):
    """The digests of the initial file and its program's record."""
    digest(path.parent.parent, results, f"init_{flavour}", [path])
    publish(results / f"init_{flavour}.json", (path.parent / "DONE").read_text())


def same_values(path, other):
    """(True, []) or (False, every difference) by ci/nc_same.py; an error when it could not compare."""
    done = subprocess.run([sys.executable, str(Path(cases.__file__).resolve().parent / "nc_same.py"), str(path), str(other)], stdin=subprocess.DEVNULL,
                          capture_output=True, text=True, timeout=SECONDS)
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
    """The record of a pair, from the files of both programs, which have ended: every file of the plan compared, both programs' digests. It can be
    repeated as long as the files are there. They are deleted only when inventory.pair() finds in the results on the disk that all of the plan is
    there and the same."""
    run, (flavour, ranks) = work / label, split(label)
    want, sides = names_of(session, flavour, ranks), {"mpas": run, "cppmpas": run / "cppmpas"}
    remove = lambda: [path.unlink() for directory in sides.values() for path in directory.glob("state.*.nc")]
    proven = lambda: not inventory.pair(session, label, results)[0]
    if proven():
        remove()
        return
    if status_of(results, label) == "same" and not any(run.glob("state.*.nc")):
        raise RuntimeError("the evidence is not whole, and the state files are gone")
    record = {"part": session, "run": label, "steps": steps_of(session, ranks), **{p: json.loads((run / f"{p}_{label}.done.json").read_text()) for p in sides}}
    problems, errors, tables, equal, texts = [], [], {}, {}, []
    for program, directory in sides.items():
        files = sorted(directory.glob("state.*.nc"))
        prefix = f"{directory.relative_to(work)}/"
        piece = results / "digests" / f"{program}_{label}.txt"
        problems += [f"{program} {name}: not expected" for name in sorted({p.name for p in files} - want.keys())]
        try:
            try:
                there = {name.removeprefix(prefix) for name in inventory.read(piece)}
            except (OSError, ValueError):
                there = set()
            if there != {p.name for p in files}:
                digest(work, results, f"{program}_{label}", files)
            tables[program] = {name.removeprefix(prefix): row for name, row in inventory.read(piece).items()}
            problems += [x for x in inventory.check(tables[program], want, program) if x not in problems]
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
            for program in sides:  # one of them is of other bytes: both are taken again
                (results / "digests" / f"{program}_{label}.txt").unlink(missing_ok=True)
        texts += [f"{name}: {x}" for x in found]
        say(results, f"{label} {name}: " + ("the same" if equal[name] else "DIFFERENT " + "; ".join(found[:20])))
    try:
        record["acted"] = acted([run / name for name in want], results, f"mpas_{label}", schemes_of(session))
    except Exception as error:
        errors.append(f"the table of schemes: {error}")
    record |= {"files": equal, "different": sum(not x for x in equal.values()), "problems": problems, "errors": errors}
    record["status"] = "different" if problems or record["different"] else "incomplete" if errors else "same"
    if problems:
        say(results, "\n".join([f"{label}: NOT THE INVENTORY", *problems[:20]]))
    if texts or problems:
        publish(results / f"{label}.differences.txt", "\n".join([*problems, *texts]) + "\n")
    publish(results / f"{label}.json", json.dumps(record, indent=1) + "\n")
    if proven():
        remove()
    if record["status"] == "same" and (lacking := inventory.pair(session, label, results)[0]):
        errors.append("not proven yet: " + ", ".join(lacking))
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
    publish(results / "KEPT", "".join(line + "\n" for line in lines))
    return lines


def verdict(name, results):
    """inventory.judge() of a part, after digests.txt is made from its pieces."""
    try:
        publish(results / "digests.txt", inventory.combined(results))
    except OSError as error:
        say(results, f"digests.txt: {error}")
    return inventory.judge(name, results)


def conclude(name, results):
    """The end of a session: every part is judged again, from what is on the disk now. The last line of verdicts.txt and of session.log says all of it.
    0 only if every part is complete and this is written."""
    rows = {part: verdict(part, results / part) for part in PARTS[name]}
    done = sum(not bad for bad, _ in rows.values())
    try:
        lines = kept(over=True)
    except OSError as error:
        lines = [f"KEPT could not be written: {error}", "", ""]
    last = (f"ALL OF {name}: {done} of {len(rows)} parts with every file the same" + (", COMPLETE" if done == len(rows) else ", NOT COMPLETE OR DIFFERENT")
            + "".join(f"; {part}: {', '.join(bad[:8])}" for part, (bad, _) in rows.items() if bad)
            + (f"; files kept in work: {', '.join(' '.join(x.split()) for x in lines[:-2])}" if lines else ""))
    written = False
    for _ in range(Evidence.TRIES):
        try:
            publish(results / "verdicts.txt", "".join(line + "\n" for _, line in rows.values()) + last + "\n")
            written = True
            break
        except OSError as error:
            say(results, f"verdicts.txt: {error}")
            time.sleep(Evidence.RETRY)
    say(results, last)
    return 0 if written and done == len(rows) else 1


LIVE = []  # (thread, what stops its program) of every program of the session


def parts(name, kit, work, results):
    """The parts of a session; a part that fails or is stopped does not keep the next one from running."""
    ends = forecast_parts(name, cpus_here())
    say(results, f"session {name}: " + ", ".join(f"{part} expected to end at {end / 60:.0f} min" for part, end in ends.items()))
    lines, books = [], []
    for part in PARTS[name]:
        for directory in (work / part, results / part):
            directory.mkdir()
        book = Evidence(results / part)
        books.append(book)
        end = time.monotonic() + 300  # what the guard has stopped may take a moment to give its memory back
        while (survivors() or in_use() > float(SESSIONS[part][6] or "inf") / 2) and time.monotonic() < end:
            time.sleep(1)
        try:
            session(part, kit, work / part, results / part, work / "inits", book)
        except Exception as error:
            say(results / part, f"{part}: FAILED: {error}")
            for thread, stop in LIVE:  # nothing of it may run beside the next part
                stop.set()
                thread.join()
        lines.append(verdict(part, results / part)[1])
        try:
            publish(results / "verdicts.txt", "".join(line + "\n" for line in lines))
        except OSError as error:
            say(results, f"verdicts.txt: {error}")
        say(results, f"part {part} is over: {lines[-1]}")
    for book in books:  # what could not be written before, once more
        if book.failed:
            book.finish()
    if repeated := sum(book.repeated for book in books):
        say(results, f"{repeated} pieces of evidence failed at first and were written later")
    return conclude(name, results)


def again(name, work, results):
    """After a session that was cut off, or whose evidence failed or is lost: what is missing, from the files; no program runs."""
    for part in PARTS[name]:
        a, b, mesh = work / part, results / part, SESSIONS[part][0]
        b.mkdir(exist_ok=True)
        book = Evidence(b)
        for p in inits_of(part):
            path = work / "inits" / mesh / p / f"{mesh}.init.nc"
            if (path.parent / "DONE").is_file():
                book.later(f"digests of {p}", lambda path=path, p=p: initial_digest(path, part, p[5:], b))
                book.later(f"logs of {p}", lambda path=path, p=p: keep(path.parent, b, p))
        for label in runs_of(part):
            programs = [f"{p}_{label}" for p in ("mpas", "cppmpas")]
            if without := [p for p in programs if not (a / label / f"{p}.done.json").is_file()]:
                say(b, f"{label}: not compared, there is no record that these ended well: {', '.join(without)}; what they wrote stays")
                continue
            for p in programs:
                if not (b / f"{p}.log").is_file():
                    book.later(f"logs of {p}", lambda p=p, label=label: keep(a / label, b, p))
            if status_of(b, label) != "different":
                book.later(f"comparison of {label}", lambda label=label: together(a, part, label, b))
        book.queue.join()
        write_table(runs_of(part), b)
        say(b, verdict(part, b)[1])
    return conclude(name, results)


def guard_on(state):
    """GUARD_FROM=PROGRAM (a rehearsal): the guard looks only once this program of the part has begun, for a strike late in a part."""
    program = os.environ.get("GUARD_FROM")
    return not program or state.get(program, "waits") != "waits"


def session(name, kit, work, results, inits, evidence):
    """The programs of one part. inits: the directory of the initial files, which the parts share. The guard ends the part."""
    cpus = cpus_here()
    try:
        cpu = Path("/proc/cpuinfo").read_text()
        say(results, "CPU: " + ", ".join(dict.fromkeys(re.findall(r"(?:vendor_id|model name)\s*: (.*)", cpu))) + f", {cpus} CPUs")
        say(results, Path("/proc/meminfo").read_text().splitlines()[0])
    except OSError as error:
        say(results, str(error))
    guard = float(os.environ.get("GUARD_GIB") or SESSIONS[name][6] or "inf")
    order, runs = plan(name), runs_of(name)
    ends = forecast(name, cpus, [p[5:] for p in inits_of(name) if (inits / SESSIONS[name][0] / p / "DONE").is_file()])
    say(results, "\n".join([f"expected, in proportion to 30 km; the guard strikes above {guard:g} GiB in use",
                            f"{'program':18} {'peak GiB':>8} {'minutes':>8} {'ends at':>8}  silent and not busy: stopped after min",
                            *(f"{p:18} {e[0]:8.1f} {(e[1] + sum(e[2]) + e[3]) / 60:8.1f} {ends[p] / 60:8.1f}  "
                              f"{max(STALL_SECONDS, STALL_FACTOR * max(e[1], *e[2], 0)) / 60:.0f}" for p in order for e in [expected(name, p, cpus)])]))
    comparisons, digests = wanted(name)
    say(results, f"the plan: {comparisons} comparisons, {digests} digests\n" + "\n".join(
        f"  {label}: {len(files)} files of {len(next(iter(files.values())))} variables in {inventory.real(split(label)[0])}: {' '.join(files)}"
        for label in runs for files in [names_of(name, *split(label))]))
    for label in runs:
        stage(kit, work, name, *split(label))
    state = dict.fromkeys(order, "waits")  # waits, runs, done, failed
    compared, struck, told = set(), False, None
    stop = threading.Event()  # the guard's, for all programs of the part

    def work_on(program):
        kind, _, label = program.partition("_")
        _, first, steps, rest = expected(name, program, cpus)
        times = (first, max([*steps, rest]))
        try:
            if kind == "init":
                path = initial(kit, inits, name, label, results, times, stop, evidence)
                evidence.later(f"digests of {program}", lambda: initial_digest(path, name, label, results))
            else:
                {"mpas": mpas, "cppmpas": cppmpas}[kind](kit, work, inits, name, *split(label), results, times, stop, evidence)
            state[program] = "done"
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

    def compare_all():
        for label in runs:
            if label not in compared and all(state[f"{p}_{label}"] == "done" for p in ("mpas", "cppmpas")):
                compared.add(label)
                evidence.later(f"comparison of {label}", lambda label=label: compare(label))

    while {"waits", "runs"} & set(state.values()):
        for program, after in order.items():
            if state[program] != "waits" or not all(state[p] in ("done", "failed") for p in after):
                continue
            kind, _, label = program.partition("_")
            needs = () if kind == "init" else (f"init_{split(label)[0]}", *((f"mpas_{label}",) if kind == "cppmpas" else ()))
            if struck or any(state[p] == "failed" for p in needs):
                say(results, f"{program}: not run, " + ("the guard has struck" if struck else "what it needs has failed"))
                state[program] = "failed"
                continue
            if left := survivors():
                if left != told:
                    told = left
                    say(results, f"WARNING {program} waits: processes of {', '.join(left)} are still there")
                continue
            state[program] = "runs"
            thread = threading.Thread(target=work_on, args=(program,), daemon=True)
            LIVE.append((thread, stop))
            say(results, f"{program}: starts, {in_use():.1f} GiB in use, {expected(name, program, cpus)[0]:.1f} expected")
            thread.start()
        compare_all()
        running = [p for p in order if state[p] == "runs"]
        if running and not struck and guard_on(state) and (used := in_use()) > guard:
            struck = True
            evidence.do("guard", (results / "GUARD").touch)
            say(results, f"memory guard: {used:.1f} GiB in use, more than {guard:g}: {', '.join(running)} stopped, the rest of {name} is not run")
            stop.set()
        evidence.retry()
        time.sleep(0.5)
    compare_all()  # pairs that ended after the last look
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
        need = max(SESSIONS[p][6] or 0 for p in PARTS[name])
        if mode == "session" and need and (cgroup_gib() or 0) < need + 10:  # not known: no start either
            sys.exit(f"The container has less than {need + 10} GiB, or its limit cannot be read")
        if name.startswith("x442") and mode == "session" and cpus_here() < SESSIONS[PARTS[name][0]][4]:
            sys.exit(f"The container has {cpus_here()} CPUs, fewer than the ranks")
        TOP[:] = [Path(work).resolve(), Path(results).resolve()]
        sys.exit(again(name, *TOP) if mode == "again" else parts(name, Path(kit).resolve(), *TOP))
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
