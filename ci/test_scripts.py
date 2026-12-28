#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""The rules of the reference scripts on made-up files, without MPAS: python3 ci/test_scripts.py (needs netCDF4)."""
import copy
from datetime import datetime, timedelta
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import unittest
from unittest import mock
import xml.etree.ElementTree as ET

import netCDF4 as nc
import numpy as np

CI = Path(__file__).resolve().parent
sys.path[:0] = [str(CI), str(CI / "kcount")]
import acceptance
import cases
import count
import warm
import ref

START = datetime(2026, 10, 12)


def receipt(tag, run, vendor, trials=1):
    case = {"input_asset": "a", "input_sha256": "1" * 64, "mesh": "m", "mesh_sha256": "2" * 64, "trials": trials}
    return {"tag": tag, "mpas": {"precision": "single", "commit": "c"}, "build": {"asset_sha256": "3" * 64},
            "environment": {"cpu": {"vendor_id": vendor, "model name": "x"}}, "cases": {"RG30": case},
            "workflow": {"GITHUB_REPOSITORY": "r", "GITHUB_RUN_ID": run, "GITHUB_RUN_ATTEMPT": "1", "GITHUB_SHA": "s"}}


def write(path, moments, fields, bad=None, columns=4):
    with nc.Dataset(path, "a" if path.exists() else "w", format="NETCDF3_64BIT_DATA") as data:
        data.createDimension("Time", None)
        data.createDimension("StrLen", 64)
        data.createDimension("nCells", columns)
        data.createVariable("xtime", "S1", ("Time", "StrLen"))
        for name in fields:
            data.createVariable(name, "f8", ("Time", "nCells"))
        for i, moment in enumerate(moments):
            data["xtime"][i] = nc.stringtochar(np.array([cases.stamp_of(moment).ljust(64)], "S64"))[0]
            for name in fields:
                data[name][i] = np.nan if name == bad else 1.0


# In place of init_atmosphere_model, atmosphere_model and cppmpas (test_large_*)
STAND_IN = """#!@PYTHON@
import os, sys, time
from pathlib import Path
import netCDF4 as nc
assert sys.stdin.read() == ""
FLAVOUR = Path(sys.argv[0]).resolve().parts[-3 if len(sys.argv) == 1 else -2]
assert os.environ["LD_PRELOAD"].endswith(f"/kit/libmvec_{FLAVOUR}.so"), os.environ["LD_PRELOAD"]
name, mpas = Path(sys.argv[0]).name, len(sys.argv) == 1
CP = "convection_permitting" in Path("namelist.atmosphere").read_text() if name != "init_atmosphere_model" else False
if mpas and name != "init_atmosphere_model":
    assert Path("MP_THOMPSON_x.DBL").is_file() == CP
elif not mpas:
    assert ("--thompson" in sys.argv, "ni,nr" in " ".join(sys.argv)) == (CP, CP)
def steps():  # of 1800 s, from the namelist or the command
    if not mpas:
        return int(sys.argv[sys.argv.index("--steps") + 1])
    text = Path("namelist.atmosphere").read_text().split("config_run_duration")[1].split("'")[1]
    days, clock = text.split("_") if "_" in text else ("0", text)
    h, m, s = map(int, clock.split(":"))
    return (int(days) * 86400 + h * 3600 + m * 60 + s) // 1800
def write(path, value):
    with nc.Dataset(path, "w", format="NETCDF3_64BIT_DATA") as data:
        data.createDimension("Time", None)
        data.createDimension("nCells", 4)
        for field in ("u", "rainc"):
            data.createVariable(field, "f8", ("Time", "nCells"))[0] = [value] * 4
if name == "init_atmosphere_model":
    sys.exit(write(Path.cwd() / (os.readlink(next(Path.cwd().glob("*.static.nc"))).split("/")[-1].replace("static", "init")), 0.5))
several = Path.cwd().name.endswith("4")
if mpas:
    Path("log.atmosphere.0000.out").write_text(" Timing for integration step: 1.0 s\\n")
for step in range(steps() + 1):
    write((Path.cwd() if mpas else Path(sys.argv[3])) / f"state.{step}.nc", step + (not mpas and step == 3 and "DIFFERENT" in os.environ))
    if not mpas and "EXTRA" in os.environ:
        write(Path(sys.argv[3]) / "state.99.nc", 0)
    time.sleep(float(os.environ.get("PACE", 0.3 if several else 1.5)))
    if mpas and several and step == 1 and "FAIL" in os.environ and os.environ["FAIL"] in str(Path.cwd()):
        sys.exit(9)
"""


class Scripts(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name)

    def test_acceptance(self):
        sides = [receipt("t-001", "11", "GenuineIntel"), receipt("t-002", "12", "AuthenticAMD")]
        sums, run = ("a" * 64, "b" * 64), {"GITHUB_RUN_ID": "13"}
        record = acceptance.make(sides, sums, 9, 5, run)
        acceptance.check(record, "t-002", "b" * 64)
        for tag, archive in (("t-002", "a" * 64), ("t-003", "b" * 64)):
            with self.assertRaises(acceptance.Refused):
                acceptance.check(record, tag, archive)

        def refused(change, archives=sums, environ=run):
            both = copy.deepcopy(sides)
            change(both)
            with self.assertRaises(acceptance.Refused):
                acceptance.make(both, archives, 9, 5, environ)

        refused(lambda s: s[1]["environment"]["cpu"].update(vendor_id="GenuineIntel"))
        refused(lambda s: s[1]["workflow"].update(GITHUB_RUN_ID="11"))
        refused(lambda s: s[1].update(tag="t-001"))
        refused(lambda s: s[1]["cases"]["RG30"].update(mesh_sha256="4" * 64))
        refused(lambda s: s[1]["build"].update(asset_sha256="4" * 64))
        refused(lambda s: s[1]["cases"].update(RG60=s[1]["cases"]["RG30"]))
        refused(lambda s: None, ("a" * 64, "a" * 64))
        refused(lambda s: None, sums, {})
        for change in (lambda r: r["comparison"].update(differences=1), lambda r: r.pop("comparison"), lambda r: r["releases"].pop()):
            broken = copy.deepcopy(record)
            change(broken)
            with self.assertRaises(acceptance.Refused):
                acceptance.check(broken)

    def test_one_large_case(self):
        self.assertEqual(cases.parse_cases("RG30"), ["RG30"])
        self.assertEqual(cases.parse_cases("RG480 RGCP480"), ["RG480", "RGCP480"])
        with self.assertRaises(ValueError):
            cases.parse_cases("RG30 RG480")
        self.assertEqual(cases.parse_cases("RGRE12C"), ["RGRE12C"])
        # one trial goes with a job of its own, but for the sets on 48 ranks: they are small, several share a job
        sets = {*cases.SET_CASES, *cases.MORE_SETS} - {"RGNMPP48"}
        self.assertEqual(set(cases.DISK_GIB) | sets, set(cases.ONE_TRIAL_CASES))
        self.assertFalse(sets & set(cases.DISK_GIB))
        self.assertEqual(cases.parse_cases("RGKFP48 RGOFFP48"), ["RGKFP48", "RGOFFP48"])

    def test_icosahedron(self):
        sys.path.insert(0, str(CI / "rg12"))
        import icosahedron
        g = (1 + 5 ** 0.5) / 2
        corners = icosahedron.unit(np.array([p for a in (1, -1) for b in (g, -g) for p in ((0, a, b), (a, b, 0), (b, 0, a))], "f8"))
        m = icosahedron.build(corners)
        self.assertEqual((len(m["dcEdge"]), len(m["areaTriangle"]), set(m["nEdgesOnCell"])), (30, 20, {5}))
        for name in ("areaCell", "areaTriangle"):
            self.assertAlmostEqual(m[name].sum(), 4 * np.pi, 12)
        with self.assertRaises(ValueError):
            icosahedron.build(icosahedron.unit(np.array([(a, b, c) for a in (1, -1) for b in (1, -1) for c in (1, -1)], "f8")))  # squares
        points = corners
        for cells in (42, 162):  # refined as NCAR's meshes are: the old cells first, then the middles of the edges
            points = np.concatenate([points, icosahedron.unit(points[m["cellsOnEdge"][:, 0] - 1] + points[m["cellsOnEdge"][:, 1] - 1])])
            m = icosahedron.build(points)
            self.assertEqual((len(points), sorted(m["nEdgesOnCell"])), (cells, [5] * 12 + [6] * (cells - 12)))
            self.assertAlmostEqual(m["areaCell"].sum(), 4 * np.pi, 11)

        for parts, cells in ((3, 92), (5, 252)):  # odd: no refinement of the 12 cells gives them
            points = icosahedron.cut(corners, parts)
            m = icosahedron.build(points)
            self.assertEqual((len(points), sorted(m["nEdgesOnCell"])), (cells, [5] * 12 + [6] * (cells - 12)))
            self.assertEqual(points[:12].tobytes(), icosahedron.unit(corners).tobytes())
            for name in ("areaCell", "areaTriangle"):
                self.assertAlmostEqual(m[name].sum(), 4 * np.pi, 11)
            self.assertGreater((m["kiteAreasOnVertex"] / m["areaTriangle"][:, None]).min(), 0.3)  # every vertex lies inside its triangle
            w = np.zeros((len(m["dcEdge"]),) * 2)
            for e, k in enumerate(m["nEdgesOnEdge"]):
                w[e, m["edgesOnEdge"][e, :k] - 1] = m["weightsOnEdge"][e, :k]
            w *= m["dcEdge"][:, None] / m["dvEdge"]
            self.assertLess(np.abs(w + w.T).max(), 1e-14)  # the Coriolis term does no work (Thuburn et al. 2009)
            self.assertAlmostEqual(m["dcEdge"].min() * 6371229.0, float(cases.TINY_MESHES[cells]), 0)
            self.assertEqual(icosahedron.nearest(points, points).tolist(), list(range(cells)))

    def test_coarse_cases(self):
        """Both suites, both ends of the time step, and lengths that are whole steps; the inputs of every case are known to inputs.sh."""
        inputs = (CI / "inputs.sh").read_text()
        for case, (suite, cells, dt) in cases.COARSE_CASES.items():
            forecast, history, checkpoint, rest = cases.COARSE_RUNS[dt]
            self.assertEqual((checkpoint + rest, forecast % dt, history % dt, checkpoint % dt), (forecast, 0, 0, 0), case)
            self.assertEqual(case in cases.THOMPSON_CASES, suite == "RGCP", case)
            self.assertEqual(cases.MESH_CASES[case][0], "x1.2562" if cells == 480 else f"x1.{cells}", case)
            self.assertRegex(inputs, rf"[ |]{case}[|)]")
        for case in cases.WARM_CASES:
            dt = float(cases.INTERVAL_CASES[case][0][1])
            self.assertEqual((dt > 120, round(dt / 90)), (True, 1), case)
            self.assertRegex(inputs, rf"[ |]{case}[|)]")

    def test_large_source(self):
        """ci/large: a commit that is not on main comes from submit.sh's bundle through source.sh, and nothing else does."""
        source, remote = self.path / "source", self.path / "remote.git"
        git = lambda *a: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-C", str(source), *a], check=True, capture_output=True,
                                        text=True).stdout.strip()
        subprocess.run(["git", "init", "-q", "-b", "main", str(source)], check=True)
        for text in "abc":
            (source / "f").write_text(text)
            git("add", "f")
            git("commit", "-q", "-m", text)
            if text == "a":
                subprocess.run(["git", "clone", "-q", "--bare", str(source), str(remote)], check=True)
                git("remote", "add", "origin", str(remote))
        main, middle, head = git("rev-parse", "HEAD~2"), git("rev-parse", "HEAD~1"), git("rev-parse", "HEAD")
        bundle = self.path / "b.bundle"
        run = lambda script, *a, **env: subprocess.run(["bash", str(CI / "large" / script), *map(str, a)], capture_output=True, text=True,
                                                       env={**os.environ, "CPPMPAS_URL": str(remote), **env})
        made = run("submit.sh", "x480", source, head, BUNDLE_ONLY=str(bundle))
        self.assertEqual(made.returncode, 0, made.stderr)
        sha = hashlib.sha256(bundle.read_bytes()).hexdigest()
        self.assertIn(sha, made.stdout)
        for n, (code, *args) in enumerate(((0, head, bundle, sha), (0, main), (1, head), (1, middle, bundle, sha), (1, head, bundle, "0" * 64),
                                           (2, head, bundle))):
            done = run("source.sh", self.path / f"out{n}", *args)
            self.assertEqual(done.returncode, code, (n, done.stderr))
            if code == 0:
                self.assertEqual((self.path / f"out{n}" / "f").read_text(), "c" if args[0] == head else "a")

    def test_stream_forms(self):
        """The input files of ci/rgsio's cases: every record of the source once, under the name MPAS gives it, and the inputs of every case."""
        inputs = (CI / "inputs.sh").read_text()
        for case, (base, steps, again) in cases.FORM_CASES.items():
            self.assertRegex(inputs, rf"[ |]{case}[|)]")
            self.assertEqual(steps % 6 and case not in ("RGSSTI", "RGSSTT", "RGSSTF", "RGLONE", "RGLREF"), 0, case)
        fields = ("sst", "rainc")
        stamps = [f"2026-10-{d}_{h:02}:00:00" for d, h in ((12, 0), (12, 6), (12, 12), (12, 18), (13, 0))]
        names = {"RGSSTI": [f"sfc.{s.replace(':', '.')}.nc" for s in stamps], "RGSSTT": ["sfc.2026-10-12.nc", "sfc.2026-10-13.nc"],
                 "RGSSTC": ["sfc.2026-10-12.nc", "sfc.2026-10-13.nc"],
                 "RGSSTF": ["sfc.11_21.nc", "sfc.12_03.nc", "sfc.12_09.nc", "sfc.12_15.nc", "sfc.12_21.nc"]}
        for case in names:
            trial = self.path / case
            for phase in ("sfc", "forecast"):
                (trial / phase).mkdir(parents=True)
            moments = [datetime.strptime(s, "%Y-%m-%d_%H:%M:%S") for s in stamps]
            write(trial / "sfc" / "s.nc", moments, fields)
            (trial / "forecast" / "s.nc").symlink_to("../sfc/s.nc")
            (trial / "plan.json").write_text(json.dumps({"case": case, "sfc": {"file": "s.nc"}}))
            cases.stage_forms(trial, "forecast")
            made = sorted((trial / "forecast").iterdir())
            self.assertEqual([p.name for p in made], names[case])
            self.assertEqual([s for p in made for s in cases.records(p)], stamps)
            with nc.Dataset(trial / "sfc" / "s.nc") as whole, nc.Dataset(made[-1]) as last:
                self.assertEqual(whole["sst"][-1].tobytes(), last["sst"][-1].tobytes())
        trial = self.path / "RGIAUN"
        for phase in ("iau", "forecast"):
            (trial / phase).mkdir(parents=True)
        write(trial / "iau" / "i.nc", [datetime(2026, 10, 12)], fields)
        (trial / "forecast" / "a.nc").symlink_to("../iau/i.nc")
        (trial / "plan.json").write_text(json.dumps({"case": "RGIAUN", "iau": {"file": "i.nc", "name": "a.nc", "restart_name": "b.nc", "fields": ["sst"]}}))
        cases.stage_forms(trial, "forecast")
        self.assertEqual(cases.records(trial / "forecast" / "a.nc"), ["2026-10-11_23:00:00", "2026-10-12_01:00:00"])
        with nc.Dataset(trial / "forecast" / "a.nc") as data:
            self.assertEqual((data["sst"][0] * 0.5).tobytes(), data["sst"][1].tobytes())
        trial = self.path / "RGFLT1"
        for phase in ("init", "forecast"):
            (trial / phase).mkdir(parents=True)
        write(trial / "init" / "i.nc", moments[:1], ("theta", "rho"))
        (trial / "forecast" / "i.nc").symlink_to("../init/i.nc")
        (trial / "plan.json").write_text(json.dumps({"case": "RGFLT1", "init_file": "i.nc"}))
        cases.stage_forms(trial, "forecast")
        with nc.Dataset(trial / "init" / "i.nc") as whole, nc.Dataset(trial / "forecast" / "i.nc") as made:
            self.assertEqual((made["theta"].dtype, made["rho"].dtype), ("f4", whole["rho"].dtype))
            self.assertEqual(whole["theta"][:].astype("f4").tobytes(), made["theta"][:].tobytes())
        self.assertEqual([cases.form_stamp(c, datetime(2000, 1, 1, 0, 0, 36)) for c in ("MWDIAG", "RGWA")], ["0000-01-01_00:00:36", "2000-01-01_00:00:36"])
        trial = self.path / "RGLONE"
        for phase in ("lbc", "forecast"):
            (trial / phase).mkdir(parents=True)
        for n, moment in enumerate(moments):
            write(trial / "lbc" / f"l{n}.nc", [moment], fields)
            (trial / "forecast" / f"l{n}.nc").symlink_to(f"../lbc/l{n}.nc")
        (trial / "plan.json").write_text(json.dumps({"case": "RGLONE", "lbc": {"files": [f"l{n}.nc" for n in range(5)]}}))
        cases.stage_forms(trial, "forecast")
        self.assertEqual([p.name for p in (trial / "forecast").iterdir()], ["lbc.nc"])
        self.assertEqual(cases.records(trial / "forecast" / "lbc.nc"), stamps)
        for case, name in (("RGAPX", "history.nc"), ("RGRATT", "r.nc")):
            trial = self.path / case
            for phase in ("forecast", "restart"):
                (trial / phase).mkdir(parents=True)
            write(trial / "forecast" / name, moments[:3] if case == "RGAPX" else moments[:1], ("theta_m", "ru_p"))
            (trial / "plan.json").write_text(json.dumps({"case": case, "input_restart": "r.nc"}))
            cases.stage_forms(trial, "restart")
            with nc.Dataset(trial / "forecast" / name) as a, nc.Dataset(trial / "restart" / name) as b:
                self.assertEqual(b.data_model, "NETCDF3_64BIT_DATA")
                self.assertEqual(a["ru_p"][:].tobytes(), b["ru_p"][:].tobytes())
                if case == "RGAPX":
                    self.assertTrue(b["user_field"].shape[0] == 3 and (b["user_field"][:] == 7).all())
                else:
                    self.assertEqual(b["ru_p"].long_name, "ru_p of the checkpoint")

    def test_acted(self):
        """Files of different streams, as the workflow acted reads them: no field is in all of them, and each count stays with its file."""
        sys.path.insert(0, str(CI / "large"))
        import large
        held = (("smois",), ("rainc", "cldfrac", "smois"), ("rthcuten", "smois"), ("rainc", "rthcuten"))
        files = []
        for n, names in enumerate(held):
            files.append(self.path / f"{n}.nc")
            write(files[-1], [START], names)
            with nc.Dataset(files[-1], "a") as data:
                for name in names:
                    data[name][0] = 0.0
                if n == 2:
                    data["rthcuten"][0, 0] = data["smois"][0, 1] = 1.0
                if n == 3:
                    data["rainc"][0] = 1.0
        table = large.acted(files, self.path, "reference")
        text = (self.path / "session.log").read_text()
        whole = int(np.prod(nc.Dataset(files[3])["rainc"].shape[1:2]))
        self.assertEqual(table["new Tiedtke convection"], {"rainc": [0, None, whole], "rthcuten": [None, 1, 0]})
        self.assertEqual(table["Noah land surface"], {"smois": [0, 1, None]})
        self.assertIn(f"new Tiedtke convection: acted first in step 2; rainc 0 - {whole}, rthcuten - 1 0", text)
        self.assertIn("cloud fraction: DID NOT ACT; cldfrac 0 - -", text)

    def test_large_table(self):
        sys.path.insert(0, str(CI / "large"))
        import large
        (self.path / "r").mkdir()
        script = "import time\nfor n in range(3):\n    open(f'state.{n}.nc', 'w').close()\n    time.sleep(1.2)"
        row = large.execute([sys.executable, "-c", script], self.path / "r", {}, self.path, "t", lambda: len(list((self.path / "r").glob("state.*.nc"))))
        self.assertEqual(len(row["between_files"]), 2)
        self.assertTrue(all(0.6 <= x <= 2.5 for x in row["between_files"]), row)
        text = large.table([{"run": "single1", "mpas": {**row, "step_seconds": [1.0, 2.0]}, "cppmpas": row}])
        self.assertEqual(len(text.splitlines()), 4)

    def test_large_stops(self):
        """A program that gets no stdin, one without CPU time, one without new files and nearly idle, one that is silent and busy and goes on, one that the guard stops with its children."""
        sys.path.insert(0, str(CI / "large"))
        import large
        run = lambda code, **more: large.execute(["bash", "-c", code], self.path, {}, self.path, "t", lambda: 0, **more)
        mine, (end, other) = os.dup(0), os.pipe()  # a stdin with a line in it, as inside a `while read` loop
        os.write(other, b"line\n")
        os.close(other)
        os.dup2(end, 0)
        try:
            run("! read -r line")
        finally:
            os.dup2(mine, 0)
        # by hand: also a rank that its launcher has left behind
        threading.Timer(1.5, (self.path / "CANCEL_t").touch).start()
        with self.assertRaisesRegex(RuntimeError, "stopped by hand"):
            run("(setsid sleep 63.75 &); exec sleep 62.75", times=(50, 0))
        self.assertNotRegex(subprocess.run(["ps", "-eo", "args"], capture_output=True, text=True).stdout, r"(?m)^sleep 6[23]\.75$")
        self.assertFalse((self.path / "CANCEL_t").exists())
        for name, value in (("STALL_SECONDS", 2), ("STALL_FACTOR", 1)):
            self.addCleanup(setattr, large, name, getattr(large, name))
            setattr(large, name, value)
        with self.assertRaisesRegex(RuntimeError, "CPU time"):
            run("sleep 60 & wait", times=(50, 0))
        with self.assertRaisesRegex(RuntimeError, "no new file for 4 s"):
            run(f"exec {sys.executable} -c 'import time\nwhile True:\n    e = time.process_time() + 0.15\n    while time.process_time() < e: pass\n    time.sleep(0.8)'",
                times=(4, 0))
        for name, value in (("BUSY", 0.3),):  # this machine may be loaded
            self.addCleanup(setattr, large, name, getattr(large, name))
            setattr(large, name, value)
        run("timeout 9 bash -c 'while :; do :; done'; true", times=(3, 0))  # MPAS's start on one rank at 15 km: silent for long, but busy
        self.assertIn("no new file for 3 s, longer than expected", (self.path / "session.log").read_text())
        stop = threading.Event()
        threading.Timer(1, stop.set).start()
        with self.assertRaises(large.Stopped):
            run("sleep 61.25 & wait", times=(50, 0), stop=stop)
        self.assertNotIn("61.25", subprocess.run(["ps", "-eo", "args"], capture_output=True, text=True).stdout)

    def large_session(self, name, guard="", **behaviour):
        """A session of ci/large with stand-ins for the programs: each writes made-up files where MPAS and CPPMPAS write theirs."""
        kit, stand = self.path / "kit", CI / "large"
        for flavour in ("double", "single"):
            for directory in (f"mpas/{flavour}/bin", f"mpas/{flavour}/tables", f"cppmpas/{flavour}"):
                (kit / directory).mkdir(parents=True)
            for program in (f"mpas/{flavour}/bin/init_atmosphere_model", f"mpas/{flavour}/bin/atmosphere_model", f"cppmpas/{flavour}/cppmpas",
                            f"cppmpas/{flavour}/cppmpas_mpi"):
                (kit / program).write_text(STAND_IN.replace("@PYTHON@", sys.executable))
                (kit / program).chmod(0o755)
            (kit / "thompson" / flavour).mkdir(parents=True)
            (kit / "thompson" / flavour / "MP_THOMPSON_x.DBL").touch()
        (kit / "inputs").mkdir()
        (self.path / "bin").mkdir()
        (self.path / "bin" / "mpiexec").write_text('#!/bin/bash\nwhile [ "$1" != -n ]; do shift; done\nshift 2\nexec "$@"\n')
        (self.path / "bin" / "mpiexec").chmod(0o755)
        env = {**os.environ, "PATH": f"{self.path / 'bin'}:{os.environ['PATH']}", "GUARD_GIB": guard, **behaviour}
        done = subprocess.run([sys.executable, str(stand / "large.py"), "session", name, str(kit), str(self.path / "work"), str(self.path / "results")],
                              capture_output=True, text=True, env=env, timeout=100)
        return done.returncode, done.stdout + done.stderr

    def order(self, log):
        """starts and ends of the programs, in order"""
        words = []
        for line in log.splitlines():
            if len(parts := line.split()) > 2 and parts[1].endswith(":") and parts[2] in ("starts,", "ended", "stopped"):
                words.append(parts[1][:-1] + {"starts,": "+", "ended": "-", "stopped": "!"}[parts[2]])
        return words

    def test_large_beside(self):
        code, log = self.large_session("x480b")
        self.assertEqual(code, 0, log)
        words = self.order(log)
        self.assertLess(words.index("cppmpas_double1+"), words.index("mpas_double1-"))
        self.assertGreater(words.index("mpas_double4+"), max(words.index("mpas_double1-"), words.index("cppmpas_double1-")))
        self.assertGreater(words.index("cppmpas_double4+"), words.index("mpas_double4-"))
        self.assertFalse((self.path / "results" / "GUARD").exists())
        self.assertEqual(list((self.path / "work").glob("double*/**/state.*.nc")), [])
        lines = (self.path / "results" / "digests.txt").read_text().splitlines()
        both = lambda other: sorted(x.replace("/cppmpas/", "/").split()[0] for x in lines if ("/cppmpas/" in x) == other and "init" not in x)
        self.assertEqual(both(True), both(False))  # the digests of both programs
        self.assertEqual(len({x.replace("/cppmpas/", "/") for x in lines if "/state." in x}), len(both(True)))
        lines = [x for x in lines if "/cppmpas/" not in x]
        self.assertEqual(sorted({x.split()[0] for x in lines}), sorted([f"double{r}/state.{n}.nc" for r in (1, 4) for n in range(4)]
                                                                       + ["init_double/x1.2562.init.nc"]))

    def test_large_series(self):
        """x15's plan: one program at a time, one step on one rank and two on several; the guard stops nothing that runs alone."""
        code, log = self.large_session("x480", "0.01")
        self.assertEqual(code, 0, log)
        self.assertEqual(self.order(log), [p + x for p in ("init_double", "mpas_double1", "cppmpas_double1", "mpas_double4", "cppmpas_double4") for x in "+-"])
        self.assertIn("mpas_double4 runs alone: it goes on", log)
        self.assertFalse((self.path / "results" / "GUARD").exists())
        for ranks, steps in ((1, 1), (4, 2)):
            record = json.loads((self.path / "results" / f"double{ranks}.json").read_text())
            self.assertEqual((record["steps"], record["files"], record["different"]), (steps, steps + 1, 0))
        files = {x.split()[0] for x in (self.path / "results" / "digests.txt").read_text().splitlines() if "/cppmpas/" not in x}
        self.assertEqual(files, {"init_double/x1.2562.init.nc", *(f"double1/state.{n}.nc" for n in range(2)), *(f"double4/state.{n}.nc" for n in range(3))})
        sys.path.insert(0, str(CI / "large"))
        import large
        self.assertEqual((large.SESSIONS["x15"][5], large.SESSIONS["x15"][3]), ("series", (1, 2)))
        self.assertLess(max(large.forecast("x15", 120).values()), 24000 - 1800)

    def test_large_several_alone(self):
        """The programs on several ranks run one after another and beside nothing, FP32 last; x30i ends inside its limit."""
        sys.path.insert(0, str(CI / "large"))
        self.addCleanup(sys.path.remove, str(CI / "large"))
        import large
        order = large.plan("x30i")

        def before(program):
            direct = {d.split(":")[0] for d in order[program][0]}
            return direct.union(*map(before, direct))
        several = ["mpas_double48", "cppmpas_double48", "mpas_single48", "cppmpas_single48"]
        self.assertEqual([p for p in order if p.endswith("48")], several)
        one = {p for p in order if p.endswith("1") or p.startswith("init")}
        for i, program in enumerate(several):
            self.assertEqual(before(program), one | set(several[:i]), program)
        self.assertLess(max(large.forecast("x30i", 26).values()), 10200 - 600)

    def test_large_guard(self):
        code, log = self.large_session("x480b", "0.01")
        self.assertEqual(code, 0, log)
        words = [w for w in self.order(log) if "4" not in w and "init" not in w]
        self.assertEqual(words, ["mpas_double1+", "cppmpas_double1+", "cppmpas_double1!", "mpas_double1-", "cppmpas_double1+", "cppmpas_double1-"])
        self.assertLess(self.order(log).index("cppmpas_double1-"), self.order(log).index("mpas_double4+"))
        self.assertTrue((self.path / "results" / "GUARD").exists())

    def test_large_guard_last(self):
        code, log = self.large_session("x480i", "0.01")
        self.assertEqual(code, 0, log)
        words = self.order(log)
        self.assertIn("mpas_single1!", words)
        self.assertEqual(words[-8:], [f"{p}_single{n}{x}" for n in (1, 4) for p in ("mpas", "cppmpas") for x in "+-"])
        self.assertNotIn("mpas_double1!", words)

    def test_large_parts(self):
        """x442b's plan: each part has its digests, verdict and steps; the initial files are made once; a part that fails keeps none away."""
        code, log = self.large_session("x480pb", PACE="0.15", FAIL="x480cp/double4")
        self.assertEqual(code, 1, log)
        results = self.path / "results"
        self.assertEqual(self.verdicts(), ["x480cp: not complete or different: cppmpas_double4, double4, mpas_double4", "x480ml: every file the same"], log)
        files = lambda part: {x.split()[0] for x in (results / part / "digests.txt").read_text().splitlines() if "/cppmpas/" not in x}
        states = lambda run, steps: {f"{run}/state.{n}.nc" for n in range(steps + 1)}
        inits = {f"init_{f}/x1.2562.init.nc" for f in ("double", "single")}
        self.assertEqual(files("x480ml"), inits | states("double4", 12) | states("single4", 12))
        # the file that was being written when the run failed may be cut off: no digest of it
        self.assertEqual(files("x480cp"), inits | states("double1", 3) | states("single1", 3) | states("double4", 0) | states("single4", 12))
        self.assertEqual(log.count("init_single: ended with 0"), 1, log)
        self.assertRegex(log, r"ALL OF x480pb: 1 of 2 parts .*files kept in work: x480cp/double4 and x480cp/double4/cppmpas")
        self.assertEqual(log.count("init_single: made before"), 1, log)
        self.assertEqual(len(list((self.path / "work" / "inits" / "x1.2562").glob("init_*/DONE"))), 2)

    def test_large_parts_single(self):
        """x442a's plan: 48 ranks, then one rank, one program at a time, FP32 only, from one initial file."""
        code, log = self.large_session("x480pa", PACE="0.15")
        self.assertEqual(code, 0, log)
        self.assertEqual(self.verdicts(), ["x480s: every file the same", "x480s1: every file the same"], log)
        self.assertEqual(self.order(log), [p + x for p in ("init_single", "mpas_single4", "cppmpas_single4", "mpas_single1", "cppmpas_single1") for x in "+-"
                                           ] [:6] + ["init_single+"] + [p + x for p in ("mpas_single1", "cppmpas_single1") for x in "+-"])
        for part, run, steps in (("x480s", "single4", 2), ("x480s1", "single1", 1)):
            files = {x.split()[0] for x in (self.path / "results" / part / "digests.txt").read_text().splitlines() if "/cppmpas/" not in x}
            self.assertEqual(files, {"init_single/x1.2562.init.nc", *(f"{run}/state.{n}.nc" for n in range(steps + 1))})

    def verdicts(self):
        return [line.split(" session ")[1] for line in (self.path / "results" / "verdicts.txt").read_text().splitlines()]

    def test_large_parts_guard(self):
        """The guard ends a part, also with one program running, and the next part goes on."""
        code, log = self.large_session("x480pb", "0.01", PACE="0.1")
        self.assertEqual(code, 1, log)
        self.assertEqual([v.split(":")[0] for v in self.verdicts()], ["x480cp", "x480ml"], log)
        self.assertTrue(all("not complete" in v for v in self.verdicts()))
        self.assertEqual(log.count("is not run"), 2, log)
        self.assertIn("ALL OF x480pb: 0 of 2 parts with every file the same, NOT COMPLETE", log)
        # none of this session's programs is left; other tests and other users of this machine may run theirs
        self.assertNotIn(str(self.path / "kit"), subprocess.run(["ps", "-eo", "args"], capture_output=True, text=True).stdout)

    def test_large_parts_plan(self):
        """What was agreed for x442a and x442b: the order, the steps, 30 % over the expected time under 30 USD, the limits, the memory of the machine."""
        sys.path.insert(0, str(CI / "large"))
        self.addCleanup(sys.path.remove, str(CI / "large"))
        import large
        self.assertEqual((large.PARTS["x442a"], large.PARTS["x442b"]), (("x15s", "x15s1"), ("x30cp", "x30ml")))
        self.assertEqual([large.SESSIONS[p][3] for p in ("x15s", "x15s1", "x30cp", "x30ml")], [(1, 2), (1, 2), (3, 12), (3, 12)])
        for session in ("x442a", "x442b"):
            end = max(large.forecast_parts(session, 60).values())
            self.assertLess(end, 5.7 * 3600)
            self.assertLess(1.3 * end / 3600 * 3.98, 30)
            limit = int(re.search(rf"{session}\) limit=(\d+)", (CI / "large" / "run.sh").read_text())[1])
            self.assertTrue(1.3 * end < limit < 1.35 * end, (session, end, limit))
            for part in large.PARTS[session]:
                order = list(large.plan(part))
                most = max(large.expected(part, p, 60)[0] for p in order)
                pair = sum(sorted((large.expected(part, p, 60)[0] for p in order if p.endswith("1")), reverse=True)[:2])
                self.assertLess(most if part == "x15s1" else max(most, pair), large.SESSIONS[part][6] - 50, part)
        # MPAS's start on one rank grows with the square of the cells: at least the 2,320 s that were not enough at 15 km; on 48 ranks it does not
        self.assertGreater(large.expected("x15s1", "mpas_single1", 60)[1], 2320)
        self.assertLess(large.expected("x15s", "mpas_single48", 60)[1], 200)
        # 30 minutes: the second radiation call is inside the 12 steps, not inside 3
        _, _, steps, _ = large.expected("x30ml", "mpas_double48", 60)
        self.assertEqual([i for i, x in enumerate(steps, 1) if x == steps[0]], [1, 11])

    def test_large_different(self):
        code, log = self.large_session("x480b", DIFFERENT="1")
        self.assertEqual(code, 1, log)
        self.assertIn("double1 state.3.nc: DIFFERENT DATA-DIFF u value bytes differ", log)
        self.assertEqual(len(list((self.path / "work" / "double1").glob("state.*.nc"))), 4)

    def test_large_extra(self):
        """A file that only CPPMPAS wrote is a difference, and nothing is deleted."""
        code, log = self.large_session("x480b", EXTRA="1", PACE="0.1")
        self.assertEqual(code, 1, log)
        self.assertIn("only from CPPMPAS: ['state.99.nc']", log)
        self.assertGreater(len(list((self.path / "work" / "double1").glob("state.*.nc"))), 0)

    def test_large_failed(self):
        code, log = self.large_session("x480b", FAIL="double4")
        self.assertEqual(code, 1, log)
        self.assertIn("cppmpas_double4: not run", log)
        self.assertIn("double4/state.0.nc", (self.path / "results" / "digests.txt").read_text())

    def test_large_preload(self):
        """The library of each precision defines what MPAS's programs of that precision call (their calls as read from mpas-8.4.2-*-7be24aab...)."""
        double = {"init_atmosphere_model": "2v_acos 2v_asin 2v_cos 2v_exp 2v_sin 2vv_pow", "atmosphere_model": "2v_atan 2v_cos 2v_exp 2v_log 2v_log10 2v_sin 2vv_pow"}
        single = {"init_atmosphere_model": "2v_acos 2v_sin 4v_cosf 4v_expf 4v_sinf 4vv_powf",
                  "atmosphere_model": "2v_cos 2v_exp 2v_log 2v_log10 2vv_pow 4v_atanf 4v_cosf 4v_expf 4v_logf 4v_sinf 4vv_powf"}
        kit = self.path / "kit"

        def program(flavour, name, calls):
            path = kit / "mpas" / flavour / "bin" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            names = [f"_ZGVbN{c}" for c in calls.split()]
            code = "".join(f"void {n}(void);\n" for n in names) + "int main(void) {" + "".join(f"{n}();" for n in names) + "}\n"
            subprocess.run(["gcc", "-x", "c", "-", "-o", str(path), "-Wl,--no-as-needed", "-lmvec", "-lm"], input=code, text=True, check=True)

        for flavour, programs in (("double", double), ("single", single)):
            for name, calls in programs.items():
                program(flavour, name, calls)
        subprocess.run(["bash", str(CI / "large" / "preload.sh"), str(CI), str(kit)], check=True)
        check = lambda: subprocess.run([sys.executable, str(CI / "large" / "large.py"), "preload", str(kit)], capture_output=True, text=True)
        done = check()
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        right = (kit / "libmvec_single.so").read_bytes()
        (kit / "libmvec_single.so").write_bytes((kit / "libmvec_double.so").read_bytes())  # the old kit
        done = check()
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        for name, function in (("atmosphere_model", "N4vv_powf"), ("init_atmosphere_model", "N4vv_powf"), ("init_atmosphere_model", "N2v_acos")):
            self.assertIn(f"\nsingle {name}: libmvec_single.so does not define _ZGVb{function}\n", done.stdout)
        (kit / "libmvec_single.so").write_bytes(right)
        program("double", "atmosphere_model", double["atmosphere_model"] + " 2v_acos")  # allowed for init_atmosphere_model alone
        self.assertIn("double atmosphere_model: libmvec_double.so does not define _ZGVbN2v_acos", check().stdout)
        (kit / "mpas" / "double" / "bin" / "atmosphere_model").write_text("no program")
        self.assertNotEqual(check().returncode, 0)

    def test_digests(self):
        write(self.path / "a.nc", [START], ("u", "w"))
        new, old = self.path / "new", self.path / "old"
        run = lambda *a: subprocess.run([sys.executable, str(CI / "large" / "digests.py"), *map(str, a)], capture_output=True, text=True)
        self.assertEqual(run("write", self.path, new, self.path / "a.nc").returncode, 0)
        text = new.read_text()
        self.assertEqual(text.splitlines()[1], "a.nc u float64 1x4 " + hashlib.sha256(np.ones(4).tobytes()).hexdigest())
        for changed, code, found in ((text, 0, "3 variables the same, 0"), (text + "double1/cppmpas/b.nc u f 1 " + "0" * 64 + "\n", 0, "3 variables the same, 0"),
                                     ("".join("extra/" + x for x in text.splitlines(True)), 0, "3 variables"),
                                     (text[:-3] + "xx\n", 1, "1 of 3 DIFFERENT: w values"), (text.replace("a.nc w", "a.nc v"), 1, "only in the new"),
                                     (text + text.replace("a.nc", "b.nc"), 1, "b.nc: only in the reference"), ("", 1, "a.nc: only in the new"),
                                     (text + text[:-3] + "xx\n", 1, "listed twice"), (text[:-9], 1, "not a line")):
            old.write_text(changed)
            if "only in the" in found and ".nc: only" in found and changed:
                self.assertEqual(run("common:1", new, old).returncode, 0, found)  # files of one side do not count
            done = run("compare", new, old)
            self.assertEqual((done.returncode, found in done.stdout + done.stderr), (code, True), (found, done.stdout, done.stderr))

    def test_large_run(self):
        """run.sh with stand-ins for Docker and the kit: a normal end, the limit, the limit after the guard, the wrong vendor; a loop's stdin stays."""
        machine = self.path / "machine"
        (machine / "kit").mkdir(parents=True)
        (machine / "bin").mkdir()
        (machine / "bin" / "docker").write_text(
            '#!/bin/bash\ncase "$1" in\nrun) cat > "$RESULTS/stdin"; [ -z "$STRIKE" ] || touch "$RESULTS/GUARD"; exec sleep "$LASTS" ;;\nkill) pkill -f "^sleep $LASTS\\$" ;;\nesac\nexit 0\n')
        (machine / "bin" / "docker").chmod(0o755)
        (machine / "kit" / "image.tar").write_text("x")
        shell = lambda code, **env: subprocess.run(["bash", "-c", code], cwd=machine, capture_output=True, text=True, timeout=60,
                                                   env={**os.environ, "PATH": f"{machine / 'bin'}:{os.environ['PATH']}", "NO_STOP": "1", "STRIKE": "", **env})
        made = shell(f"cp {CI / 'large' / 'run.sh'} . && (cd kit && sha256sum image.tar > SHA256SUMS) && tar -cf - kit | zstd -q > large-x480.tar.zst.part00 "
                     "&& echo c > SOURCE && echo x > docker-static.tgz && sha256sum large-* SOURCE run.sh docker-static.tgz > SHA256SUMS && rm -r kit")
        self.assertEqual(made.returncode, 0, made.stderr)
        for lasts, strike, limits, code, least, most in (("1.51", "", ("30", "0"), 0, 1, 15), ("45.52", "", ("4", "20"), 1, 3, 12), ("45.53", "1", ("4", "5"), 1, 8, 18)):
            begin = time.monotonic()
            done = shell("printf '%s\\n' a b | { read -r x; bash run.sh x480; c=$?; read -r x; echo \"left: $x\"; exit $c; }; c=$?; rm -r results/GUARD kit; exit $c",
                         LASTS=lasts, STRIKE=strike, LIMIT_SECONDS=limits[0], GUARD_EXTRA_SECONDS=limits[1], LOOK_SECONDS="1")
            took = time.monotonic() - begin
            self.assertEqual(done.returncode, code, done.stdout + done.stderr)
            self.assertTrue(least <= took <= most, (took, done.stdout))
            self.assertIn("left: b", done.stdout)
            self.assertEqual((machine / "results" / "stdin").read_text(), "")
            self.assertEqual("s more were given\n" in done.stdout, bool(strike), done.stdout)
        # the limit is moved while the session runs: later than its first end, and nonsense in the file changes nothing
        begin = time.monotonic()
        done = shell("(sleep 2; echo x > LIMIT_END; sleep 2; echo $(($(date +%s) + 7)) > LIMIT_END) & bash run.sh x480; c=$?; rm -r kit; exit $c",
                     LASTS="45.54", LIMIT_SECONDS="6", LOOK_SECONDS="1")
        took = time.monotonic() - begin
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertEqual(done.stdout.count("The limit is moved to"), 1, done.stdout)
        self.assertTrue(10 <= took <= 22, (took, done.stdout))
        other = {"GenuineIntel": "AuthenticAMD", "AuthenticAMD": "GenuineIntel"}[re.search(r"vendor_id\s*: (\S+)", Path("/proc/cpuinfo").read_text())[1]]
        done = shell("bash run.sh x480", LASTS="1", REQUIRE_CPU_VENDOR=other)
        self.assertEqual(done.returncode, 3)
        self.assertIn("nothing was run", done.stdout)
        done = shell("bash run.sh x442", LASTS="1")
        self.assertEqual((done.returncode, "x442a and x442b" in done.stderr), (2, True))
        done = shell("mkdir work; bash run.sh x480; c=$?; rmdir work; exit $c", LASTS="1")
        self.assertEqual((done.returncode, "earlier session" in done.stdout), (3, True))
        done = shell("bash run.sh x480; c=$?; rm -r kit; exit $c", LASTS="1", SAVE_COMMAND="false")
        self.assertEqual(done.returncode, 6, done.stdout)
        done = shell("bash run.sh x15", LASTS="1")
        self.assertEqual(done.returncode, 3)
        self.assertIn("Less than 770 GiB", done.stdout)

    def test_too_late(self):
        log = self.path / "log"
        line = " Timing for integration step: {} s\n"
        log.write_text(line.format("500.0") + line.format("100.0") + line.format("0.1200E+03"))
        self.assertIsNone(ref.too_late(log, 12, 0, 991))  # 9 steps of 110 s
        self.assertIn("3 of 12", ref.too_late(log, 12, 0, 989))
        self.assertIsNone(ref.too_late(log, 3, 0, 1))
        self.assertIsNotNone(ref.too_late(self.path / "none", 12, 5, 5))
        log.write_text(line.format("5000.0"))
        self.assertIsNone(ref.too_late(log, 12, 0, 10))

    def test_watchdog_stops_the_run(self):
        ref.time.sleep, sleep = (lambda s: sleep(min(s, 0.2))), time.sleep
        self.addCleanup(lambda: setattr(time, "sleep", sleep))
        (self.path / "log.atmosphere.0000.out").write_text(" Timing for integration step: 50.0 s\n" * 3)
        stopped, begin = [], time.monotonic()
        status, _ = ref.run_measured(["sh", "-c", "sleep 60 & wait"], lambda p: ref.watch(p, self.path, 12, time.time() + 100, stopped),
                                     start_new_session=True)
        self.assertNotEqual(status, 0)
        self.assertLess(time.monotonic() - begin, 20)
        self.assertEqual(len(stopped), 1)
        self.assertEqual(ref.run_measured(["true"], lambda p: ref.watch(p, self.path, 12, time.time() + 1e6, []))[0], 0)

    def test_streams(self):
        """The files and records of ci/rgpop4's streams as the published 4-rank cases have them: 11 with 20 and 9 with 18."""
        dt, half = 600, 12 * 600
        text = (CI / "rgpop4" / "streams.atmosphere").read_text().replace("@INPUT@", "init.nc")
        for key, seconds in (("@EVERY@", 4 * dt), ("@BUDGET@", 8 * dt), ("@CHECKPOINT@", half)):
            text = text.replace(key, cases.duration(seconds))
        (self.path / "plan.json").write_text(json.dumps({"case": "TEST", "dt_seconds": dt, "steps_per_run": 24}))
        totals = []
        for phase, begin in ((cases.STREAMS_PHASE, START), (cases.RESTART_PHASE, START + timedelta(seconds=half))):
            run = self.path / phase
            run.mkdir()
            (run / "streams.atmosphere").write_text(text)
            (run / "namelist.atmosphere").write_text(f"&nhyd_model\n    config_start_time = '{cases.stamp_of(begin)}'\n/\n")
            for name in ("output", "diagnostics"):
                (run / f"stream_list.atmosphere.{name}").write_text("theta\n")
            at = lambda *steps: [begin + timedelta(seconds=s * dt) for s in steps]
            name = lambda stem, moment: run / cases.expand(f"{stem}.{cases.STAMP}.nc", moment)
            write(name("pool", begin), at(*range(0, 25, 4)), ["swdnb"])
            write(name("pv", begin), at(0, 8, 16, 24), ["cldfrac_low_UPP"])
            write(name("fin", at(24)[0]), at(24), ["swdnb"])
            for stem in ("history", "diag"):
                for moment in at(0, 12, 24)[0 if phase == cases.STREAMS_PHASE else 1:]:
                    write(name(stem, moment), [moment], ["theta"])
            for moment in at(12, 24):
                write(name("restart", moment), [moment], ["theta"])
            files = len(list(run.glob("*.nc")))
            totals.append((files, 2 * files, 20 if phase == cases.STREAMS_PHASE else 18))
        self.assertEqual([t[0] for t in totals], [11, 9])
        cases.CHECKED_STREAMS_CASES["TEST"] = tuple(totals)
        self.addCleanup(cases.CHECKED_STREAMS_CASES.pop, "TEST")
        cases.check_streams_written(self.path)
        last = self.path / cases.STREAMS_PHASE / cases.expand(f"fin.{cases.STAMP}.nc", START + timedelta(hours=4))
        last.unlink()
        with self.assertRaisesRegex(ValueError, "was not written"):
            cases.check_streams_written(self.path)
        write(last, [START + timedelta(hours=4)], ["swdnb"], bad="swdnb")
        with self.assertRaisesRegex(ValueError, "not finite"):
            cases.check_streams_written(self.path)
        last.unlink()
        write(last, [START + timedelta(hours=3)], ["swdnb"])
        with self.assertRaisesRegex(ValueError, "holds"):
            cases.check_streams_written(self.path)
        last.unlink()
        write(last, [START + timedelta(hours=4)], ["swdnb", "other"])
        with self.assertRaisesRegex(ValueError, "variables"):
            cases.check_streams_written(self.path)

    def test_nca(self):
        plan = {"case": "T", "nca_interval_seconds": 1800, "dt_seconds": 90, "forecast_seconds": 1800}
        for minutes in (0, 30):
            moment = START + timedelta(minutes=minutes)
            write(self.path / cases.expand(f"nca.{cases.STAMP}.nc", moment), [moment], ["nca"])
        start = cases.time_value(cases.stamp_of(START))
        with self.assertRaisesRegex(ValueError, "no column"):  # 1 s is less than a step
            cases.validate_nca(self.path, plan, start)
        with nc.Dataset(self.path / cases.expand(f"nca.{cases.STAMP}.nc", START + timedelta(minutes=30)), "a") as data:
            data["nca"][0] = [0.0, 1800.0, 2430.0, -100.0]
        cases.validate_nca(self.path, plan, start)

    def test_counts(self):
        row = lambda most, first: " ".join("7" if n == 0 else "1" if n == min(most, 32) else "0" for n in range(33))
        line = lambda n, most=40, first=3: f"call {n} max_passes {most} column 5 max_first {first} grew 0 passes {row(most, 0)} first {row(first, 0)}"
        path = self.path / "kessler_count.txt"
        path.write_text("\n".join(line(n) for n in (1, 2, 3)) + "\n")
        calls = count.read_counts(path, 3, 8)
        self.assertEqual((calls[0][0], calls[0][5]), (40, 3))
        self.assertIn("most sub-steps 40", count.summary("steps", calls)[0])
        for steps, columns in ((4, 8), (2, 8), (3, 9)):
            with self.assertRaises(ValueError):
                count.read_counts(path, steps, columns)
        path.write_text(line(1).replace("max_first 3", "max_first 4") + "\n")
        with self.assertRaises(ValueError):
            count.read_counts(path, 1, 8)

    def test_warm(self):
        import xml.etree.ElementTree as ET
        root = ET.Element("streams")
        cases.add_stream(root, "warm", cases.WARM_STREAM, "00:02:10")
        self.assertEqual([(x.tag, x.get("name")) for x in root[0]], [("var", "xtime"), ("var", "theta"), ("var", "pressure"), ("var_array", "scalars")])
        plan = {"case": "T", "dt_seconds": 130, "forecast_steps": 2}
        for n in range(3):
            moment = START + timedelta(seconds=130 * n)
            write(self.path / cases.expand(f"warm.{cases.STAMP}.nc", moment), [moment], cases.WARM_FIELDS)
        start = cases.time_value(cases.stamp_of(START))

        def state(n, **values):
            with nc.Dataset(self.path / cases.expand(f"warm.{cases.STAMP}.nc", START + timedelta(seconds=130 * n)), "a") as data:
                for name, value in {"theta": 280.0, "pressure": 1.0e5, "qc": 1.0e-4, "qr": 0.0, "qs": 0.0, "qg": 0.0, **values}.items():
                    data[name][0] = value

        for n in range(3):
            state(n)
        with self.assertRaisesRegex(ValueError, "no cell"):
            cases.validate_warm(self.path, plan, start)
        state(2, qs=1.0e-4)  # the last state enters no call
        state(1, qs=1.0e-4, theta=270.0)
        with self.assertRaisesRegex(ValueError, "no cell"):
            cases.validate_warm(self.path, plan, start)
        state(1, qg=1.0e-4)
        cases.validate_warm(self.path, plan, start)

        path = self.path / "warm_count.txt"
        path.write_text("call 1 levels 9 snow 0 graupel 0\ncall 2 levels 9 snow 2 graupel 0\n")
        self.assertEqual(warm.read_warm(path, 2), [(9, 0, 0), (9, 2, 0)])
        with self.assertRaises(ValueError):
            warm.read_warm(path, 3)
        path.write_text("call 1 levels 9 snow 0 graupel 0\n")
        with self.assertRaisesRegex(ValueError, "moved nothing"):
            warm.read_warm(path, 1)

    def test_gocart(self):
        """RGTHAW: nifa zero in the init file, its profile's line and nwfa's GOCART line in the logs."""
        for directory in ("package", "init", "steps", "forecast"):
            (self.path / directory).mkdir()
        (self.path / "package" / "g").write_text("x")
        (self.path / "init" / "g").symlink_to(Path("..") / "package" / "g")
        (self.path / "init" / "log.init_atmosphere.0000.out").write_text("ok\n")
        init = self.path / "init" / "i.nc"
        write(init, [START], ["nwfa", "nifa"])
        cases.zero_field(init, "nifa")
        with self.assertRaisesRegex(ValueError, "zero already"):
            cases.zero_field(init, "nifa")
        log = [cases.GOCART_LOG[0], cases.PROFILE_LOG["nifa"]]
        plan = {"init_file": "i.nc", "gocart": {"file": "g", "zero": "nifa", "log": log}}
        for phase in ("steps", "forecast"):
            (self.path / phase / "log.atmosphere.0000.out").write_text("\n".join(log))
        cases.validate_gocart(self.path, plan, ("steps", "forecast"))
        for change in ({"zero": "nwfa"}, {"zero": None}, {"log": list(cases.GOCART_LOG)}):
            with self.assertRaises(ValueError):
                cases.validate_gocart(self.path, {**plan, "gocart": {**plan["gocart"], **change}}, ("steps", "forecast"))

    def test_gocart_both(self):
        """RGTHAG and RGCPTHAG, in single precision too: one rank, both aerosols kept, steps, and a restart from the cold start's own checkpoint."""
        for case, checkpoint in (("RGTHAG", 43200), ("RGCPTHAG", 43800)):
            self.assertIn(case, cases.GOCART_CASES)
            for table in (cases.ZERO_AEROSOL, cases.PARALLEL_CASES, cases.NO_STEPS_CASES):
                self.assertNotIn(case, table)
            forecast, _ = cases.LONG_CASES[case]
            self.assertEqual(checkpoint + cases.RESTART_CASES[case][0], forecast, case)
        self.assertEqual((cases.CP_CASES.count("RGTHAG"), cases.CP_CASES.count("RGCPTHAG")), (0, 1))

    def test_other_suite(self):
        """The cases that run a suite where only the other one ran: suite, tables, lengths, and a mesh checksum for each regional one."""
        for case, base in (("RGCP60", "RG60L"), ("RGCP60H", "RG60H"), ("RGCPL60", "RGL60")):
            self.assertEqual((case in cases.CP_CASES, case in cases.THOMPSON_CASES, base in cases.CP_CASES), (True, True, False), case)
            self.assertEqual((cases.LONG_CASES[case], cases.RG_PACKAGES[case]), (cases.LONG_CASES[base], cases.RG_PACKAGES[base]), case)
            self.assertIn(case, cases.NO_STEPS_CASES)
        pinned = {line.split()[1] for line in (CI / "rgcpf" / "mesh.sha256").read_text().splitlines()}
        for case, spacing in cases.make_mesh.SPACING.items():
            self.assertLessEqual({f"{case}/{name}" for name in (cases.make_mesh.GRID, cases.make_mesh.GRAPH)}, pinned)
            dt, forecast, first, every = cases.FINE_CASES[case]
            self.assertEqual((forecast % 3600, first % dt, every % dt, (forecast - first) % every), (0, 0, 0, 0), case)
            self.assertEqual(case in cases.CP_CASES, not case.startswith("RGLT"), case)
            self.assertLessEqual(dt, 6.01 * spacing / 1000, case)

    def test_range_ends(self):
        """ci/rgend: every case has inputs, whole steps, a restart run that ends with the forecast, and the suite its name says."""
        fine = [f"{suite}{tail}" for suite in ("RGLT", "RGCPT") for tail in ("C", "CS15", "W")] + ["RGCPF0276"]
        inputs = (CI / "inputs.sh").read_text()
        for case in (*cases.END_CASES, *fine):
            dt = cases.END_CASES.get(case) or cases.FINE_CASES[case][0]
            (forecast, _), first = cases.LONG_CASES[case], cases.FORECAST_RESTART_SECONDS[case]
            self.assertEqual((forecast % dt, first % dt), (0, 0), case)
            self.assertEqual(first + cases.RESTART_CASES.get(case, (0,))[0], forecast, case)
            self.assertGreater(forecast - dt, 1800, case)  # the second radiation call is inside the run
            self.assertEqual([case in t for t in (cases.CP_CASES, cases.THOMPSON_CASES)], [case.startswith("RGCP")] * 2, case)
            self.assertRegex(inputs, rf"[ |]{case}[|)]")
        for case in [f"{case}P4" for case in cases.END_CASES if "V48" not in case] + ["RGL60P2", "RGCPL60P2", "RGLT0375P4", "RG120RP2", "RGCP120RP2"]:
            self.assertEqual(cases.PARALLEL_CASES[case], (case[:-2], int(case[-1])))
            self.assertRegex(inputs, rf"[ |]{case}[|)]")
        self.assertEqual(sum(cases.SIZED_PARTITIONS["RGL60P2"]), 74554)
        part = [int(x) for x in cases.METIS_PARTITIONS["RGVSP4"].read_text().split()]
        self.assertEqual([part.count(i) for i in range(5)], [2561, 2561, 2560, 2560, 0])

    def test_one_option(self):
        """ci/rgone: every case has inputs, whole steps and its own option; its namelist has that option once and the clock's end inside the last step."""
        inputs = (CI / "inputs.sh").read_text()
        base = (CI / "rg" / "namelist.atmosphere").read_text()
        steps = {"RGLUS": 180}
        ones = ("RGNM", "RGCPNM", "RGLOG", "RGLUS", "RGMPTH", "RGNL127", "RGCPNL127", "RGDAC", "RGCPDAC", "RGSTP", "RGDUR")
        for case in (*ones, "SCNM", "SCMIX", "RGUGWPP4"):
            self.assertRegex(inputs, rf"[ |]{case}[|)]")
            self.assertIn(case, cases.CASES)
        for case in ones:
            dt, (forecast, every) = steps.get(case, 600), cases.LONG_CASES[case]
            self.assertEqual((forecast % dt, every % dt, forecast % every), (0, 0, 0), case)
            self.assertEqual(case in cases.CP_CASES, case.startswith("RGCP"), case)
            self.assertEqual(case in cases.THOMPSON_CASES, case.startswith("RGCP") or case == "RGMPTH", case)
            if case in cases.RESTART_CASES:  # to the forecast's end from the checkpoint one step after the middle
                self.assertEqual((forecast // (2 * dt) + 1) * dt + cases.RESTART_CASES[case][0], forecast, case)
            else:
                self.assertIn(case, cases.SHORT_ENDS)
                self.assertTrue(0 < cases.SHORT_ENDS[case] < dt)
        self.assertEqual(dict(cases.DYN_CASES["RGLUS"]), {"config_dt": "180.0", "config_split_dynamics_transport": "false", "config_relax_zone_divdamp_coef": "2.0"})
        # RGLUSC: RGLTC's mesh and phases at half its step, the coefficient left at its default
        self.assertEqual(cases.DYN_CASES["RGLUSC"], (("config_split_dynamics_transport", "false"),))
        self.assertEqual(cases.FINE_CASES["RGLUSC"], (360, 6 * 3600, 3 * 3600, 3600))
        self.assertRegex(inputs, r"[ |]RGLUSC[|)]")
        for table in (cases.CASES, cases.LONG_CASES, cases.FORECAST_RESTART_SECONDS, cases.RESTART_CASES, cases.RG_PACKAGES, cases.LBC_CASES, cases.SWAP_GIB, cases.make_mesh.CUT_POINTS):
            self.assertEqual(table["RGLUSC"], table["RGLTC"])
        self.assertTrue("RGLUSC" in cases.RG_CASES and "RGLUSC" in cases.STATIC_CASES and "RGLUSC" not in cases.CP_CASES)
        text = base
        for key, value, after in cases.PRINT_CASES["RGLOG"]:
            text = cases.add_nml(text, after, key, value) if after else cases.set_nml(text, key, value)
        printed = re.search(r"&printout\n(.*?)\n/", text, re.S)[1]
        self.assertIn("config_print_global_minmax_vel = false", printed)
        self.assertIn("config_print_global_minmax_sca = true", printed)
        self.assertIn("config_do_DAcycling = true", re.search(r"&restart\n(.*?)\n/", cases.add_nml(base, "config_do_restart", "config_do_DAcycling", "true"), re.S)[1])
        self.assertEqual(cases.LEVEL_CASES["RGNL127"], (127, None))
        self.assertEqual(cases.PARALLEL_CASES["RGUGWPP4"], ("RGUGWP", 4))

    def test_new_steps(self):
        """ci/rgstep: config_dt alone differs from the base; the radiation is called again with a step after it; inputs are known; no other case has this step"""
        inputs = (CI / "inputs.sh").read_text()
        calls = {}
        for case, (base, dt) in cases.NEW_STEPS.items():
            length, every = cases.LONG_CASES[case]
            self.assertEqual((length % dt, every, cases.FORECAST_RESTART_SECONDS[case]), (0, length, length), case)
            self.assertGreaterEqual(length // dt, 12, case)
            second = -(-1800 // dt)  # the step that starts at or after 00:30, from 0
            self.assertGreaterEqual(length // dt, second + 2, case)
            self.assertNotIn(case, cases.RESTART_CASES)
            for table in ("CP_CASES", "THOMPSON_CASES", "RG_CASES"):
                self.assertEqual(case in getattr(cases, table), base in getattr(cases, table), (case, table))
            for table in ("OPTION_CASES", "RG_PACKAGES", "CASES"):
                self.assertEqual(getattr(cases, table).get(case), getattr(cases, table).get(base), (case, table))
            without = lambda c: tuple(x for x in cases.INTERVAL_CASES.get(c, ()) if x[0] != "config_dt")
            self.assertEqual(without(case), without(base), case)
            if base in cases.MESH_CASES:
                self.assertEqual(cases.MESH_CASES[case], (cases.MESH_CASES[base][0], f"{dt}.0", cases.MESH_CASES[base][2]), case)
                self.assertNotEqual(cases.MESH_CASES[case][1], cases.MESH_CASES[base][1], case)
            else:
                self.assertEqual(dict(cases.INTERVAL_CASES[case])["config_dt"], f"{dt}.0", case)
                self.assertNotEqual(cases.set_step(base), dt, case)
            self.assertRegex(inputs, rf"[ |]{case}[|)]")
            if base == "RGCPTHA":
                calls[dt] = max(1, int(dt / 90 + 0.5))
        self.assertEqual(calls, {90: 1, 120: 1, 135: 2, 300: 3, 315: 4, 585: 7, 900: 10})
        self.assertEqual([cases.LONG_CASES[c][0] // cases.NEW_STEPS[c][1] for c in ("RGCPTHADT2", "RGCPTHAS135")], [18, 18])
        self.assertEqual(cases.NCA_CASES["RGKFDT3"], 1800)

    def test_ideal_cases(self):
        """ci/rgideal: what each case changes, its lengths, its inputs and its ranks."""
        inputs = (CI / "inputs.sh").read_text()
        steps = {"JW": 450, "JW642": 450, "MW": 6, "SC": 3, "SCLES": 3, "SCTKE": 3, "SCSED": 3}
        levels = {"JW642L4": 4, "JW642L256": 256, "MWNL4": 4, "MWNL25": 25, "MWNL256": 256}
        rain = {"SCSED90": 30, "SCLESSED": 20, "SCTKESED": 20}
        plane = {"SCDT6": 2, "SCLESDT6": 2, "SCTKEDT6": 2, "SCY6": 1}
        for case, (base, lengths) in cases.IDEAL_CASES.items():
            dt = float(cases.TIME_STEP_CASES.get(case, steps[base])) * rain.get(case, 1)
            if lengths:
                self.assertEqual(cases.LONG_CASES[case], lengths, case)
                self.assertEqual((lengths[0] % lengths[1], lengths[1] % dt), (0, 0), case)
                self.assertGreaterEqual(lengths[0] // dt, 10, case)
            self.assertEqual(cases.CASES[case][:2], cases.CASES[base][:2], case)
            self.assertEqual(cases.SC_LEVEL_CASES.get(case), levels.get(case), case)
            self.assertEqual(cases.LES_CASES.get(case), cases.LES_CASES.get(base), case)
            self.assertEqual(cases.RAIN_SCALES.get(case, cases.RAIN_SCALE) if case in cases.RAIN_CASES else 1, rain.get(case, 1), case)
            self.assertEqual(cases.PLANE_CASES.get(case, (base, None))[1], plane.get(case), case)
            self.assertEqual(case in cases.SUPERCELL_CASES, base in cases.SUPERCELL_CASES, case)
            self.assertRegex(inputs, rf"[ |]{case}[|)]")
        self.assertEqual({case: float(cases.TIME_STEP_CASES[case]) for case in cases.IDEAL_CASES if case in cases.TIME_STEP_CASES}, {
            "JWDT3": 180, "JWDT750": 750, "JW30S180": 180, "MWDT2": 2, "MWDT7": 7, "SCDT1": 1, "SCDT2": 2, "SCDT6": 6, "SCLESDT6": 6, "SCTKEDT6": 6})
        for case, (base, ranks) in cases.IDEAL_PARALLEL.items():
            self.assertEqual((cases.PARALLEL_CASES[case], cases.CASES[case]), ((base, ranks), cases.CASES[base]), case)
            self.assertFalse(case in cases.SIZED_PARTITIONS or case in cases.METIS_PARTITIONS or case in cases.RANGE_PARTITIONS, case)
            self.assertRegex(inputs, rf"[ |]{case}[|)]")
        self.assertEqual(cases.PLANE_COPIES, {"SCY6": 6})
        self.assertLessEqual(set(cases.JW_SPHERES), set(cases.ONE_TRIAL_CASES) & set(cases.SWAP_GIB) & set(cases.DISK_GIB))

    def test_rain_parts(self):
        """The parts of Kessler's first fall: nint(0.5 + Courant number / 0.75), from the fastest column and layer."""
        path = self.path / "init.nc"
        rain, rho, depth = 0.015, 0.9, 500.0
        speed = 36.34 * (0.001 * rho * rain) ** 0.1364 * (1.0 / rho) ** 0.5
        for step, parts in ((0.74, 1), (0.76, 2), (1.49, 2), (1.51, 3)):
            with nc.Dataset(path, "w") as data:
                for name, n in (("Time", 1), ("nCells", 2), ("nVertLevels", 2), ("nVertLevelsP1", 3)):
                    data.createDimension(name, n)
                data.createVariable("zgrid", "f8", ("nCells", "nVertLevelsP1"))[:] = [[0, 2000, 2000 + depth]] * 2
                data.createVariable("rho", "f8", ("Time", "nCells", "nVertLevels"))[:] = [[[1.0, rho]] * 2]
                data.createVariable("qr", "f8", ("Time", "nCells", "nVertLevels"))[:] = [[[0, 0], [0, rain]]]
            self.assertEqual(cases.rain_parts(path, step * depth / speed), parts, step)
            if parts > 1:
                cases.check_rain(path, step * depth / speed, "SCSED")
            else:
                self.assertRaisesRegex(ValueError, "less than 0.75", cases.check_rain, path, step * depth / speed, "SCSED")

    def test_cloud(self):
        """Cloud water must be in the last record of the history; rain alone or cloud before it does not do."""
        path = self.path / "output.nc"
        for qc, good in (([0, 1e-4], True), ([1e-4, 0], False)):
            with nc.Dataset(path, "w") as data:
                for name, n in (("Time", 2), ("nCells", 3), ("nVertLevels", 2)):
                    data.createDimension(name, n)
                for name, values in (("qc", qc), ("qr", [1e-4, 1e-4])):
                    data.createVariable(name, "f4", ("Time", "nCells", "nVertLevels"))[:] = np.array(values)[:, None, None]
            if good:
                cases.validate_cloud(path, "SCDT2")
            else:
                self.assertRaisesRegex(ValueError, "no cloud water", cases.validate_cloud, path, "SCDT2")

    def test_unit_sphere(self):
        """A mesh of the Earth's size comes back to the unit sphere: lengths by the radius, areas by its square, the rest as it was."""
        source, target = self.path / "static.nc", self.path / "grid.nc"
        radius, places = 6371229.0, {"Cell": "nCells", "Edge": "nEdges", "Vertex": "nVertices"}
        sizes = {"nCells": 4, "nEdges": 6, "nVertices": 4, "maxEdges": 3, "maxEdges2": 6, "TWO": 2, "vertexDegree": 3}
        lengths = [a + b for b in places for a in "xyz"] + ["dvEdge", "dcEdge"]
        shapes = {**{a + b: (d,) for b, d in places.items() for a in ("lat", "lon", "x", "y", "z")}, "dvEdge": ("nEdges",), "dcEdge": ("nEdges",),
                  "angleEdge": ("nEdges",), "meshDensity": ("nCells",), "areaCell": ("nCells",), "areaTriangle": ("nVertices",),
                  "kiteAreasOnVertex": ("nVertices", "vertexDegree"), "weightsOnEdge": ("nEdges", "maxEdges2")}
        whole = {**{f"indexTo{b}ID": (d,) for b, d in places.items()}, "cellsOnEdge": ("nEdges", "TWO"), "verticesOnEdge": ("nEdges", "TWO"),
                 "nEdgesOnCell": ("nCells",), "nEdgesOnEdge": ("nEdges",), "edgesOnEdge": ("nEdges", "maxEdges2"), "edgesOnCell": ("nCells", "maxEdges"),
                 "cellsOnCell": ("nCells", "maxEdges"), "verticesOnCell": ("nCells", "maxEdges"), "edgesOnVertex": ("nVertices", "vertexDegree"),
                 "cellsOnVertex": ("nVertices", "vertexDegree")}
        for good in (True, False):
            target.unlink(missing_ok=True)
            with nc.Dataset(source, "w") as data:
                data.on_a_sphere, data.sphere_radius = "YES", radius if good else 1.0
                for name, n in sizes.items():
                    data.createDimension(name, n)
                for kind, table in (("f8", shapes), ("i4", whole)):
                    for name, dims in table.items():
                        unit = np.pi if name == "areaCell" else 0.5
                        scale = radius ** 2 if name.startswith(("area", "kite")) else radius if name in lengths else 1
                        data.createVariable(name, kind, dims)[:] = 3 if kind == "i4" else unit * scale
            if not good:
                self.assertRaisesRegex(ValueError, "Earth's size", cases.unit_sphere, source, target)
                continue
            cases.unit_sphere(source, target)
            with nc.Dataset(target) as data:
                self.assertEqual((data.sphere_radius, set(data.variables)), (1.0, set(shapes) | set(whole)))
                for name in data.variables:
                    want = 3 if name in whole else np.pi if name == "areaCell" else 0.5
                    self.assertTrue(np.allclose(data[name][:], want, rtol=1e-12), name)

    def test_outside_sets(self):
        """ci/rgone: the options of &damping are in that group, once and in every run of the case; the others in &nhyd_model."""
        inputs = (CI / "inputs.sh").read_text()
        base = (CI / "rg" / "namelist.atmosphere").read_text()
        for case in (*cases.DAMPING_CASES, "RGPDF", "MWRK3", "SCRK3", "RGLRK3", "SCMPT", "SCBUK"):
            self.assertRegex(inputs, rf"[ |]{case}[|)]")
            self.assertIn(case, cases.CASES)
            self.assertNotIn(case, cases.PARTITION_DIR_CASES)
        for case, options in cases.DAMPING_CASES.items():
            text = base
            for key, value, after in options:
                text = cases.add_nml(text, after, key, value)
            group = re.search(r"&damping\n(.*?)\n/", text, re.S)[1]
            for key, value, _ in options:
                self.assertIn(f"{key} = {value}", group, case)
            self.assertEqual(len(text.splitlines()), len(base.splitlines()) + len(options), case)
        self.assertEqual(dict(cases.DYN_CASES["RGPDF"]), {"config_monotonic": "false", "config_positive_definite": "true"})
        self.assertIn("RGPD", cases.PARTITION_DIR_CASES)  # another case, as before
        for case in ("MWRK3", "SCRK3"):
            self.assertEqual(cases.IDEAL_OPTIONS[case], ("config_time_integration_order", "3"))
        self.assertEqual(cases.DYN_CASES["RGLRK3"], (("config_time_integration_order", "3"),))
        self.assertEqual([t["RGLRK3"] for t in (cases.LBC_CASES, cases.LONG_CASES, cases.RESTART_CASES)],
                         [t["RGDYL"] for t in (cases.LBC_CASES, cases.LONG_CASES, cases.RESTART_CASES)])
        self.assertEqual([[key for key, *_ in cases.IDEAL_PHYSICS[case]] for case in ("SCMPT", "SCBUK")],
                         [["config_microphysics_top"], ["config_bucket_update", "config_bucket_rainnc"]])

    def test_axes(self):
        """ci/rgaxis: every case has inputs, whole steps, a restart run to the forecast's end, and what its name says beside its base case."""
        inputs = (CI / "inputs.sh").read_text()
        for case in cases.AXIS_CASES:
            if case not in cases.YE_OFF:  # these by the ends of their names
                self.assertRegex(inputs, rf"[ |]{case}[|)]")
            self.assertIn(case, cases.CASES)
            if case in cases.RG_CASES:
                self.assertEqual([case in t for t in (cases.CP_CASES, cases.THOMPSON_CASES)], [case.startswith("RGCP")] * 2, case)
        for case, start in cases.START_CASES.items():
            if case in cases.SET_FORMS:
                continue
            self.assertEqual(cases.RG_MET_NAMES[case], f"FILE:{start[:13]}")
            begin = datetime.strptime(start, "%Y-%m-%d_%H:%M:%S")
            forecast = timedelta(seconds=cases.LONG_CASES[case][0])
            if case in cases.YE_OFF:
                self.assertEqual((begin + forecast).year, 2025, case)
            elif case != "RGCPLY":  # the restart run crosses the midnight the case is there for
                first = timedelta(seconds=cases.FORECAST_RESTART_SECONDS[case])
                self.assertEqual(first + timedelta(seconds=cases.RESTART_CASES[case][0]), forecast, case)
                self.assertNotEqual((begin + first).month, (begin + forecast).month, case)
        for case in ("RGIAUS15", "RGIAUDT20"):
            self.assertEqual(cases.FORECAST_RESTART_SECONDS[case] + cases.RESTART_CASES[case][0], cases.LONG_CASES[case][0], case)
        self.assertGreater(cases.FORECAST_RESTART_SECONDS["RGIAUDT20"], 21600)

    def test_five_sided(self):
        """ci/rgfive: both suites on the same four regions, pinned, 6 s of time step per km, a restart to the forecast's end inside the
        boundary files; the parent's archive is pinned and comes with its own role. RGCPLP2 has RGLRP2's blocks."""
        roles = [line.split("\t")[:2] for line in (CI / "upstream.tsv").read_text().splitlines() if line and line[0] != "#"]
        pinned = {line.split()[1] for line in (CI / "upstream.sha256").read_text().splitlines() if line}
        inputs = (CI / "inputs.sh").read_text()
        self.assertEqual(len(cases.FIVE_CASES), 8)
        for case, (km, _) in cases.FIVE_CASES.items():
            archive, source, twin = cases.CASES[case][1], cases.REGION_CASES[case][0], case.replace("RGCPLF", "RGLF")
            self.assertEqual((cases.REGION_CASES[case], cases.CASES[case]), (cases.REGION_CASES[twin], cases.CASES[twin]))
            self.assertEqual((cases.REGION_DT[case], archive), (f"{6.0 * km}", source.replace(".static.nc", "_static.tar.gz")), case)
            self.assertIn([f"RG{km}", archive], roles)
            self.assertIn(archive, pinned)
            self.assertRegex(inputs, rf"[ |]{case}[|)][^\n]*ids=\(RG RGL RG{km}\)")
            for digest in cases.REGION_CASES[case][2:]:
                self.assertRegex(digest, r"^[0-9a-f]{64}$")
            (forecast, _), first, dt = cases.LONG_CASES[case], cases.FORECAST_RESTART_SECONDS[case], 6 * km
            self.assertEqual((forecast % dt, first % dt, first + cases.RESTART_CASES[case][0]), (0, 0, forecast), case)
            every, files = cases.LBC_CASES[case]
            self.assertGreaterEqual(every * (len(files) - 1), forecast, case)
            self.assertNotIn(case, cases.NO_STEPS_CASES)
        self.assertEqual((cases.PARALLEL_CASES["RGCPLP2"], cases.SIZED_PARTITIONS["RGCPLP2"]), (("RGCPL", 2), cases.SIZED_PARTITIONS["RGLRP2"]))
        self.assertEqual((cases.PARALLEL_CASES["RGLF30IP4"], cases.CASES["RGLF30IP4"]), (("RGLF30I", 4), cases.CASES["RGLF30I"]))
        self.assertRegex(inputs, r"[ |]RGLF30IP4[|)][^\n]*ids=\(RG RGL RG30\)")
        self.assertNotIn("RGLF30IP4", (*cases.SIZED_PARTITIONS, *cases.METIS_PARTITIONS, *cases.RANGE_PARTITIONS))  # rg_partition's sectors

    def test_deep_soil_year_end(self):
        """RGSSTYE*: a day has ended before the last step of the year divides by their number (physics_update_deepsoiltemp), but for RGSSTYEM60."""
        def days_at_year_end(start, steps, dt, days=0):
            """ndays_accum when each year ends, and what is left at the end of the run."""
            found = []
            for n in range(steps):
                now = start + timedelta(seconds=n * dt)
                julian = (now - datetime(now.year, 1, 1)).total_seconds() / 86400
                if abs(julian - round(julian)) * 86400 > dt / 2:
                    continue
                if (366 if now.year % 4 == 0 else 365) - (julian - 1 + dt / 86400) <= 1:
                    found.append(days)
                    days = 0
                else:
                    days += 1
            return found, days

        ends = {}
        for case in (*cases.YE_DT, "RGSSTYE", "RGSSTYESHORT"):  # RGSSTYE: its restart run is its last 145 steps
            start = datetime.strptime(cases.START_CASES.get(case, "2024-12-30_00:00:00"), "%Y-%m-%d_%H:%M:%S")
            dt = cases.YE_DT.get(case, 595)
            ends[case], _ = days_at_year_end(start, cases.LONG_CASES[case][0] // dt, dt)
            if case in cases.RESTART_CASES:
                first = cases.LONG_CASES[case][0] - cases.RESTART_CASES[case][0]
                _, days = days_at_year_end(start, first // dt, dt)
                again, _ = days_at_year_end(start + timedelta(seconds=first), cases.RESTART_CASES[case][0] // dt, dt, days)
                self.assertEqual(again, ends[case], case)
        self.assertEqual(ends, {"RGSSTYEM60": [0], "RGSSTYEM120": [1], "RGSSTYEMV": [1], "RGSSTYE": [2], "RGSSTYESHORT": [1]})
        # validate_set reads the year's mean in the last checkpoint of the forecast and of the restarted run: both must lie after that step
        checked = {case for case in cases.YE_DT if "year" in cases.off_evidence(*cases.OFF_CASES[case])}
        checked |= {cases.PARALLEL_CASES[case][0] for case, evidence in cases.SET_EVIDENCE.items() if "year" in evidence}
        self.assertEqual(checked, {"RGSSTYEM120", "RGSSTYEMV", "RGSSTYESHORT"})
        for case in checked:
            start, dt = datetime.strptime(cases.START_CASES[case], "%Y-%m-%d_%H:%M:%S"), cases.YE_DT.get(case, 595)
            length, every = cases.LONG_CASES[case][0], cases.FORECAST_RESTART_SECONDS[case]
            self.assertEqual(len(days_at_year_end(start, length // every * every // dt, dt)[0]), 1, f"{case}: the last checkpoint of the forecast")
            if case in cases.RESTART_CASES:
                run, _, again = cases.RESTART_CASES[case]
                self.assertEqual(every + run, length, case)
                self.assertEqual(len(days_at_year_end(start, every // dt, dt)[0]), 0, f"{case}: the restart is before the year's end")
                self.assertEqual(len(days_at_year_end(start, (every + run // again * again) // dt, dt)[0]), 1, f"{case}: that of the restarted run")
        self.assertEqual({case for case in cases.YE_DT if "no year" in cases.off_evidence(*cases.OFF_CASES[case])}, {"RGSSTYEM60"})

    def test_boundary_times(self):
        """Every run of every limited-area case, as `prepare` stages it, finds the boundary files that MPAS will ask for."""
        lbc = {case for case in cases.CASES
               if cases.PARALLEL_CASES.get(base := cases.STREAMS_CASES.get(case, case), (base,))[0] in cases.LBC_CASES}
        self.assertLessEqual({"RGLS", "RGCPLSS15P4", "RGLF30", "RGCPLF15I", "RGLR", "RGCPLRP2", "RGLSTR", "RGREML", "RGL60P2"}, lbc)
        downloads, build = self.path / "downloads", self.path / "build"
        downloads.mkdir()
        (build / "tables").mkdir(parents=True)
        for name in {name for _, files in (*cases.LBC_CASES.values(), *cases.SFC_CASES.values()) for name, _ in files} | {
                cases.RG_MET[0], cases.UGWP_NGW_FILE, cases.GOCART_FILE, cases.OFF_STATIC}:
            (downloads / name).write_bytes(b"")
        mesh = self.path / "mesh.nc"
        with nc.Dataset(mesh, "w", format="NETCDF3_64BIT_OFFSET") as data:
            data.createDimension("nCells", 4)

        def stand_in(case, _, package):
            shutil.copyfile(mesh, package / cases.CASES[case][2])
            (package / cases.RG_PACKAGES[case][1]).write_text("4 3\n")

        def fine(_, case, package, check=True):
            stand_in(case, None, package)

        blocks = lambda _, sizes, zones=(): "".join(f"{rank}\n" for rank in range(len(sizes)))
        even = lambda _, ranks: "".join(f"{rank}\n" for rank in range(ranks))
        phases = failed = 0
        with mock.patch.multiple(cases.make_mesh, make_mesh=fine, rotate_mesh=lambda *_: None), mock.patch.multiple(
                cases, cut_region=stand_in, graph_partition=blocks, rg_partition=even, extract_geog=lambda _: None):
            for case in sorted(lbc):
                archive, name = cases.CASES[case][1:]
                base = cases.PARALLEL_CASES.get(base := cases.STREAMS_CASES.get(case, case), (base,))[0]
                with tarfile.open(downloads / archive, "w:gz", compresslevel=1) as out:
                    out.add(mesh, name)
                    out.add(mesh, cases.RG_PACKAGES[base][1])
                trial = self.path / "trial"
                with self.subTest(case):
                    if case in cases.SINGLE_ONLY and cases.FLAVOUR != "single":
                        continue
                    cases.prepare(case, downloads, build, trial)
                    phases += 1
                    path = trial / cases.RESTART_PHASE / "streams.atmosphere"
                    if path.exists():  # without the reference time the check must stop a restart between two files
                        start = datetime.strptime(cases.nml_value((path.parent / "namelist.atmosphere").read_text(), "config_start_time"), "%Y-%m-%d_%H:%M:%S")
                        streams = ET.parse(path)
                        del cases.stream(streams.getroot(), "lbc_in").attrib["reference_time"]
                        streams.write(path)
                        if start.hour % 6 or start.minute:
                            failed += 1
                            with self.assertRaisesRegex(ValueError, "the run reads lbc"):
                                cases.check_boundaries(trial)
                shutil.rmtree(trial, ignore_errors=True)
        print(f"limited areas: {phases} cases staged, {failed} restarts refused without the reference time")
        self.assertGreater(failed, 30)

    def test_double_plane(self):
        """Every element of the plane put two or six times beside itself has its neighbours at the distance they had, and the links go both ways."""
        for copies in (2, 6):
            with self.subTest(copies):
                self.check_plane(copies)

    def check_plane(self, copies):
        rows, columns, dc = 6, 4, 10.0  # cells on lines dc / 2 apart in y
        cells = np.array([(c * dc * 3**0.5 / 2, (r + (c % 2) / 2) * dc) for c in range(columns) for r in range(rows)])
        size = np.array([columns * dc * 3**0.5 / 2, rows * dc])
        apart = lambda a, b, size: np.hypot(*np.moveaxis((b - a + size / 2) % size - size / 2, -1, 0))
        near = np.array([np.flatnonzero(np.abs(apart(p, cells, size) - dc) < 1e-6) for p in cells])
        path = self.path / "grid.nc"
        with nc.Dataset(path, "w", format="NETCDF3_64BIT_OFFSET") as data:
            data.on_a_sphere, data.y_period = "NO", size[1]
            for name, n in (("nCells", len(cells)), ("nEdges", 1), ("nVertices", 1), ("maxEdges", 7)):
                data.createDimension(name, n)
            for place, dimension in (("Cell", "nCells"), ("Edge", "nEdges"), ("Vertex", "nVertices")):
                for axis in (0, 1):
                    data.createVariable("xy"[axis] + place, "f8", (dimension,))[:] = cells[:, axis] if place == "Cell" else 0
            data.createVariable("indexToCellID", "i4", ("nCells",))[:] = np.arange(len(cells)) + 1
            data.createVariable("cellsOnCell", "i4", ("nCells", "maxEdges"))[:] = np.pad(near + 1, ((0, 0), (0, 1)))
        cases.double_plane(path, *([copies] if copies != 2 else []))
        with nc.Dataset(path) as data:
            data.set_auto_maskandscale(False)
            both = np.stack([data["xCell"][:], data["yCell"][:]], axis=-1)
            links = data["cellsOnCell"][:]
            self.assertEqual((len(both), data.y_period, data["indexToCellID"][:].tolist()), (24 * copies, 60.0 * copies, list(range(1, 24 * copies + 1))))
        self.assertTrue((links[:, 6] == 0).all() and (links[:, :6] > 0).all())
        distance = apart(both[:, None], both[links[:, :6] - 1], size * (1, copies))
        self.assertLess(np.abs(distance - dc).max(), 1e-6)
        pairs = {(i + 1, int(j)) for i, line in enumerate(links[:, :6]) for j in line}
        self.assertEqual(pairs, {(j, i) for i, j in pairs})
        self.assertFalse(list(self.path.glob("*.one")))

    def test_stretch(self):
        """The conformal map keeps the sphere, its scale is the ratio of the distances, and factor 1 changes nothing."""
        sys.path.insert(0, str(CI / "rg12"))
        import icosahedron
        rng = np.random.default_rng(1)
        points = icosahedron.unit(rng.normal(size=(200, 3)))
        near = icosahedron.unit(points + 1e-5 * rng.normal(size=(200, 3)))
        moved, scale = icosahedron.stretch(points, 1.1)
        ratio = icosahedron.arc(moved, icosahedron.stretch(near, 1.1)[0]) / icosahedron.arc(points, near)
        self.assertLess(np.abs(ratio / scale - 1).max(), 1e-4)
        self.assertAlmostEqual(icosahedron.stretch(np.array([[0, 0, 1.0], [0, 0, -1.0]]), 1.1)[1].tolist()[0], 1.1)
        self.assertLess(np.abs(icosahedron.stretch(points, 1)[0] - points).max(), 1e-15)

    def test_off_mesh(self):
        """OFF_CASES: the option lines are those of the one-rank case's own namelist, the lengths fit, the inputs are known."""
        def physics(text):
            body = re.search(r"(?ms)^&physics[ \t]*\n(.*?)^/", text)[1]
            return dict(re.split(r"\s*=\s*", line.strip(), maxsplit=1) for line in body.splitlines())

        plain = physics((CI / "rg" / "namelist.atmosphere").read_text())
        for case, (base, kind) in cases.OFF_CASES.items():
            lines = dict(cases.INTERVAL_CASES.get(case, ()))
            for table in (cases.OPTION_CASES, cases.CAM_CASES, cases.MYNN_CASES, cases.NOAHMP_CASES, cases.UGWP_CASES, cases.DYN_CASES):
                self.assertFalse(lines.keys() & dict(table.get(case, ())).keys(), case)
                lines.update(table.get(case, ()))
            acts = lines or case in cases.OML_CASES or case in cases.IAU_CASES or case in cases.SOUNDING_CASES
            self.assertTrue(acts, f"{case} changes nothing")
            if base not in (*cases.SURFACE_CASES, *cases.SWITCH_CASES, *cases.CADENCE_CASES):
                package = physics((CI / cases.RG_PACKAGES[base][0] / "namelist.atmosphere").read_text())
                changed = {key: value for key, value in package.items() if plain.get(key) != value and key != "config_physics_suite"}
                self.assertLessEqual(changed.items(), lines.items(), case)
            self.assertEqual([case in t for t in (cases.CP_CASES, cases.THOMPSON_CASES)], [base in t for t in (cases.CP_CASES, cases.THOMPSON_CASES)], case)
            dt, (forecast, _), first = cases.YE_DT.get(case, cases.OFF_DT[kind]), cases.LONG_CASES[case], cases.FORECAST_RESTART_SECONDS[case]
            self.assertEqual((forecast % dt, first % dt, forecast % first), (0, 0, 0), case)
            self.assertEqual(first + cases.RESTART_CASES.get(case, (0,))[0], forecast, case)
            self.assertGreaterEqual(forecast // dt, 12, case)
            self.assertEqual(case in cases.NO_STEPS_CASES, case not in (*cases.OFF_ALL_PHASES, *cases.YE_DAY), case)
            if case not in cases.OFF_ALL_PHASES:
                self.assertNotIn(case, cases.RESTART_CASES)
                self.assertGreater((forecast // dt - 1) * dt, 1800, case)  # the second radiation call, at 30 minutes, is inside the run
                self.assertFalse(set(cases.off_evidence(base, kind)) & cases.SUITE_EVIDENCE, case)

    def test_kept_states(self):
        """after_phase leaves the state after steps 1, 2 and 10 of a run that wrote all of them, and stops if one is missing."""
        plan = {"bisection_template": cases.BISECTION_TEMPLATE, "state_steps": list(cases.OFF_STATES), "forecast_steps": 12, "dt_seconds": 360}
        (self.path / "plan.json").write_text(json.dumps(plan))
        run = self.path / "forecast"
        run.mkdir()
        (run / "namelist.atmosphere").write_text(f"    config_start_time = '{cases.stamp_of(START)}'\n")
        name = lambda n: cases.expand(cases.BISECTION_TEMPLATE, START + timedelta(seconds=360 * n))
        for n in range(13):
            (run / name(n)).write_bytes(b"")
        (run / name(5)).unlink()
        with self.assertRaisesRegex(ValueError, "steps 0 to 12"):
            cases.after_phase(self.path, "forecast")
        self.assertEqual(len(list(run.glob("*.nc"))), 12)
        (run / name(5)).write_bytes(b"")
        cases.after_phase(self.path, "init")
        cases.after_phase(self.path, "forecast")
        self.assertEqual(sorted(p.name for p in run.glob("*.nc")), [name(n) for n in cases.OFF_STATES])

    def test_off_mesh_evidence(self):
        """What validate_set takes as evidence for a case of OFF_CASES, and what it refuses."""
        for phase in ("init", "forecast"):
            (self.path / phase).mkdir()
        end = START + timedelta(seconds=7200)
        plan = {"case": "RGREML", "bisection_template": f"step.{cases.STAMP}.nc", "bisection_steps": 10, "init_file": "i.nc",
                "restart_template": f"restart.{cases.STAMP}.nc"}
        check = lambda *evidence: cases.validate_set(self.path, {**plan, "set_evidence": list(evidence)})
        last = self.path / "forecast" / cases.expand(plan["restart_template"], end)
        write(self.path / "init" / "i.nc", [START], ["sst", "snoalb"])
        write(last, [end], ["u", "qv", "sst", "snoalb", "tlag"])
        for evidence, text in (("sst", "both halves"), ("snoalb", "init file's"), ("tlag", "did not move"),
                               ("green", "0 greenness")):
            with self.assertRaisesRegex(ValueError, text):
                check(evidence)
        with nc.Dataset(last, "a") as data:
            for name in ("sst", "snoalb", "tlag"):
                data[name][0, 1] = 2.0
        (self.path / "forecast" / "log.atmosphere.0000.out").write_text(f" {cases.GREEN_LINE}\n" * 2)
        check("sst", "snoalb", "tlag", "green")

    def test_year_mean(self):
        """validate_set on the deep soil's year: the last checkpoint of both runs, and the bits of MPAS's 0 / 0."""
        plan = {"case": "T", "init_file": "i.nc", "restart_template": f"restart.{cases.STAMP}.nc", "set_evidence": ["year"],
                "restart_run": {"run_seconds": 1}}
        for phase in ("init", "forecast", cases.RESTART_PHASE):
            (self.path / phase).mkdir()
        write(self.path / "init" / "i.nc", [START], ["tmn"])
        place = lambda phase, hour: self.path / phase / cases.expand(plan["restart_template"], START + timedelta(hours=hour))

        def put(path, mean, days):
            if not path.exists():
                write(path, [START], ["tyear_mean", "ndays_accum"])
            with nc.Dataset(path, "a") as data:
                data["tyear_mean"][0], data["ndays_accum"][0] = mean, days

        put(place("forecast", 1), 1.0, 1.0)  # the only checkpoint lies before the year's end
        put(place(cases.RESTART_PHASE, 2), 2.0, 0.0)
        with self.assertRaisesRegex(ValueError, "forecast: .* did not end as expected"):
            cases.validate_set(self.path, plan)
        put(place("forecast", 2), 2.0, 0.0)
        cases.validate_set(self.path, plan)
        put(place(cases.RESTART_PHASE, 2), 1.0, 1.0)
        with self.assertRaisesRegex(ValueError, "restart: .* did not end as expected"):
            cases.validate_set(self.path, plan)

        plan = {**plan, "set_evidence": ["no year"], "restart_run": None}
        nan = lambda bits: np.array([bits], "u8").view("f8")[0]
        invalid = np.full(4, nan(0xFFF8000000000000))
        put(place("forecast", 2), invalid, 0.0)
        with mock.patch.object(cases, "FLAVOUR", "double"):
            cases.validate_set(self.path, plan)
            for wrong in (0x7FF8000000000000, 0xFFF8000000000001):  # the other sign, a payload
                put(place("forecast", 2), np.append(invalid[:3], nan(wrong)), 0.0)
                with self.assertRaisesRegex(ValueError, "did not end as expected"):
                    cases.validate_set(self.path, plan)

    def test_sets(self):
        """The 120 option sets on 48 ranks: their definitions, and what validate_set accepts as evidence."""
        self.assertEqual(len(cases.SET_CASES), 120)
        for case, base in cases.SET_CASES.items():
            short, ranks = cases.PARALLEL_CASES[case]
            self.assertEqual((ranks, len(cases.SIZED_PARTITIONS[case])), (48, 48), case)
            self.assertTrue(set(cases.SET_EVIDENCE.get(case, ("suite",))), case)
            if short in cases.RESTART_CASES and short in cases.FORECAST_RESTART_SECONDS and short in cases.LONG_CASES:
                self.assertEqual(cases.FORECAST_RESTART_SECONDS[short] + cases.RESTART_CASES[short][0], cases.LONG_CASES[short][0], case)
            self.assertEqual(case in cases.ONE_TRIAL_CASES, case != "RGNMPP48", case)
            self.assertEqual(short in cases.SET_FORMS, base not in cases.SET_KEPT, case)
        for short, base in cases.SET_FORMS.items():
            dt, (forecast, _), first = cases.set_step(base), cases.LONG_CASES[short], cases.FORECAST_RESTART_SECONDS[short]
            self.assertEqual((forecast % dt, first % dt, short in cases.RESTART_CASES), (0, 0, base in cases.RESTART_CASES), short)
            self.assertGreaterEqual(forecast // dt, 12, short)
            if short in cases.RESTART_CASES:
                self.assertEqual(first + cases.RESTART_CASES[short][0], forecast, short)
            if short in cases.START_CASES:  # midnight is in the forecast and in the restarted run
                start = datetime.strptime(cases.START_CASES[short], "%Y-%m-%d_%H:%M:%S")
                midnight = datetime(start.year, start.month, start.day) + timedelta(days=1)
                self.assertTrue(start + timedelta(seconds=first) < midnight < start + timedelta(seconds=forecast), short)
            if short in cases.SFC_CASES:
                every, files = cases.SFC_CASES[short]
                self.assertEqual(files[0][1][4:], cases.START_CASES.get(short, "2026-10-12_00")[:13], short)
                self.assertGreater(every * len(files), forecast, short)
        # a second call of hourly physics after the restart
        for base in ("RGCPIV", "RGCPIVA", "RGCPIVB", "RGIVDY", "RGCPIVDY", "RGIV", "RGIVB"):
            self.assertGreater(cases.RESTART_CASES[f"{base}SHORT"][0], 5400 if base == "RGIVB" else 3600, base)
        self.assertEqual(len(cases.MORE_SETS), 14)
        for case in cases.MORE_SETS:
            blocks = cases.SIZED_PARTITIONS.get(case) or cases.SIZED_PARTITIONS[cases.STREAMS_CASES[case]]
            self.assertEqual((len(blocks), min(blocks)), (48, 1), case)
        for phase in ("steps", cases.SUITE_PHASE, "init", "forecast", cases.RESTART_PHASE):
            (self.path / phase).mkdir()
        end = START + timedelta(seconds=6000)
        plan = {"case": "T", "bisection_template": f"step.{cases.STAMP}.nc", "bisection_steps": 10, "set_evidence": ["suite"],
                "init_file": "i.nc", "restart_template": f"restart.{cases.STAMP}.nc"}
        fields = ["u", "theta", "qv"]
        for phase in ("steps", cases.SUITE_PHASE):
            write(self.path / phase / cases.expand(plan["bisection_template"], end), [end], fields)
        with self.assertRaisesRegex(ValueError, "did not change"):
            cases.validate_set(self.path, plan)
        cases.validate_set(self.path, {**plan, "set_evidence": ["same"]})
        with nc.Dataset(self.path / "steps" / cases.expand(plan["bisection_template"], end), "a") as data:
            data["theta"][0, 1] = 2.0
        cases.validate_set(self.path, plan)
        with self.assertRaisesRegex(ValueError, "changed the state"):
            cases.validate_set(self.path, {**plan, "set_evidence": ["same"]})

        names = ["sst", "i_rainc", "i_rainnc", "i_acswdnt"]
        paths = [self.path / "init" / "i.nc", self.path / "forecast" / cases.expand(plan["restart_template"], end),
                 self.path / cases.RESTART_PHASE / cases.expand(plan["restart_template"], end + timedelta(seconds=6000))]
        for path, sst, bucket in zip(paths, (1.0, 2.0, 2.0), (0.0, 3.0, 0.0)):
            write(path, [START], names)
            with nc.Dataset(path, "a") as data:
                data["sst"][0], data["i_rainc"][0] = sst, bucket
        with self.assertRaisesRegex(ValueError, "both halves"):
            cases.validate_set(self.path, {**plan, "set_evidence": ["sst"]})
        with self.assertRaisesRegex(ValueError, "never emptied"):
            cases.validate_set(self.path, {**plan, "set_evidence": ["buckets"]})
        cases.validate_set(self.path, {**plan, "set_evidence": ["buckets printed"]})
        with nc.Dataset(paths[2], "a") as data:
            data["sst"][0, 0], data["i_rainc"][0] = 3.0, 4.0
        cases.validate_set(self.path, {**plan, "set_evidence": ["sst", "buckets"]})

        # the form of 12 steps: the state after step 10 is the forecast's, and both runs must have passed midnight
        form = {**plan, "state_steps": [1, 2, 10], "restart_run": {"run_seconds": 1}, "restart_template": f"later.{cases.STAMP}.nc"}
        shutil.rmtree(self.path / "steps")
        state = self.path / "forecast" / cases.expand(plan["bisection_template"], end)
        write(state, [end], fields)
        with self.assertRaisesRegex(ValueError, "did not change"):
            cases.validate_set(self.path, form)
        with nc.Dataset(state, "a") as data:
            data["qv"][0, 1] = 2.0
        cases.validate_set(self.path, form)
        for phase, hours in (("forecast", (1, 2)), (cases.RESTART_PHASE, (2,))):
            for hour in hours:
                write(self.path / phase / cases.expand(form["restart_template"], START + timedelta(hours=hour)), [START], ["tlag"])
        lag = lambda phase: self.path / phase / cases.expand(form["restart_template"], START + timedelta(hours=2))
        for phase in ("forecast", cases.RESTART_PHASE):
            with self.assertRaisesRegex(ValueError, "did not move"):
                cases.validate_set(self.path, {**form, "set_evidence": ["tlag"]})
            with nc.Dataset(lag(phase), "a") as data:
                data["tlag"][0, 1] = 2.0
        cases.validate_set(self.path, {**form, "set_evidence": ["tlag"]})

    def test_disk_and_vendor_named_for_one_trial_cases(self):
        out = lambda *a: subprocess.run([sys.executable, str(CI / "cases.py"), *a], capture_output=True, text=True, check=True).stdout.strip()
        self.assertEqual(out("one-trial", "RG30"), "RG30")
        self.assertEqual(out("one-trial", "RG480"), "")
        self.assertEqual(out("disk", "RG480"), "0")
        self.assertGreater(int(out("disk", "RGL30")), 0)


if __name__ == "__main__":
    os.environ.pop("MODEL_DEADLINE", None)
    unittest.main()
