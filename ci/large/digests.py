#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""SHA-256 of the raw values of every variable, one line each: `file variable type shape sha256` (file: relative to ROOT).
    digests.py write ROOT OUT FILE...        writes OUT whole; not 0 if a file could not be read: OUT then holds the others, or stays as it was
    digests.py compare NEW REFERENCE...      variable by variable; 0 only if both sides hold the same files and variables with equal digests
    digests.py common:N NEW REFERENCE...     the same for the files that both sides hold; the others are named and do not count; at least N variables
compare leaves out what CPPMPAS wrote (directories cppmpas), and a leading extra/ of a file's name (the 30-km session of 28 December 2026)."""
import hashlib
import os
from pathlib import Path
import sys


def lines_of(path, name):
    import netCDF4

    lines = []
    with netCDF4.Dataset(path) as data:
        data.set_auto_maskandscale(False)
        for key, var in data.variables.items():
            var.set_auto_chartostring(False)
            digest = hashlib.sha256()
            if var.ndim and var.shape[0] > 1:
                step = max(1, var.shape[0] // 64)
                for i in range(0, var.shape[0], step):
                    digest.update(var[i:i + step].tobytes())
            elif var.ndim > 1:  # one record
                step = max(1, var.shape[1] // 64)
                for i in range(0, var.shape[1], step):
                    digest.update(var[0:1, i:i + step].tobytes())
            else:
                digest.update(var[...].tobytes())
            lines.append(f"{name} {key} {var.dtype} {'x'.join(map(str, var.shape))} {digest.hexdigest()}\n")
    return lines


def write(root, out, files):
    """OUT whole or not at all: a temporary name, fsync, rename. A file that cannot be read is named and does not keep the others away, but an
    OUT that is there already stays then: it may hold the only digests of files that are gone."""
    text, bad = [], 0
    for path in files:
        try:
            text += lines_of(path, Path(path).relative_to(root))
        except Exception as error:
            print(f"{path}: {error}", file=sys.stderr)
            bad += 1
    out = Path(out)
    if bad and out.exists():
        return bad
    publish(out, "".join(text))
    return bad


def publish(path, text):
    """A small file whole or not at all, and on the disk when this returns."""
    new = path.with_name(path.name + ".new")
    with new.open("w") as out:
        out.write(text)
        out.flush()
        os.fsync(out.fileno())
    new.rename(path)
    sync_directory(path.parent)


def sync_directory(path):
    directory = os.open(path, os.O_RDONLY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def read(paths):
    """{file: {variable: (type, shape, digest)}}. A variable that is listed twice must have the same digest."""
    table = {}
    for path in paths:
        for number, line in enumerate(Path(path).read_text().splitlines(), 1):
            # a scalar's shape is empty
            fields = line.split(" ")
            if len(fields) != 5 or len(fields[4]) != 64:
                raise SystemExit(f"{path}:{number}: not a line of digests")
            name = fields[0].removeprefix("extra/")
            if "/cppmpas/" in name:
                continue
            row = tuple(fields[2:])
            if table.setdefault(name, {}).setdefault(fields[1], row) != row:
                raise SystemExit(f"{path}:{number}: {name} {fields[1]} is listed twice with different digests")
    return table


def compare(new, references, common=False, least=1):
    new, old = read([new]), read(references)
    bad = same = 0
    for name in sorted(new.keys() | old.keys()):
        a, b = new.get(name), old.get(name)
        if a is None or b is None:
            print(f"{name}: only in the {'reference' if a is None else 'new digests'}")
            bad += not common
            continue
        wrong = [f"{v} " + ("only in the reference" if v not in a else "only in the new digests" if v not in b else
                            "type or shape" if a[v][:2] != b[v][:2] else "values") for v in dict.fromkeys([*b, *a]) if a.get(v) != b.get(v)]
        same += len(a.keys() & b.keys()) - sum(v.split()[0] in a and v.split()[0] in b for v in wrong)
        bad += len(wrong)
        print(f"{name}: " + (f"{len(a)} variables, the same" if not wrong else f"{len(wrong)} of {len(b)} DIFFERENT: " + "; ".join(wrong)))
    print(f"{same} variables the same, {bad} differences or missing files")
    if same < least:
        print(f"FEWER than the {least} that were asked for")
    return bad > 0 or same < least


if __name__ == "__main__":
    if len(sys.argv) >= 5 and sys.argv[1] == "write":
        sys.exit(write(Path(sys.argv[2]), sys.argv[3], sys.argv[4:]) > 0)
    elif len(sys.argv) >= 4 and (sys.argv[1] == "compare" or sys.argv[1].startswith("common:")):
        common = sys.argv[1].startswith("common:")
        sys.exit(compare(sys.argv[2], sys.argv[3:], common, int(sys.argv[1].split(":")[1]) if common else 1))
    else:
        sys.exit(__doc__)
