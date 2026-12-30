#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""ci/pair on made-up files, without MPAS or CPPMPAS: python3 ci/pair/test_pair.py (needs netCDF4). Above all the ways of saying SAME wrongly."""
import atexit
import base64
import contextlib
import copy
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import stat
import struct
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import unittest
from unittest import mock
import zlib

import netCDF4 as nc
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import accept
import cases
import digest
import inventory
import nc_same
import pair
import box
import plan as planner
import port
import registry

NAMELIST = """&nhyd_model
    config_dt = 720.0
    config_start_time = '{start}'
    config_run_duration = '{length}'
/
&restart
    config_do_restart = {restart}
/
&physics
    config_physics_suite = 'mesoscale_reference'
/
"""
STREAMS = """<streams>
<immutable_stream name="input" type="input" filename_template="x.init.nc" input_interval="initial_only" />
<immutable_stream name="restart" type="input;output" filename_template="restart.$Y-$M-$D_$h.$m.$s.nc" input_interval="initial_only" output_interval="{restart}" />
<stream name="output" type="output" filename_template="history.$Y-$M-$D_$h.$m.$s.nc" output_interval="00:24:00">
 <file name="stream_list.output"/></stream>
<stream name="diagnostics" type="output" filename_template="diag.nc" filename_interval="none" output_interval="00:12:00">
 <var name="xtime"/><var name="qv"/></stream>
<immutable_stream name="da_state" type="input;output" filename_template="mpasout.$Y.nc" packages="jedi_da" input_interval="initial_only" output_interval="0_06:00:00" />
</streams>
"""
if "PAIR_TEST_CACHE" not in os.environ:  # the stand-in processes inherit it
    os.environ["PAIR_TEST_CACHE"] = tempfile.mkdtemp(prefix="pair-test-")
    atexit.register(shutil.rmtree, os.environ["PAIR_TEST_CACHE"], ignore_errors=True)
IDS = iter(f"{i:010d}" for i in range(os.getpid() * 1000 % 10 ** 9, 10 ** 10))


def write(path, times, parent, change=None, fid=None, order=("theta", "qv"), dtype="f8", first="xtime"):
    """A file as MPAS writes it: two record variables, a fixed one, attributes"""
    with nc.Dataset(path, "w", format="NETCDF3_64BIT_DATA") as data:
        data.setncattr("on_a_sphere", "YES")
        data.setncattr("parent_id", parent)
        data.setncattr("file_id", fid or next(IDS))
        for name, n in (("Time", None), ("StrLen", 64), ("nCells", 5), ("nVert", 5)):
            data.createDimension(name, n)
        data.createVariable("xtime", "S1", ("Time", "StrLen"))
        data.createVariable("area", "f4", ("nCells",))[:] = [0.0, -0.0, 1.5, 2.0, 3.0]
        for name in order:
            data.createVariable(name, dtype, ("Time", "nCells", "nVert")).setncattr("units", "K")
        for r, when in enumerate(times):
            data["xtime"][r] = np.frombuffer(when.ljust(64).encode(), "S1")
            for i, name in enumerate(order):
                data[name][r] = np.arange(25.0).reshape(5, 5) + r + i
        if change:
            change(data)


SIZES = {"nCells": 5, "nEdges": 9, "nVertices": 6, "maxEdges": 3, "maxEdges2": 6, "vertexDegree": 3, "nVertLevels": 5}


def size(name, table=registry.load()):
    rule = table["dims"].get(name) or str(SIZES.get(name, ""))
    if rule.startswith("namelist:"):
        rule = table["options"][rule[9:]]["default"]
    return sum(int(x) if x.isdigit() else size(x) for x in rule.split("+"))


def write_stream(path, times, parent, fields, without=(), restart=False):
    """A file with the header that MPAS gives a stream with these fields (registry.py). Every file has an identifier of its own; the rest is made once"""
    key = hashlib.sha256(repr((times, len(parent), sorted(fields), without, restart)).encode()).hexdigest()
    cache, marks = Path(os.environ["PAIR_TEST_CACHE"]) / key, (b"#" * len(parent), b"@" * 10)
    if not cache.is_file():
        draft = cache.with_suffix(f".{os.getpid()}")
        make_stream(draft, times, marks[0].decode(), fields, without, marks[1].decode(), restart)
        draft.rename(cache)
    data = cache.read_bytes()
    for mark, value in zip(marks, (parent.encode(), next(IDS).encode()), strict=True):
        if data.count(mark) != 1:
            raise ValueError("the cached file cannot be marked")
        data = data.replace(mark, value)
    Path(path).write_bytes(data)


def make_stream(path, times, parent, fields, without, file_id, restart):
    table = registry.load()
    with nc.Dataset(path, "w", format="NETCDF3_64BIT_DATA", diskless=True, persist=True) as data:
        globals_ = dict(model_name="mpas", core_name="atmosphere", version="8.4.2", git_version="v8.4.2", source="MPAS",
                        Conventions="MPAS", history="mpirun -n 1 ./atmosphere_model", parent_id=parent, file_id=file_id,
                        mesh_spec="1.1", on_a_sphere="YES", is_periodic="NO", sphere_radius=6371220., x_period=0., y_period=0.)
        for name in sorted(registry.GLOBAL):
            data.setncattr(name, globals_[name])
        values = dict(config_dt="720", config_start_time="2026-10-12_00:24:00" if restart else "2026-10-12_00:00:00",
                      config_run_duration="00:24:00" if restart else "00:48:00", config_do_restart=str(restart),
                      config_physics_suite="mesoscale_reference", config_convection_scheme="cu_ntiedtke", config_gwdo_scheme="bl_ysu_gwdo",
                      config_lsm_scheme="sf_noah", config_microp_scheme="mp_wsm6", config_pbl_scheme="bl_ysu", config_radt_cld_scheme="cld_fraction",
                      config_radt_lw_scheme="rrtmg_lw", config_radt_sw_scheme="rrtmg_sw", config_sfclayer_scheme="sf_monin_obukhov_rev")
        for name, spec in table["options"].items():
            value = values.get(name, spec["default"].strip("'"))
            convert = {"logical": lambda x: "YES" if x.lower() == "true" else "NO", "integer": np.int32,
                       "real": lambda x: np.float64(x.lower().replace("d", "e")), "character": str}
            data.setncattr(name, convert[spec["type"]](value))
        used = {d for f in fields.values() for d in f["dims"] + ["StrLen"] * (f["type"] == "text")}
        for name in sorted(used):
            data.createDimension(name, None if name == "Time" else 64 if name == "StrLen" else size(name))
        data.set_fill_off()
        made = []
        for name, f in fields.items():
            if name in without:
                continue
            dims = ["Time"] * ("Time" in f["dims"]) + [d for d in f["dims"][::-1] if d != "Time"] + ["StrLen"] * (f["type"] == "text")
            var = data.createVariable(name, {"text": "S1", "integer": "i4"}.get(f["type"], "f8"), dims)
            for key, text in f["texts"].items():
                var.setncattr(key, text)
            if name == "Time":
                var.setncattr("units", "seconds since 2026-10-12 00:00:00")
            made.append((name, f, var))
        for name, f, var in made:
            if name == "xtime":
                for i, when in enumerate(times):
                    var[i] = np.frombuffer(when.ljust(64).encode(), "S1")
            elif f["type"] != "text":
                shape = [len(times) if d == "Time" else len(data.dimensions[d]) for d in var.dimensions]
                values = np.arange(np.prod(shape, dtype=int), dtype="f8").reshape(shape) % 97
                if "Time" in f["dims"] or shape:
                    var[...] = values
                else:
                    var[...] = 1


def clean(path, ancestors=None):
    return digest.entry(path, ancestors)


class Digest(unittest.TestCase):
    def setUp(self):
        held = tempfile.TemporaryDirectory()
        self.addCleanup(held.cleanup)
        self.path = Path(held.name)

    def manifest(self, path, name="a.nc", ancestors=None):
        return digest.manifest("T", "dbl", 1, [("forecast", name, clean(path, ancestors))])

    def differ(self, change=None, **kwargs):
        """The lines of digest.compare for a file with this change, and what the direct comparison says"""
        a, b = self.path / "a.nc", self.path / "b.nc"
        times = ["2026-10-12_00:00:00", "2026-10-12_00:12:00", "2026-10-12_00:24:00"]
        write(a, times, "p\n")
        write(b, kwargs.pop("times", times), kwargs.pop("parent", "p\n"), change, **kwargs)
        return digest.compare(self.manifest(a), self.manifest(b)), list(nc_same.compare(a, b))

    def test_same(self):
        self.assertEqual(self.differ(), ([], []))

    def test_vectors(self):
        """The same bytes have the same digests in both repositories (vectors.json, made once)"""
        vectors = json.loads((HERE / "vectors.json").read_text())
        path = self.path / "v.nc"
        for name, item in vectors.items():
            path.write_bytes(bytes.fromhex(item["file"]))
            self.assertEqual(clean(path, item["ancestors"])["sha256"], item["sha256"], name)
        self.assertEqual({bytes.fromhex(i["file"])[3] for i in vectors.values()}, {1, 2, 5})

    def test_values(self):
        """The last bit of the last value of the last record, -0.0, a NaN's payload: record and variable are named, by both comparisons"""
        def last(data):
            raw = bytearray(np.asarray(data["qv"][2, 4, 4]).tobytes())
            raw[0] ^= 1
            data["qv"][2, 4, 4] = np.frombuffer(bytes(raw), "f8")[0]

        lines, direct = self.differ(last)
        self.assertEqual(lines, ["forecast/a.nc: qv: values of record 2"])
        self.assertEqual(len(direct), 1)
        found = port.detail(self.path / "a.nc", self.path / "b.nc")
        self.assertEqual(len(found), 1)
        self.assertIn("qv[2, 4, 4]: MPAS np.float64(27.0)", found[0])
        self.assertIn("1 of 25 values of this record", found[0])
        lines, direct = self.differ(lambda d: d["area"].__setitem__(0, -0.0))
        self.assertEqual(lines, ["forecast/a.nc: area: values"])
        self.assertTrue(direct)
        quiet, payload = (np.frombuffer(struct.pack("<Q", bits), "f8")[0] for bits in (0x7FF8000000000000, 0x7FF8000000000001))
        a, b = self.path / "a.nc", self.path / "b.nc"
        write(a, ["t"], "p", lambda d: d["qv"].__setitem__((0, 0, 0), quiet))
        write(b, ["t"], "p", lambda d: d["qv"].__setitem__((0, 0, 0), payload))
        self.assertTrue(digest.compare(self.manifest(a), self.manifest(b)))

    def test_layout(self):
        times = ["2026-10-12_00:00:00", "2026-10-12_00:12:00", "2026-10-12_00:24:00"]
        for text, kwargs in (("numrecs 3 | 2", {"times": times[:2]}), ("type", {"dtype": "f4"}), ("order of the variables", {"order": ("qv", "theta")}),
                             ("values of record 0", {"times": [times[1], times[0], times[2]]}), ("global attributes ['parent_id']", {"parent": "q\n"}),
                             ("global attributes ['x']", {"change": lambda d: d.setncattr("x", 1)}), ("qv: attributes", {"change": lambda d: d["qv"].setncattr("units", "k")}),
                             ("global attributes ['file_id']", {"fid": "not random"}), ("more missing", None)):
            if kwargs is None:
                continue
            lines, direct = self.differ(**kwargs) if text != "global attributes ['file_id']" else (self.differ_id(), [1])
            self.assertTrue(any(text in line for line in lines), (text, lines))
            self.assertTrue(direct or text.startswith("order"), text)
        a, b = self.path / "a.nc", self.path / "b.nc"
        write(a, times, "p"), write(b, times, "p")
        raw = b.read_bytes()  # two dimensions of one size, exchanged in the header
        first = raw.index(b"nCells")
        b.write_bytes(raw[:first] + b"nCellz" + raw[first + 6:])
        self.assertIn("dimensions", digest.compare(self.manifest(a), self.manifest(b))[0])

    def differ_id(self):
        a, b = self.path / "a.nc", self.path / "b.nc"
        write(a, ["t"], "p"), write(b, ["t"], "p", fid="not random")
        return digest.compare(self.manifest(a), self.manifest(b))

    def test_unfinished(self):
        """A file that is not complete has no digest"""
        path = self.path / "a.nc"
        write(path, ["t", "u"], "p")
        whole = path.read_bytes()
        for size in (len(whole) - 8, len(whole) // 2, 40, 0):
            path.write_bytes(whole[:size])
            with self.assertRaises(digest.Bad, msg=size):
                clean(path)
        path.write_bytes(whole[:-8])
        with self.assertRaisesRegex(digest.Bad, "truncated"):  # from the header, before a value is read
            clean(path)
        path.write_bytes(whole[:4] + b"\xff" * 8 + whole[12:])
        with self.assertRaisesRegex(digest.Bad, "unfinished"):
            clean(path)
        write(path, [], "p")
        with self.assertRaisesRegex(digest.Bad, "no record"):
            clean(path)
        write(path, ["t", "u"], "p")
        real = digest._signature
        calls = []
        with mock.patch.object(digest, "_signature", lambda f: (*real(f), len(calls), calls.append(1))[:5]):
            with self.assertRaisesRegex(digest.Bad, "while it was read"):
                clean(path)
        with nc.Dataset(path, "w") as data:  # netCDF-4
            data.createDimension("x", 1)
        with self.assertRaisesRegex(digest.Bad, "not a classic"):
            clean(path)

    def test_ancestors(self):
        """Random identifiers by name, only those of the trial's own files; another input is another digest"""
        a, b, c = (self.path / f"{n}.nc" for n in "abc")
        write(a, ["t"], "aaaaaaaaaa\nmesh000000\n"), write(b, ["t"], "bbbbbbbbbb\nmesh000000\n"), write(c, ["t"], "bbbbbbbbbb\nmesh000001\n")
        one, two = self.manifest(a, "a.nc", {"aaaaaaaaaa": "init/i.nc"}), self.manifest(b, "a.nc", {"bbbbbbbbbb": "init/i.nc"})
        self.assertEqual(digest.compare(one, two), [])
        for other in (self.manifest(b), self.manifest(b, "a.nc", {"bbbbbbbbbb": "forecast/r.nc"}), self.manifest(c, "a.nc", {"bbbbbbbbbb": "init/i.nc"})):
            self.assertEqual(digest.compare(one, other), ["forecast/a.nc: global attributes ['parent_id']"])

    def test_manifest(self):
        a = self.path / "a.nc"
        write(a, ["t"], "p")
        one = self.manifest(a)
        with self.assertRaisesRegex(digest.Bad, "empty"):
            digest.manifest("T", "dbl", 1, [])
        two = digest.manifest("T", "dbl", 1, [("forecast", "a.nc", clean(a)), ("forecast", "b.nc", clean(a))])
        self.assertEqual(digest.compare(two, one), ["forecast/b.nc: missing"])
        self.assertEqual(digest.compare(one, two), ["forecast/b.nc: not in the reference"])
        self.assertEqual(digest.compare(one, one, ["restart"]), ["nothing to compare"])
        self.assertTrue(digest.compare(one, digest.manifest("T", "sgl", 1, [("forecast", "a.nc", clean(a))])))
        for edit in (lambda m: m["files"].clear(), lambda m: m["files"][0]["variables"].pop(), lambda m: m["files"][0]["variables"][0]["records"].pop(),
                     lambda m: m["counts"].update(variables=9), lambda m: m.update(case="U"), lambda m: m.pop("sha256")):
            wrong = copy.deepcopy(one)
            edit(wrong)
            with self.assertRaises(digest.Bad):
                digest.compare(wrong, one)
            with self.assertRaises(digest.Bad):
                digest.compare(one, wrong)
        for name in ("m.json", "m.json.gz"):
            digest.save(self.path / name, one)
            self.assertEqual(digest.load(self.path / name), one)


class Inventory(unittest.TestCase):
    def test_expected(self):
        text = lambda **k: NAMELIST.format(**{"start": "2026-10-12_00:00:00", "length": "00:48:00", "restart": "false", **k})
        found = inventory.expected(text(), STREAMS.format(restart="00:24:00"))
        self.assertEqual({k: len(v) for k, v in found.items()}, {
            "history.2026-10-12_00.00.00.nc": 1, "history.2026-10-12_00.24.00.nc": 1, "history.2026-10-12_00.48.00.nc": 1, "diag.nc": 5,
            "restart.2026-10-12_00.24.00.nc": 1, "restart.2026-10-12_00.48.00.nc": 1})
        again = inventory.expected(text(start="2026-10-12_00:24:00", length="00:24:00", restart="true"), STREAMS.format(restart="none"))
        self.assertEqual({k: len(v) for k, v in again.items()}, {"history.2026-10-12_00.48.00.nc": 1, "diag.nc": 2})
        self.assertEqual(inventory.stamp(inventory.moment("0000-02-29_00:00:01")), "0000-02-29_00:00:01")
        self.assertEqual(inventory.stamp(inventory.moment("1869-02-28_00:00:00")), "1869-02-28_00:00:00")
        self.assertEqual(inventory.stamp(inventory.moment("2010-02-28_00:00:00")), "2010-02-28_00:00:00")
        good = STREAMS.format(restart="none")
        for old, new in (('output_interval="00:24:00"', 'output_interval="output:output_interval"'), ('output_interval="00:24:00"', 'output_interval="00:20:00"'),
                         ('name="output"', 'name="output" packages="what"'), ('name="output"', 'name="output" clobber_mode="append"'),
                         ('name="output"', 'name="output" reference_time="2026-10-12_00:00:00"')):
            with self.assertRaises(inventory.Unknown, msg=new):
                inventory.expected(text(), good.replace(old, new, 1))

    def test_problems(self):
        files = {"a.nc": ["t", "u"], "b.nc": ["t"]}
        self.assertEqual(inventory.problems(files, {"a.nc": 2, "b.nc": 1}, {"a.nc": ["t", "u"], "b.nc": None}), [])
        for found, times in (({"a.nc": 2}, {}), ({"a.nc": 1, "b.nc": 1}, {}), ({"a.nc": 2, "b.nc": 1, "c.nc": 1}, {}), ({"a.nc": 2, "b.nc": 1}, {"a.nc": ["u", "t"]})):
            self.assertEqual(len(inventory.problems(files, found, times)), 1, found)


class Registry(unittest.TestCase):
    """headers.json: the headers of files that MPAS wrote (published references: RG642, RGCP642, RGNMP, RGUGWP), with the texts of their runs"""

    def setUp(self):
        held = tempfile.TemporaryDirectory()
        self.addCleanup(held.cleanup)
        self.path = Path(held.name)

    def header(self, text, change=lambda b: b):
        path = self.path / "h.nc"
        path.write_bytes(change(zlib.decompress(base64.b85decode(text))))
        return digest.header(path)

    def test_real_files(self):
        kinds = set()
        for run, item in json.loads((HERE / "headers.json").read_text()).items():
            nml, start = inventory.options(item["texts"]["namelist.atmosphere"]), self.header(item["start"])
            for stream, (name, data) in item["files"].items():
                wanted = registry.contents(stream, nml, item["texts"]["streams.atmosphere"], item["texts"].__getitem__)
                check = lambda header, fields=wanted, real=item["real"]: registry.problems(header, fields, real, start, nml)
                self.assertEqual(check(self.header(data)), [], (run, name))
                kinds.add((stream, len(wanted)))
                last = sorted(wanted)[-1]
                self.assertEqual(len(check(self.header(data), {k: v for k, v in wanted.items() if k != last})) >= 1, True)
                self.assertIn(f"{last}2: missing, the stream holds it", check(self.header(data), {**wanted, last + "2": wanted[last]}))
                self.assertTrue(any(": type " in x for x in check(self.header(data), real=11 - item["real"])))
                self.assertTrue(any("units" in x or "attributes" in x for x in check(self.header(data, lambda b: b.replace(b"units", b"unitz", 1)))))
                self.assertTrue(any("global attributes missing" in x for x in check(self.header(data, lambda b: b.replace(b"config_dt", b"config_dx", 1)))))
                for change, text in ((lambda size: size + 1, "dimension nCells = "), (None, "dimension nCells is neither")):
                    other = self.header(item["start"])
                    other.dims = [(n, change(s) if n == "nCells" else s) for n, s in other.dims if change or n != "nCells"]
                    self.assertTrue(any(text in x for x in registry.problems(self.header(data), wanted, item["real"], other, nml)))
        self.assertEqual({k for k, _ in kinds}, {"output", "restart", "diagnostics", "bisection"})
        self.assertEqual(len({n for k, n in kinds if k == "restart"}), 3)  # suites and Noah-MP have other checkpoints

    def test_unknown(self):
        item = json.loads((HERE / "headers.json").read_text())["mpas842-sgl-rg642-001/forecast"]
        nml, streams = inventory.options(item["texts"]["namelist.atmosphere"]), item["texts"]["streams.atmosphere"]
        for stream, read, options in (("none", None, {}), ("output", lambda name: "theta\nnot_there\n", {}), ("output", lambda name: "", {}),
                                      ("output", lambda name: "theta", {"config_physics_suite": "other"})):
            with self.assertRaises(registry.Unknown):
                registry.contents(stream, {**nml, **options}, streams, read)


class Ending(unittest.TestCase):
    def test_direct(self):
        """Faults that a second check would find too: each by its own check"""
        with tempfile.TemporaryDirectory() as held:
            a, b = Path(held) / "a", Path(held) / "b"
            for path in (a, b):
                path.write_text("x")
            self.assertEqual(port.compare_files("p", {"t": a}, {"t": b, "u": b}, None)[0], ["p/u: not in the reference", "p: no NetCDF file was compared"])
            self.assertEqual(port.compare_files("p", {"t": a, "u": a}, {"t": b}, None)[0], ["p/u: missing", "p: no NetCDF file was compared"])
            plan = {"restart_timestamp_file": "restart_timestamp"}
            self.assertEqual(port.check_inventory({"other.txt": a}, {}, plan, "p", STREAMS.format(restart="none")), ["p/unexpected files ['other.txt']"])

    def test_ending(self):
        with tempfile.TemporaryDirectory() as held:
            end, log = Path(held) / "result", Path(held) / "log"
            log.write_text("ERROR: this has no verified port\n")
            good = "complete steps 12 end 2026-10-12_02:24:00\n"
            for status, said, verdict in ((0, good, None), (1, "refused x\n", "REFUSED"), (1, "refused x", "CRASH"), (1, "refused x\n" * 2, "CRASH"), (None, good, "TIMEOUT"), (1, None, "CRASH"), (0, None, "CRASH"), (0, "", "CRASH"),
                                          (1, good, "CRASH"), (0, "refused x\n", "CRASH"), (0, good[:-1], "CRASH"), (0, good * 2, "CRASH"), (1, "failed no verified port\n", "CRASH"),
                                          (0, good.replace("12 end", "11 end"), "CRASH"), (0, good.replace("02:24", "02:12"), "CRASH"), (0, "complete\n", "CRASH")):
                end.unlink(missing_ok=True)
                if said is not None:
                    end.write_text(said)
                found = port.ending(status, end, log, (12, "2026-10-12_02:24:00"))
                self.assertEqual(found and found[0], verdict, (status, said))
        self.assertEqual(inventory.steps(NAMELIST.format(start="2026-10-12_23:30:00", length="00:50:00", restart="false")), (5, "2026-10-13_00:30:00"))


class Box(unittest.TestCase):
    def test_command(self):
        """No request can mount what lies outside the work directory, or an output directory that is not empty"""
        with tempfile.TemporaryDirectory() as held:
            work = Path(held) / "work"
            for name in ("run", "out", "end", "kit"):
                (work / name).mkdir(parents=True)
            for name in ("a.nc", "lib.so"):
                (work / name).write_text("x")
            (Path(held) / "secret").write_text("x")
            (work / "way").symlink_to("../secret")
            spec = {"run": "/work/run", "out": "/work/out", "end": "/work/end", "preload": "/work/lib.so", "inputs": {"x.nc": "/work/a.nc"}, "env": {"A": "b"}, "command": ["c"]}
            line = box.command(spec, work, work / "kit", "image", ["--memory", "1"], "n")
            self.assertEqual(line[-2:], ["image", "c"])
            self.assertIn(f"{work}/a.nc:/port/run/x.nc:ro", line)
            self.assertEqual(line[line.index("--network") + 1], "none")
            for change in ({"run": "/etc"}, {"inputs": {"x.nc": "/work/../secret"}}, {"inputs": {"x.nc": "/work/way"}}, {"inputs": {"../out/x": "/work/a.nc"}}, {"inputs": {"x": "/work/run"}}):
                with self.assertRaises(box.Error, msg=change):
                    box.command({**spec, **change}, work, work / "kit", "image", [], "n")
            (work / "out" / "old").write_text("x")
            with self.assertRaisesRegex(box.Error, "not empty"):
                box.command(spec, work, work / "kit", "image", [], "n")


# In place of gh: a run that ended well, whose artifacts are the directory ARTIFACTS (none: the download fails); releases are files below RELEASES
GH = """#!/usr/bin/env bash
case "$1 $2" in
"run list") echo 7 ;;
"run view") echo "completed success completed" ;;
"run download") [[ -d "$ARTIFACTS" ]] || { echo "no artifact matches" >&2; exit 1; }; cp -r "$ARTIFACTS"/. "${@: -1}"; exit "${BROKEN:-0}" ;;
"release view") [[ -d "$RELEASES/$3" ]] && ls "$RELEASES/$3" ;;
"release create") mkdir "$RELEASES/$3" && for f in "${@:4}"; do [[ "$f" != --* ]] || break; cp "$f" "$RELEASES/$3/"; done ;;
esac
"""


class Scripts(unittest.TestCase):
    """submit.sh and `host.sh archive`, with stand-ins for gh, sudo and sleep"""

    def setUp(self):
        held = tempfile.TemporaryDirectory()
        self.addCleanup(held.cleanup)
        self.path = Path(held.name)
        for name, text in (("gh", GH), ("sudo", '#!/bin/sh\nexec "$@"\n'), ("sleep", "#!/bin/sh\n")):
            tool = self.path / "bin" / name
            tool.parent.mkdir(exist_ok=True)
            tool.write_text(text)
            tool.chmod(0o755)
        ci = self.path / "repo" / "ci"
        ci.mkdir(parents=True)
        for path in HERE.parent.iterdir():
            if path.name not in ("pair", "large", "__pycache__"):
                (ci / path.name).symlink_to(path)
        shutil.copytree(HERE, ci / "pair", ignore=shutil.ignore_patterns("__pycache__"))
        (ci / "large").mkdir()
        (ci / "large" / "submit.sh").write_text("")
        self.ci = ci
        (self.path / "releases").mkdir()
        self.env = {**os.environ, "PATH": f"{self.path}/bin:{os.environ['PATH']}", "RELEASES": str(self.path / "releases"), "ARTIFACTS": str(self.path / "artifacts"),
                    "PYTHONDONTWRITEBYTECODE": "1"}

    def test_submit(self):
        source = self.path / "source"
        source.mkdir()
        git = ["git", "-C", str(source), "-c", "user.name=x", "-c", "user.email=x@example.org"]
        subprocess.run([*git, "init", "-q"], check=True)
        subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "x"], check=True)
        subprocess.run([*git[:2], str(self.path / "repo"), *git[3:], "init", "-q"], check=True)
        subprocess.run([*git[:2], str(self.path / "repo"), *git[3:], "add", "ci/pair/differed.tsv"], check=True)
        subprocess.run([*git[:2], str(self.path / "repo"), *git[3:], "commit", "-qm", "test"], check=True)
        numbers = iter(range(99))

        def submit(**env):
            done = subprocess.run(["bash", str(self.ci / "pair" / "submit.sh"), "t", str(source), "HEAD", str(self.path / f"out{next(numbers)}"), "--vendor", "GenuineIntel",
                                   "--flavours", "double", "RGREML"], env={**self.env, **env}, capture_output=True, text=True, timeout=60)
            return done.returncode, done.stdout + done.stderr

        code, text = submit()
        self.assertNotEqual(code, 0)
        self.assertIn("no artifact matches", text)
        held = self.path / "artifacts" / "pair-dbl-intel-01"
        held.mkdir(parents=True)
        row = {"case": "RGREML", "verdict": "SAME", "precision": "dbl", "cpu": {"vendor_id": "GenuineIntel"}, "workflow": {"GITHUB_RUN_ID": "7"}}
        for change, good in (({}, False), ({"case": "RG"}, False), ({"workflow": {"GITHUB_RUN_ID": "8"}}, False), ({"verdict": "REFUSED"}, False),
                             ({"verdict": "DIFFERENT"}, False)):
            (held / "summary.json").write_text(json.dumps([{**row, **change}]))
            code, text = submit()
            self.assertEqual(code == 0, good, text)
            if not change:
                self.assertNotEqual(submit(BROKEN="1")[0], 0)
        self.assertIn("RGREML\tdbl\tGenuineIntel\t7\n", (self.ci / "pair" / "differed.tsv").read_text())
        (held / "summary.json").rename(held / "other.json")
        self.assertNotEqual(submit()[0], 0)

    def test_publish(self):
        """The archive's tag and sum go into the case's result; a tag that exists is never written over"""
        work = self.path / "repo" / ".ci-work"
        archive, result = work / "archive" / "RG", work / "result" / "RG" / "result.json"
        result.parent.mkdir(parents=True)

        def publish():
            archive.mkdir(parents=True, exist_ok=True)
            (archive / "SHA256SUMS").write_text("x")
            (archive / "provenance.json").write_text(json.dumps({"tag": "mpas842-dbl-rg-001"}))
            result.write_text('{"case": "RG"}')
            return subprocess.run(["bash", str(self.ci / "pair" / "host.sh"), "archive"], cwd=self.path / "repo", capture_output=True, text=True, timeout=60,
                                  env={**self.env, "ARCHIVE_NUMBER": "001", "FLAVOUR": "double", "GITHUB_REPOSITORY": "o/r", "GITHUB_SHA": "a" * 40, "GITHUB_RUN_ID": "1",
                                       "JOB_MINUTES": "60"})

        done = publish()
        self.assertEqual(done.returncode, 0, done.stderr)
        release = self.path / "releases" / "mpas842-dbl-rg-001"
        parts = b"".join(p.read_bytes() for p in sorted(release.glob("*.part*")))
        self.assertEqual(json.loads(result.read_text())["archive"], {"tag": release.name, "sha256": hashlib.sha256(parts).hexdigest()})
        self.assertNotEqual(publish().returncode, 0)
        self.assertNotIn("archive", json.loads(result.read_text()))


# In place of cppmpas: writes what the test's MPAS wrote, changed as MODE says
LIBM = "/lib/x86_64-linux-gnu/libm.so.6"  # a library that the loader does take, for the runs outside docker
STAND_IN = """#!{python}
import os, sys
if sys.argv[1:] == ["device"]:  # outside docker: the normal build
    print("precision " + os.environ.get("PRECISION", "float64") + "\\npending runs " + os.environ.get("RUNS", "closed")); sys.exit(0)
sys.path[:0] = [{here!r}, {ci!r}]
import test_pair
test_pair.stand_in(sys.argv)
"""


def model(run, out, parent, change=None, without=()):
    """What a run with the namelist and streams of `run` writes"""
    files = inventory.expected((run / "namelist.atmosphere").read_text(), (run / "streams.atmosphere").read_text())
    fields = port.contents(run, {}, "forecast")
    for name, times in files.items():
        write_stream(out / name, times, parent, fields[name], without if name == "diag.nc" else (), "config_do_restart = true" in (run / "namelist.atmosphere").read_text())
    if any(name.startswith("restart.") for name in files):
        (out / "restart_timestamp").write_text(" " + max(t for n, t in files.items() if n.startswith("restart."))[0] + "\n")
    if change:
        change(out)


def parent_of(path):
    with nc.Dataset(path) as data:
        return data.getncattr("file_id") + "\n" + data.getncattr("parent_id")


def say(text):
    with open(os.environ["CPPMPAS_RESULT"], "x") as file:
        file.write(text)


def stand_in(argv):
    mode, start, out = os.environ.get("MODE", ""), Path(argv[2]), Path(argv[3])
    run = Path(argv[argv.index("--namelist") + 1]).parent
    restart = start.name.startswith("restart")
    end = "complete steps {} end {}\n".format(*inventory.steps((run / "namelist.atmosphere").read_text()))
    if mode == "refuse":  # in words that no list of phrases knows
        print("ERROR: run --streams: only the physics suite's runs have one")
        say("refused run --streams: only the physics suite's runs have one\n")
        sys.exit(1)
    if mode == "phrase":  # the old phrase alone is no refusal
        print("ERROR: this has no verified port")
        sys.exit(1)
    if mode == "crash":
        os.abort()
    if mode == "error":
        print("ERROR: something else")
        say("failed something else\n")
        sys.exit(1)
    if mode == "sleep":
        time.sleep(60)
    if mode == "nothing":
        say(end)
        return
    model(run, out, parent_of(start) if mode != "ancestor" else "zzzzzzzzzz\n", without=("qv",) if mode == "variable" else ())
    history = sorted(out.glob("history.*"))[-1]
    reference = Path(os.environ["REFERENCE"]) / ("restart" if restart else "forecast")
    if mode == "missing":
        history.unlink()
    if mode == "extra":
        shutil.copyfile(history, out / "more.nc")
    if mode == "log":
        (out / "log.0000.out").write_text("x")
    if mode == "beside":
        (run / "more.nc").write_text("x")
    if mode == "symlink":
        (out / "more").symlink_to("/nowhere")
    if mode == "short":
        when = digest.times(out / "diag.nc")
        write_stream(out / "diag.nc", when[:-1], parent_of(start), port.contents(run, {}, "forecast")["diag.nc"])
    if mode == "bit" and restart:
        pair.flip(history, "theta", 0)
    if mode == "copy":
        shutil.copyfile(reference / history.name, history)
    if mode == "link":
        history.unlink()
        os.link(reference / history.name, history)
    if mode == "stamp":
        (out / "restart_timestamp").write_text(" x\n")
    if mode == "touch":
        pair.flip(reference / "diag.nc", "qv", 0) if not restart else None
    if mode == "lines":
        print("run-key-v2 k 1\nrun-facts-v1 x  y")
    if mode == "silent":
        return
    if mode == "early":  # all files are there, but the loop ended a step before
        end = end.replace("steps 4", "steps 3").replace("steps 2", "steps 1")
    if mode == "zero":  # files, exit status 0, and an error
        print("ERROR: not all is well")
        end = "failed not all is well\n"
    say(end)


# In place of docker: the command on the host, with the paths of the container replaced. What was mounted is written beside it
DOCKER = """#!{python}
import json, os, shutil, subprocess, sys, tempfile
a = sys.argv[1:]
if a[0] == "kill":
    os.killpg(int(open({work!r} + "/" + a[1]).read()), 9); sys.exit(0)
mounts, env, i = [], dict(os.environ), 1
while a[i].startswith("--"):
    if a[i] == "--volume": mounts.append(a[i + 1].split(":"))
    if a[i] == "--env": env.__setitem__(*a[i + 1].split("=", 1))
    i += 1 if a[i] in ("--rm", "--read-only") else 2
with open({log!r}, "a") as f: f.write(json.dumps(mounts) + chr(10))
inside = tempfile.mkdtemp(dir={work!r})
where = {{}}
for source, target, mode in sorted(mounts, key=lambda m: m[1].count("/")):
    if target == "/port/run":
        where[target] = inside + "/run"; shutil.copytree(source, where[target])
    elif target.startswith("/port/run/"):
        os.unlink(inside + "/run" + target[9:]); os.symlink(source, inside + "/run" + target[9:])
    else:
        where[target] = source
def put(text):
    for k in sorted(where, key=len, reverse=True):
        if text == k or text.startswith(k + "/"): return where[k] + text[len(k):]
    return text
env = {{k: put(v) if k == "CPPMPAS_RESULT" else v for k, v in env.items() if k != "LD_PRELOAD"}}
before = set(os.listdir(where["/port/run"]))
args, mode = a[i + 1:], env.get("MODE")
if "LD_TRACE_LOADED_OBJECTS" in env:
    print("ERROR: ld.so: object cannot be preloaded: ignored." if mode == "no_preload" else "\\t/port/preload.so (0x1)"); sys.exit(0)
if args[1:] == ["device"]:
    print("backend cpu\\nprecision float" + ("32" if mode == "other_precision" else "64") + "\\npending runs " + ("closed" if mode == "normal" else "open")); sys.exit(0)
if mode != "lost_preload": print("pair-preload cppmpas serial")
process = subprocess.Popen([put(x) for x in args], env=env, cwd=where["/port/run"], start_new_session=True)
with open({work!r} + "/" + a[a.index("--name") + 1], "w") as f: f.write(str(process.pid))
code = process.wait()
if set(os.listdir(where["/port/run"])) != before:
    print("Read-only file system"); code = 99  # as the real one: such a write fails
shutil.rmtree(inside)
sys.exit(code if code >= 0 else 128 - code)
"""


def hash_of(text):
    return sum(text.encode())


class Pair(unittest.TestCase):
    """One case through pair.one, judge and accept, with stand-ins for ci/ref.py's MPAS runs and for cppmpas"""

    def setUp(self):
        held = tempfile.TemporaryDirectory()
        self.addCleanup(held.cleanup)
        self.work = Path(held.name)
        self.kit = self.work / "kit"
        for flavour in ("double", "rrtmg"):
            (self.kit / flavour).mkdir(parents=True)
        exe = self.kit / "double" / "cppmpas"
        exe.write_text(STAND_IN.format(python=sys.executable, here=str(HERE), ci=str(HERE.parent)))
        exe.chmod(exe.stat().st_mode | stat.S_IXUSR)
        shutil.copyfile(exe, exe.parent / "cppmpas_mpi")
        for kind in ("lw", "sw"):
            for suffix in ("", "_r4"):
                (self.kit / "rrtmg" / f"rrtmg_{kind}_tables{suffix}.bin").write_text(kind)
        for target, value in ((pair, "WORK"), (pair.ref, "WORK")):
            patch = mock.patch.object(target, value, self.work)
            patch.start()
            self.addCleanup(patch.stop)
        docker = self.work / "bin" / "docker"
        docker.parent.mkdir()
        docker.write_text(DOCKER.format(python=sys.executable, log=str(self.work / "mounts"), work=str(self.work / "bin")))
        docker.chmod(0o755)
        (self.work / "libmvec_intel.so").write_bytes(b"library")
        for target, name, value in ((box, "INSIDE", self.work), (pair.ref, "MVEC_PRELOAD", self.work / "libmvec_intel.so"),
                                    (pair, "archived", lambda: set(self.archived)), (os, "environ", os.environ)):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.archived = set()
        real = Path
        patch = mock.patch.object(pair, "Path", lambda *a: self.kit if a == ("/cppmpas",) else real(*a))
        patch.start()
        self.addCleanup(patch.stop)

    def stage(self, trial):
        """As cases.prepare: a cold start of 4 steps with a checkpoint after 2, and 2 steps from it"""
        plan = {"case": "RG", "phases": ["init", "forecast", "restart"], "init_file": "x.init.nc", "restart_timestamp_file": "restart_timestamp",
                "forecast_seconds": 2880, "restart_run": {"input_restart": "restart.2026-10-12_00.24.00.nc"}}
        for phase in plan["phases"]:
            (trial / phase).mkdir(parents=True)
        (trial / "plan.json").write_text(json.dumps(plan))
        for name in ("namelist", "streams"):
            (trial / "init" / f"{name}.init_atmosphere").write_text("<streams/>" if name == "streams" else name)
        for phase, start, length, restart, every in (("forecast", "00:00", "00:48:00", "false", "00:24:00"), ("restart", "00:24", "00:24:00", "true", "00:24:00")):
            run = trial / phase
            (run / "namelist.atmosphere").write_text(NAMELIST.format(start=f"2026-10-12_{start}:00", length=length, restart=restart))
            (run / "streams.atmosphere").write_text(STREAMS.format(restart=every))
            (run / "stream_list.output").write_text("xtime\ntheta\nqv\nareaCell\n")
            (run / "x.init.nc").symlink_to("../init/x.init.nc")
        (trial / "restart" / "restart.2026-10-12_00.24.00.nc").symlink_to("../forecast/restart.2026-10-12_00.24.00.nc")

    def ref_main(self, vendor="GenuineIntel", second=None, first=None, trials=("A", "B"), without=()):
        """The order of ci/ref.py's main around the hooks"""
        def main(hooks):
            target, replicas = self.work / "reference", self.work / "trials" / "RG"
            (target / "RG").mkdir(parents=True)
            for name in trials:
                trial = replicas / name
                self.stage(trial)
                for phase in ("init", "forecast", "restart"):
                    hooks.before(trial, phase)
                    run = trial / phase
                    if phase == "init":
                        self.start_file(trial)
                    else:
                        start = run / ("x.init.nc" if phase == "forecast" else "restart.2026-10-12_00.24.00.nc")
                        model(run, run, parent_of(start), (second if name == "B" else first) if phase == "forecast" else None, without)
                    (run / ("log.init_atmosphere.0000.out" if phase == "init" else "log.atmosphere.0000.out")).write_text(name)
                    binary = "init_atmosphere_model" if phase == "init" else "atmosphere_model"
                    (run / "mpiexec.log").write_text(f"pair-preload {binary} 0\n")
                    hooks.after(trial, phase)
                hooks.validated(trial)
            for phase in ("init", "forecast", "restart"):  # as stage_trial
                (target / "RG" / phase).mkdir()
                for path in (replicas / "A" / phase).iterdir():
                    if not path.is_symlink():
                        os.link(path, target / "RG" / phase / path.name)
            shutil.copyfile(replicas / "A" / "plan.json", target / "RG" / "plan.json")
            files = sorted(p.relative_to(target / "RG") for p in (target / "RG").glob("*/*.nc"))
            (target / "RG/determinism.txt").write_text("".join(f"DATA-SAME {p}\n" for p in files) + f"{len(files)} NetCDF files compared, 0 differences\n")
            hooks.staged("RG", replicas, target / "RG")
            shutil.rmtree(replicas)
            plan, some = json.loads((target / "RG" / "plan.json").read_text()), "3" * 64
            made = {"tag": "t", "mpas": {"precision": "double", "commit": "c" * 40, "version": "8.4.2"},
                    "build": {"asset_sha256": some, "recipe_sha256": some, "executables_sha256": dict.fromkeys(("atmosphere", "init_atmosphere", "build_tables"), some)},
                    "run": {"ld_preload": {"sha256": pair.ref.sha256(self.work / "libmvec_intel.so")}},
                    "environment": {"cpu": {"vendor_id": vendor, "model name": "x"}, "package_versions": dict(line.split("=") for line in (HERE.parent / "debian-packages.txt").read_text().splitlines()), "container_image_id": "sha256:" + some, "apt": {"snapshot": "20261123T000000Z", "inrelease_sha256": "bfacad4ca61899ce20d4a0d439f29339f66541561b67506364efb88e27dee870"},
                                    "container_base": "debian@sha256:" + some}, "workflow": self.workflow(vendor),
                    "cases": {"RG": {"trials": len(trials), "plan": plan, "input_asset": "a", "input_sha256": some, "mesh": "m", "mesh_sha256": some,
                                     "partition": "none", "package_files_sha256": {"p": some}}}}
            for key in ("make_commands", "make_options", "link_commands"):
                made["build"][key] = {"atmosphere": "make", "init_atmosphere": "make"}
            made["run"].update(launcher="mpiexec", mpi_environment={"pml": "ob1"}, mpi_version="5", glibc="2.41", io="CDF5",
                               stack_limit="hard", environment={"TZ": "UTC"})
            meta = target / "build-metadata"
            meta.mkdir()
            (meta / "packages.tsv").write_text((HERE.parent / "debian-packages.txt").read_text().replace("=", "\t"))
            (meta / "build-SHA256SUMS").write_text("".join(f"{some}  ./bin/{n}\n" for n in ("build_tables", "atmosphere_model", "init_atmosphere_model")))
            (target / "provenance.json").write_text(json.dumps(made))
            (target / "SHA256SUMS").write_text("x")
        return main

    def start_file(self, trial):
        write_stream(trial / "init" / "x.init.nc", ["2026-10-12_00:00:00"], "mesh000000\n", port.contents(trial / "forecast", {}, "forecast")["restart.2026-10-12_00.24.00.nc"])

    def workflow(self, vendor="GenuineIntel"):
        return {"GITHUB_REPOSITORY": "o/r", "GITHUB_SHA": "a" * 40, "GITHUB_RUN_ID": "1" if vendor == "GenuineIntel" else "2", "GITHUB_RUN_ATTEMPT": "1"}

    def run_one(self, mode="", vendor="GenuineIntel", deadline=600, start=None, **kwargs):
        """run_all with one case, whose process is this one; its result"""
        for name in ("result", "reference", "trials", "port", "failed", "box", "archive"):
            shutil.rmtree(self.work / name, ignore_errors=True)
        (self.work / "cpu.json").write_text(json.dumps({"vendor_id": vendor, "model name": "x"}))
        env = {"MODEL_DEADLINE": str(time.time() + deadline), "CPPMPAS_COMMIT": "d" * 40, "MODE": mode, "REFERENCE": str(self.work / "trials" / "RG" / "A"),
               **self.workflow(vendor), **kwargs.pop("env", {}),
               "PATH": f"{self.work}/bin:{os.environ['PATH']}"}

        def process(case, environ, log):
            with mock.patch.dict(os.environ, {**env, "ATTEMPT": environ["ATTEMPT"]}), mock.patch.object(pair.ref, "main", self.ref_main(vendor, **kwargs)):
                return pair.one(case)

        with mock.patch.dict(os.environ, env), contextlib.redirect_stdout(io.StringIO()), mock.patch.object(pair, "RESERVE", 0):
            (self.work / "box").mkdir()
            server = threading.Thread(target=box.serve, args=(self.work, self.kit, "image", [], 0.02))
            server.start()
            try:
                status = pair.run_all(["RG"], start or process)
            finally:
                (self.work / "box" / "stop").touch()
                server.join()
        result = json.loads((self.work / "result" / "summary.json").read_text())[0]
        self.assertEqual(status == 0, result["verdict"] == "SAME", result)
        return result

    def test_same(self):
        result = self.run_one()
        self.assertEqual(result["verdict"], "SAME", result)
        self.assertEqual((result["trials"], result["compared"]["netcdf_files"], result["counts"]["netcdf"]), (2, 9, 10))
        # CPPMPAS saw its inputs and empty directories: nothing that MPAS wrote but the checkpoint it starts from, no manifest, no result
        seen = [json.loads(x) for x in (self.work / "mounts").read_text().splitlines()]
        self.assertEqual(len(seen), 4)  # the first two ask the loader and the program, without inputs
        for mounts, start in zip(seen, ([], [], ["trials/RG/A/init/x.init.nc"], ["trials/RG/A/forecast/restart.2026-10-12_00.24.00.nc", "trials/RG/A/init/x.init.nc"]), strict=True):
            inputs = sorted(str(Path(s).relative_to(self.work)) for s, target, mode in mounts if target.startswith("/port/run/"))
            self.assertEqual(inputs, start)
            self.assertEqual({t: m for _, t, m in mounts if not t.startswith("/port/run/")},
                             {"/port/run": "ro", "/port/out": "rw", "/port/end": "rw", "/cppmpas": "ro", "/port/preload.so": "ro"})
            self.assertTrue(all(m == "ro" for _, t, m in mounts if t.startswith("/port/run/")))
            self.assertFalse([s for s, _, _ in mounts if Path(s) in (self.work, self.work / "trials", self.work / "result", self.work / "trials/RG/A")])
        self.assertEqual({p.name for p in (self.work / "result" / "RG").iterdir()}, {"job.log", "mpas.json.gz", "provenance.json", "recipe.tar.gz", "result.json"})
        self.assertFalse((self.work / "failed").exists() or (self.work / "trials").exists() or (self.work / "port").exists())

    def test_not_same_0(self):
        self.not_same(0)

    def test_not_same_1(self):
        self.not_same(1)

    def test_not_same_2(self):
        self.not_same(2)

    def not_same(self, part=None):
        for mode, verdict, text in (
                ("bit", "DIFFERENT", "restart/history.2026-10-12_00.48.00.nc: theta: values of record 0"), ("missing", "DIFFERENT", "missing"),
                ("extra", "DIFFERENT", "more.nc: not in the reference"), ("short", "DIFFERENT", "diag.nc: numrecs 5 | 4"),
                ("ancestor", "DIFFERENT", "global attributes ['parent_id']"), ("stamp", "DIFFERENT", "restart_timestamp: bytes"),
                ("copy", "INCOMPLETE", "copy of the other"), ("link", "INCOMPLETE", "compared with itself"), ("touch", "MPAS_INVALID", "not those of its digests"),
                ("nothing", "DIFFERENT", "no NetCDF file was compared"), ("refuse", "REFUSED", "only the physics suite's"), ("crash", "CRASH", "exit status 134"),
                ("phrase", "CRASH", "did not say how it ended"), ("silent", "CRASH", "did not say how it ended"), ("early", "CRASH", "expected 4 steps"),
                ("zero", "CRASH", "failed not all is well"), ("variable", "DIFFERENT", "diag.nc: qv: missing, the stream holds it"),
                ("log", "DIFFERENT", "log.0000.out"), ("symlink", "DIFFERENT", "more: neither file nor directory"), ("beside", "CRASH", "exit status 99"),
                ("error", "CRASH", "something else")):
            if part is not None and hash_of(mode) % 3 != part:
                continue
            with self.subTest(mode):
                result = self.run_one(mode)
                self.assertEqual(result["verdict"], verdict, result)
                self.assertIn(text, result["reason"])
                if True:  # both sides are kept, whatever went wrong
                    self.assertTrue(list((self.work / "failed" / "RG" / "mpas").rglob("history.*")))
                    self.assertEqual(bool(list((self.work / "failed" / "RG" / "cppmpas").glob("*/out/*.nc"))), mode not in ("nothing", "refuse", "crash", "error", "phrase"))
                    self.assertEqual((self.work / "archive" / "RG" / "SHA256SUMS").is_file(), verdict == "DIFFERENT")

    def test_sets(self):
        """The direct comparison sees a missing and an extra file without the inventory's help"""
        sides = [self.work / "x", self.work / "y"]
        for side in sides:
            side.mkdir()
            write(side / "a.nc", ["t"], "p")
        write(sides[1] / "b.nc", ["t"], "p")
        x, y = ({p.name: p for p in side.iterdir()} for side in sides)
        same = lambda a, b: nc_same.compare(a, b)
        self.assertEqual(port.compare_files("forecast", x, y, same), (["forecast/b.nc: not in the reference"], 1))
        self.assertEqual(port.compare_files("forecast", y, x, same), (["forecast/b.nc: missing"], 1))

    def test_timeout(self):
        self.assertEqual(self.run_one("sleep", deadline=4)["verdict"], "TIMEOUT")

    def test_no_time(self):
        self.assertEqual(self.run_one(deadline=-1)["verdict"], "NOT_RUN")

    def test_planted(self):
        result = self.run_one(env={"PLANT": "RG:forecast/diag.nc:qv:3"})
        self.assertEqual(result["verdict"], "PLANTED")
        self.assertIn("forecast/diag.nc: qv: values of record 3", result["reason"])
        self.assertIn("forecast/diag.nc: qv[3, 4, 4]: MPAS", result["reason"])
        self.assertNotIn("theta", result["reason"])
        self.assertFalse((self.work / "archive").exists())
        jobs = [{"id": "j", "cases": "RG", "flavour": "double", "vendor": "GenuineIntel"}]
        artifacts = self.work / "artifacts"
        shutil.copytree(self.work / "result", artifacts / "pair-j")
        self.assertTrue(accept.collect(jobs, artifacts, "RG:forecast/diag.nc:qv:3")[1])
        self.assertFalse(accept.collect(jobs, artifacts, "")[1])
        self.assertFalse(accept.collect(jobs, artifacts, "RG:forecast/diag.nc:qv:2")[1])

    def test_not_planted(self):
        """A plant that was asked for and did not happen is no SAME"""
        for spec, text in (("RG:forecst/diag.nc:qv:3", "happened 0 times"), ("RG:forecast/none.nc:qv:3", "no file"), ("RG:forecast/diag.nc:none:3", "KeyError")):
            result = self.run_one(env={"PLANT": spec})
            self.assertEqual(result["verdict"], "INCOMPLETE", result)
            self.assertIn(text, result["reason"])
        for spec in ("RG", "XX:forecast/diag.nc:qv:3", "RG:forecast/diag.nc:qv"):
            with self.assertRaisesRegex(ValueError, "PLANT"):
                self.run_one(env={"PLANT": spec})

    def test_archives(self):
        """Priority 1 and what ever differed: the archive is made without being asked for, and its absence is no SAME"""
        self.archived = {"RG"}
        self.assertEqual(self.run_one()["verdict"], "SAME")
        self.assertTrue((self.work / "archive" / "RG" / "SHA256SUMS").is_file())
        with self.assertRaisesRegex(accept.Refused, "archive must be published"):
            accept.side(self.work / "result" / "RG")
        self.assertEqual(self.run_one("refuse")["verdict"], "REFUSED")
        self.assertTrue((self.work / "archive" / "RG").is_dir())
        real = self.ref_main

        def without(*args, **kwargs):
            def main(hooks):
                real(*args, **kwargs)(hooks)
                (self.work / "reference" / "SHA256SUMS").unlink()
            return main

        with mock.patch.object(self, "ref_main", without):
            self.assertIn("archive", self.run_one()["reason"])

    def test_replay(self):
        """After a later mismatch: MPAS again, both sides kept whatever the verdict, and MPAS's files are the accepted ones"""
        result = self.run_one()
        good = result["manifest_sha256"]
        token = f"RG:dbl:{good}:{'a' * 40}"
        self.assertEqual(self.run_one(env={"EXPECT": token})["verdict"], "SAME")
        for side in ("mpas", "cppmpas"):
            self.assertTrue(list((self.work / "failed" / "RG" / side).rglob("history.*")))
        result = self.run_one("refuse", env={"EXPECT": token.replace(good, "0" * 64), "ARCHIVE_CASES": "RG"})
        self.assertEqual(result["verdict"], "MPAS_CHANGED")
        self.assertEqual(result["port_verdict"], "REFUSED")
        self.assertTrue((self.work / "archive/RG/SHA256SUMS").exists())
        with self.assertRaisesRegex(ValueError, "EXPECT"):
            self.run_one(env={"EXPECT": "RG:dbl:1"})

    def test_mpas(self):
        """MPAS's side alone: trials that differ, a set of files that is too small on both"""
        result = self.run_one(second=lambda out: pair.flip(out / "diag.nc", "qv", 1))
        self.assertEqual(result["verdict"], "NONDETERMINISTIC", result)
        self.assertIn("qv: values of record 1", result["reason"])
        drop = lambda out: (out / "history.2026-10-12_00.24.00.nc").unlink()
        result = self.run_one(first=drop, second=drop)
        self.assertEqual(result["verdict"], "MPAS_INVALID", result)
        self.assertIn("history.2026-10-12_00.24.00.nc: not written", result["reason"])
        self.assertEqual(self.run_one(trials=("A",))["verdict"], "INCOMPLETE")
        # the same variable missing in both models' files: no comparison of the two can see it
        result = self.run_one("variable", without=("qv",))
        self.assertEqual(result["verdict"], "MPAS_INVALID", result)
        self.assertIn("diag.nc: qv: missing, the stream holds it", result["reason"])
        result = self.run_one("variable", without=("xtime",))
        self.assertIn("diag.nc: xtime: missing", result["reason"])

    def test_no_result(self):
        """A process that dies, or leaves the result of another attempt, has no result"""
        self.assertEqual(self.run_one(start=lambda *a: 1)["verdict"], "INCOMPLETE")
        self.assertEqual(self.run_one(start=lambda *a: 0)["verdict"], "INCOMPLETE")
        self.run_one()
        old = self.work / "old"
        shutil.copytree(self.work / "result" / "RG", old)

        def stale(case, env, log):
            shutil.copytree(old, self.work / "result" / "RG", dirs_exist_ok=True)
            return 0

        self.assertEqual(self.run_one(start=stale)["verdict"], "INCOMPLETE")

    def test_accept(self):
        sides = {}
        for vendor in accept.VENDORS:
            self.assertEqual(self.run_one(vendor=vendor)["verdict"], "SAME")
            sides[vendor] = self.work / vendor
            shutil.copytree(self.work / "result" / "RG", sides[vendor])
        intel, amd = sides.values()
        target = accept.make(self.work / "kept", [intel, amd])
        self.assertEqual(accept.check(target)["ranks"], 1)
        with self.assertRaises(FileExistsError):
            accept.make(self.work / "kept", [intel, amd])
        with self.assertRaisesRegex(accept.Refused, "vendors"):
            accept.judge([intel, intel])
        with self.assertRaisesRegex(accept.Refused, "vendors"):
            accept.judge([amd, intel])

        def edit(name, change):
            def do(path):
                held = json.loads((path / name).read_text())
                change(held)
                (path / name).write_text(json.dumps(held))
            return do

        def other(path):
            held = digest.load(path / "mpas.json.gz")
            held = digest.manifest("RG", "dbl", 1, [(f["phase"], f["path"], {k: v for k, v in f.items() if k not in ("phase", "path")}) for f in held["files"][:-1]])
            digest.save(path / "mpas.json.gz", held)

        def case(change):
            return edit("provenance.json", lambda r: change(r["cases"]["RG"]))

        def both(name, change):
            """The same change on both sides: equal, and still refused"""
            return lambda path: (edit(name, change)(path), edit(name, change)(self.work / "first"))

        def rewrite(change):
            def do(path):
                with tarfile.open(path / "recipe.tar.gz") as tar:
                    held = {m.name: tar.extractfile(m).read() for m in tar}
                change(held)
                with tarfile.open(path / "recipe.tar.gz", "w:gz") as tar:
                    for name, data in held.items():
                        info = tarfile.TarInfo(name)
                        info.size = len(data)
                        tar.addfile(info, io.BytesIO(data))
            return do

        def change_init(path):
            change = rewrite(lambda h: h.update({"mpas/init/namelist.init_atmosphere": b"x"}))
            change(path)
            change(self.work / "first")

        def one_run(path):
            for name in ("result.json", "provenance.json"):
                edit(name, lambda r: r["workflow"].update(GITHUB_RUN_ID="1"))(path)

        for text, do in (("DIFFERENT", edit("result.json", lambda r: r.update(verdict="DIFFERENT"))), ("planted", edit("result.json", lambda r: r.update(planted="x"))),
                         ("another run", edit("provenance.json", lambda r: r["workflow"].update(GITHUB_RUN_ID="7"))), ("1 trials", edit("result.json", lambda r: r.update(trials=1))),
                         ("not from two workflow runs", one_run),
                         ("MPAS build", edit("provenance.json", lambda r: r["build"].update(asset_sha256="4" * 64))), ("not those of the result", other),
                         ("CPPMPAS commit", edit("result.json", lambda r: r["cppmpas"].update(commit="e" * 40))),
                         ("not all", edit("result.json", lambda r: r["compared"].update(netcdf_files=8))),
                         ("not all", edit("result.json", lambda r: r["compared"].update(phases=["forecast"], inputs=["init", "restart"]))),
                         ("log ends", lambda path: (path / "job.log").write_text("VERDICT RG double DIFFERENT\n")),
                         ("another mesh_sha256", case(lambda c: c.update(mesh_sha256="4" * 64))),
                         ("mesh_sha256 is missing", both("provenance.json", lambda r: r["cases"]["RG"].pop("mesh_sha256"))),
                         ("package_files_sha256 is missing", both("provenance.json", lambda r: r["cases"]["RG"].update(package_files_sha256={}))),
                         ("container is missing", both("provenance.json", lambda r: r["environment"].pop("container_image_id"))),
                         ("should not have", both("provenance.json", lambda r: r["cases"]["RG"].update(gocart_sha256={"a": "3" * 64}))),
                         ("level_init, which the case should not have", both("provenance.json", lambda r: r["cases"]["RG"].update(level_init={"phase": "init"}))),
                         ("another preload", both("result.json", lambda r: r.update(preload_sha256="3" * 64))),
                         ("container of its own", both("result.json", lambda r: r["cppmpas"].update(isolated=False))),
                         ("pending", both("result.json", lambda r: r["cppmpas"]["said"].update(pending_runs=False))),
                         ("inputs of the runs", both("result.json", lambda r: r["inputs"].pop("restart"))),
                         ("another inputs", edit("result.json", lambda r: r["inputs"]["forecast"].update({"namelist.atmosphere": "5" * 64}))),
                         ("no mpas/restart/namelist", rewrite(lambda h: h.pop("mpas/restart/namelist.atmosphere"))),
                         ("stream_list.output", rewrite(lambda h: (h.pop("mpas/forecast/stream_list.output"), h.pop("cppmpas/forecast/run/stream_list.output")))),
                         ("recorded input", rewrite(lambda h: h.update({"mpas/forecast/stream_list.output": b"xtime", "cppmpas/forecast/run/stream_list.output": b"xtime"}))),
                         ("another plan", rewrite(lambda h: h.update({"mpas/plan.json": b"{}"}))),
                         ("not the text MPAS ran", rewrite(lambda h: h.update({"cppmpas/forecast/run/namelist.atmosphere": b"&a\n/\n"}))),
                         ("recorded input", change_init)):
            first = self.work / "first"
            shutil.rmtree(first, ignore_errors=True)
            shutil.copytree(intel, first)
            wrong = self.work / "wrong"
            shutil.rmtree(wrong, ignore_errors=True)
            shutil.copytree(amd, wrong)
            do(wrong)
            with self.subTest(text), self.assertRaisesRegex(accept.Refused, text):
                accept.judge([first, wrong])
        # AMD's result agrees with itself, but its MPAS wrote one other value: every other check passes
        wrong = self.work / "wrong"
        shutil.rmtree(wrong)
        shutil.copytree(amd, wrong)
        held = digest.load(wrong / "mpas.json.gz")
        item = next(f for f in held["files"] if f["path"] == "diag.nc")
        path = self.work / "diag.nc"
        # Keep the stream membership right so this tests a difference in values alone.
        write_stream(path, ["t"] * item["numrecs"], "parent", {k: registry.load()["fields"][k] for k in ("xtime", "qv")})
        new = {**digest.entry(path), "phase": item["phase"], "path": item["path"]}
        held = digest.manifest("RG", "dbl", 1, [(f["phase"], f["path"], {k: v for k, v in f.items() if k not in ("phase", "path")})
                                               for f in (new if f is item else f for f in held["files"])])
        digest.save(wrong / "mpas.json.gz", held)
        edit("result.json", lambda r: r.update(manifest_sha256=held["sha256"], counts=held["counts"]))(wrong)
        (wrong / "job.log").write_text(f"VERDICT RG double SAME {held['sha256']}\n")
        accept.side(wrong)
        with self.assertRaisesRegex(accept.Refused, "Intel and AMD differ: forecast/diag.nc"):
            accept.judge([intel, wrong])
        (target / "amd" / "job.log").write_text("changed\n")
        with self.assertRaisesRegex(accept.Refused, "kept file"):
            accept.check(target)

    def test_collect(self):
        """Every planned case has a result of its own run; what is finished is not run again, everything else is"""
        self.assertEqual(self.run_one()["verdict"], "SAME")
        jobs = [{"id": "j", "cases": "RG", "flavour": "double", "vendor": "GenuineIntel"}]
        artifacts, held, differed = self.work / "artifacts", self.work / "artifacts" / "pair-j", self.work / "differed.tsv"
        differed.write_text("")
        shutil.copytree(self.work / "result", held)
        collect = lambda jobs=jobs, **k: accept.collect(jobs, artifacts, differed=differed, **k)[1]
        self.assertTrue(collect(run_id="1"))
        self.assertFalse(collect(run_id="2"))
        self.assertFalse(collect(plant="RG:forecast/diag.nc:qv:3"))  # asked for, and every case is SAME
        for wrong in ([], jobs + [{**jobs[0], "id": "k"}], [{**jobs[0], "cases": "RG RGCP"}], [{**jobs[0], "vendor": "AuthenticAMD"}], [{**jobs[0], "flavour": "single"}]):
            self.assertFalse(collect(wrong), wrong)
        done = lambda port_commit="d" * 40, data="a" * 40: planner.finished([artifacts], port_commit, data)
        self.assertEqual(done(), {("RG", "double", "GenuineIntel")})
        self.assertEqual((done("e" * 40), done(data="b" * 40)), (set(), set()))
        summary = json.loads((held / "summary.json").read_text())
        for change in ({"verdict": "INCOMPLETE"}, {"attempt": "0" * 32}):  # the parent process says otherwise
            (held / "summary.json").write_text(json.dumps([{**summary[0], **change}]))
            self.assertEqual(done(), set())
        (held / "summary.json").write_text(json.dumps(summary))
        (held / "RG" / "job.log").write_text("cut")
        self.assertEqual(done(), set())
        (held / "summary.json").write_text(json.dumps([{**summary[0], "verdict": "DIFFERENT"}]))
        self.assertFalse(collect())
        self.assertFalse(collect())
        self.assertEqual(differed.read_text(), "RG\tdbl\tGenuineIntel\t1\n")

    def test_archive(self):
        """An archive of the old route against the digests; the case drops the states of steps 1 and 3, as cases.after_phase does"""
        held = self.work / "archive"
        self.stage(held)
        plan = json.loads((held / "plan.json").read_text())
        self.start_file(held)
        for phase, start in (("forecast", "x.init.nc"), ("restart", "restart.2026-10-12_00.24.00.nc")):
            model(held / phase, held / phase, parent_of(held / phase / start))
        states = [f"step.2026-10-12_00.{m:02d}.00.nc" for m in range(0, 49, 12)]
        for i, name in enumerate(states):
            write(held / "forecast" / name, [f"t{i}"], "p")
        plan.update(state_steps=[0, 2, 4], forecast_steps=4, dt_seconds=720, bisection_template="step.$Y-$M-$D_$h.$m.$s.nc")
        (held / "plan.json").write_text(json.dumps(plan))
        known = port.ancestors(held, plan)
        whole = digest.manifest("RG", "dbl", 1, [i for phase in ("init", "forecast", "restart") for i in port.entries(phase, {
            p.name: p for p in (held / phase).iterdir() if not p.is_symlink() and (p.suffix == ".nc" or p.name == "restart_timestamp")}, known)])
        for n in (1, 3):
            (held / "forecast" / states[n]).unlink()
        count = len(whole["files"])
        self.assertEqual(accept.archive(whole, held), (count - 2, 2))
        self.assertEqual(count, 1 + 7 + 5 + 4)
        diag = held / "restart" / "diag.nc"
        pair.flip(diag, "qv", 1)
        with self.assertRaisesRegex(accept.Refused, "restart/diag.nc: qv: values of record 1"):
            accept.archive(whole, held)
        pair.flip(diag, "qv", 1)
        self.assertEqual(accept.archive(whole, held)[1], 2)
        shutil.copyfile(diag, held / "restart" / "more.nc")
        with self.assertRaisesRegex(accept.Refused, "more .*more.nc"):
            accept.archive(whole, held)
        (held / "restart" / "more.nc").unlink()
        (held / "forecast" / states[2]).unlink()
        with self.assertRaisesRegex(accept.Refused, "missing .*00.24.00.nc"):
            accept.archive(whole, held)

    def test_regress(self):
        """The later test: inputs made again, the port alone, its own checkpoint"""
        self.assertEqual(self.run_one()["verdict"], "SAME")
        intel = self.work / "intel"
        shutil.copytree(self.work / "result" / "RG", intel)
        self.assertEqual(self.run_one(vendor="AuthenticAMD")["verdict"], "SAME")
        target = accept.make(self.work / "kept", [intel, self.work / "result" / "RG"])
        pins = self.work / "accepted.tsv"
        pins.write_text(f"# comment\nRG dbl {accept.sha(target / 'acceptance.json')}\n")
        patch = mock.patch.object(port, "__file__", str(self.work / "port.py"))
        patch.start()
        self.addCleanup(patch.stop)
        record, manifest = port.pinned(target)
        trial = self.work / "trial"
        self.stage(trial)
        listing = {p: sorted(x.name for x in (trial / p).iterdir()) for p in ("init", "forecast", "restart")}
        self.start_file(trial)
        runner = lambda **k: {"exe_dir": self.kit / "double", "rrtmg": self.kit / "rrtmg", "launcher": lambda n: [], "env": lambda n: {**os.environ, "LD_PRELOAD": LIBM}, "deadline": time.time() + 60,
                              "preload_sha256": record["preload_sha256"], **k}

        def verdict(mode="", held=manifest, **k):
            shutil.rmtree(self.work / "r", ignore_errors=True)
            with mock.patch.dict(os.environ, {"MODE": mode, "REFERENCE": "/nowhere"}), contextlib.redirect_stdout(io.StringIO()):
                return port.regress(trial, record, held, runner(**k), self.work / "r", listing)

        # a manifest that agrees with itself and with wrong files, but is not the pinned one
        for name in ("acceptance.json", "mpas.json.gz", "amd/result.json"):
            other = self.work / "other"
            shutil.rmtree(other, ignore_errors=True)
            shutil.copytree(target, other)
            (other / name).write_bytes((other / name).read_bytes() + b"\n")
            with self.assertRaisesRegex(digest.Bad, "pinned" if name == "acceptance.json" else "not the accepted file"):
                port.pinned(other)
        pins.write_text("RG sgl " + accept.sha(target / "acceptance.json") + "\n")
        with self.assertRaisesRegex(digest.Bad, "pinned"):
            port.pinned(target)
        self.assertEqual(verdict(preload_sha256="0" * 64)[0], "INPUTS_DIFFER")
        self.assertEqual(verdict("beside"), ("DIFFERENT", ["forecast/run/more.nc: written or changed outside the output directory"]))
        self.assertEqual(verdict(), ("SAME", []))
        for change in ({"RUNS": "open"}, {"LD_PRELOAD": "/none.so"}, {"PRECISION": "float32"}):  # the build for pending comparisons; no preload; another precision
            with self.assertRaises(port.Failed) as held_back:
                verdict(env=lambda n: {**os.environ, "LD_PRELOAD": LIBM, **change})
            self.assertEqual(held_back.exception.verdict, "INCOMPLETE")
        self.assertEqual(verdict("nothing")[0], "DIFFERENT")
        for mode, text in (("bit", "restart/history.2026-10-12_00.48.00.nc: theta: values of record 0"), ("short", "diag.nc"), ("missing", "missing"), ("extra", "more.nc")):
            kind, lines = verdict(mode)
            self.assertEqual(kind, "DIFFERENT", mode)
            self.assertTrue(any(text in x for x in lines), lines)
        with self.assertRaises(port.Failed) as held:
            verdict("refuse")
        self.assertEqual(held.exception.verdict, "REFUSED")
        less = digest.manifest("RG", "dbl", 1, [(f["phase"], f["path"], {k: v for k, v in f.items() if k not in ("phase", "path")})
                                               for f in manifest["files"] if f["phase"] != "restart"])
        with self.assertRaisesRegex(digest.Bad, "other phases"):
            verdict(held=less)
        text = trial / "forecast" / "stream_list.output"
        text.write_text(text.read_text() + "\n")
        self.assertIn("forecast/stream_list.output", verdict()[1][0])
        text.write_text(text.read_text()[:-1])
        pair.flip(trial / "init" / "x.init.nc", "theta", 0)
        self.assertEqual(verdict()[0], "INPUTS_DIFFER")


class Plan(unittest.TestCase):
    def test_pack(self):
        minutes = {c: dict.fromkeys(planner.COLUMNS.values(), m) for c, m in (("RGCAMM60", 70), ("RGMY2M120", 40), ("RGMYBM120", 40), ("RGCPIVFM240", 13), ("RG", 13))}
        jobs = planner.pack(list(minutes), ["double"], ["GenuineIntel", "AuthenticAMD"], minutes)
        for vendor in ("GenuineIntel", "AuthenticAMD"):
            mine = [j for j in jobs if j["vendor"] == vendor]
            self.assertEqual(sorted(" ".join(j["cases"] for j in mine).split()), sorted(minutes))
            self.assertIn("RGCAMM60", [j["cases"] for j in mine])  # alone
            self.assertTrue(all(len({cases.SWAP_GIB.get(c, 0) for c in j["cases"].split()}) == 1 for j in mine))
        self.assertEqual(len({j["id"] for j in jobs}), len(jobs))
        left = planner.pack(["RG", "RGCPIVFM240"], ["double"], ["GenuineIntel"], minutes, {("RG", "double", "GenuineIntel")})
        self.assertEqual([j["cases"] for j in left], ["RGCPIVFM240"])
        for selected, text in ((["RG", "RG"], "twice"), ([], "no case"), (["RGR"], "no time"), (["NONE"], "unknown")):
            with self.assertRaisesRegex(ValueError, text):
                planner.pack(selected, ["double"], ["GenuineIntel"], minutes)

    def test_table(self):
        self.assertLessEqual(planner.table(HERE / "minutes.tsv").keys(), cases.CASES.keys())

    def test_lists(self):
        """The 144 names of priority 1 have archives, asked for or not; a line of differed.tsv has four columns"""
        self.assertGreaterEqual(len(pair.names_in(HERE / "keep.tsv")), 144)
        self.assertLessEqual({"JW30", "RGCPTHAI", "RGS15", "SCDZP4"}, pair.archived())
        self.assertTrue(all(len(x.split("\t")) == 4 for x in (HERE / "differed.tsv").read_text().splitlines() if x[0] != "#"))


if __name__ == "__main__":
    unittest.main()
