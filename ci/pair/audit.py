# SPDX-License-Identifier: GPL-3.0-or-later
"""A second reader of the digests and of the files they describe. It calls nothing of digest.py: a mistake of the writer does not confirm itself."""
import hashlib
import json
import math
import re


WIDTH = (0, 1, 1, 2, 4, 4, 8, 1, 2, 4, 8, 8)


def check_hash(kind, item):
    body = dict(item)
    value = body.pop("sha256")
    h = hashlib.sha256((kind + "\0").encode())
    h.update(json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode())
    if h.hexdigest() != value:
        raise ValueError(f"wrong {kind} hash")


def manifest(data):
    if data["schema"] != "cppmpas-mpas-digest/1":
        raise ValueError("unknown schema")
    counts = dict(netcdf=0, other=0, variables=0, records=0)
    seen = set()
    for entry in data["files"]:
        file = dict(entry)
        key = file.pop("phase"), file.pop("path")
        if key in seen:
            raise ValueError("duplicate file")
        seen.add(key)
        check_hash("file", file)
        if file["kind"] == "bytes":
            counts["other"] += 1
            continue
        if file["kind"] != "netcdf" or not file["variables"]:
            raise ValueError("bad file")
        counts["netcdf"] += 1
        for field in file["variables"]:
            check_hash("variable", field)
            counts["variables"] += 1
            dims = [file["dimensions"][i] for i in field["dimids"]]
            shape = [file["numrecs"] if unlimited else n for _, n, unlimited in dims]
            if shape != field["shape"]:
                raise ValueError("wrong shape")
            timed = bool(dims and dims[0][2])
            length = WIDTH[field["type"]] * math.prod(shape[int(timed):])
            records = field["records"]
            if not records or len(records) != (file["numrecs"] if timed else 1):
                raise ValueError("missing record")
            for i, (number, size, value) in enumerate(records):
                if number != (i if timed else None) or size != length or not re.fullmatch("[0-9a-f]{64}", value):
                    raise ValueError("bad record")
                counts["records"] += 1
    if not counts["netcdf"] or counts != data["counts"]:
        raise ValueError("wrong counts")
    check_hash("manifest", data)


def identifier(path):
    """Read just the global file_id from the input header."""
    with path.open("rb") as f:
        magic = f.read(4)
        if magic not in (b"CDF\1", b"CDF\2", b"CDF\5"):
            raise ValueError(f"{path}: bad input header")
        width = 8 if magic[-1] == 5 else 4

        def count(n=width):
            raw = f.read(n)
            if len(raw) != n:
                raise ValueError(f"{path}: short header")
            return int.from_bytes(raw, "big")

        def raw(n):
            return f.read((n + 3) & ~3)[:n]

        count()
        count(4)
        for _ in range(count()):
            raw(count())
            count()
        count(4)
        for _ in range(count()):
            key, kind = raw(count()), count(4)
            value = raw(count() * WIDTH[kind])
            if key == b"file_id" and kind == 2 and re.fullmatch(b"[a-z0-9]{10}", value):
                return value.decode()


def parents(root, plan):
    files = {"init": plan["init_file"], "static": plan.get("static_file"),
             "forecast": (plan.get("restart_run") or {}).get("input_restart")}
    if plan.get("iau"):
        files["iau"] = files["init"]
    result = {}
    for phase, name in files.items():
        if name and (path := root / phase / name).is_file() and not path.is_symlink():
            if key := identifier(path):
                if key in result:
                    raise ValueError("repeated file_id")
                result[key] = path.relative_to(root).as_posix()
    return result


def file_values(path, entry, ancestors):
    """Walk the file in the order prescribed by the manifest. Check raw header lengths and records."""
    with path.open("rb") as f:
        if entry["kind"] == "bytes":
            if path.stat().st_size != entry["size"] or hashlib.file_digest(f, "sha256").hexdigest() != entry["content_sha256"]:
                yield "bytes"
            return
        version = int(entry["format"].split("-")[1])
        width = 8 if version == 5 else 4

        def take(n):
            data = f.read(n)
            if len(data) != n:
                raise ValueError("short file")
            return data

        def number(n=width):
            return int.from_bytes(take(n), "big")

        def require(ok, message):
            if not ok:
                raise ValueError(message)

        def block(size):
            return take((size + 3) // 4 * 4)[:size]

        def name(expected):
            require(block(number()) == expected.encode(), f"expected {expected}")

        def group(tag, items):
            code, count = number(4), number()
            require(count == len(items) and (code == tag or not code and not count), "header list")

        def attributes(items, global_scope=False):
            group(12, items)
            for key, kind, count, value in items:
                name(key)
                require((number(4), number()) == (kind, count), key)
                raw = block(count * WIDTH[kind])
                if global_scope and kind == 2:
                    if key == "file_id" and re.fullmatch(b"[a-z0-9]{10}", raw):
                        raw = b"<random>"
                    if key == "parent_id":
                        for fid, source in ancestors.items():
                            raw = re.sub(b"(?m)^" + fid.encode() + b"$", b"<" + source.encode() + b">", raw)
                require(raw.hex() == value, f"attribute {key}")

        require(take(4) == b"CDF" + bytes([version]), "format")
        n = number()
        require(n == entry["numrecs"], f"numrecs {entry['numrecs']} | {n}")
        group(10, entry["dimensions"])
        for key, size, unlimited in entry["dimensions"]:
            name(key)
            require(number() == (0 if unlimited else size), f"dimension {key}")
        attributes(entry["attributes"], True)
        group(11, entry["variables"])
        offsets, sizes = [], []
        for v in entry["variables"]:
            name(v["name"])
            require([number() for _ in range(number())] == v["dimids"], "dimension order")
            attributes(v["attributes"])
            require(number(4) == v["type"], "variable type")
            number()  # vsize: CDF-2 cuts it at 4 GiB, so the step between records comes from the shapes
            if v["records"][0][0] is not None:
                sizes.append((v["records"][0][1] + 3) & ~3)
            offsets.append(number(4 if version == 1 else 8))
        require(min(offsets) >= f.tell(), "data inside header")
        for offset, v in zip(offsets, entry["variables"]):
            whole = hashlib.sha256()
            for i, length, expected in v["records"]:
                step = sum(sizes) if len(sizes) > 1 else length
                f.seek(offset + (i or 0) * step)
                part = hashlib.sha256()
                while length:
                    raw = take(min(length, 4 * 1024**2))
                    whole.update(raw)
                    part.update(raw)
                    length -= len(raw)
                if part.hexdigest() != expected:
                    yield f"{v['name']}: values" + ("" if i is None else f" of record {i}")
                    break
            else:
                require(whole.hexdigest() == v["values_sha256"], f"{v['name']}: value hash")


def compare(data, phase, files, ancestors):
    entries = {f["path"]: f for f in data["files"] if f["phase"] == phase}
    lines = [f"{phase}/{name}: missing" for name in entries.keys() - files.keys()]
    lines += [f"{phase}/{name}: not in the reference" for name in files.keys() - entries.keys()]
    for name in entries.keys() & files.keys():
        try:
            lines.extend(f"{phase}/{name}: {line}" for line in file_values(files[name], entries[name], ancestors))
        except ValueError as e:
            lines.append(f"{phase}/{name}: {e}")
    return lines
