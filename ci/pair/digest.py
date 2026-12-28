#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""SHA-256 of everything an MPAS run wrote, by file, variable and record: what is kept of a reference instead of its files.

    digest.py file PATH [ID=NAME ...]         the entry of one file as JSON
    digest.py compare EXPECTED ACTUAL         two manifests (.json, .json.gz); every difference by phase, file, variable and record

A NetCDF file (classic formats only: CDF-1, CDF-2, CDF-5) is read here byte by byte, without the NetCDF library, so that this and ci/nc_same.py
have no code in common. An entry holds, in file order: the format, the number of records, the dimensions, every attribute with its type, its length and its
bytes, every variable with its type, dimensions and attributes and the SHA-256 of each record's bytes as they are in the file (big-endian; without the
padding between variables). Nothing is converted, masked or rounded: -0.0, the payload of a NaN and a fill value count.

Two attributes differ between identical runs. `file_id` is ten random characters (src/framework/random_id.c), entered as "<random>". `parent_id` begins with
the file_id of the file the run started from, one line for each ancestor; a line that is the file_id of a file in `ancestors` ({file_id: name}, files of the
same trial) is entered as "<name>", every other line as it is. So a run that started from another file has another digest.

This file is the same in cppmpas-data (ci/pair/digest.py) and in CPPMPAS (tests/digests/digest.py); both test it with the same vectors."""
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import sys

SCHEMA = "cppmpas-mpas-digest/1"
RANDOM_ID = re.compile(rb"[0-9a-z]{10}")
SIZES = {1: 1, 2: 1, 3: 2, 4: 4, 5: 4, 6: 8, 7: 1, 8: 2, 9: 4, 10: 8, 11: 8}  # netcdf.h: NC_BYTE 1 ... NC_UINT64 11
BLOCK = 8 * 1024 * 1024


class Bad(ValueError):
    """A file that cannot be digested: no result, never "the same"."""


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()


def seal(kind, value):
    """The SHA-256 of an entry without its own `sha256`, with its kind in front"""
    return hashlib.sha256(kind.encode() + b"\0" + canonical({k: v for k, v in value.items() if k != "sha256"})).hexdigest()


class _Header:
    def __init__(self, file, path):
        self.file, self.path = file, path
        magic = self.take(4)
        if magic[:3] != b"CDF" or magic[3] not in (1, 2, 5):
            raise Bad(f"{path}: not a classic NetCDF file")
        self.version = magic[3]
        self.numrecs = self.count()
        if self.numrecs == 2 ** (64 if self.version == 5 else 32) - 1:
            raise Bad(f"{path}: the number of records is not written (an unfinished file)")
        self.dims = [(self.name(), self.count()) for _ in range(self.list(0x0A, "dimensions"))]
        self.atts = self.attributes()
        self.vars = []
        for _ in range(self.list(0x0B, "variables")):
            name = self.name()
            dimids = [self.count() for _ in range(self.count())]
            atts = self.attributes()
            typ = self.type(name)
            self.count()  # vsize: redundant, and capped for large variables
            self.vars.append((name, dimids, atts, typ, self.integer(4 if self.version == 1 else 8)))
        self.end = file.tell()

    def take(self, n):
        data = self.file.read(n)
        if len(data) != n:
            raise Bad(f"{self.path}: ends inside its header")
        return data

    def integer(self, n):
        return int.from_bytes(self.take(n), "big")

    def count(self):
        return self.integer(8 if self.version == 5 else 4)

    def padded(self, n):
        data = self.take(n + -n % 4)
        return data[:n]

    def name(self):
        return self.padded(self.count()).decode("utf-8")

    def type(self, name):
        typ = self.integer(4)
        if typ not in SIZES:
            raise Bad(f"{self.path}: {name} has the unknown type {typ}")
        return typ

    def list(self, tag, what):
        found, n = self.integer(4), self.count()
        if found != tag and (found or n):
            raise Bad(f"{self.path}: bad list of {what}")
        return n

    def attributes(self):
        out = []
        for _ in range(self.list(0x0C, "attributes")):
            name = self.name()
            typ, n = self.type(name), self.count()
            out.append((name, typ, n, self.padded(n * SIZES[typ])))
        return out


def _named(attribute, ancestors):
    """A global attribute as it enters the digest: the random identifiers by name (above), all others as they are"""
    name, typ, _, data = attribute
    if name == "file_id" and typ == 2 and RANDOM_ID.fullmatch(data):
        return name, typ, len(data), b"<random>"
    if name == "parent_id" and typ == 2:
        lines = data.split(b"\n")
        lines = [b"<" + ancestors[x.decode()].encode() + b">" if RANDOM_ID.fullmatch(x) and x.decode() in ancestors else x for x in lines]
        return name, typ, len(data), b"\n".join(lines)
    return attribute


def _attributes(items):
    return [[name, typ, n, data.hex()] for name, typ, n, data in items]


def header(path):
    with open(path, "rb") as file:
        return _Header(file, path)


def random_id(path):
    """The file_id of a NetCDF file, or None"""
    with open(path, "rb") as file:
        found = [data for name, typ, _, data in _Header(file, path).atts if name == "file_id" and typ == 2]
    return found[0].decode("latin-1") if found and RANDOM_ID.fullmatch(found[0]) else None


def records(path):
    """The number of records in the header"""
    with open(path, "rb") as file:
        return _Header(file, path).numrecs


def times(path):
    """The records of the variable xtime as text, None without one"""
    with open(path, "rb") as file:
        h = _Header(file, path)
        found = [v for v in h.vars if v[0] == "xtime"]
        if not found:
            return None
        _, dimids, _, typ, begin = found[0]
        if typ != 2 or len(dimids) != 2 or h.dims[dimids[0]][1]:
            raise Bad(f"{path}: xtime is no text by record")
        step, records = 0, [v for v in h.vars if v[1] and not h.dims[v[1][0]][1]]
        for _, dims, _, kind, _ in records:
            n = SIZES[kind]
            for d in dims[1:]:
                n *= h.dims[d][1]
            step += n if len(records) == 1 else n + -n % 4
        out = []
        for r in range(h.numrecs):
            file.seek(begin + r * step)
            out.append(h.take(h.dims[dimids[1]][1]).decode("latin-1").strip(" \0"))
    return out


def _signature(file):
    s = os.fstat(file.fileno())
    return s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns


def netcdf(path, ancestors=None):
    with open(path, "rb") as file:
        before = _signature(file)
        h = _Header(file, path)
        unlimited = [i for i, (_, n) in enumerate(h.dims) if n == 0]
        if len(unlimited) > 1:
            raise Bad(f"{path}: {len(unlimited)} unlimited dimensions")
        for names in ([n for n, _ in h.dims], [v[0] for v in h.vars], [a[0] for a in h.atts]):
            if len(names) != len(set(names)):
                raise Bad(f"{path}: a name is there twice")
        if not h.vars:
            raise Bad(f"{path}: no variable")
        layout = []
        for name, dimids, atts, typ, begin in h.vars:
            if any(d >= len(h.dims) or d in unlimited and i for i, d in enumerate(dimids)):
                raise Bad(f"{path}: {name} has impossible dimensions")
            record = bool(dimids) and dimids[0] in unlimited
            length = SIZES[typ]
            for d in dimids[1 if record else 0:]:
                length *= h.dims[d][1]
            layout.append((record, length, begin))
        records = [length for record, length, _ in layout if record]
        step = records[0] if len(records) == 1 else sum(n + -n % 4 for n in records)
        if records and not h.numrecs:
            raise Bad(f"{path}: no record")
        end = max([h.end] + [begin + (h.numrecs - 1) * step * record + length for record, length, begin in layout])
        if before[2] < end:
            raise Bad(f"{path}: {before[2]} bytes, but its header places data up to {end} (truncated)")
        variables = []
        for (name, dimids, atts, typ, _), (record, length, begin) in zip(h.vars, layout, strict=True):
            if begin < h.end:
                raise Bad(f"{path}: {name} begins inside the header")
            whole, parts = hashlib.sha256(), []
            for r in range(h.numrecs if record else 1):
                file.seek(begin + r * step)
                one, left = hashlib.sha256(), length
                while left:
                    data = file.read(min(left, BLOCK))
                    if not data:
                        raise Bad(f"{path}: {name} ends early")
                    one.update(data)
                    whole.update(data)
                    left -= len(data)
                parts.append([r if record else None, length, one.hexdigest()])
            entry = {"name": name, "type": typ, "dimids": dimids, "shape": [h.numrecs if d in unlimited else h.dims[d][1] for d in dimids],
                     "attributes": _attributes(atts), "records": parts, "values_sha256": whole.hexdigest()}
            entry["sha256"] = seal("variable", entry)
            variables.append(entry)
        if _signature(file) != before or _signature(file)[:2] != (os.stat(path).st_dev, os.stat(path).st_ino):
            raise Bad(f"{path}: was written while it was read")
    entry = {"kind": "netcdf", "format": f"CDF-{h.version}", "numrecs": h.numrecs,
             "dimensions": [[name, n, i in unlimited] for i, (name, n) in enumerate(h.dims)],
             "attributes": _attributes([_named(a, ancestors or {}) for a in h.atts]),
             "variables": variables}
    entry["sha256"] = seal("file", entry)
    return entry


def plain(path):
    with open(path, "rb") as file:
        before = _signature(file)
        digest = hashlib.file_digest(file, "sha256").hexdigest()
        if _signature(file) != before:
            raise Bad(f"{path}: was written while it was read")
    entry = {"kind": "bytes", "size": before[2], "content_sha256": digest}
    entry["sha256"] = seal("file", entry)
    return entry


def entry(path, ancestors=None):
    return netcdf(path, ancestors) if str(path).endswith(".nc") else plain(path)


def manifest(case, precision, ranks, files):
    """files: [(phase, name, entry)] in the order of the run's phases, the names of a phase sorted"""
    listed = [{"phase": phase, "path": name, **item} for phase, name, item in files]
    keys = [(f["phase"], f["path"]) for f in listed]
    if len(keys) != len(set(keys)):
        raise Bad("a file is listed twice")
    net = [f for f in listed if f["kind"] == "netcdf"]
    if not net:
        raise Bad("no NetCDF file: an empty manifest is no reference")
    out = {"schema": SCHEMA, "case": case, "precision": precision, "ranks": ranks, "files": listed,
           "counts": {"netcdf": len(net), "other": len(listed) - len(net), "variables": sum(len(f["variables"]) for f in net),
                      "records": sum(len(v["records"]) for f in net for v in f["variables"])}}
    out["sha256"] = seal("manifest", out)
    return out


def check(m):
    """Raises Bad unless every hash of the manifest is the one of what it holds, and the counts are its own."""
    try:
        if m["schema"] != SCHEMA:
            raise Bad(f"schema {m['schema']!r}")
        files = []
        for f in m["files"]:
            item = {k: v for k, v in f.items() if k not in ("phase", "path")}
            for v in item.get("variables", ()):
                if v["sha256"] != seal("variable", v) or not v["records"]:
                    raise Bad(f"{f['phase']}/{f['path']} {v['name']}: the hash is not that of the entry")
            if item["sha256"] != seal("file", item):
                raise Bad(f"{f['phase']}/{f['path']}: the hash is not that of the entry")
            files.append((f["phase"], f["path"], item))
        again = manifest(m["case"], m["precision"], m["ranks"], files)
    except (KeyError, TypeError, IndexError) as error:
        raise Bad(f"incomplete manifest: {error!r}") from error
    if again != m:
        raise Bad("the counts or the hash of the manifest are not its own")
    return m


def _variable(x, y):
    """What differs between two entries of one variable"""
    out = [key for key in ("type", "dimids", "shape", "attributes") if x[key] != y[key]]
    a, b = x["records"], y["records"]
    if len(a) != len(b):
        out.append(f"{len(a)} records | {len(b)}")
    wrong = [r[0] for r, s in zip(a, b) if r != s]
    if wrong:
        out.append("values" if wrong == [None] else f"values of record {wrong[0]}" + (f" and {len(wrong) - 1} more" if len(wrong) > 1 else ""))
    return out or ["hash"]


def compare(expected, actual, phases=None):
    """Every difference of two manifests, one line each; none only if they are equal. phases: only these (of both), at least one file."""
    check(expected), check(actual)
    out = [f"{key} {expected[key]!r} | {actual[key]!r}" for key in ("case", "precision", "ranks") if expected[key] != actual[key]]
    a, b = ([f for f in m["files"] if phases is None or f["phase"] in phases] for m in (expected, actual))
    if not any(f["kind"] == "netcdf" for f in a):
        return out + ["nothing to compare"]
    left, right = ({(f["phase"], f["path"]): f for f in files} for files in (a, b))
    for key in left:
        name = "/".join(key)
        if key not in right:
            out.append(f"{name}: missing")
            continue
        x, y = left[key], right[key]
        if x == y:
            continue
        lines = []
        if x["kind"] != "netcdf" or y["kind"] != "netcdf":
            lines.append(f"{name}: bytes")
        else:
            for part in ("format", "numrecs", "dimensions"):
                if x[part] != y[part]:
                    lines.append(f"{name}: {part} {x[part]} | {y[part]}")
            if x["attributes"] != y["attributes"]:
                p, q = ({i[0]: i for i in z["attributes"]} for z in (x, y))
                lines.append(f"{name}: global attributes {sorted(k for k in p.keys() | q.keys() if p.get(k) != q.get(k)) or 'in another order'}")
            p, q = ({v["name"]: v for v in z["variables"]} for z in (x, y))
            lines += [f"{name}: {v} missing" for v in p if v not in q] + [f"{name}: {v} not in the reference" for v in q if v not in p]
            if p.keys() == q.keys() and list(p) != list(q):
                lines.append(f"{name}: the order of the variables")
            lines += [f"{name}: {v}: {', '.join(_variable(p[v], q[v]))}" for v in p if v in q and p[v] != q[v]]
        out += lines or [f"{name}: hash"]
    out += [f"{'/'.join(key)}: not in the reference" for key in right if key not in left]
    if not out and (a != b or phases is None and expected["sha256"] != actual["sha256"]):
        out.append("the order of the files or the hash of the manifest")
    return out


def load(path):
    data = Path(path).read_bytes()
    return json.loads(gzip.decompress(data) if str(path).endswith(".gz") else data)


def save(path, value):
    """Whole or not at all; a .gz without a time, so that equal manifests are equal files"""
    data = canonical(value)
    part = Path(f"{path}.part")
    part.write_bytes(gzip.compress(data, 9, mtime=0) if str(path).endswith(".gz") else data)
    part.replace(path)


def main(argv):
    if len(argv) >= 2 and argv[0] == "file":
        print(json.dumps(entry(argv[1], dict(x.split("=", 1) for x in argv[2:])), indent=1))
        return 0
    if len(argv) == 3 and argv[0] == "compare":
        found = compare(load(argv[1]), load(argv[2]))
        print(*(found or ["SAME"]), sep="\n")
        return 1 if found else 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except (Bad, OSError, ValueError) as error:
        sys.exit(f"digest.py: {error}")
