#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""ci/pair on made-up files, without MPAS or CPPMPAS: python3 ci/pair/test_pair.py (needs netCDF4). Above all the ways of saying SAME wrongly."""
import contextlib
import copy
import io
import json
import os
from pathlib import Path
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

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
import plan as planner
import port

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
<stream name="output" type="output" filename_template="history.$Y-$M-$D_$h.$m.$s.nc" output_interval="00:24:00" />
<stream name="diagnostics" type="output" filename_template="diag.nc" filename_interval="none" output_interval="00:12:00" />
<immutable_stream name="da_state" type="input;output" filename_template="mpasout.$Y.nc" packages="jedi_da" input_interval="initial_only" output_interval="0_06:00:00" />
</streams>
"""
IDS = iter(f"{i:010d}" for i in range(10 ** 6))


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


# In place of cppmpas: writes what the test's MPAS wrote, changed as MODE says
STAND_IN = """#!{python}
import os, sys
sys.path[:0] = [{here!r}, {ci!r}]
import test_pair
test_pair.stand_in(sys.argv)
"""


def model(run, out, parent, change=None):
    """What a run with the namelist and streams of `run` writes"""
    files = inventory.expected((run / "namelist.atmosphere").read_text(), (run / "streams.atmosphere").read_text())
    for name, times in files.items():
        write(out / name, times, parent)
    if any(name.startswith("restart.") for name in files):
        (out / "restart_timestamp").write_text(" " + max(t for n, t in files.items() if n.startswith("restart."))[0] + "\n")
    if change:
        change(out)


def parent_of(path):
    with nc.Dataset(path) as data:
        return data.getncattr("file_id") + "\n" + data.getncattr("parent_id")


def stand_in(argv):
    mode, start, out = os.environ.get("MODE", ""), Path(argv[2]), Path(argv[3])
    run = Path(argv[argv.index("--namelist") + 1]).parent
    restart = start.name.startswith("restart")
    if mode == "refuse":
        print("ERROR: run: this option has no verified port")
        sys.exit(1)
    if mode == "crash":
        os.abort()
    if mode == "error":
        print("ERROR: something else")
        sys.exit(1)
    if mode == "sleep":
        time.sleep(60)
    if mode == "nothing":
        return
    model(run, out, parent_of(start) if mode != "ancestor" else "zzzzzzzzzz\n")
    history = sorted(out.glob("history.*"))[-1]
    if mode == "missing":
        history.unlink()
    if mode == "extra":
        shutil.copyfile(history, out / "more.nc")
    if mode == "short":
        when = digest.times(out / "diag.nc")
        write(out / "diag.nc", when[:-1], parent_of(start))
    if mode == "bit" and restart:
        pair.flip(history, "theta", 0)
    if mode == "copy":
        shutil.copyfile(os.environ["REFERENCE"] + ("/restart/" if restart else "/forecast/") + history.name, history)
    if mode == "link":
        history.unlink()
        os.link(os.environ["REFERENCE"] + ("/restart/" if restart else "/forecast/") + history.name, history)
    if mode == "stamp":
        (out / "restart_timestamp").write_text(" x\n")
    if mode == "touch":
        reference = Path(os.environ["REFERENCE"]) / "forecast" / "diag.nc"
        reference.write_bytes(reference.read_bytes())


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
        for target, value in ((pair, "WORK"), (pair.ref, "WORK")):
            patch = mock.patch.object(target, value, self.work)
            patch.start()
            self.addCleanup(patch.stop)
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
        for phase, start, length, restart, every in (("forecast", "00:00", "00:48:00", "false", "00:24:00"), ("restart", "00:24", "00:24:00", "true", "00:24:00")):
            run = trial / phase
            (run / "namelist.atmosphere").write_text(NAMELIST.format(start=f"2026-10-12_{start}:00", length=length, restart=restart))
            (run / "streams.atmosphere").write_text(STREAMS.format(restart=every))
            (run / "x.init.nc").symlink_to("../init/x.init.nc")
        (trial / "restart" / "restart.2026-10-12_00.24.00.nc").symlink_to("../forecast/restart.2026-10-12_00.24.00.nc")

    def ref_main(self, vendor="GenuineIntel", second=None, first=None, trials=("A", "B")):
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
                        write(run / "x.init.nc", ["2026-10-12_00:00:00"], "mesh000000\n")
                    else:
                        start = run / ("x.init.nc" if phase == "forecast" else "restart.2026-10-12_00.24.00.nc")
                        model(run, run, parent_of(start), (second if name == "B" else first) if phase == "forecast" else None)
                    (run / "log.0000.out").write_text(name)
                    hooks.after(trial, phase)
                hooks.validated(trial)
            hooks.staged("RG", replicas, target / "RG")
            shutil.rmtree(replicas)
            made = {"tag": "t", "mpas": {"precision": "double", "commit": "c"}, "build": {"asset_sha256": "3" * 64}, "run": {"ld_preload": {}},
                    "environment": {"cpu": {"vendor_id": vendor}, "package_versions": {}}, "workflow": self.workflow(), "cases": {"RG": {"trials": len(trials)}}}
            (target / "provenance.json").write_text(json.dumps(made))
        return main

    def workflow(self):
        return {"GITHUB_REPOSITORY": "r", "GITHUB_SHA": "s", "GITHUB_RUN_ID": "1", "GITHUB_RUN_ATTEMPT": "1"}

    def run_one(self, mode="", vendor="GenuineIntel", deadline=600, start=None, **kwargs):
        """run_all with one case, whose process is this one; its result"""
        for name in ("result", "reference", "trials", "port", "failed"):
            shutil.rmtree(self.work / name, ignore_errors=True)
        (self.work / "cpu.json").write_text(json.dumps({"vendor_id": vendor, "model name": "x"}))
        env = {"MODEL_DEADLINE": str(time.time() + deadline), "CPPMPAS_COMMIT": "d" * 40, "MODE": mode, "REFERENCE": str(self.work / "trials" / "RG" / "A"),
               **self.workflow(), **kwargs.pop("env", {})}

        def process(case, environ, log):
            with mock.patch.dict(os.environ, {**env, "ATTEMPT": environ["ATTEMPT"]}), mock.patch.object(pair.ref, "main", self.ref_main(vendor, **kwargs)):
                return pair.one(case)

        with mock.patch.dict(os.environ, env), contextlib.redirect_stdout(io.StringIO()), mock.patch.object(pair, "RESERVE", 0):
            status = pair.run_all(["RG"], start or process)
        result = json.loads((self.work / "result" / "summary.json").read_text())[0]
        self.assertEqual(status == 0, result["verdict"] == "SAME", result)
        return result

    def test_same(self):
        result = self.run_one()
        self.assertEqual(result["verdict"], "SAME", result)
        self.assertEqual((result["trials"], result["compared"]["netcdf_files"], result["counts"]["netcdf"]), (2, 9, 10))
        self.assertEqual({p.name for p in (self.work / "result" / "RG").iterdir()}, {"job.log", "mpas.json.gz", "provenance.json", "recipe.tar.gz", "result.json"})
        self.assertFalse((self.work / "failed").exists() or (self.work / "trials").exists() or (self.work / "port").exists())

    def test_not_same(self):
        for mode, verdict, text in (
                ("bit", "DIFFERENT", "restart/history.2026-10-12_00.48.00.nc: theta: values of record 0"), ("missing", "DIFFERENT", "missing"),
                ("extra", "DIFFERENT", "more.nc: not in the reference"), ("short", "DIFFERENT", "diag.nc: numrecs 5 | 4"),
                ("ancestor", "DIFFERENT", "global attributes ['parent_id']"), ("stamp", "DIFFERENT", "restart_timestamp: bytes"),
                ("copy", "INCOMPLETE", "copy of the other"), ("link", "INCOMPLETE", "compared with itself"), ("touch", "INCOMPLETE", "changed while"),
                ("nothing", "DIFFERENT", "no NetCDF file was compared"), ("refuse", "REFUSED", "no verified port"), ("crash", "CRASH", "exit status -6"),
                ("error", "CRASH", "something else")):
            with self.subTest(mode):
                result = self.run_one(mode)
                self.assertEqual(result["verdict"], verdict, result)
                self.assertIn(text, result["reason"])
                if verdict != "INCOMPLETE":  # both sides are kept
                    self.assertTrue(list((self.work / "failed" / "RG" / "mpas").rglob("history.*")))
                    self.assertEqual(bool(list((self.work / "failed" / "RG" / "cppmpas").rglob("*.nc"))), mode not in ("nothing", "refuse", "crash", "error"))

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
        self.assertEqual(result["verdict"], "DIFFERENT")
        self.assertIn("forecast/diag.nc: qv: values of record 3", result["reason"])
        self.assertIn("forecast/diag.nc: qv[3, 4, 4]: MPAS", result["reason"])
        self.assertNotIn("theta", result["reason"])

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

        for text, do in (("DIFFERENT", edit("result.json", lambda r: r.update(verdict="DIFFERENT"))), ("planted", edit("result.json", lambda r: r.update(planted="x"))),
                         ("another run", edit("provenance.json", lambda r: r["workflow"].update(GITHUB_RUN_ID="7"))), ("1 trials", edit("result.json", lambda r: r.update(trials=1))),
                         ("MPAS build", edit("provenance.json", lambda r: r["build"].update(asset_sha256="4" * 64))), ("not those of the result", other),
                         ("CPPMPAS commit", edit("result.json", lambda r: r["cppmpas"].update(commit="e" * 40))),
                         ("not all", edit("result.json", lambda r: r["compared"].update(netcdf_files=8))),
                         ("log ends", lambda path: (path / "job.log").write_text("VERDICT RG double DIFFERENT\n")),
                         ("another mesh", edit("provenance.json", lambda r: r["cases"]["RG"].update(mesh="m")))):
            wrong = self.work / "wrong"
            shutil.rmtree(wrong, ignore_errors=True)
            shutil.copytree(amd, wrong)
            do(wrong)
            with self.assertRaisesRegex(accept.Refused, text):
                accept.judge([intel, wrong])
        # AMD's result agrees with itself, but its MPAS wrote one other value: every other check passes
        wrong = self.work / "wrong"
        shutil.rmtree(wrong)
        shutil.copytree(amd, wrong)
        held = digest.load(wrong / "mpas.json.gz")
        item = next(f for f in held["files"] if f["path"] == "diag.nc")
        path = self.work / "diag.nc"
        write(path, ["t"] * item["numrecs"], "p")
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

    def test_archive(self):
        """An archive of the old route against the digests; the case drops the states of steps 1 and 3, as cases.after_phase does"""
        held = self.work / "archive"
        self.stage(held)
        plan = json.loads((held / "plan.json").read_text())
        write(held / "init" / "x.init.nc", ["2026-10-12_00:00:00"], "mesh000000\n")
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
        manifest = digest.load(self.work / "result" / "RG" / "mpas.json.gz")
        trial = self.work / "trial"
        self.stage(trial)
        listing = {p: sorted(x.name for x in (trial / p).iterdir()) for p in ("init", "forecast", "restart")}
        write(trial / "init" / "x.init.nc", ["2026-10-12_00:00:00"], "mesh000000\n")
        runner = lambda: {"exe_dir": self.kit / "double", "rrtmg": self.kit, "launcher": lambda n: [], "env": lambda n: dict(os.environ), "deadline": time.time() + 60,
                          "precision": "dbl"}

        def verdict(mode="", held=manifest):
            shutil.rmtree(self.work / "r", ignore_errors=True)
            with mock.patch.dict(os.environ, {"MODE": mode}), contextlib.redirect_stdout(io.StringIO()):
                return port.regress(trial, held, runner(), self.work / "r", listing)

        self.assertEqual(verdict(), ("SAME", []))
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


if __name__ == "__main__":
    unittest.main()
