# SPDX-License-Identifier: GPL-3.0-or-later
"""What a session must leave, computed before it starts from its plan alone, not from what the programs wrote: files, times, variables with type and
shape, numbers of comparisons and digests, bytes. The verdict is given against it (large.py). Lines of digests as digests.py writes them."""
from datetime import datetime, timedelta
import hashlib
import os
from pathlib import Path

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
        if len(fields) != 5 or len(fields[4]) != 64:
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
