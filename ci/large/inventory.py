# SPDX-License-Identifier: GPL-3.0-or-later
"""What a session must leave, computed before it starts from its plan alone, not from what the programs wrote: files, times, variables with type and
shape, numbers of comparisons and digests, bytes. Lines of digests as digests.py writes them.
judge() is the only place that says whether a part is complete: from the files in its results, whoever wrote them and whenever. large.py asks it before it
deletes state files, after each part, at the end and in `again`; fetch.sh asks it about the copy it has received (nothing but Python is needed for that):
    inventory.py SESSION RESULTS          the verdicts, 0 only if every part is complete and every file the same
    inventory.py SESSION RESULTS SOURCE   check the received status and evidence against the approved SOURCE"""
from datetime import datetime, timedelta
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sys

# (mesh, config_dt, config_len_disp, steps on one rank and on several, ranks of the latter, plan, GiB in use above which the guard ends the part)
SESSIONS = {
    "x480": ("x1.2562", "1800.0", "480000.0", (1, 2), 4, "series", None),  # x15's plan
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
# What run.sh is called with: the parts, one after another on one machine. Each has its own directory of results with its digests, and its verdict stands
# in verdicts.txt before the next one begins. The guard ends a part, never the session. The parts share the initial files (mesh and precision). One kit,
# x442, holds what x442a and x442b need; x480pa and x480pb are their rehearsals, from the kit x480p.
PARTS = {"x442a": ("x15s", "x15s1"), "x442b": ("x30cp", "x30ml"), "x480pa": ("x480s", "x480s1"), "x480pb": ("x480cp", "x480ml"),
         **{name: (name,) for name in ("x15", "x30", "x30i", "x480", "x480d90")}}
# The programs of a plan, the most valuable first, and what each waits for. N: the ranks above.
PLANS = {
    "one": {"init_double": (), "mpas_double1": ("init_double",), "cppmpas_double1": ("mpas_double1",)},
    "series": {"init_double": (), "mpas_double1": ("init_double",), "cppmpas_double1": ("mpas_double1",),
               "mpas_doubleN": ("cppmpas_double1",), "cppmpas_doubleN": ("mpas_doubleN",)},
    "lanes": {"init_double": (), "mpas_double1": ("init_double",), "cppmpas_double1": ("mpas_double1",),
              "mpas_doubleN": ("cppmpas_double1", "cppmpas_single1"), "cppmpas_doubleN": ("mpas_doubleN",),
              "init_single": (), "mpas_single1": ("init_single",), "cppmpas_single1": ("mpas_single1",),
              "mpas_singleN": ("cppmpas_doubleN", "cppmpas_single1"), "cppmpas_singleN": ("mpas_singleN",)},
    "several": {"init_double": (), "init_single": (), "mpas_doubleN": ("init_double", "init_single"),
                "cppmpas_doubleN": ("mpas_doubleN",), "mpas_singleN": ("cppmpas_doubleN",), "cppmpas_singleN": ("mpas_singleN",)},
    "several32": {"init_single": (), "mpas_singleN": ("init_single",), "cppmpas_singleN": ("mpas_singleN",)},
    "one32": {"init_single": (), "mpas_single1": ("init_single",), "cppmpas_single1": ("mpas_single1",)}}

START = datetime(2026, 10, 12)  # said here again on purpose: a wrong config_start_time in the namelist must be found
LEVELS, SOIL = 55, 4
SCALARS = ("qv", "qc", "qr", "qi", "qs", "qg")
SURFACE = ("rainnc", "rainc", "dusfcg", "dvsfcg", "hfx", "qfx", "ust")
COLUMNS = ("theta", "rho", "rthcuten", "rublten", "rthblten", "rqvblten", "rthratenlw", "rthratensw", "cldfrac")
BYTES = {"float64": 8, "float32": 4, "int32": 4, "|S1": 1}


def sizes(mesh):
    cells = int(mesh.split(".")[1])
    if mesh == "x1.2562":  # the stand-ins of ci/test_scripts.py write a few columns
        cells = int(os.environ.get("STAND_IN_CELLS") or cells)
    return {"C": cells, "E": 3 * cells - 6, "V": 2 * cells - 4}


def real(flavour):
    return {"double": "float64", "single": "float32"}[flavour]


def stamp(dt, step):
    return (START + timedelta(seconds=float(dt) * step)).strftime("%Y-%m-%d_%H:%M:%S")


def initial(mesh, flavour):
    """{variable: (type, shape, digest or None)} of the initial file."""
    size, table = sizes(mesh), {}
    for line in (Path(__file__).resolve().parent / "init_variables.txt").read_text().splitlines():
        if not line.startswith("#"):
            name, kind, shape = line.split()
            shape = "" if shape == "-" else "x".join(str(size.get(x, x)) for x in shape.split("x"))
            table[name] = (real(flavour) if kind == "R" else kind, shape, time_digest(stamp(0, 0)) if name == "xtime" else None)
    return table


def time_digest(text):
    return hashlib.sha256(text.ljust(64).encode()).hexdigest()


def states(mesh, flavour, dt, steps, cp):
    """{file: {variable: (type, shape, digest or None)}} of a run, for either program."""
    size, kind = sizes(mesh), real(flavour)
    table = {"u": f"1x{size['E']}x{LEVELS}", "w": f"1x{size['C']}x{LEVELS + 1}"}
    table |= dict.fromkeys(COLUMNS + SCALARS + (("ni", "nr") if cp else ()), f"1x{size['C']}x{LEVELS}")
    table |= dict.fromkeys(SURFACE, f"1x{size['C']}") | dict.fromkeys(("smois", "tslb"), f"1x{size['C']}x{SOIL}")
    return {f"state.{stamp(dt, i).replace(':', '.')}.nc": {"xtime": ("|S1", "1x64", time_digest(stamp(dt, i))),
                                                           **{name: (kind, shape, None) for name, shape in table.items()}} for i in range(steps + 1)}


def size_of(variables):
    """Bytes of the values of a file."""
    total = 0
    for kind, shape, _ in variables.values():
        count = 1
        for x in filter(None, shape.split("x")):
            count *= int(x)
        total += count * BYTES[kind]
    return total


def read(path):
    """{file: {variable: (type, shape, digest)}} of a file of digests."""
    table = {}
    for number, line in enumerate(Path(path).read_text().splitlines(), 1):
        fields = line.split(" ")
        if len(fields) != 5 or not re.fullmatch("[0-9a-f]{64}", fields[4]):
            raise ValueError(f"{path}:{number}: not a line of digests")
        if fields[1] in table.setdefault(fields[0], {}):
            raise ValueError(f"{path}:{number}: listed twice")
        table[fields[0]][fields[1]] = tuple(fields[2:])
    return table


def check(found, wanted, label):
    """What found (of read, the names without directories) lacks, has too many or has otherwise than wanted, in words."""
    problems = [f"{label} {name}: " + ("no digests" if name in wanted else "not expected") for name in sorted(found.keys() ^ wanted.keys())]
    for name in sorted(found.keys() & wanted.keys()):
        have, want = found[name], wanted[name]
        problems += [f"{label} {name} {v}: " + ("missing" if v in want else "not expected") for v in sorted(have.keys() ^ want.keys())]
        for v in (v for v in want if v in have):
            if have[v][:2] != want[v][:2]:
                problems.append(f"{label} {name} {v}: {have[v][0]} {have[v][1]}, expected {want[v][0]} {want[v][1]}")
            elif want[v][2] not in (None, have[v][2]):
                problems.append(f"{label} {name} {v}: not the time of the plan")
    return problems


def steps_of(session, ranks):
    return SESSIONS[session][3][ranks > 1]


def plan(session):
    """{program: what it waits for}, in the order of their value."""
    *_, ranks, name, _ = SESSIONS[session]
    return {p.replace("N", str(ranks)): tuple(d.replace("N", str(ranks)) for d in after) for p, after in PLANS[name].items()}


def split(label):
    """double48: double, 48. The label of an initial file has no ranks."""
    flavour, ranks = re.fullmatch(r"(double|single)(\d*)", label).groups()
    return flavour, int(ranks or 1)


def runs_of(name):
    return [p.partition("_")[2] for p in plan(name) if p.startswith("mpas_")]


def inits_of(name):
    return [p for p in plan(name) if p.startswith("init_")]


def names_of(session, flavour, ranks):
    """{file: its variables} that a run must leave, from the plan."""
    mesh, dt, *_ = SESSIONS[session]
    return states(mesh, flavour, dt, steps_of(session, ranks), session in CONVECTION_PERMITTING)


EXTRACT_BYTES = 256 << 20


def collector(name):
    """GiB for two copies of results (1 GiB for logs and summaries per copy), and for all states separately."""
    runs = [names_of(part, *split(label)) for part in PARTS[name] for label in runs_of(part)]
    states = 2 * sum(size_of(table) for run in runs for table in run.values())
    return 2 * (1 + math.ceil(len(runs) * EXTRACT_BYTES / 2**30)), math.ceil(1.02 * states / 2**30)


def wanted(name):
    """(comparisons, digests) that a part must have."""
    comparisons = digests = 0
    for label in runs_of(name):
        files = names_of(name, *split(label))
        comparisons, digests = comparisons + len(files), digests + 2 * sum(map(len, files.values()))
    return comparisons, digests + sum(len(initial(SESSIONS[name][0], p[5:])) for p in inits_of(name))


def timings(row, steps, mpas):
    def number(x):
        return type(x) in (float, int) and math.isfinite(x) and x >= 0

    def series(values):
        return isinstance(values, list) and len(values) == steps and all(map(number, values))

    return (isinstance(row, dict) and number(row.get("seconds")) and number(row.get("peak_gib"))
            and series(row.get("between_files")) and (not mpas or series(row.get("step_seconds"))))


def of_program(results, name, program, record, ranks, prefix, want):
    """(what is wrong, its digests) of a program: its record with the library seen in each rank, its log, the digests of its files."""
    problems, table = [], {}
    seen = record.get("ranks_with_library", 0) if isinstance(record, dict) else 0
    steps = 0 if program.startswith("init_") else len(want) - 1
    if not timings(record, steps, program.startswith("mpas_")):
        problems.append(f"{program}: incomplete timing record")
    stand = SESSIONS[name][0] == "x1.2562" and os.environ.get("STAND_IN_CELLS")
    if type(ranks) != int or ranks < 1 or (seen != ranks and not (seen is None and stand)):  # None: a kit without the library, only that of ci/test_scripts.py
        problems.append(f"{program}: the library was seen in {seen} of {ranks} ranks")
    log = results / f"{program}.log"
    if not log.is_file() or (not stand and not log.stat().st_size):
        problems.append(f"{program}: no log")
    try:
        piece = read(results / "digests" / f"{program}.txt")
        if any(not file.startswith(prefix) for file in piece):
            problems.append(f"{program}: wrong digest path")
        table = {file.removeprefix(prefix): row for file, row in piece.items()}
        problems += check(table, want, program)
    except (OSError, ValueError) as error:
        problems.append(f"{program}: no digests ({error})".replace(str(results) + "/", ""))
    return problems, table


def load(path):
    try:
        record = json.loads(path.read_text())
        return record if isinstance(record, dict) else None
    except (OSError, ValueError):
        return None


def pair(name, label, results):
    """(what is wrong, comparisons that are the same, digests) of a run of both programs."""
    record, want = load(results / f"{label}.json"), names_of(name, *split(label))
    if record is None:
        return ["no comparison"], 0, 0
    problems = [] if (record.get("part"), record.get("run")) == (name, label) else ["the record of another run"]
    if record.get("status") != "same":
        problems.append(str(record.get("status")))
    if record.get("steps") != len(want) - 1:
        problems.append("wrong step count")
    files, tables = record.get("files"), []
    if not isinstance(files, dict):
        files = {}
    if record.get("different") != sum(x is False for x in files.values()):
        problems.append("wrong number of differences")
    if record.get("status") == "same" and (record.get("errors"), record.get("problems")) != ([], []):
        problems.append("the record does not show a clean comparison")
    if files.keys() != want.keys() or any(x is not True for x in files.values()):
        problems.append("not every file of the plan was compared and the same")
    for program, prefix in (("mpas", f"{label}/"), ("cppmpas", f"{label}/cppmpas/")):
        wrong, table = of_program(results, name, f"{program}_{label}", record.get(program), split(label)[1], prefix, want)
        problems += wrong
        tables.append(table)
    if tables[0] != tables[1]:
        problems.append("the digests of the two programs differ")
    return problems, sum(files.get(file) is True for file in want), sum(len(x) for t in tables for x in t.values())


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


def combined(results):
    """digests.txt: the pieces of all programs, one behind the other. The pieces are what counts; this is made from them."""
    return "".join(p.read_text() for p in sorted((results / "digests").glob("*.txt")))


def judge(name, results):
    """(what is wrong, the line) of a part, from its results alone."""
    bad, compared, digests = [], 0, 0
    for label in runs_of(name):
        problems, same, lines = pair(name, label, results)
        bad += [f"{label}: {x}" for x in problems]
        compared, digests = compared + same, digests + lines
    for p in inits_of(name):
        record = load(results / f"{p}.json") or {}
        file = f"{SESSIONS[name][0]}.init.nc"
        problems, initial_table = of_program(results, name, p, record, record.get("ranks"), f"{p}/", {file: initial(SESSIONS[name][0], p[5:])})
        bad, digests = bad + problems, digests + sum(map(len, initial_table.values()))
    if (compared, digests) != wanted(name):
        bad.append("not the numbers of the plan")
    try:
        if (results / "digests.txt").read_text() != combined(results):
            bad.append("digests.txt is not the sum of its pieces")
    except OSError:
        bad.append("no digests.txt")
    if not bad:
        records = [load(results / f"{label}.json") for label in runs_of(name)]
        if not (results / "table.txt").is_file() or (results / "table.txt").read_text() != table(records) + "\n":
            bad.append("table.txt does not agree with the records")
    if (results / "GUARD").exists():
        bad.insert(0, "memory guard")  # the cause of the rest
    more = f", and {len(bad) - 8} more" if len(bad) > 8 else ""
    return bad, (f"session {name}: " + ("every file the same" if not bad else "not complete or different: " + ", ".join(bad[:8]) + more)
                 + " ({} of {} comparisons the same, {} of {} digests)".format(compared, wanted(name)[0], digests, wanted(name)[1]))


def aggregate(name, rows, lines):
    done = sum(not bad for bad, _ in rows.values())
    return (f"ALL OF {name}: {done} of {len(rows)} parts with every file the same" + (", COMPLETE" if done == len(rows) and not lines else ", NOT COMPLETE OR DIFFERENT")
            + "".join(f"; {part}: {', '.join(bad[:8])}" for part, (bad, _) in rows.items() if bad)
            + (f"; files kept in work: {', '.join(' '.join(x.split()) for x in lines[:-2])}" if lines else ""))


def receipt(name, results, source):
    """Check a received session against the collector's plan and approved SOURCE."""
    status = (results / "STATUS").read_text().strip()
    match = re.fullmatch(rf"\S+ {name} (preparing|running|ended with ([013-8])); limit [0-9]+ \S+.*", status)
    if not match:
        sys.exit(f"wrong session or bad STATUS for {name}")
    code = match[2]
    if code is None and match[1] == "preparing":
        return
    if (results / "SOURCE").read_bytes() != source.read_bytes() or not source.stat().st_size:
        sys.exit("wrong SOURCE")
    if code is None:
        return
    if not (results / "run.log").stat().st_size:
        sys.exit("empty run.log")
    if code not in ("0", "1"):
        print(f"interrupted ({code}), diagnostics only")
        return
    for log in ["session.log", "container.log", *(f"{part}/session.log" for part in PARTS[name])]:
        if not (results / log).stat().st_size:
            sys.exit(f"empty {log}")
    rows = {part: judge(part, results / part) for part in PARTS[name]}
    kept = (results / "KEPT").read_text().splitlines()
    last = aggregate(name, rows, kept)
    expected = [line for _, line in rows.values()] + [last]
    if (code == "0") != (not kept and all(not bad for bad, _ in rows.values())):
        sys.exit("exit code disagrees with inventory")
    if ((results / "verdicts.txt").read_text().splitlines() != expected
            or not (results / "session.log").read_text().rstrip().endswith(" " + last)
            or not status.endswith(f"; session {name} ended with {code}; " + last[:2000].rstrip())):
        sys.exit("aggregate disagrees with inventory, log or STATUS")
    print(*expected, sep="\n")


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "collector":
        need, states = collector(sys.argv[2])
        free = int(sys.stdin.read()) / 2**30
        if "COLLECTOR_FREE_GIB" in os.environ:
            value = os.environ["COLLECTOR_FREE_GIB"]
            if not re.fullmatch(r"[0-9]+(?:[.][0-9]+)?", value):
                sys.exit("invalid COLLECTOR_FREE_GIB")
            free = min(free, float(value))
        print(f"need {need} GiB at the collector, {free:.2f} GiB free, plus {states} GiB to fetch all states")
        sys.exit(free < need)
    if len(sys.argv) == 4 and sys.argv[1] in PARTS:
        try:
            receipt(sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]))
        except (OSError, ValueError) as error:
            sys.exit(str(error))
        sys.exit(0)
    if len(sys.argv) != 3 or sys.argv[1] not in PARTS:
        sys.exit(__doc__)
    rows = [judge(part, Path(sys.argv[2]) / part) for part in PARTS[sys.argv[1]]]
    print(*(line for _, line in rows), sep="\n")
    sys.exit(any(bad for bad, _ in rows))
