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
from cases import levels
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
sys.path.insert(0, "@LARGE@")
import inventory
def write(path, value, table):
    with nc.Dataset(path, "w", format="NETCDF3_64BIT_DATA") as data:
        for field, (kind, shape, _) in table.items():
            shape = [int(x) for x in shape.split("x") if x]
            names = [f"d{i}_{n}" for i, n in enumerate(shape)]
            for dimension, n in zip(names, shape):
                if dimension not in data.dimensions:
                    data.createDimension(dimension, n)
            made = data.createVariable(field, {"|S1": "S1", "int32": "i4", "float32": "f4", "float64": "f8"}[kind], names)
            if field == "xtime":
                made[0] = nc.stringtochar(np.array([stamp.ljust(64)], "S64"))[0]
            elif kind != "|S1":
                made[...] = value
import numpy as np
stamp = "2026-10-12_00:00:00"
if name == "init_atmosphere_model":
    mesh = os.readlink(next(Path.cwd().glob("*.static.nc"))).split("/")[-1].replace(".static.nc", "")
    once = Path(os.environ.get("FAIL_INIT", "/"))
    if not once.exists():
        once.touch()
        sys.exit("this one fails")
    if "RANKS" in os.environ:
        assert Path(f"{mesh}.graph.info.part.{os.environ['RANKS']}").exists()
    sys.exit(write(Path.cwd() / f"{mesh}.init.nc", 0.5, inventory.initial(mesh, FLAVOUR)))
several = Path.cwd().name.endswith("4")
wrong = os.environ.get("WRONG", "")  # both programs do the same wrong thing
files = inventory.states("x1.2562", FLAVOUR, 900 if wrong == "time" else 1800, steps(), CP)
if mpas:
    Path("log.atmosphere.0000.out").write_text(" Timing for integration step: 0.1200E+03 s\\n" * steps())
for step, (file, table) in enumerate(files.items()):
    stamp = file[6:-3].replace(".", ":")
    if wrong == "xtime" and step == 1:
        stamp = "2026-10-12_00:00:07"
    if wrong == "variable":
        del table["cldfrac"]
    if wrong == "precision":
        table["rho"] = ("float32" if FLAVOUR == "double" else "float64", *table["rho"][1:])
    write((Path.cwd() if mpas else Path(sys.argv[3])) / file, step + (not mpas and step == 1 and "DIFFERENT" in os.environ), table)
    if not mpas and "EXTRA" in os.environ:
        write(Path(sys.argv[3]) / "state.99.nc", 0, table if os.environ["EXTRA"] == "1" else {})
    time.sleep(float(os.environ.get("PACE", 0.3 if several else 1.5)))
    if mpas and several and step == 1 and "FAIL" in os.environ and os.environ["FAIL"] in str(Path.cwd()):
        sys.exit(9)
"""


def state(n):
    """The name of the stand-ins' state file of step n (1800 s each)."""
    return f"state.2026-10-12_{n // 2:02}.{n % 2 * 30:02}.00.nc"


class Scripts(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name)

    def test_host_python(self):
        """The runner's own Python lists the cases before any container is there: it has neither numpy nor netCDF4."""
        code = ("import sys, runpy\nfor m in ('numpy', 'netCDF4', 'scipy'): sys.modules[m] = None\n"
                "sys.argv = ['cases.py', *sys.argv[1:]]\nsys.path.insert(0, %r)\nrunpy.run_path(%r, run_name='__main__')" % (str(CI), str(CI / "cases.py")))
        for mode in ("list", "one-trial", "swap", "disk"):
            subprocess.run([sys.executable, "-c", code, mode, "SCM2DZ450"], check=True, capture_output=True, text=True)
        subprocess.run([sys.executable, "-c", code, "inputs", "RGDS9", "RG"], check=True, capture_output=True, text=True)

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
            dt = float(cases.MESH_CASES[case][1] if case in cases.MESH_CASES else cases.INTERVAL_CASES[case][0][1])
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

    def test_port_cases(self):
        """Stage the short runs with a stand-in mesh and distinct surface records."""
        root = self.path
        (root / "tables").mkdir()
        (root / cases.RG_MET[0]).touch()
        for name, _ in cases.SFC_CASES["RGSUS"][1]:
            (root / name).touch()
        _, archive, mesh = cases.CASES["RG"]
        with nc.Dataset(root / mesh, "w") as data:
            data.createDimension("nCells", 10242)
            data.createVariable("lonCell", "f8", ("nCells",))[:] = np.arange(10242)
        with tarfile.open(root / archive, "w:gz") as out:
            out.add(root / mesh, mesh)
        # The mountain wave archive supplies its own namelists and streams.
        _, archive, mesh = cases.CASES["MW"]
        (root / mesh).touch()
        (root / "namelist.init_atmosphere").write_text("config_init_case = 6\n")
        (root / "namelist.atmosphere").write_text(
            "config_dt = 6\nconfig_start_time = '0000-01-01_00:00:00'\nconfig_do_restart = false\nconfig_run_duration = '00:10:00'\nconfig_block_decomp_file_prefix = 'mtn_wave.graph.info.part.'\n")
        for name in ("streams.init_atmosphere", "streams.atmosphere"):
            (root / name).write_text((CI / "rg" / name).read_text().replace("x1.10242.static.nc", mesh))
        with tarfile.open(root / archive, "w:gz") as out:
            for ranks in (2, 4):
                (root / f"mtn_wave.graph.info.part.{ranks}").write_text("".join(f"{n}\n" for n in range(ranks)))
            for path in [root / mesh, *root.glob("namelist.*"), *root.glob("streams.*"), *root.glob("mtn_wave.graph.*")]:
                out.add(path, path.name)
        runs = {**{case: 10 for case in cases.IDEAL_RESTARTS if case.startswith("MW")}, "RGSCA": 2, "RGVEL": 2, "RGNL101": 12, "RGCPNL101": 12, "RGTH": 12, "RGINTOK": 12,
                "RGR24TS": 144, "RGSTRAEX": 24, "RGR24MULT": 73, "MWSTR": 10, "MWPER": 10, "RGRQUOTE": 12, "RGRCR": 12, "RGSNDCR": 12,
                "RGRECSFC": 33, "RGSFCZERO": 6, "RGSUSROT": 38, "RGSUSREF": 38, "RGSUSDATE": 38, "RGSSTROT": 65, "RGSSTREF": 35, "RGSSTTOK": 12}
        whole = ["x1.10242.sfc_update.nc"]
        names = {"RGSUSDATE": ["sfc.2026-10-12.nc"], "RGSUSROT": [f"sfc.2026-10-12_{h}.00.00.nc" for h in ("00", "06")],
                 "RGSSTROT": [f"surface.{h}.nc" for h in ("00", "06", "12")], "RGSUSREF": whole, "RGRECSFC": whole, "RGSSTREF": whole, "RGSSTTOK": whole}
        for case, times in {"RGDATE": ("2026-09-08", "2026-9-9_0:0:0"), "RGDATE2": ("2026-9-8_0:0:0", "2026-09-09")}.items():
            with self.subTest(case):
                cases.prepare(case, root, root, root / case)
                nml = (root / case / "forecast" / "namelist.atmosphere").read_text()
                self.assertEqual(tuple(cases.nml_value(nml, f"config_{x}_time") for x in ("start", "stop")), times)
                self.assertEqual(cases.nml_value(nml, "config_run_duration"), "none")
                init = (root / case / "init" / "namelist.init_atmosphere").read_text()
                self.assertEqual(cases.nml_value(init, "config_start_time"), "2026-09-08_00:00:00")
        for case, steps in runs.items():
            with self.subTest(case):
                trial = root / case
                cases.prepare(case, root, root, trial)
                plan = json.loads((trial / "plan.json").read_text())
                self.assertEqual(plan["case"], case)
                cold = trial / ("streams" if case == "RGSTRAEX" else "forecast")
                nml = (cold / "namelist.atmosphere").read_text()
                dt = int(float(cases.nml_value(nml, "config_dt")))
                self.assertEqual(cases.interval(cases.nml_value(nml, "config_run_duration")), steps * dt)
                self.assertEqual(dt, plan["dt_seconds"])
                self.assertEqual("tables" in cases.plan_phases(plan), case in ("RGTH", "RGCPNL101"))
                xml = ET.parse(cold / "streams.atmosphere").getroot()
                resume = trial / cases.RESTART_PHASE
                if case.endswith("101"):
                    init = (trial / "init/namelist.init_atmosphere").read_text()
                    self.assertEqual(cases.nml_value(init, "config_nvertlevels"), "101")
                    self.assertEqual(float(cases.nml_value(init, "config_ztop")), 30000)
                if case in ("RGSCA", "RGVEL"):
                    for key in ("sca", "vel"):
                        self.assertEqual(cases.nml_value(nml, "config_print_global_minmax_" + key), str(case == "RG" + key.upper()).lower())
                if case == "RGTH":
                    self.assertEqual(cases.nml_value(nml, "config_microp_scheme"), "mp_thompson")
                if case == "RGINTOK":
                    self.assertEqual(cases.stream(xml, "input").get("filename_template"), "x1.$M242.init.nc")
                if case in cases.IDEAL_RESTARTS:
                    _, before, after = cases.IDEAL_RESTARTS[case]
                    self.assertTrue((resume / plan["input_restart"]).is_symlink())
                    self.assertEqual(plan["input_restart"], "restart.0000-01-01_00.00.30.nc")
                    again = (resume / "namelist.atmosphere").read_text()
                    self.assertEqual([cases.nml_value(again, f"config_{x}") for x in ("do_restart", "start_time")], ["true", "0000-01-01_00:00:30"])
                    self.assertEqual(cases.interval(cases.nml_value(again, "config_run_duration")), 30)
                    for run, ranks in ((cold, before), (resume, after)):
                        self.assertEqual(ref.plan_ranks(trial, run.name), ranks)
                        (run / "log.atmosphere.0000.out").write_text(f"Beginning MPAS-atmosphere Output Log File for task       0 of {ranks:7}\n")
                    cases.check_blocks(trial, plan)
                if case == "RGR24TS":
                    (cold / "last_restart").write_text("2026-10-12_12:10:00\n")
                    cases.before_phase(trial, cases.RESTART_PHASE)
                    self.assertEqual((resume / "last_restart").read_bytes(), (cold / "last_restart").read_bytes())
                    self.assertFalse((resume / "last_restart").is_symlink())
                if case == "RGSTRAEX":
                    for run in (cold, resume):
                        app = cases.stream(ET.parse(run / "streams.atmosphere").getroot(), "app")
                        self.assertEqual(app.find("var[@name='hfx']") is not None, run == cold)
                        self.assertIsNotNone(app.find("var[@name='t2m']"))
                if case == "RGSNDCR":
                    cases.stage_forms(trial, "forecast")
                    text = (cold / plan["soundings"]["locations"]).read_bytes()
                    self.assertEqual(text.count(b"\r\n"), text.count(b"\n"))
                    self.assertEqual(text.replace(b"\r\n", b"\n"), (CI / "rgsnd" / plan["soundings"]["locations"]).read_bytes())
                if case in ("RGRQUOTE", "RGRCR"):
                    cases.stage_forms(trial, cases.RESTART_PHASE)
                    self.assertEqual((resume / "restart_timestamp").read_bytes(), b"\r\n '2026-10-12_01:00:00'\r\n" if case == "RGRQUOTE" else b" 2026-10-12_01:00:00\r\n")
                    again = ET.parse(resume / "streams.atmosphere").getroot()
                    self.assertEqual(cases.stream(again, "restart").get("output_interval"), "none")
                    self.assertEqual(cases.nml_value((resume / "namelist.atmosphere").read_text(), "config_start_time"), "file")
                if case == "MWPER":
                    geometry = cases.stream(xml, "geometry")
                    self.assertEqual(geometry.get("output_interval"), "1:00:00")
                    self.assertLess(steps * dt, 3600)
                    self.assertFalse([s.get("name") for s in xml if s.get("output_interval") in ("initial_only", "final_only")])
                    self.assertEqual([v.get("name") for v in geometry.findall("var")][-len(cases.PLANE_GEOMETRY):], list(cases.PLANE_GEOMETRY))
                    self.assertFalse(resume.exists())
                if case == "RGSFCZERO":
                    surface = cases.stream(xml, "surface")
                    self.assertEqual((dt, *(surface.get(n) for n in ("input_interval", "record_interval", "filename_interval"))), (600, "00:00:00", cases.duration(1200), "none"))
                    write(trial / "sfc" / plan["sfc"]["file"], [START + timedelta(hours=6*i) for i in range(9)], ("sst", "xice"))
                    cases.before_phase(trial, "forecast")
                    self.assertEqual(cases.records(cold / plan["sfc"]["file"]), [cases.stamp_of(START + timedelta(minutes=20 * n)) for n in range(3)])
                if case in ("MWSTR", "RGR24MULT"):
                    self.assertTrue((resume / plan["input_restart"]).is_symlink())
                    self.assertEqual(cases.interval(cases.stream(xml, "restart").get("output_interval")), 30 if case == "MWSTR" else 22200)
                if case in cases.SST_FORMS:
                    self.assertEqual(dt, 600 if case.startswith("RGSUS") or case == "RGRECSFC" else 720)
                    times = [START + timedelta(hours=6*i) for i in range(9)]
                    source = trial / "sfc" / plan["sfc"]["file"]
                    write(source, times, ("sst", "xice"))
                    with nc.Dataset(source, "a") as data:
                        data["sst"][:] = np.arange(9)[:, None] + np.zeros((9, 4))
                    for run in (cold, resume) if resume.exists() else (cold,):
                        cases.before_phase(trial, run.name)
                        surface = cases.stream(ET.parse(run / "streams.atmosphere").getroot(), "surface")
                        self.assertEqual(sorted(p.name for p in run.glob("*.nc") if p.name.startswith(("sfc.", "surface.")) or "sfc_update" in p.name), names[case])
                        for i in range(3 if case in cases.FORM_EARLY else 1 + steps * dt // 21600):
                            moment = times[i] - timedelta(seconds=cases.FORM_EARLY.get(case, 0))
                            path = run / cases.expand(surface.get("filename_template"), moment)
                            index = cases.records(path).index(cases.stamp_of(moment))
                            with nc.Dataset(path) as data:
                                self.assertTrue(np.all(data["sst"][index] == i))

    def test_daily_surface(self):
        """ci/rgtut: the surface stream as NCAR's tutorial writes it, the lengths, and a second read that does not show is refused."""
        (self.path / "tables").mkdir()
        (self.path / cases.RG_MET[0]).touch()
        for name, _ in cases.SFC_CASES["RGTUT"][1]:
            (self.path / name).touch()
        _, archive, mesh = cases.CASES["RG"]
        with nc.Dataset(self.path / mesh, "w") as data:  # rg_partition reads the longitudes
            data.createDimension("nCells", 10242)
            data.createVariable("lonCell", "f8", ("nCells",))[:] = np.arange(10242) * 2 * np.pi / 10242
        with tarfile.open(self.path / archive, "w:gz") as out:
            out.add(self.path / mesh, mesh)
        (self.path / cases.OFF_STATIC).touch()
        with tarfile.open(self.path / "x5.30210.tar.gz", "w:gz") as out:
            out.add(self.path / mesh, "x5.30210.graph.info")
        self.assertEqual([name for _, name in cases.SFC_CASES["RGTUT"][1]], ["SST:2026-10-12_00", "SST:2026-10-13_00"])
        self.assertEqual([cases.interval(x) for x in ("86400", "1_00:00:00", "24:00:00")], [86400] * 3)
        for case, options in {"RGTUT": ("1200.0", "false", "'01:00:00'"), "RGSSTD": ("720.0", "true", "'00:30:00'"),
                              "RGTUTR": ("1200.0", "false", "'01:00:00'"), "RGTUTP2": ("1200.0", "false", "'01:00:00'"),
                              "RGTUTP4": ("1200.0", "false", "'01:00:00'"), "RGTUTMV": ("240.0", "false", "'00:30:00'")}.items():
            end, grid = (27, "x5.30210") if case == "RGTUTMV" else (30, "x1.10242")
            trial = self.path / case
            cases.prepare(case, self.path, self.path, trial)
            plan = json.loads((trial / "plan.json").read_text())
            self.assertEqual(list(cases.plan_phases(plan)), ["init", "sfc", "steps", "forecast", cases.RESTART_PHASE])
            self.assertEqual((plan["restart_seconds"], plan["forecast_seconds"], plan["restart_run"]["run_seconds"]), (86400, end * 3600, (end - 24) * 3600))
            if case[-2] == "P":
                self.assertEqual((plan["case"], plan["partition_file"]), (case, f"x1.10242.graph.info.part.{case[-1]}"))
                self.assertEqual({int(x) for x in (trial / "package" / plan["partition_file"]).read_text().split()}, set(range(int(case[-1]))))
            self.assertEqual((plan["sfc"]["records"], plan["sfc"]["interval_seconds"]), (2, 86400))
            init = (trial / "sfc" / "namelist.init_atmosphere").read_text()
            self.assertEqual(tuple(cases.nml_value(init, f"config_{x}") for x in ("fg_interval", "stop_time")), ("86400", "2026-10-13_00:00:00"))
            made = cases.stream(ET.parse(trial / "sfc" / "streams.init_atmosphere").getroot(), "surface")
            self.assertEqual(made.get("output_interval"), "86400")
            for phase, length in (("steps", 10 * plan["dt_seconds"]), ("forecast", end * 3600), (cases.RESTART_PHASE, (end - 24) * 3600)):
                nml = (trial / phase / "namelist.atmosphere").read_text()
                self.assertEqual(tuple(cases.nml_value(nml, f"config_{x}") for x in ("dt", "sst_update", "radtlw_interval")), tuple(x.strip("'") for x in options))
                self.assertEqual(cases.nml_value(nml, "config_radtsw_interval"), options[2].strip("'"))
                self.assertEqual([cases.nml_value(nml, f"config_{x}_update") for x in ("sstdiurn", "deepsoiltemp")], ["false"] * 2)
                self.assertEqual(cases.nml_value(nml, "config_run_duration"), cases.duration(length))
                surface = cases.stream(ET.parse(trial / phase / "streams.atmosphere").getroot(), "surface")
                self.assertEqual(dict(surface.attrib), {"name": "surface", "type": "input", "filename_template": f"{grid}.sfc_update.nc",
                                                        "filename_interval": "none", "input_interval": "86400"})

            days = [START, START + timedelta(days=1)]
            source = trial / "sfc" / plan["sfc"]["file"]
            write(source, days, ("sst", "xice"))
            with nc.Dataset(source, "a") as data:
                data["sst"][:] = np.arange(2)[:, None] + np.zeros((2, 4))

            def log(phase, moments):
                (trial / phase / "log.atmosphere.0000.out").write_text("".join(f"  Read 'surface' input stream valid at {cases.stamp_of(m)}\n" for m in moments))

            def history(phase, sst):
                path = trial / phase / cases.expand(plan["history_template"], START + timedelta(hours=end))
                path.unlink(missing_ok=True)
                write(path, [START + timedelta(hours=end)], ("sst",))
                with nc.Dataset(path, "a") as data:
                    data["sst"][:] = sst

            resume = trial / cases.RESTART_PHASE
            root = ET.parse(resume / "streams.atmosphere").getroot()
            self.assertEqual([s.get("output_interval") for s in root.findall("stream[@name='sfc_winds']")], ["60:00"] if case == "RGTUTR" else [])
            self.assertEqual(cases.nml_value((resume / "namelist.atmosphere").read_text(), "config_sounding_interval"), "3:00:00" if case == "RGTUTR" else "none")
            self.assertEqual(cases.nml_value((trial / "forecast" / "namelist.atmosphere").read_text(), "config_sounding_interval"), "none")
            extra = []
            if case == "RGTUTR":
                self.assertEqual([x.split()[2] for x in (resume / "sounding_locations.txt").read_text().splitlines()], list(cases.TUTORIAL_STATIONS))
                extra = [resume / f"{name}.20261013{h:02}00.snd" for name in cases.TUTORIAL_STATIONS for h in (0, 3, 6)]
                extra += [resume / f"surface_winds.2026-10-13_{h:02}.nc" for h in range(7)]

            def finish():
                for path in extra:
                    path.touch()
                log("steps", days[:1]), log("forecast", days), log(cases.RESTART_PHASE, days[1:])
                history("forecast", [1, 1, 1, 7]), history(cases.RESTART_PHASE, [1, 1, 1, 7])

            check = lambda: cases.validate_daily_surface(trial, plan, cases.time_value(cases.stamp_of(START)))  # as validate() calls it
            finish()
            check()
            for damage, said in ((lambda: log("forecast", days[:1]), "read"), (lambda: log(cases.RESTART_PHASE, []), "read"),
                                 (lambda: history("forecast", [0, 0, 0, 7]), "second record"), (lambda: history(cases.RESTART_PHASE, [0, 0, 1, 1]), "second record")):
                finish()
                damage()
                with self.assertRaisesRegex(ValueError, said):
                    check()
            for path in extra[::5]:
                finish()
                path.unlink()
                with self.assertRaisesRegex(ValueError, "expected"):
                    check()
            finish()
            with nc.Dataset(source, "a") as data:
                data["sst"][:] = 1
            with self.assertRaisesRegex(ValueError, "the same in both"):
                check()

    def test_boundary_intervals(self):
        """RGLBC3, RGLBC1: the boundaries every three hours and every hour, written and read alike; both runs read one inside them."""
        (self.path / "tables").mkdir()
        for name in {cases.RG_MET[0], *(name for name, _ in cases.LBC_CASES["RGL"][1])}:
            (self.path / name).touch()
        _, archive, mesh = cases.CASES["RGL"]
        (self.path / mesh).touch()
        with tarfile.open(self.path / archive, "w:gz") as out:
            out.add(self.path / mesh, mesh)
            out.add(self.path / mesh, cases.RG_PACKAGES["RGL"][1])
        for case, (every, hours, first) in {"RGLBC3": (3, [0, 3, 6], 8640), "RGLBC1": (1, [0, 1, 2], 2160)}.items():
            trial = self.path / case
            cases.prepare(case, self.path, self.path, trial)
            plan = json.loads((trial / "plan.json").read_text())
            self.assertEqual((plan["forecast_seconds"], plan["restart_seconds"], plan["restart_run"]["run_seconds"]), (hours[-1] * 3600, first, hours[-1] * 3600 - first))
            self.assertEqual((plan["lbc"]["interval_seconds"], plan["lbc"]["files"]), (every * 3600, [f"lbc.2026-10-12_{h:02}.00.00.nc" for h in hours]))
            self.assertEqual(len({source for source, _ in cases.LBC_CASES[case][1]}), 3)
            init = (trial / "lbc" / "namelist.init_atmosphere").read_text()
            self.assertEqual(tuple(cases.nml_value(init, f"config_{x}") for x in ("fg_interval", "stop_time")), (str(every * 3600), f"2026-10-12_{hours[-1]:02}:00:00"))
            self.assertEqual(cases.stream(ET.parse(trial / "lbc" / "streams.init_atmosphere").getroot(), "lbc").get("output_interval"), f"{every}:00:00")
            self.assertTrue(first % (every * 3600) and first < hours[-2] * 3600)
            for phase in ("steps", "forecast", cases.RESTART_PHASE):
                entry = cases.stream(ET.parse(trial / phase / "streams.atmosphere").getroot(), "lbc_in")
                self.assertEqual((entry.get("input_interval"), entry.get("filename_interval")), (f"{every}:00:00", "input_interval"))
                self.assertEqual(entry.get("reference_time"), "2026-10-12_00:00:00" if phase == cases.RESTART_PHASE else None)
                self.assertEqual(cases.nml_value((trial / phase / "namelist.atmosphere").read_text(), "config_dt"), "720.0")

    def test_tutorial_region(self):
        """RGTUL60: RGL60's area with the two options of the tutorial's regional namelist, and a restart run to the forecast's end."""
        text = (CI / "rgl" / "namelist.atmosphere").read_text()
        self.assertEqual(dict(cases.DYN_CASES["RGTUL60"]), {"config_number_of_sub_steps": "2", "config_epssm": "0.1"})
        self.assertIsNone(cases.assignment(text, "config_epssm"))
        self.assertEqual((cases.REGION_CASES["RGTUL60"], cases.CASES["RGTUL60"], cases.REGION_DT["RGTUL60"]),
                         (cases.REGION_CASES["RGL60"], cases.CASES["RGL60"], "360.0"))
        length, first, again = cases.LONG_CASES["RGTUL60"][0], cases.FORECAST_RESTART_SECONDS["RGTUL60"], cases.RESTART_CASES["RGTUL60"]
        self.assertEqual((first % 360, first + again[0], again), (0, length, (again[0],) * 3))
        self.assertGreaterEqual(21600 * (len(cases.LBC_CASES["RGTUL60"][1]) - 1), length)
        self.assertRegex((CI / "inputs.sh").read_text(), r"[ |]RGTUL60[|)][^\n]*ids=\(RG RGL RG60\)")

    def test_user_streams(self):
        """ci/rgsio: RGUSRP3's streams, the zeros its restart run finds, and that the check finds a record, a value, a precision or a field that is wrong."""
        case, start = "RGUSRP3", datetime(2026, 10, 12)
        self.assertEqual((cases.PARALLEL_CASES["RGR24P3"], cases.FORM_CASES[case]), (("RGR24", 3), ("RGR24P3", *cases.FORM_CASES["RGOVW"][1:])))
        nml = "config_dt = 600.0\nconfig_start_time = '2026-10-12_00:00:00'\nconfig_run_duration = '1_00:00:00'\n"
        streams = "<streams>" + "".join(f'<stream name="{n}" type="output" filename_template="{f}.$Y-$M-$D_$h.$m.$s.nc" output_interval="6:00:00"><var name="t"/></stream>'
                                        for n, f in (("restart", "restart"), ("output", "history"), ("diagnostics", "diag"))) + "</streams>"
        trial = self.path / case
        for name in ("package", "forecast", "restart"):
            (trial / name).mkdir(parents=True)
            (trial / name / "namelist.atmosphere").write_text(nml + ("config_do_restart = true\n" if name == "restart" else ""))
            (trial / name / "streams.atmosphere").write_text(streams)
        (trial / "plan.json").write_text(json.dumps({"case": "RGR24P3", "dt_seconds": 600, "restart_template": "restart.$Y-$M-$D_$h.$m.$s.nc", "phases": ["init", "forecast", "restart"],
                                                     "init_file": "i.nc", "mpi_ranks": 3}))
        cases.prepare_forms(case, trial)
        for phase in ("forecast", "restart"):
            root = ET.parse(trial / phase / "streams.atmosphere").getroot()
            attributes = lambda name: {k: v for k, v in cases.stream(root, name).attrib.items() if k not in ("name", "type")}
            self.assertEqual(attributes("output"), {"filename_template": "history.$Y-$M-$D.nc", "filename_interval": "1_00:00:00", "reference_time": "2026-10-11_00:00:00", "precision": "single",
                                                    "clobber_mode": "overwrite", "output_interval": "0_01:00:00"})
            self.assertEqual(attributes("diagnostics"), {"filename_template": "diag.$Y-$M-$D_$h.nc", "filename_interval": "0_02:00:00", "reference_time": "2026-10-12_00:00:00", "precision": "double",
                                                         "clobber_mode": "truncate", "output_interval": "0_01:00:00"})
            for name in ("first", "last"):
                self.assertEqual([(v.get("name"), v.get("packages")) for v in cases.stream(root, name)], [("xtime", None), ("u", None), ("theta", None), ("w", "iau")])

        def made(path, hours, kind="f8", fields=("u",)):
            with nc.Dataset(path, "a" if path.exists() else "w", format="NETCDF3_64BIT_DATA") as data:
                if "xtime" not in data.variables:
                    for name, size in (("Time", None), ("StrLen", 64), ("nCells", 4)):
                        data.createDimension(name, size)
                    data.createVariable("xtime", "S1", ("Time", "StrLen"))
                    for name in fields:
                        data.createVariable(name, kind, ("Time", "nCells"))
                for n, hour in hours:
                    data["xtime"][n] = nc.stringtochar(np.array([cases.stamp_of(start + timedelta(hours=hour)).ljust(64)], "S64"))[0]
                    for name in fields:
                        data[name][n] = 1.0
        run, again = trial / "forecast", trial / "restart"
        day, early, late = "history.2026-10-12.nc", "diag.2026-10-12_00.nc", "diag.2026-10-12_02.nc"
        for name, hours, kind in ((day, [(0, 0), (1, 1), (2, 2)], "f4"), (early, [(0, 0), (1, 1)], "f8"), (late, [(0, 2)], "f8"), ("first.nc", [(0, 0)], "f8"), ("last.nc", [(0, 2)], "f8")):
            made(run / name, hours, kind)
        cases.stage_forms(trial, "restart")
        self.assertEqual({p.name: cases.records(p) for p in again.glob("*.nc") if p.is_file()}, {p.name: cases.records(p) for p in run.glob("*.nc") if p.name in (day, early, late)})
        with nc.Dataset(again / day) as data:
            self.assertEqual((data["u"].dtype.str[1:], np.any(data["u"][:])), ("f4", False))
        made(again / day, [(2, 2), (3, 3)])
        made(again / "first.nc", [(0, 1)])
        made(again / "last.nc", [(0, 3)])
        check = lambda: cases.check_user_streams(trial, start, 3600)
        with self.assertRaises(ValueError):  # diagnostics' second file still the forecast's
            check()
        (again / late).unlink()
        made(again / late, [(0, 2), (1, 3)])
        check()
        for name, spoil in ((day, lambda p: made(p, [(1, 1)])), (day, lambda p: p.unlink() or made(p, [(n, n) for n in range(4)], "f8")), ("last.nc", lambda p: p.unlink() or made(p, [(0, 2)])),
                            ("first.nc", lambda p: p.unlink() or made(p, [(0, 1)], fields=("u", "w")))):
            kept = (again / name).read_bytes()
            spoil(again / name)
            with self.assertRaises(ValueError):
                check()
            (again / name).write_bytes(kept)
        check()

    def test_absolute_partition(self):
        """ci/rgpd: RGPDAP2's runs read the package's partition through one absolute path and have none of their own; its base is RGPDP2's."""
        case, name = "RGPDAP2", "x1.10242.graph.info.part."
        self.assertEqual((cases.PARALLEL_CASES[case], cases.CASES[case]), (cases.PARALLEL_CASES["RGPDP2"], cases.CASES["RGPDP2"]))
        self.assertRegex((CI / "inputs.sh").read_text(), rf"[ |]{case}[|)]")
        phases = ("steps", "forecast", "restart")
        plan = {"case": case, "base_case": "RGPD", "mpi_ranks": 2, "phases": ["init", *phases], "partition_file": f"partitions/{name}2"}
        trials = []
        for trial in (self.path / "A", self.path / "B"):
            for phase in ("package", *phases):
                (trial / phase / "partitions").mkdir(parents=True)
                (trial / phase / "namelist.atmosphere").write_text(f"&decomposition\n    config_block_decomp_file_prefix = 'partitions/{name}'\n/\n")
            (trial / "package" / "partitions" / f"{name}2").write_text(f"{trial.name}\n")
            for phase in phases:
                (trial / phase / "partitions" / f"{name}2").symlink_to(f"../../package/partitions/{name}2")
            (trial / "plan.json").write_text(json.dumps(plan))
            cases.move_partition(trial, phases)
            trials.append(trial)
        link = self.path / "link"
        with mock.patch.object(cases, "absolute_partition", lambda: str(link)):
            for trial in trials:
                with self.assertRaises(ValueError):  # the namelists name the real place, this test's another
                    cases.check_absolute_partition(trial, plan)
        self.assertEqual(cases.absolute_partition(), f"/var/tmp/mpas_rgpda_{cases.FLAVOUR}")
        with mock.patch.object(cases, "link_partition") as made:
            for phase in ("init", *phases):
                cases.before_phase(trials[0], phase)
            self.assertEqual(made.call_count, 3)
        for trial in trials:
            cases.check_absolute_partition(trial, plan)
            self.assertEqual(cases.nml_value((trial / "restart" / "namelist.atmosphere").read_text(), "config_block_decomp_file_prefix"), f"{cases.absolute_partition()}/{name}")
            with mock.patch.object(cases, "absolute_partition", lambda: str(link)):
                cases.link_partition(trial)  # the second trial's takes the place of the first's
            self.assertEqual((link / f"{name}2").read_text(), f"{trial.name}\n")
        (trials[0] / "steps" / f"{name}2").write_text("")
        (trials[1] / "forecast" / "partitions").mkdir()
        for trial in trials:
            with self.assertRaises(ValueError):
                cases.check_absolute_partition(trial, plan)
        with self.assertRaises(ValueError):
            cases.move_partition(trials[0], phases)  # moved already

    def test_output_cases(self):
        """ci/rgout: the clock and the streams of every case, and that the check of a finished run finds a stream, an alarm or a field that is wrong."""
        nml = "config_dt = 600.0\nconfig_start_time = '2026-10-12_00:00:00'\nconfig_run_duration = '1_00:00:00'\n"
        streams = "<streams>" + "".join(f'<stream name="{n}" type="output" filename_template="{f}.$Y-$M-$D_$h.$m.$s.nc" output_interval="6:00:00"><var name="t"/></stream>'
                                        for n, f in (("restart", "restart"), ("output", "history"), ("diagnostics", "diag"))) + "</streams>"
        start = datetime(2026, 10, 12)
        stamp = lambda n: cases.stamp_of(start + timedelta(seconds=600 * n))
        ends = {"RGZERO": ("0_00:00:00", "none"), "RGEQUAL": ("none", stamp(0)), "RGEQUALR": ("none", stamp(6)), "RGLZERO": ("0_00:00:00", "none"),
                "RGWARN": ("0_00:10:00", stamp(2)), "RGOVER": ("none", "2026-10-12_00:00:01"), "RGDOVER": ("0_00:00:01", "none")}
        self.assertEqual(set(ends), set(cases.CLOCK_ENDS))
        alarms = {"RGAUX": [2, 4], "RGCPAUXREV": [2, 4], "RGCPTHAAUXOFF": [2, 4], "RGAUXDIA": [2, 4], "RGCPAUXSAME": [2, 4], "RGAUXNONE": [], "RGCPAUXONCE": [2, 4],
                  "RGCPTHAMAX": [1, 2, 3, 4], "RGINACTD": [2, 4], "RGINACTR": [2, 4], "RGRECDIA": [1, 2, 3, 4], "RGNODIAG": [2, 4]}
        # the intervals of ci/rgout/README.md: output, diagnostics, the state stream
        tails = {"AUX": (2, 3, "step"), "AUXREV": (3, 2, "step"), "AUXOFF": (2, 0, "step"), "AUXDIA": (0, 2, "step"), "AUXSAME": (2, 2, "step"),
                 "AUXNONE": (0, 0, "step"), "AUXONCE": (2, 3, "final_only"), "MAX": (1, 0, "step")}
        self.assertEqual(cases.DIAG_ALARMS, {base + tail: (base, *row) for base in ("RG", "RGCP", "RGCPTHA") for tail, row in tails.items()})
        for case in (*ends, *alarms, *cases.DYNAMICS_FIELDS):
            with self.subTest(case):
                trial = self.path / case
                base, steps, again = cases.FORM_CASES[case]
                for name in ("package", "forecast", *(("restart",) if again else ())):
                    (trial / name).mkdir(parents=True)
                    (trial / name / "namelist.atmosphere").write_text(nml if name != "restart" else nml + "config_do_restart = true\n")
                    (trial / name / "streams.atmosphere").write_text(streams)
                (trial / "plan.json").write_text(json.dumps({"case": base, "dt_seconds": 600, "restart_template": "restart.$Y-$M-$D_$h.$m.$s.nc", "phases": ["init", "forecast"],
                                                             "init_file": "i.nc"}))
                cases.prepare_forms(case, trial)
                plan = json.loads((trial / "plan.json").read_text())
                run = trial / ("restart" if again else "forecast")
                text, root = (run / "namelist.atmosphere").read_text(), ET.parse(run / "streams.atmosphere").getroot()
                every = lambda name: cases.stream(root, name).get("output_interval")
                self.assertEqual((plan["case"], plan["forecast_steps"]), (case, steps))
                self.assertEqual(plan.get("allow_errors"), ["forecast"] if case == "RGNODIAG" else None)
                first = again[0] if again else 0
                count = again[1] if again else steps
                log = "Begin timestep x\n" * count
                make = lambda name, numbers, fields=("u",): [write(run / f"{name}.{stamp(first + n).replace(':', '.')}.nc", [start + timedelta(seconds=600 * (first + n))], fields)
                                                             for n in numbers]
                if case in ends:
                    self.assertEqual((cases.nml_value(text, "config_run_duration"), cases.nml_value(text, "config_stop_time")), ends[case])
                    self.assertEqual((every("first"), every("last"), every("output")), ("initial_only", "final_only", "0_00:10:00"))
                    if again:
                        self.assertEqual(cases.nml_value(text, "config_start_time"), "file")
                        (trial / "forecast" / "restart_timestamp").write_text(" x\n")
                        cases.stage_forms(trial, "restart")
                        self.assertEqual((run / "restart_timestamp").read_text(), " x\n")
                    else:
                        make("history", range(count + 1))
                        make("diag", range(count + 1))
                    write(run / "first.nc", [start + timedelta(seconds=600 * first)], ("u",))
                    late = run / ("last.01.nc" if "$s" in cases.CLOCK_ENDS[case][2] else "last.nc")
                    write(late, [start + timedelta(seconds=600 * (first + count))], ("u",))
                    if case == "RGWARN":
                        log += cases.CLOCK_WARNING
                    spoil = lambda: late.unlink() or write(late, [start + timedelta(seconds=600 * (first + count) + 1)], ("u",))
                elif case in alarms:
                    listed = [v.get("name") for v in cases.stream(root, "state")]
                    self.assertEqual(listed, ["xtime", *(cases.DIAG_FIELDS[:-1] if case.endswith("MAX") or case == "RGINACTD" else cases.DIAG_FIELDS)])
                    if case != "RGNODIAG":
                        self.assertEqual([v.get("name") for v in cases.stream(root, "diagnostics")], ["xtime", "u"] + ["w_velocity_max"] * (case == "RGINACTD"))
                    self.assertEqual([v.get("name") for v in cases.stream(root, "output")], ["xtime", "u"])
                    _, a, b, when = {**cases.DIAG_ALARMS, **cases.OTHER_ALARMS}[case]
                    there = ("restart",) if case == "RGNODIAG" else ("restart", "diagnostics")
                    self.assertEqual([s.get("name") for s in root if s.get("name") in ("restart", "diagnostics")], list(there))
                    self.assertEqual([every(n) for n in ("output", *there[1:])], [cases.duration(600 * n) if n else "none" for n in (a, b)][:len(there)])
                    self.assertEqual({n: cases.stream(root, n).get("packages") for n in there}, {n: "iau" if cases.INACTIVE.get(case) == n else None for n in there})
                    if case == "RGINACTR":
                        (run / "restart_timestamp").write_text(f" {stamp(4)}\n")
                    for name, n in (("history", a), ("diag", 0 if case == "RGINACTD" else b)):
                        if n:
                            make(name, range(0, 5, n))
                    make("state", range(5) if when == "step" else [4], cases.DIAG_FIELDS)
                    if case == "RGINACTD":  # the last step's own maximum, without the level above nVertLevels and not below 0
                        make("late", [4], ("w_velocity_max",))
                        with nc.Dataset(next(run.glob("late.*.nc")), "a") as data:
                            data.createDimension("nVertLevelsP1", 3)
                            data.createVariable("w", "f8", ("Time", "nCells", "nVertLevelsP1"))[0] = [[1, 2, 9], [3, 1, 9], [-2, -1, 9], [0, 0, 9]]
                            data["w_velocity_max"][0] = [2, 3, 0, 0]
                    for n in range(5):
                        path = run / f"state.{stamp(n).replace(':', '.')}.nc"
                        if path.is_file():
                            with nc.Dataset(path, "a") as data:
                                for name in cases.DIAG_FIELDS:
                                    data[name][:] = 1 + sum(k <= n for k in alarms[case])
                                if case == "RGINACTD" and n == 4:
                                    data["refl10cm_1km_max"][:] = 0.5
                    log += "".join(f" --- time to calculate additional physics_diagnostics               = {'T' if n in alarms[case] else 'F'}\n" for n in range(1, 5))
                    spoil = lambda: (run / "log.atmosphere.0000.out").write_text(log.replace("= T", "= F") if "= T" in log else log.replace("= F", "= T"))
                else:
                    self.assertEqual((every("output"), every("diagnostics"), every("extra")), ("1:00:00", "none", "0_00:10:00"))
                    fields = cases.DYNAMICS_FIELDS[case]
                    self.assertEqual([v.get("name") for v in cases.stream(root, "extra")], ["xtime", "u", *fields])
                    write(run / "extra.nc", [datetime(2000, 1, 1) + (start - datetime(2026, 10, 12)) + timedelta(seconds=600 * n) if case.startswith("SC") else
                                             start + timedelta(seconds=600 * n) for n in range(3)], fields)
                    if case.startswith("SC"):  # the clock of the supercell starts in the year 0
                        (trial / "package" / "namelist.atmosphere").write_text(nml.replace("2026-10-12", "0000-01-01"))
                        with nc.Dataset(run / "extra.nc", "a") as data:
                            data["xtime"][:, :4] = np.array([list("0000")] * 3, "S1")
                    with nc.Dataset(run / "extra.nc", "a") as data:
                        for name in fields:
                            data[name][:] = 0 if name in cases.DYNAMICS_ZERO.get(case, ()) else 1
                            if case == "RGLHIST":
                                data[name][0] = 0

                    def spoil():
                        with nc.Dataset(run / "extra.nc", "a") as data:
                            data[fields[0]][:] = 0
                (run / "log.atmosphere.0000.out").write_text(log)
                if case == "RGNODIAG":  # MPAS's one message, as it stands in the log; none, and one more, are found
                    message = "Beginning MPAS-atmosphere Error Log File for task       0 of       1\n\nERROR: Stream diagnostics does not exist in call to MPAS_stream_mgr_get_property().\n"
                    for text in ("", message + "ERROR: another\n", message + "CRITICAL ERROR: another\n"):
                        (run / "log.atmosphere.0000.err").write_text(text)
                        with self.assertRaises(ValueError):
                            cases.validate_forms(trial)
                    (run / "log.atmosphere.0000.err").write_text(message)
                cases.validate_forms(trial)
                wrong = [log + "Begin timestep x\n"]  # a step too many, and for the clock the warning where it must not be or none where it must
                if case in ends:
                    wrong.append(log.replace(cases.CLOCK_WARNING, "") if case == "RGWARN" else log + cases.CLOCK_WARNING)
                for text in wrong:
                    (run / "log.atmosphere.0000.out").write_text(text)
                    with self.assertRaises(ValueError):
                        cases.validate_forms(trial)
                (run / "log.atmosphere.0000.out").write_text(log)
                if case == "RGINACTD":
                    late = next(run.glob("late.*.nc"))
                    for held in ([2, 3, 0, 4], [9, 9, 9, 9], [0, 0, 0, 0]):  # of an earlier step, with the top level, never computed
                        with nc.Dataset(late, "a") as data:
                            data["w_velocity_max"][0] = held
                        with self.assertRaisesRegex(ValueError, "w_velocity_max is not the last step's"):
                            cases.validate_forms(trial)
                    with nc.Dataset(late, "a") as data:
                        data["w_velocity_max"][0] = [2, 3, 0, 0]
                    cases.validate_forms(trial)
                spoil()
                with self.assertRaises(ValueError):
                    cases.validate_forms(trial)

    def test_stream_forms(self):
        """The input files of ci/rgsio's cases: every record of the source once, under the name MPAS gives it, and the inputs of every case."""
        inputs = (CI / "inputs.sh").read_text()
        for case, (base, steps, again) in cases.FORM_CASES.items():
            self.assertRegex(inputs, rf"[ |]{case}[|)]")
            self.assertEqual(steps % cases.FORM_HISTORY.get(case, 6) and case not in ("RGSSTI", "RGSSTT", "RGSSTF", "RGLONE", "RGLREF", *cases.OUTPUT_CASES), 0, case)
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
        for case, first in (("RGIAUN", "2026-10-11_23:00:00"), ("RGIAUA", "2026-10-11_22:00:00")):
            trial = self.path / case
            for phase in ("iau", "forecast"):
                (trial / phase).mkdir(parents=True)
            write(trial / "iau" / "i.nc", [datetime(2026, 10, 12)], fields)
            (trial / "forecast" / "a.nc").symlink_to("../iau/i.nc")
            (trial / "plan.json").write_text(json.dumps({"case": case, "iau": {"file": "i.nc", "name": "a.nc", "restart_name": "b.nc", "fields": ["sst"]}}))
            cases.stage_forms(trial, "forecast")
            self.assertEqual(cases.records(trial / "forecast" / "a.nc"), [first, "2026-10-12_01:00:00"])
            with nc.Dataset(trial / "forecast" / "a.nc") as data:
                self.assertEqual((data["sst"][0] * 0.5).tobytes(), data["sst"][1].tobytes())
        # two records in the init file: the first an hour early and warmer
        trial = self.path / "RGINREC"
        for phase in ("init", "forecast"):
            (trial / phase).mkdir(parents=True)
        write(trial / "init" / "i.nc", moments[:1], ("theta", "skintemp", "tslb", "u"))
        (trial / "forecast" / "i.nc").symlink_to("../init/i.nc")
        (trial / "plan.json").write_text(json.dumps({"case": "RGINREC", "init_file": "i.nc"}))
        cases.stage_forms(trial, "forecast")
        made = trial / "forecast" / "i.nc"
        self.assertFalse(made.is_symlink())
        self.assertEqual(cases.records(made), ["2026-10-11_23:00:00", "2026-10-12_00:00:00"])
        with nc.Dataset(trial / "init" / "i.nc") as whole, nc.Dataset(made) as data:
            for name in ("theta", "skintemp", "tslb"):
                self.assertEqual(whole[name][0].tobytes(), data[name][1].tobytes())
                self.assertEqual((whole[name][0] + 2.0).tobytes(), data[name][0].tobytes())
            self.assertEqual(data["u"][0].tobytes(), data["u"][1].tobytes())
        # another ice cover in the file, the same sst
        trial = self.path / "RGSSTPKG"
        for phase in ("sfc", "forecast"):
            (trial / phase).mkdir(parents=True)
        write(trial / "sfc" / "s.nc", moments, ("sst", "xice"))
        (trial / "forecast" / "s.nc").symlink_to("../sfc/s.nc")
        (trial / "plan.json").write_text(json.dumps({"case": "RGSSTPKG", "sfc": {"file": "s.nc"}}))
        cases.stage_forms(trial, "forecast")
        with nc.Dataset(trial / "sfc" / "s.nc") as whole, nc.Dataset(trial / "forecast" / "s.nc") as data:
            self.assertEqual(whole["sst"][:].tobytes(), data["sst"][:].tobytes())
            self.assertEqual((1.0 - whole["xice"][:]).tobytes(), data["xice"][:].tobytes())
        # a plane of 4 columns of two hexagons, joined at its sides
        trial = self.path / "MWPER"
        for phase in ("init", "forecast"):
            (trial / phase).mkdir(parents=True)
        dx, dc = 500.0, 1000.0 / 3.0 ** 0.5
        place = [(dx * (i + 1), dc * (j + 0.5 * (i % 2))) for i in range(4) for j in range(2)]
        joined = []
        for a, (xa, ya) in enumerate(place):
            for ex, ey in ((0.0, dc), (dx, 0.5 * dc), (dx, -0.5 * dc)):
                far = [b for b, (xb, yb) in enumerate(place)
                       if abs((xb - xa - ex + 2 * dx) % (4 * dx) - 2 * dx) < 1 and abs((yb - ya - ey + dc) % (2 * dc) - dc) < 1]
                joined.append((a + 1, far[0] + 1))
        with nc.Dataset(trial / "init" / "i.nc", "w") as data:
            for name, n in (("nCells", 8), ("nEdges", 24), ("TWO", 2)):
                data.createDimension(name, n)
            for name, n, values in (("xCell", "nCells", [p[0] for p in place]), ("yCell", "nCells", [p[1] for p in place]), ("dcEdge", "nEdges", [dc] * 24)):
                data.createVariable(name, "f8", (n,))[:] = values
            data.createVariable("cellsOnEdge", "i4", ("nEdges", "TWO"))[:] = joined
            data.setncatts({"is_periodic": "NO", "x_period": 0.0, "y_period": 0.0})
        (trial / "forecast" / "i.nc").symlink_to("../init/i.nc")
        (trial / "plan.json").write_text(json.dumps({"case": "MWPER", "init_file": "i.nc"}))
        cases.stage_forms(trial, "forecast")
        with nc.Dataset(trial / "init" / "i.nc") as whole, nc.Dataset(trial / "forecast" / "i.nc") as data:
            self.assertEqual((whole.is_periodic, data.is_periodic, float(data.x_period)), ("NO", "YES", 2000.0))
            self.assertAlmostEqual(float(data.y_period), 2 * dc, 9)
            self.assertEqual(whole["xCell"][:].tobytes(), data["xCell"][:].tobytes())
        # the drag's files of two years
        trial = self.path / "RGNGWTOK"
        for phase in ("init", "forecast", "package"):
            (trial / phase).mkdir(parents=True)
        for name in ("o.nc", "n.nc"):
            write(trial / "init" / name, moments[:1], ("theta",))
            (trial / "forecast" / name).symlink_to(f"../init/{name}")
        (trial / "package" / "namelist.atmosphere").write_text("config_start_time = '2026-10-12_00:00:00'\n")
        (trial / "plan.json").write_text(json.dumps({"case": "RGNGWTOK", "ugwp": {"oro_file": "o.nc", "ngw_file": "n.nc"}}))
        cases.stage_forms(trial, "forecast")
        self.assertEqual(sorted(p.name for p in (trial / "forecast").glob("*.nc")),
                         ["ugwp_limb.2025.nc", "ugwp_limb.2026.nc", "ugwp_oro.2025.nc", "ugwp_oro.2026.nc"])
        with nc.Dataset(trial / "init" / "o.nc") as whole, nc.Dataset(trial / "forecast" / "ugwp_oro.2026.nc") as now, nc.Dataset(trial / "forecast" / "ugwp_oro.2025.nc") as old:
            self.assertEqual(whole["theta"][:].tobytes(), now["theta"][:].tobytes())
            self.assertEqual((whole["theta"][:] * 0.5).tobytes(), old["theta"][:].tobytes())
        # the mesh and the state from two files
        trial = self.path / "RGBOOT"
        for phase in ("init", "forecast", "package"):
            (trial / phase).mkdir(parents=True)
        write(trial / "init" / "i.nc", moments[:1], ("theta", "skintemp", "tslb", "fEdge", "u"))
        (trial / "forecast" / "i.nc").symlink_to("../init/i.nc")
        (trial / "package" / "namelist.atmosphere").write_text("config_start_time = '2026-10-12_00:00:00'\n")
        (trial / "plan.json").write_text(json.dumps({"case": "RGBOOT", "init_file": "i.nc"}))
        cases.stage_forms(trial, "forecast")
        self.assertEqual(sorted(p.name for p in (trial / "forecast").iterdir()), ["ic.2026-10-11.nc", "ic.2026-10-12.nc"])
        self.assertEqual(cases.records(trial / "forecast" / "ic.2026-10-11.nc"), ["2026-10-11_00:00:00"])
        with nc.Dataset(trial / "init" / "i.nc") as whole, nc.Dataset(trial / "forecast" / "ic.2026-10-11.nc") as mesh, nc.Dataset(trial / "forecast" / "ic.2026-10-12.nc") as state:
            self.assertEqual(state["theta"][:].tobytes(), whole["theta"][:].tobytes())
            self.assertEqual((whole["theta"][:] + 2.0).tobytes(), mesh["theta"][:].tobytes())
            self.assertEqual(whole["u"][:].tobytes(), mesh["u"][:].tobytes())
        # the init file in two
        trial = self.path / "RGINVAR"
        for phase in ("init", "forecast", "restart", "package"):
            (trial / phase).mkdir(parents=True)
        write(trial / "init" / "i.nc", moments[:1], ("theta", "zgrid", "landmask"))
        (trial / "forecast" / "i.nc").symlink_to("../init/i.nc")
        (trial / "package" / "namelist.atmosphere").write_text("config_start_time = '2026-10-12_00:00:00'\n")
        (trial / "plan.json").write_text(json.dumps({"case": "RGINVAR", "init_file": "i.nc"}))
        for phase in ("forecast", "restart"):
            cases.stage_forms(trial, phase)
            with nc.Dataset(trial / phase / "invariant.nc") as mesh:
                self.assertEqual(set(mesh.variables), {"zgrid", "landmask"})
        with nc.Dataset(trial / "init" / "i.nc") as whole, nc.Dataset(trial / "forecast" / "i.nc") as state:
            self.assertEqual(set(state.variables), set(whole.variables) - {"zgrid", "landmask"})
            self.assertEqual(state["theta"][:].tobytes(), whole["theta"][:].tobytes())
        self.assertFalse((trial / "restart" / "i.nc").exists())
        self.assertEqual((len(cases.INVARIANT_FIELDS), cases.INVARIANT_FIELDS[0], cases.INVARIANT_FIELDS[-1]), (87, "latCell", "soilcl4"))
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
        # the launcher ends by itself and leaves a rank: also one whose environment is another, in the process group
        run("sleep 63.25 & env -i sleep 63.5 & sleep 1")
        self.assertNotRegex(subprocess.run(["ps", "-eo", "args"], capture_output=True, text=True).stdout, r"(?m)^sleep 63\.(25|5)$")
        self.assertEqual(large.survivors(), [])
        # one that cannot be ended is known, and gone from the list once it has ended
        real, large.kill = large.kill, lambda pid, value: large.alive(pid, value)
        try:
            run("setsid sleep 6.125 & sleep 1")
        finally:
            large.kill = real
        self.assertEqual(large.survivors(), ["t"])
        self.until(lambda: not large.survivors(), 20)
        # an error of the watching ends no run, and is said once
        def broken():
            raise OSError("no such disk")
        self.assertEqual(large.execute(["sleep", "2"], self.path, {}, self.path, "blind", broken)["between_files"], [])
        self.assertEqual((self.path / "session.log").read_text().count("blind: not watched for a moment: no such disk"), 1)
        # the preloaded library in the memory of every rank
        library, sleep = self.path / "library.so", shutil.which("sleep")
        subprocess.run(["gcc", "-shared", "-x", "c", "/dev/null", "-o", str(library)], check=True)
        two = lambda **env: large.execute(["bash", "-c", f"{sleep} 9 & {sleep} 9 & wait"], self.path, env, self.path, "ranks", lambda: 0, ranks=(sleep, 2))
        self.assertEqual(two(LD_PRELOAD=str(library))["ranks_with_library"], 2)
        with self.assertRaisesRegex(RuntimeError, "2 of 2 ranks run without"):
            two(LD_PRELOAD=f"{library} ")  # the loader takes it, but this is not its name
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
        with self.assertRaisesRegex(RuntimeError, "stopped by the memory guard"):
            run("sleep 61.25 & wait", times=(50, 0), stop=stop)
        self.assertNotIn("61.25", subprocess.run(["ps", "-eo", "args"], capture_output=True, text=True).stdout)

    def large_session(self, name, guard="", meanwhile=None, **behaviour):
        """A session of ci/large with stand-ins for the programs: each writes made-up files where MPAS and CPPMPAS write theirs."""
        kit, stand = self.path / "kit", CI / "large"
        for flavour in ("double", "single"):
            for directory in (f"mpas/{flavour}/bin", f"mpas/{flavour}/tables", f"cppmpas/{flavour}"):
                (kit / directory).mkdir(parents=True)
            for program in (f"mpas/{flavour}/bin/init_atmosphere_model", f"mpas/{flavour}/bin/atmosphere_model", f"cppmpas/{flavour}/cppmpas",
                            f"cppmpas/{flavour}/cppmpas_mpi"):
                (kit / program).write_text(STAND_IN.replace("@PYTHON@", sys.executable).replace("@LARGE@", str(stand)))
                (kit / program).chmod(0o755)
            (kit / "thompson" / flavour).mkdir(parents=True)
            (kit / "thompson" / flavour / "MP_THOMPSON_x.DBL").touch()
        (kit / "inputs").mkdir()
        (self.path / "bin").mkdir()
        (self.path / "bin" / "mpiexec").write_text('#!/bin/bash\nwhile [ "$1" != -n ]; do shift; done\nshift 2\nexec "$@"\n')
        (self.path / "bin" / "mpiexec").chmod(0o755)
        env = {**os.environ, "PATH": f"{self.path / 'bin'}:{os.environ['PATH']}", "GUARD_GIB": guard, "STAND_IN_CELLS": "4", "PYTHONDONTWRITEBYTECODE": "1", **behaviour}
        (kit / "inputs" / "x1.2562.graph.info.part.4").touch()
        command = lambda mode: [sys.executable, str(stand / "large.py"), mode, name, str(kit), str(self.path / "work"), str(self.path / "results")]
        self.again = lambda: subprocess.run(command("again"), capture_output=True, text=True, env=env, timeout=100)
        with (self.path / "out").open("w") as out:
            process = subprocess.Popen(command("session"), stdout=out, stderr=subprocess.STDOUT, env=env)
            try:
                if meanwhile:
                    meanwhile(process, lambda text, seconds=60: self.until(lambda: text in (self.path / "out").read_text() or process.poll() is not None, seconds))
                process.wait(100)
            finally:
                process.kill()
                process.wait()
        return process.returncode, (self.path / "out").read_text()

    def until(self, what, seconds=60):
        end = time.monotonic() + seconds
        while not what():
            self.assertLess(time.monotonic(), end, "waited too long")
            time.sleep(0.05)

    def order(self, log):
        """starts and ends of the programs, in order"""
        words = []
        for line in log.splitlines():
            if len(parts := line.split()) > 2 and parts[1].endswith(":") and parts[2] in ("starts,", "ended", "stopped"):
                words.append(parts[1][:-1] + {"starts,": "+", "ended": "-", "stopped": "!"}[parts[2]])
        return words

    def test_large_series(self):
        """x15's plan: one program at a time, one step on one rank and two on several; the digests of both programs; no state file is left."""
        code, log = self.large_session("x480", PACE="0.15")
        self.assertEqual(code, 0, log)
        self.assertEqual(self.order(log), [p + x for p in ("init_double", "mpas_double1", "cppmpas_double1", "mpas_double4", "cppmpas_double4") for x in "+-"])
        self.assertEqual(list((self.path / "work").glob("**/state.*.nc")), [])
        self.assertEqual((self.path / "results" / "KEPT").read_text(), "")
        for ranks, steps in ((1, 1), (4, 2)):
            record = json.loads((self.path / "results" / "x480" / f"double{ranks}.json").read_text())
            self.assertEqual(record["mpas"]["step_seconds"], [120.0] * steps)
            self.assertEqual((record["steps"], len(record["files"]), record["different"]), (steps, steps + 1, 0))
        files = {x.split()[0] for x in (self.path / "results" / "x480" / "digests.txt").read_text().splitlines()}
        self.assertEqual(files, {"init_double/x1.2562.init.nc", *(f"double{r}/{c}{state(n)}" for r, k in ((1, 2), (4, 3)) for n in range(k) for c in ("", "cppmpas/"))})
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
        before = lambda program: set(order[program]).union(*map(before, order[program]))
        several = ["mpas_double48", "cppmpas_double48", "mpas_single48", "cppmpas_single48"]
        self.assertEqual([p for p in order if p.endswith("48")], several)
        one = {p for p in order if p.endswith("1") or p.startswith("init")}
        for i, program in enumerate(several):
            self.assertEqual(before(program), one | set(several[:i]), program)
        self.assertLess(max(large.forecast("x30i", 26).values()), 10200 - 600)

    def test_large_parts(self):
        """x442b's plan: each part has its digests, verdict and steps; the initial files are made once; a part that fails keeps none away."""
        code, log = self.large_session("x480pb", PACE="0.15", FAIL="x480cp/double4")
        self.assertEqual(code, 1, log)
        results = self.path / "results"
        self.assertEqual(self.verdicts(), ["x480cp: not complete or different: double4: no comparison, not the numbers of the plan (21 of 34 comparisons the same, 1486 of 2240 digests)",
                                           "x480ml: every file the same (26 of 26 comparisons the same, 1672 of 1672 digests)"], log)
        files = lambda part: {x.split()[0] for x in (results / part / "digests.txt").read_text().splitlines() if "/cppmpas/" not in x}
        states = lambda run, steps: {f"{run}/{state(n)}" for n in range(steps + 1)}
        inits = {f"init_{f}/x1.2562.init.nc" for f in ("double", "single")}
        self.assertEqual(files("x480ml"), inits | states("double4", 12) | states("single4", 12))
        # the file that was being written when the run failed may be cut off: no digest of it
        self.assertEqual(files("x480cp"), inits | states("double1", 3) | states("single1", 3) | states("double4", 0) | states("single4", 12))
        self.assertEqual(log.count("init_single: ended with 0"), 1, log)
        self.assertRegex(log, r"ALL OF x480pb: 1 of 2 parts .*files kept in work: 0\.00 GiB x480cp/double4\n")
        self.assertEqual(log.count("init_single: made before"), 1, log)
        self.assertEqual(len(list((self.path / "work" / "inits" / "x1.2562").glob("init_*/DONE"))), 2)

    def test_large_parts_single(self):
        """x442a's plan: 48 ranks, then one rank, one program at a time, FP32 only, from one initial file."""
        code, log = self.large_session("x480pa", PACE="0.15")
        self.assertEqual(code, 0, log)
        self.assertEqual(self.verdicts(), ["x480s: every file the same (3 of 3 comparisons the same, 296 of 296 digests)",
                                           "x480s1: every file the same (2 of 2 comparisons the same, 242 of 242 digests)"], log)
        self.assertEqual(self.order(log), [p + x for p in ("init_single", "mpas_single4", "cppmpas_single4", "mpas_single1", "cppmpas_single1") for x in "+-"
                                           ] [:6] + ["init_single+"] + [p + x for p in ("mpas_single1", "cppmpas_single1") for x in "+-"])
        for part, run, steps in (("x480s", "single4", 2), ("x480s1", "single1", 1)):
            files = {x.split()[0] for x in (self.path / "results" / part / "digests.txt").read_text().splitlines() if "/cppmpas/" not in x}
            self.assertEqual(files, {"init_single/x1.2562.init.nc", *(f"{run}/{state(n)}" for n in range(steps + 1))})

    def verdicts(self):
        return [line.removeprefix("session ") for line in (self.path / "results" / "verdicts.txt").read_text().splitlines() if line.startswith("session ")]

    def test_large_parts_guard(self):
        """The guard ends a part, also with one program running, and the next part goes on."""
        code, log = self.large_session("x480pb", "0.01", PACE="0.1")
        self.assertEqual(code, 1, log)
        self.assertEqual([v.split(":")[0] for v in self.verdicts()], ["x480cp", "x480ml"], log)
        self.assertTrue(all("not complete" in v and "memory guard" in v for v in self.verdicts()))
        self.assertEqual(log.count(" stopped, the rest of x480"), 2, log)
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
        # what run.sh gives, half an hour to fetch, at 3.98 USD an hour
        self.assertTrue(all((int(x) + 1800) / 3600 * 3.98 < 30 for x in re.findall(r"x442[ab]\) limit=(\d+)", (CI / "large" / "run.sh").read_text())))
        # measured on 28 December 2026 at 15 km in FP64, one rank: seconds to the first file, and init's
        for program, seconds in (("mpas_double1", 3700), ("cppmpas_double1", 416), ("init_double", 5149)):
            self.assertTrue(0.99 * seconds < large.expected("x15", program, 120)[1] < 1.02 * seconds, program)
        # MPAS's start on one rank grows with the square of the cells: at least the 2,320 s that were not enough at 15 km; on 48 ranks it does not
        self.assertGreater(large.expected("x15s1", "mpas_single1", 60)[1], 2320)
        self.assertLess(large.expected("x15s", "mpas_single48", 60)[1], 200)
        # 30 minutes: the second radiation call is inside the 12 steps, not inside 3
        _, _, steps, _ = large.expected("x30ml", "mpas_double48", 60)
        self.assertEqual([i for i, x in enumerate(steps, 1) if x == steps[0]], [1, 11])

    def test_large_inventory(self):
        """The plan's own numbers, as the second outside reading computed them by hand; the sizes of the files; the times."""
        sys.path.insert(0, str(CI / "large"))
        self.addCleanup(sys.path.remove, str(CI / "large"))
        import inventory
        import large
        self.assertEqual([large.wanted(p) for p in ("x15s", "x15s1", "x30cp", "x30ml")], [(3, 296), (2, 242), (34, 2240), (26, 1672)])
        self.assertEqual([n[17:-3] for n in large.names_of("x15s", "single", 48)], ["00.00.00", "00.01.30", "00.03.00"])
        self.assertEqual([n[17:-3] for n in large.names_of("x30ml", "single", 48)], [f"00.{3 * i:02}.00" for i in range(13)])
        self.assertEqual([inventory.collector(n) for n in ("x442a", "x442b")], [(4, 106), (6, 504)])
        gib = lambda table: round(inventory.size_of(table) / 2 ** 30, 3)
        self.assertEqual([gib(inventory.initial("x1.2621442", f)) for f in ("double", "single")], [43.096, 22.197])
        self.assertEqual([gib(next(iter(large.names_of(s, f, 48).values()))) for s, f in (("x15s", "single"), ("x30ml", "double"), ("x30cp", "double"))],
                         [10.361, 5.181, 5.718])

    def test_large_wrong_experiment(self):
        """Both programs agree, but on something else than the plan: never `the same`, and the files stay."""
        for wrong, found in (("xtime", f"mpas {state(1)} xtime: not the time of the plan"), ("variable", f"cppmpas {state(0)} cldfrac: missing"),
                             ("precision", "rho: float32"), ("time", "not the files of the plan")):
            with self.subTest(wrong):
                code, log = self.large_session("x480", WRONG=wrong, PACE="0.05")
                self.assertEqual(code, 1, log)
                self.assertIn(found, log)
                self.assertNotIn("every file the same (", log)
                self.assertEqual(len(list((self.path / "work" / "x480" / "double1").glob("state.*.nc"))), 2)
                for name in ("kit", "bin", "work", "results"):
                    shutil.rmtree(self.path / name)

    def test_large_evidence(self):
        """Evidence that cannot be written keeps no program from running; it is written when that works again."""
        block = self.path / "results" / "x480s" / "digests"  # a file where the directory must be

        def for_a_time(process, seen):
            self.until(block.parent.is_dir)
            block.touch()
            seen("EVIDENCE comparison of single4: failed")
            block.unlink()
        code, log = self.large_session("x480pa", meanwhile=for_a_time, PACE="0.05", EVIDENCE_RETRY_SECONDS="1")
        self.assertEqual(code, 0, log)
        self.assertIn("EVIDENCE comparison of single4: worked now", log)
        self.assertRegex(log, r"ALL OF x480pa: 2 of 2 parts with every file the same, COMPLETE\n")
        self.assertRegex(log, r"[1-9] pieces of evidence failed at first")
        self.assertEqual(list((self.path / "work").glob("**/state.*.nc")), [])

    def test_large_evidence_late(self):
        """The digests of MPAS's files have used up their tries when writing works again: the comparison takes them itself and deletes the files, and
        the last try, after that, must not replace them."""
        block = self.path / "results" / "x480s" / "digests"

        def for_a_time(process, seen):
            self.until(block.parent.is_dir)
            block.touch()
            seen("EVIDENCE digests of mpas_single4: failed (3)")
            seen("EVIDENCE comparison of single4: failed (1)")
            block.unlink()
        code, log = self.large_session("x480pa", meanwhile=for_a_time, PACE="3", EVIDENCE_RETRY_SECONDS="1")
        self.assertEqual(code, 0, log)
        self.assertLess(log.index("EVIDENCE comparison of single4: worked now"), log.index("EVIDENCE digests of mpas_single4: worked now"))
        self.assertRegex(log, r"ALL OF x480pa: 2 of 2 parts with every file the same, COMPLETE\n")

    def test_large_evidence_again(self):
        """It never works: every program runs, the last line says it, every file stays; `again` compares them without a program."""
        block = self.path / "results" / "x480s" / "digests"

        def for_ever(process, seen):
            self.until(block.parent.is_dir)
            block.touch()
        code, log = self.large_session("x480pa", meanwhile=for_ever, PACE="0.05", EVIDENCE_RETRY_SECONDS="0.5")
        self.assertEqual(code, 1, log)
        self.assertEqual([x for x in self.order(log) if x.endswith("-")], ["init_single-", "mpas_single4-", "cppmpas_single4-", "mpas_single1-", "cppmpas_single1-"])
        self.assertRegex(log, r"ALL OF x480pa: 1 of 2 parts .*x480s: single4: ")
        self.assertEqual(len(list((self.path / "work" / "x480s").glob("**/state.*.nc"))), 6)
        self.assertRegex((self.path / "results" / "KEPT").read_text(), r"GiB x480s/single4\n.*GiB x480s/single4/cppmpas\n")
        block.unlink()
        done = self.again()
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertNotIn("starts,", done.stdout)
        self.assertIn("ALL OF x480pa: 2 of 2 parts with every file the same, COMPLETE", done.stdout)
        self.assertEqual(self.verdicts()[0], "x480s: every file the same (3 of 3 comparisons the same, 296 of 296 digests)")
        self.assertEqual(list((self.path / "work").glob("**/state.*.nc")), [])

    def test_large_cut_off(self):
        """The session is killed after the first file of a comparison: `again` finishes that pair and says that the other part never ran."""
        def cut(process, seen):
            seen(f"single4 {state(0)}: the same")
            process.kill()
            process.wait()
            self.assertIn(f"single4 {state(0)}: the same", (self.path / "out").read_text())
            self.assertFalse((self.path / "results" / "x480s" / "single4.json").exists())
        self.large_session("x480pa", meanwhile=cut, PACE="0.05")
        done = self.again()
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertRegex(done.stdout, r"session x480s: every file the same \(3 of 3")
        self.assertRegex(done.stdout, r"ALL OF x480pa: 1 of 2 parts .*NOT COMPLETE OR DIFFERENT; x480s1: .*single1: no comparison")
        self.assertIn("single1: not compared, there is no record that these ended well: mpas_single1, cppmpas_single1", done.stdout)

    def test_large_late_guard(self):
        """A strike late in a part: the pairs before it keep their records, and the part is still not complete."""
        code, log = self.large_session("x480pb", "0.01", PACE="0.05", GUARD_FROM="cppmpas_double4")
        self.assertEqual(code, 1, log)
        results = self.path / "results"
        self.assertEqual([json.loads((results / "x480cp" / f"{r}.json").read_text())["status"] for r in ("double1", "single1")], ["same", "same"])
        self.assertIn("cppmpas_double4: stopped by the memory guard", log)
        self.assertTrue(all((results / part / "GUARD").exists() for part in ("x480cp", "x480ml")))
        self.assertRegex(self.verdicts()[0], r"x480cp: not complete .*memory guard, double4: no comparison.*\(8 of 34 ")
        self.assertRegex(log, r"mpas_double4: ended with 0")

    def judged(self, name="x480pa", results=None):
        """fetch.sh's question about a copy, without the libraries that only the machine has."""
        return subprocess.run([sys.executable, "-S", str(CI / "large" / "inventory.py"), name, str(results or self.path / "results")], capture_output=True, text=True,
                              env={**os.environ, "STAND_IN_CELLS": "4"})

    def test_large_evidence_lost(self):
        """After a complete session: whatever is lost or exchanged in the results, neither `again` nor the question about a copy says complete."""
        code, log = self.large_session("x480pb", PACE="0.02")
        self.assertEqual((code, self.judged("x480pb").returncode), (0, 0), log)
        results, saved = self.path / "results", self.path / "saved"
        shutil.copytree(results, saved)
        part = results / "x480ml"

        def edit(path, change):
            record = json.loads(path.read_text())
            change(record)
            path.write_text(json.dumps(record))
        cases_of_loss = {
            "no digests": (lambda: (part / "digests" / "cppmpas_single4.txt").unlink(), False),
            "all digests": (lambda: (shutil.rmtree(part / "digests"), (part / "digests.txt").unlink()), False),
            "another precision": (lambda: shutil.copy(part / "double4.json", part / "single4.json"), False),
            "its digests too": (lambda: [shutil.copy(part / "digests" / f"{p}_double4.txt", part / "digests" / f"{p}_single4.txt") for p in ("mpas", "cppmpas")], False),
            "both of another precision": (lambda: [(part / "digests" / f"{p}_single4.txt").write_text((part / "digests" / f"{p}_double4.txt").read_text().replace("double4/", "single4/"))
                                                   for p in ("mpas", "cppmpas")], False),
            "another part": (lambda: shutil.copy(results / "x480cp" / "double4.json", part / "double4.json"), False),
            "the library": (lambda: edit(part / "single4.json", lambda r: r["mpas"].update(ranks_with_library=0)), False),
            "a program": (lambda: edit(part / "single4.json", lambda r: r.pop("cppmpas")), False),
            "a comparison": (lambda: edit(part / "single4.json", lambda r: r["files"].popitem()), False),
            "one digest": (lambda: (part / "digests" / "mpas_single4.txt").write_text(re.sub(r"[0-9a-f]{64}\n$", "0" * 64 + "\n", (part / "digests" / "mpas_single4.txt").read_text())), False),
            "the init's digests": (lambda: (part / "digests" / "init_single.txt").unlink(), True),  # its file is still there
            "a log": (lambda: (part / "mpas_single4.log").unlink(), True),
            "the sum": (lambda: (part / "digests.txt").write_text(""), True)}
        for name, (lose, back) in cases_of_loss.items():
            with self.subTest(name):
                shutil.rmtree(results)
                shutil.copytree(saved, results)
                lose()
                done = self.judged("x480pb")
                self.assertEqual((done.returncode, "session x480cp: every file" in done.stdout), (1, True), done.stdout + done.stderr)
                self.assertEqual("single4: not every file of the plan was compared" in done.stdout, name == "a comparison", done.stdout)
                done = self.again()
                self.assertEqual((done.returncode, "2 of 2 parts" in done.stdout), (0, True) if back else (1, False), done.stdout + done.stderr)

    def test_large_lost_meanwhile(self):
        """The first part's record goes while the second part runs: the last verdict is made from what is there at the end."""
        def lose(process, seen):
            seen("part x480s is over")
            (self.path / "results" / "x480s" / "single4.json").unlink()
        code, log = self.large_session("x480pa", meanwhile=lose, PACE="0.3")
        self.assertEqual((code, self.verdicts()[1][:27]), (1, "x480s1: every file the same"), log)
        self.assertRegex(log, r"ALL OF x480pa: 1 of 2 parts .*x480s: single4: no comparison")

    def test_large_log_fails(self):
        """A log that cannot be copied for a while keeps no program from running and no file from being deleted in the end."""
        block = self.path / "results" / "x480s" / "mpas_single4"  # a file where the directory must be

        def for_a_time(process, seen):
            self.until(block.parent.is_dir)
            block.touch()
            seen("EVIDENCE comparison of single4: failed")
            self.assertEqual(len(list((self.path / "work" / "x480s").glob("**/state.*.nc"))), 6)
            block.unlink()
        code, log = self.large_session("x480pa", meanwhile=for_a_time, PACE="0.05", EVIDENCE_RETRY_SECONDS="2")
        self.assertEqual(code, 0, log)
        self.assertEqual(list((self.path / "work").glob("**/state.*.nc")), [])
        self.assertRegex(log.splitlines()[-1], r"ALL OF x480pa: 2 of 2 parts .*COMPLETE")

    def test_large_init_failed(self):
        """An initial file that fails is tried again by the next part; what the first attempt left stays, its log with its own part."""
        code, log = self.large_session("x480pa", PACE="0.05", FAIL_INIT=str(self.path / "once"))
        self.assertEqual(code, 1, log)
        self.assertRegex(log, r"ALL OF x480pa: 1 of 2 parts")
        self.assertTrue((self.path / "work" / "inits" / "x1.2562" / "init_single.failed.x480s").is_dir())
        self.assertIn("this one fails", (self.path / "results" / "x480s" / "init_single.log").read_text())
        self.assertNotIn("this one fails", (self.path / "results" / "x480s1" / "init_single.log").read_text())

    def test_large_scheduler_fails(self):
        """The scheduler of a part breaks while a program runs: the program ends before the next part begins."""
        sys.path.insert(0, str(CI / "large"))
        self.addCleanup(sys.path.remove, str(CI / "large"))
        import large
        found = []

        def session(name, kit, work, results, inits, evidence):
            if found:
                found.append(thread.is_alive())
                return
            stop = threading.Event()
            thread.run = lambda: found.append(stop.wait(20))
            large.LIVE.append((thread, stop))
            thread.start()
            found.append("begun")
            raise ValueError("broken")
        thread = threading.Thread(daemon=True)
        for name, value in (("session", session), ("TOP", [self.path / "work", self.path / "results"]), ("LIVE", [])):
            self.addCleanup(setattr, large, name, getattr(large, name))
            setattr(large, name, value)
        for name in ("work", "results"):
            (self.path / name).mkdir()
        self.assertEqual(large.parts("x480pa", None, *large.TOP), 1)
        self.assertEqual(sorted(map(str, found)), ["False", "True", "begun"])

    def test_large_init_ranks(self):
        """The switch for init_atmosphere_model on several ranks: it gets the partition; ranks without one are refused."""
        code, log = self.large_session("x480pa", PACE="0.05", INIT_RANKS="4", RANKS="4")
        self.assertEqual((code, log.count("init_single: on 4 ranks")), (0, 1), log)
        for name in ("kit", "bin", "work", "results"):
            shutil.rmtree(self.path / name)
        code, log = self.large_session("x480pa", PACE="0.05", INIT_RANKS="5")
        self.assertEqual((code, "the kit has no x1.2562.graph.info.part.5" in log), (1, True), log)

    def test_large_different(self):
        code, log = self.large_session("x480", DIFFERENT="1")
        self.assertEqual(code, 1, log)
        self.assertIn(f"double1 {state(1)}: DIFFERENT DATA-DIFF", log)
        self.assertEqual(len(list((self.path / "work" / "x480" / "double1").glob("state.*.nc"))), 2)
        summary = json.loads((self.path / "results/x480/double1.extract.json").read_text())
        self.assertEqual(summary["file"], state(1))
        self.assertEqual(summary["variables"]["theta"]["values"], ["1.0", "2.0"])

    def test_large_extract_failure(self):
        def block(process, seen):
            seen("mpas_double1: starts")
            (self.path / "results/x480/double1.extract.gz.new").mkdir()
        code, log = self.large_session("x480", DIFFERENT="1", meanwhile=block, PACE="0.2")
        self.assertEqual(code, 1, log)
        self.assertEqual(log.count("extract failed:"), 1, log)
        results = self.path / "results"
        self.assertEqual(json.loads((results / "x480/double1.json").read_text())["status"], "different")
        self.assertIn("x480/double1/cppmpas", (results / "KEPT").read_text())
        self.assertTrue((results / "x480/double4.extract.json").is_file(), log)

    def test_large_extract(self):
        for fmt in ("NETCDF4", "NETCDF3_64BIT_DATA"):
            with self.subTest(format=fmt):
                self.check_extract(fmt)

    def check_extract(self, fmt):
        import gzip
        sys.path.insert(0, str(CI / "large"))
        self.addCleanup(sys.path.remove, str(CI / "large"))
        import extract
        import nc_same
        left, right, summary = (self.path / n for n in ("a.nc", "b.nc", "extract.json"))
        for side, path in enumerate((left, right)):
            with nc.Dataset(path, "w", format=fmt) as data:
                data.createDimension("cell", 2)
                data.createDimension("level", 3)
                for name, kind in (("other", "f4"), ("u", "f8"), ("theta", "f4")):
                    var = data.createVariable(name, kind, ("cell", "level"))
                    values = np.array([1, 2, 3, 4, np.nan, np.nan], dtype=kind)
                    values[1] = -0. if side else 0.
                    values[3] = (4.25 if side else 4.)
                    values.view("u" + kind[1])[4] += side
                    var[:] = values.reshape(2, 3)
                if side:
                    data.createVariable("extra", "f4", ("cell",))
        with mock.patch.object(nc_same, "BLOCK_BYTES", 64):
            extract.extract(left, right, summary, fields=2)
        rows = json.loads(summary.read_text())["variables"]
        self.assertEqual(list(rows), ["theta", "u", "extra", "other"])
        self.assertEqual(rows["extra"], {"missing": "mpas"})
        self.assertEqual(rows["other"]["cut"], "variable limit")
        self.assertEqual(rows["other"]["count"], 3)
        with gzip.open(summary.with_suffix(".gz")) as stream:
            for name, kind in (("theta", "f4"), ("u", "f8")):
                row = rows[name]
                self.assertEqual(row["dtype"], np.dtype(kind).str)
                self.assertEqual((row["count"], row["saved"], row["max_abs"], row["undefined"]), (3, 3, 0.25, 1))
                self.assertEqual((row["first_index"], row["values"]), ([0, 1], ["0.0", "-0.0"]))
                dtype = np.dtype([("i", "<u8"), ("a", kind), ("b", kind)])
                records = np.frombuffer(stream.read(3 * dtype.itemsize), dtype)
                self.assertEqual(records["i"].tolist(), [1, 3, 4])
                for key, path in (("a", left), ("b", right)):
                    with nc.Dataset(path) as data:
                        self.assertEqual(records[key].tobytes(), data[name][:].flatten()[[1, 3, 4]].tobytes())
            self.assertEqual(stream.read(), b"")
        extract.extract(left, right, summary, limit=1)
        self.assertLessEqual(summary.with_suffix(".gz").stat().st_size, 1)
        for name in ("theta", "u", "other"):
            row = json.loads(summary.read_text())["variables"][name]
            self.assertEqual((row["cut"], row["saved"], row["count"]), ("byte limit", 0, 3))

    def test_large_extra(self):
        """A file that only CPPMPAS wrote is a difference, and nothing is deleted."""
        for extra in ("1", "empty"):
            code, log = self.large_session("x480", EXTRA=extra, PACE="0.1")
            self.assertEqual(code, 1, log)
            self.assertIn("cppmpas state.99.nc: not expected", log)
            self.assertGreater(len(list((self.path / "work" / "x480" / "double1").glob("state.*.nc"))), 0)
            for name in ("kit", "bin", "work", "results"):
                shutil.rmtree(self.path / name)

    def test_large_failed(self):
        code, log = self.large_session("x480", FAIL="double4")
        self.assertEqual(code, 1, log)
        self.assertIn("cppmpas_double4: not run", log)
        self.assertNotIn(f"double4/{state(1)}", (self.path / "results" / "x480" / "digests.txt").read_text())  # it may be cut off
        self.assertIn(f"double4/{state(0)}", (self.path / "results" / "x480" / "digests.txt").read_text())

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
            program(flavour, "build_tables", "2v_exp")
            (kit / "cppmpas" / flavour).mkdir(parents=True)
            for name in ("cppmpas", "cppmpas_mpi"):
                shutil.copy(kit / "mpas" / flavour / "bin" / "build_tables", kit / "cppmpas" / flavour / name)
        subprocess.run(["bash", str(CI / "large" / "preload.sh"), str(CI), str(kit)], check=True)
        check = lambda: subprocess.run([sys.executable, str(CI / "large" / "large.py"), "preload", str(kit)], capture_output=True, text=True)
        done = check()
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        (kit / "cppmpas" / "single" / "cppmpas_mpi").rename(self.path / "away")
        self.assertIn("single cppmpas_mpi: not in the kit", check().stdout)
        (self.path / "away").rename(kit / "cppmpas" / "single" / "cppmpas_mpi")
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
        self.assertEqual((run("write", self.path, new, self.path / "gone.nc").returncode, new.read_text()), (1, text))  # digests that are there stay
        self.assertEqual((run("write", self.path, old, self.path / "gone.nc", self.path / "a.nc").returncode, old.read_text()), (1, text))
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

    def machine(self):
        """A rented machine with stand-ins for Docker and the kit. A container is a `sleep LASTS`; its state is in dockers/ID."""
        machine = self.path / "kit"
        (machine / "kit").mkdir(parents=True)
        (machine / "bin").mkdir()
        (self.path / "dockers").mkdir()
        (machine / "bin" / "docker").write_text("""#!/bin/bash
cd "$DOCKERS" || exit 1
end() { [ -e "$1/code" ] || echo "$2" > "$1/code"; }
case "$1" in
create) id=c$$; mkdir "$id"; echo "$id" ;;
start) echo x >> ../kit/results/session.log
    setsid bash -c 'sleep "$2"; [ -e "$1/code" ] || echo "${CODE:-0}" > "$1/code"' _ "$2" "$LASTS" > /dev/null 2>&1 < /dev/null & echo $! > "$2/pid" ;;
inspect) [ ! -e no_docker ] || { echo "dial unix /run/docker.sock: connect: no such file or directory (no such host)" >&2; exit 1; }
    [ -d "$4" ] || { echo "Error: No such object: $4" >&2; exit 1; }
    case "$3" in *Running*) [ -e "$4/code" ] && echo "false $(cat "$4/code")" || echo "true 0" ;; *) cat "$4/code" ;; esac ;;
kill) echo "$2" >> killed; end "$2" 137; kill -KILL -- "-$(cat "$2/pid")" 2> /dev/null ;;
rm) mv "$2" "gone.$2" ;;
esac
exit 0
""")
        (machine / "bin" / "docker").chmod(0o755)
        (machine / "kit" / "image.tar").write_text("x")
        env = {**os.environ, "PATH": f"{machine / 'bin'}:{os.environ['PATH']}", "NO_STOP": "1", "LOCK": str(self.path / "lock"), "LOOK_SECONDS": "1",
               "DOCKERS": str(self.path / "dockers"), "LASTS": "1.5"}
        self.shell = lambda code, **more: subprocess.run(["bash", "-c", code], cwd=machine, capture_output=True, text=True, timeout=300, env={**env, **more})

        def start(name="x480", **more):
            process = subprocess.Popen(["bash", "run.sh", *name.split()], cwd=machine, stdout=(self.path / "nohup").open("a"), stderr=subprocess.STDOUT,
                                       env={**env, **more})
            self.addCleanup(process.wait)
            self.addCleanup(process.kill)  # a test that fails leaves nothing running
            return process
        self.start = start
        made = self.shell(f"cp {CI / 'large'}/{{run,snapshot}}.sh . && (cd kit && sha256sum image.tar > SHA256SUMS) && tar -cf - kit | zstd -q > large-x480.tar.zst.part00 "
                          "&& echo c > SOURCE && echo x > docker-static.tgz && sha256sum large-* SOURCE *.sh docker-static.tgz > SHA256SUMS && rm -r kit")
        self.assertEqual(made.returncode, 0, made.stderr)
        return machine

    def status(self):
        try:
            return (self.path / "kit" / "results" / "STATUS").read_text()
        except OSError:
            return ""

    def test_large_run(self):
        """run.sh: a normal end, the program's failure, the refusals; a loop's stdin stays, the lock goes."""
        machine = self.machine()
        clean = "; c=$?; rm -rf results* work kit; exit $c"
        done = self.shell("printf '%s\\n' a b | { read -r x; bash run.sh x480; c=$?; read -r x; echo \"left: $x\"; exit $c; }")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("left: b", done.stdout)
        self.assertIn("x480 ended with 0; limit ", self.status())
        self.assertFalse((self.path / "lock").exists())
        done = self.shell("bash run.sh x480")  # the results of the last one are there: nothing is touched
        self.assertEqual((done.returncode, "earlier session" in done.stderr, "ended with 0" in self.status()), (3, True, True))
        (machine / "results" / "session.log").unlink()  # without it too, as long as work holds something
        (machine / "work" / "x").touch()
        self.assertEqual((self.shell("bash run.sh x480").returncode, "ended with 0" in self.status()), (3, True))
        self.shell("true" + clean)
        self.assertEqual(self.shell("bash run.sh x480" + clean, CODE="1").returncode, 1)
        for command, more, code, words in (
                ("x442", {}, 2, "x442a and x442b"), ("x480", {"NO_STOP": "0"}, 2, "does not stop the machine"), ("x480", {"LIMIT_SECONDS": "x"}, 2, "LIMIT_SECONDS"),
                ("x15", {}, 3, "Less than 770 GiB"), ("x480 again", {}, 3, "is not there"),
                ("x480", {"REQUIRE_CPU_VENDOR": "Nobody"}, 3, "nothing was run")):
            done = self.shell(f"bash run.sh {command}", **more)
            self.assertEqual((done.returncode, words in done.stdout + done.stderr), (code, True), (command, done.stdout, done.stderr))
            self.assertFalse((self.path / "lock").exists(), command)
        self.assertEqual(self.shell("bash run.sh x480").returncode, 0)  # a refusal is no earlier session
        self.shell("true" + clean)
        (machine / "docker-static.tgz").write_text("cut")
        done = self.shell("bash run.sh x480")
        self.assertEqual((done.returncode, "damaged" in self.status()), (4, True), done.stdout)
        self.assertEqual(len(list((self.path / "dockers").glob("c*"))), 0)

    def test_large_run_twice(self):
        """A second start while the first runs, from its own directory or another one, changes nothing, and kills nothing."""
        self.machine()
        first = self.start(LASTS="20")
        self.until(lambda: " running;" in self.status())
        files = lambda: {p.name: p.read_bytes() for p in (self.path / "kit").glob("*") if p.is_file()} | {"STATUS": self.status()}
        before = files()
        other = self.path / "other"
        for command in ("bash run.sh x480", f"cp -r {self.path / 'kit'} {other}; rm -r {other}/results {other}/work; bash {other}/run.sh x480"):
            done = self.shell(command, LIMIT_SECONDS="5")
            self.assertEqual(done.returncode, 3, done.stdout + done.stderr)
            self.assertRegex(done.stderr, r"REFUSED, nothing was changed: another session holds .*x480")
        self.assertEqual(files(), before)
        self.assertFalse((other / "results").exists())
        self.assertFalse((self.path / "dockers" / "killed").exists())
        self.assertEqual(first.wait(120), 0)

    def test_large_run_limit(self):
        """The one deadline: it strikes; it is moved, by hand and by `run.sh limit`; nothing unreadable or senseless in its file changes it.
        How it ended says what struck: the container outlives every wait here, so the times need no upper bound, which a loaded machine would break."""
        machine = self.machine()
        begin = time.time()
        done = self.shell("bash run.sh x480; c=$?; rm -r results work kit; exit $c", LASTS="900", LIMIT_SECONDS="4")
        self.assertEqual((done.returncode, "the time limit" in done.stdout), (6, True), done.stdout)
        self.assertGreaterEqual(time.time() - begin, 3)
        running = self.start(LASTS="900", LIMIT_SECONDS="800")
        self.until(lambda: " running;" in self.status())
        file, log = machine / "LIMIT_END", lambda: (machine / "results" / "run.log").read_text()
        end = file.read_text()
        for n, (change, words) in enumerate(((file.unlink, "missing, empty or no time"), (lambda: file.write_text("1700000000\n"), "which is over"),
                                             (lambda: file.write_text(""), "missing, empty or no time"), (lambda: file.write_text("9999999999\n"), "two days"),
                                             (lambda: file.write_text("0123456789\n"), "no time"), (lambda: (file.unlink(), file.mkdir()), "")), 1):
            change()
            self.until(lambda: log().count("the last good limit stays") >= min(n, 5) and words in log())
            self.assertIn(f"limit {end.strip()} ", self.status())
        time.sleep(2)
        self.assertIsNone(running.poll())
        file.rmdir()
        done = self.shell("bash run.sh limit 15")
        self.assertEqual(done.returncode, 0, done.stderr)
        end = file.read_text()
        self.assertEqual(running.wait(120), 6)
        self.assertGreaterEqual(time.time(), int(end))  # not before the new limit, and long before the old one
        done = self.shell("bash run.sh limit 60")  # nothing runs: never `taken`, and nothing is written
        self.assertEqual((done.returncode, "NOT TAKEN" in done.stderr, file.read_text()), (1, True, end))

    def test_large_run_limit_early(self):
        """The limit holds while the kit is prepared, and can be moved then; one that cannot be written ends the start before any container."""
        machine = self.machine()
        (machine / "bin" / "zstd").write_text(f"#!/bin/bash\nsleep 10\nexec {shutil.which('zstd')} \"$@\"\n")
        (machine / "bin" / "zstd").chmod(0o755)
        self.assertEqual(self.shell("bash run.sh x480; c=$?; rm -rf results work kit; exit $c", LIMIT_SECONDS="2").returncode, 6)
        self.assertEqual(list((self.path / "dockers").glob("*c*")), [])  # no container, not even one that is gone: it did not wait for the end of the preparation
        running = self.start(LIMIT_SECONDS="8")
        self.until(lambda: " preparing;" in self.status())
        self.assertEqual(self.shell("bash run.sh limit 500").returncode, 0)
        self.assertEqual(running.wait(120), 0)
        self.shell("rm -rf results work kit LIMIT_END; mkdir LIMIT_END")
        made = len(list((self.path / "dockers").glob("*c*")))
        done = self.shell("bash run.sh x480")
        self.assertEqual((done.returncode, "LIMIT_END cannot be written" in done.stdout), (3, True), done.stdout)
        self.assertEqual(len(list((self.path / "dockers").glob("*c*"))), made)

    def test_large_run_launcher_lost(self):
        """run.sh itself is killed, its container lives: a second start is refused and ends nothing; when it is over, `again` has the results."""
        self.machine()
        running = self.start(LASTS="8")
        self.until(lambda: " running;" in self.status())
        running.kill()
        running.wait()
        name = (self.path / "lock" / "container").read_text().strip()
        for command in ("x480", "x480 again"):
            self.assertEqual(self.shell(f"bash run.sh {command}").returncode, 3)
        self.assertFalse((self.path / "dockers" / "killed").exists())
        self.assertEqual(self.shell("bash run.sh limit 30").returncode, 1)
        self.until((self.path / "dockers" / name / "code").exists, 20)
        self.shell(f"rm -r {self.path / 'lock'}")  # as the refusal says
        self.assertEqual(self.shell("bash run.sh x480 again").returncode, 0)

    def test_large_run_docker_silent(self):
        """Docker does not answer for a while, and its error speaks of something that is not there: the container goes on and is not killed."""
        machine = self.machine()
        running = self.start(LASTS="9")
        self.until(lambda: " running;" in self.status())
        (self.path / "dockers" / "no_docker").touch()
        self.until(lambda: "Docker does not answer" in (machine / "results" / "run.log").read_text())
        time.sleep(2)
        self.assertIsNone(running.poll())
        (self.path / "dockers" / "no_docker").unlink()
        self.assertEqual(running.wait(30), 0)
        self.assertFalse((self.path / "dockers" / "killed").exists())

    def test_large_run_killed(self):
        """The container is ended from outside, or run.sh by a signal: only this start's container goes, and STATUS says it."""
        machine = self.machine()
        (self.path / "dockers" / "another").mkdir()
        running = self.start(LASTS="60")
        self.until(lambda: " running;" in self.status())
        name = (self.path / "lock" / "container").read_text().strip()
        self.shell(f"docker kill {name}")
        self.assertEqual(running.wait(30), 8)
        self.assertIn("ended with 8; ", self.status())
        self.assertIn("ended from outside (137)", self.status())
        self.assertIn("run.sh x480 again", (machine / "results" / "run.log").read_text())
        done = self.shell("bash run.sh x480 again")
        self.assertEqual((done.returncode, "ended with 0" in self.status()), (0, True), done.stdout + done.stderr)
        self.assertIn("ended with 8; ", next((machine / "results").glob("STATUS.before.*")).read_text())
        self.shell("rm -r results work kit")
        running = self.start(LASTS="60")
        self.until(lambda: " running;" in self.status())
        name = (self.path / "lock" / "container").read_text().strip()
        running.terminate()
        self.assertEqual(running.wait(30), 7)
        self.assertEqual((self.path / "dockers" / "killed").read_text().split()[-1], name)
        self.assertTrue((self.path / "dockers" / "another").is_dir())
        self.assertFalse((self.path / "lock").exists())

    def complete(self):
        """Small results with the real names, shapes and times, without running a program."""
        sys.path.insert(0, str(CI / "large"))
        self.addCleanup(sys.path.remove, str(CI / "large"))
        import large
        import inventory as inv
        name, label = "x480d90", "double1"
        results = self.path / "results"
        part = results / name
        (part / "digests").mkdir(parents=True)
        files = inv.names_of(name, "double", 1)
        row = dict(seconds=4, peak_gib=1, ranks_with_library=1, between_files=[1] * 3)
        record = dict(part=name, run=label, steps=3, files=dict.fromkeys(files, True), status="same", different=0, problems=[], errors=[],
                      mpas=dict(row, step_seconds=[1] * 3), cppmpas=row)
        (part / "double1.json").write_text(json.dumps(record))
        (part / "init_double.json").write_text(json.dumps(dict(row, ranks=1, between_files=[])))
        for program, prefix in (("mpas_double1", "double1/"), ("cppmpas_double1", "double1/cppmpas/"), ("init_double", "init_double/")):
            want = files if program != "init_double" else {"x1.2562.init.nc": inv.initial("x1.2562", "double")}
            text = "".join(f"{prefix}{file} {v} {kind} {shape} {digest or 'a' * 64}\n"
                           for file, fields in want.items() for v, (kind, shape, digest) in fields.items())
            (part / "digests" / f"{program}.txt").write_text(text)
            (part / f"{program}.log").write_text("program log\n")
        (part / "table.txt").write_text(large.table([record]) + "\n")
        (part / "session.log").write_text("part log\n")
        bad, line = large.verdict(name, part)
        self.assertFalse(bad, bad)
        last = f"ALL OF {name}: 1 of 1 parts with every file the same, COMPLETE"
        (results / "verdicts.txt").write_text(f"{line}\n{last}\n")
        (results / "KEPT").touch()
        for log in ("container.log", "run.log", "session.log"):
            (results / log).write_text(f"12:00:00 {last}\n")
        (results / "STATUS").write_text(f"2026-12-29T12:00:00Z {name} ended with 0; limit 1798526745 2026-12-29T06:45:45Z; session {name} ended with 0; {last}\n")
        (self.path / "SOURCE").write_text("CPPMPAS " + "a" * 40 + "\ncppmpas-data " + "b" * 40 + "\n")
        shutil.copy(self.path / "SOURCE", results)
        return part

    def test_large_records(self):
        part = self.complete()
        import inventory as inv
        path = part / "double1.json"
        original = json.loads(path.read_text())
        for key, value in (("steps", 1), ("different", 1), ("errors", ["lost"]), ("problems", ["wrong"]),
                           ("mpas", {"step_seconds": []}), ("cppmpas", {"seconds": -1}), ("mpas", {"between_files": [1]}),
                           ("cppmpas", {"peak_gib": None}), ("mpas", {"ranks_with_library": None})):
            row = copy.deepcopy(original)
            if isinstance(value, dict):
                row[key].update(value)
            else:
                row[key] = value
            path.write_text(json.dumps(row))
            self.assertTrue(inv.pair(part.name, "double1", part)[0], (key, value))
        path.write_text(json.dumps(original))
        (part / "table.txt").write_text("wrong\n")
        self.assertTrue(inv.judge(part.name, part)[0])

    def test_large_durable(self):
        sys.path.insert(0, str(CI / "large"))
        self.addCleanup(sys.path.remove, str(CI / "large"))
        import digests
        out = self.path / "piece"
        events = []
        def sync(fd):
            events.append((os.path.isdir(fd), out.exists()))
        with mock.patch.object(os, "fsync", sync):
            digests.write(self.path, out, [])
        self.assertEqual(events, [(False, False), (True, True)])

    def test_large_deletion(self):
        part = self.complete()
        import large
        run = self.path / "double1"
        run.mkdir()
        state_file = run / state(0)
        state_file.touch()
        with mock.patch.object(os, "fsync", side_effect=OSError("cannot sync")):
            with self.assertRaises(OSError):
                large.together(self.path, part.name, "double1", part)
        self.assertTrue(state_file.exists())
        large.together(self.path, part.name, "double1", part)
        self.assertFalse(state_file.exists())
        self.assertIn("evidence verified on disk", (part / "session.log").read_text())

    def test_large_combined(self):
        part = self.complete()
        import large
        path = part / "digests.txt"
        before = path.read_bytes()
        path.unlink()
        block = part / "digests.txt.new"
        block.mkdir()
        self.assertIn("no digests.txt", large.verdict(part.name, part)[0])
        block.rmdir()
        work = self.path / "work"
        run = work / part.name / "double1"
        run.mkdir(parents=True)
        for program in ("mpas", "cppmpas"):
            (run / f"{program}_double1.done.json").touch()
        with mock.patch.object(large, "TOP", [work, part.parent]):
            self.assertEqual(large.again(part.name, work, part.parent), 0)
        self.assertEqual(path.read_bytes(), before)

    def test_large_submission(self):
        """The dispatch and the search for its run both use this data revision."""
        for name, script in {
                "git": 'case "${!#}" in HEAD) echo "$DATA" ;; *) echo "$CODE" ;; esac',
                "gh": 'echo "$*" >> requests; if [ "$2" = list ]; then echo 123; fi',
                "sleep": 'exit 0'}.items():
            path = self.path / name
            path.write_text("#!/bin/bash\n" + script)
            path.chmod(0o755)
        data = "b" * 40
        env = dict(os.environ, DATA=data, CODE="a" * 40, PATH=f"{self.path}:{os.environ['PATH']}", TMPDIR=str(self.path))
        subprocess.run(["bash", CI / "large/submit.sh", "x480p", ".", "main"], cwd=self.path, env=env, check=True, capture_output=True)
        dispatch, search = (self.path / "requests").read_text().splitlines()
        self.assertIn(f"data_commit={data}", dispatch)
        self.assertIn(f'.headSha == "{data}"', search)

    def test_large_receipt(self):
        part = self.complete()
        import inventory as inv
        results = part.parent
        def check():
            inv.receipt(part.name, results, self.path / "SOURCE")
        check()
        for name in ("SOURCE", "KEPT", "STATUS", "verdicts.txt", "session.log", "run.log", "container.log", "x480d90/session.log", "x480d90/table.txt"):
            path = results / name
            text = path.read_text()
            path.unlink()
            with self.assertRaises((SystemExit, OSError), msg=name):
                check()
            path.write_text("wrong\n")
            if name in ("SOURCE", "KEPT", "STATUS", "verdicts.txt", "session.log", "x480d90/table.txt"):
                with self.assertRaises(SystemExit, msg=name):
                    check()
            path.write_text(text)
        with self.assertRaises(SystemExit):
            inv.receipt("x480pa", results, self.path / "SOURCE")

    def test_large_first10(self):
        """On the collector, a short provider window or a missing rank stops admission."""
        kit, data = self.path / "kit", "a" * 40
        (kit / "evidence").mkdir(parents=True)
        (kit / "evidence/workflow.txt").write_text(f"headSha {data}\n")
        (kit / "SOURCE").write_text(f"CPPMPAS f5b29137b95126535afb9a04baee1d2a5d3a34df\ncppmpas-data {data}\n")
        shutil.copy(kit / "SOURCE", kit / "evidence")
        (kit / "docker-static.tgz").write_text("sample")
        (kit / "LIBRARIES").write_text("".join(f"{'a' * 64}  libmvec_{f}.so\n" for f in ("double", "single")))
        for script in ("admit.sh", "first10.sh", "inventory.py"):
            shutil.copy(CI / "large" / script, self.path)
        (self.path / "df").write_text("#!/bin/sh\necho 999999999999\n")
        (self.path / "ssh").write_text("""#!/bin/bash
case "${!#}" in
    'cat kit/docker-static.tgz') cat kit/docker-static.tgz ;;
    *NO_STOP=1*) test -f before || exit 1; touch started ;;
    *) cat >/dev/null ;;
esac
""")
        for name in ("ssh", "df"):
            (self.path / name).chmod(0o755)
        (self.path / "fetch.sh").write_text("""#!/bin/bash
mkdir -p "$3/results/x30cp"
touch "$3/results/MANIFEST"
if [ ! -e started ]; then touch before; exit 0; fi
echo "T $4 running; limit 1" > "$3/results/STATUS"
while read -r sum lib; do echo "$lib is loaded, SHA-256 $sum"; done < kit/LIBRARIES > "$3/results/session.log"
for f in $RANKS; do echo "init_$f: 1 ranks, each with libmvec_$f.so"; done > "$3/results/x30cp/session.log"
echo "RECEIVED: 4 files, T $4 running;"
""")
        def run(dest, seconds, ranks, free="35"):
            now = int(time.time())
            return subprocess.run(["bash", "first10.sh", "x442b", "machine", "kit", dest, data, str(now), str(now + seconds)],
                                  cwd=self.path, env={**os.environ, "COLLECTOR_FREE_GIB": free, "RANKS": ranks, "PATH": f"{self.path}:{os.environ['PATH']}"},
                                  text=True, capture_output=True, timeout=5)
        self.assertIn("STOP set the provider", run("short", 20000, "single").stdout)
        self.assertFalse((self.path / "started").exists())
        for free in ("5.99", "unknown", "-1"):
            self.assertIn("STOP", run("low" + free, 22000, "double single", free).stdout)
            self.assertFalse((self.path / "started").exists())
        (self.path / "df").write_text("#!/bin/sh\necho 1073741824\n")
        self.assertIn("1.00 GiB free", run("small", 22000, "double single").stdout)
        self.assertFalse((self.path / "started").exists())
        (self.path / "df").write_text("#!/bin/sh\necho 999999999999\n")
        stopped = run("missing", 22000, "single").stdout
        self.assertIn("STOP", stopped)
        self.assertIn("fetch.sh mirror machine missing x442b kit/SOURCE", stopped)
        (self.path / "started").unlink()
        done = run("both", 22000, "double single")
        self.assertIn("need 6 GiB at the collector, 35.00 GiB free, plus 504 GiB", done.stdout)
        self.assertIn("GO x442b", done.stdout, done.stdout + done.stderr)

    def test_large_save(self):
        """A failed rehearsal copy must fail the step before cleanup."""
        home = self.path / "machine"
        (home / "results").mkdir(parents=True)
        (home / "results/STATUS").write_text("ended")
        (self.path / "results").mkdir()
        (home / "cp").write_text("#!/bin/sh\nexit 1\n")
        (home / "cp").chmod(0o755)
        done = subprocess.run(["bash", CI / "large/save.sh", "case", "0", "0"], cwd=home, capture_output=True, text=True,
                              env={**os.environ, "LOCK": str(home / "lock"), "PATH": f"{home}:{os.environ['PATH']}"})
        self.assertEqual((done.returncode, "could not be copied" in done.stdout), (1, True))
        self.assertTrue((home / "results/STATUS").is_file())

    def test_large_source_copy(self):
        machine = self.machine()
        cp = machine / "bin/cp"
        cp.write_text("#!/bin/sh\nexit 1\n")
        cp.chmod(0o755)
        done = self.shell("bash run.sh x480")
        self.assertEqual((done.returncode, "SOURCE cannot be copied" in self.status()), (4, True), done.stdout)
        self.assertFalse((machine / "kit").exists())

    def test_large_fetch(self):
        """fetch.sh against a stand-in for ssh: before the start, through an outage, a cut transfer, the kept files; the last good copy stays."""
        machine, away = self.machine(), self.path / "away"
        (machine / "bin" / "sudo").write_text('#!/bin/bash\nshift\nexec "$@"\n')
        (machine / "bin" / "ssh_here").write_text(f"""#!/bin/bash
[ ! -e {away} ] || exit 255
[ ! -e {self.path}/nosum ] || [[ "$2" != *" sum "* ]] || exit 255
cd {self.path}
if [ -e stale ] && [[ "$2" == *" manifest" ]]; then echo stale; exit 0; fi
[ ! -e {self.path}/flip ] || {{ bash -c "$2" | sed s/twotwo/twoTwo/; exit 0; }}
[ ! -e {self.path}/cut ] || {{ bash -c "$2" | head -c 5000; exit 0; }}
exec bash -c "$2"
""")
        # cp on the machine: loses a file, or the session ends while it copies
        (machine / "bin" / "cp").write_text(f"""#!/bin/bash
if [ "$1" = -a ] && [ -e {self.path}/lose ]; then {shutil.which('cp')} "$@"; rm "$3/a"; exit 1; fi
if [ "$1" = -a ] && [ -e {self.path}/late ]; then {shutil.which('cp')} "$@"; echo "x480 ended with 1; limit 1" | tee kit/results/STATUS > "$3/STATUS"; exit 0; fi
exec {shutil.which('cp')} "$@"
""")
        (machine / "bin" / "mv").write_text(f"""#!/bin/bash
[ ! -e {self.path}/stuck ] || [[ "$1" != *.incoming ]] || exit 1
exec {shutil.which('mv')} "$@"
""")
        (machine / "bin/rm").write_text(f"""#!/bin/bash
[ ! -e {self.path}/sticky ] || [[ "$2" != *state.*.nc ]] || exit 1
exec {shutil.which('rm')} "$@"
""")
        for name in ("sudo", "ssh_here", "cp", "mv", "rm"):
            (machine / "bin" / name).chmod(0o755)
        here = self.path / "here"
        def fetch(what, run="x480 SOURCE"):
            return self.shell(f"bash {CI / 'large/fetch.sh'} {what} machine {here} {run}", SSH="ssh_here", EVERY="0.1", AGAIN="0.1")
        done = fetch("once")
        self.assertEqual((done.returncode, "no session yet" in done.stdout), (0, True), done.stdout + done.stderr)
        results, run = machine / "results", machine / "work" / "x480s" / "single4"
        (run / "cppmpas").mkdir(parents=True)
        results.mkdir()
        shutil.copy(machine / "SOURCE", results)
        (results / "run.log").write_text("log")
        (results / "a").write_text("one")
        (results / "STATUS").write_text("T x480 running; limit 1 UTC\n")
        self.assertEqual(fetch("once").returncode, 0)
        memory = results / "memory.log"
        memory.write_text("12:00:00 1024\n")
        self.assertNotIn("WARNING", fetch("once").stdout)
        with self.subTest("stale running status"):
            done = fetch("once")
            self.assertEqual(done.returncode, 0)
            self.assertIn("WARNING", done.stdout)
            self.assertIn("memory.log", done.stdout)
        memory.write_text(memory.read_text() + "12:00:10 1024\n")
        self.assertNotIn("WARNING", fetch("once").stdout)
        (results / "a").write_text("two" * 9000)
        for trouble in (away, self.path / "cut", self.path / "flip", self.path / "stuck"):
            trouble.touch()
            done = fetch("once")
            self.assertEqual((done.returncode, (here / "results" / "a").read_text()), (1, "one"), done.stdout)
            trouble.unlink()
        (self.path / "late").touch()  # the end comes during the copy: the copy does not say so, the next one does
        self.assertEqual(fetch("once").returncode, 0)
        self.assertEqual((here / "results" / "STATUS").read_text(), "T x480 running; limit 1 UTC\n")
        (self.path / "late").unlink()
        (results / "STATUS").write_text("T x480 ended with 0; limit 1 UTC\n")  # but there is no evidence at all
        done = fetch("once")
        self.assertEqual((done.returncode, "DO NOT DELETE" in done.stdout, (here / "results" / "STATUS").read_text()), (1, True, "T x480 running; limit 1 UTC\n"), done.stdout)
        with self.subTest("refused evidence survives the next outage"):
            away.touch()
            self.assertEqual(fetch("once").returncode, 1)
            away.unlink()
            self.assertTrue((here / "refused/run.log").is_file())
            self.assertEqual((here / "refused/run.log").read_text(), "log")
            self.assertEqual((here / "refused/STATUS").read_bytes(), (results / "STATUS").read_bytes())
            self.assertIn(" running;", (here / "results/STATUS").read_text())
        (results / "STATUS").write_text("T x480 ended with 8; limit 1 UTC; killed\n")
        for trouble in ("lose", "stale", "stuck"):
            (self.path / trouble).touch()
            done = fetch("once")
            self.assertEqual((done.returncode, (here / "results/a").read_text()), (1, "two" * 9000), trouble)
            (self.path / trouble).unlink()
        away.touch()
        threading.Timer(0.5, away.unlink).start()
        (results / "KEPT").write_text("0.01 GiB x480s/single4\n")
        done = fetch("mirror")
        self.assertEqual((done.returncode, "NOT RECEIVED" in done.stdout, "ARE KEPT THERE" in done.stdout), (0, True, True), done.stdout + done.stderr)
        self.assertEqual((here / "results" / "a").read_text(), "two" * 9000)
        for path in (run / state(0), run / "cppmpas" / state(0)):
            path.write_bytes(os.urandom(20000))
        (run / "x1.2562.init.nc").symlink_to("/work/nowhere")
        for directory in (run, run / "cppmpas"):
            (directory / state(1)).write_bytes(b"other")
        self.assertEqual(fetch("kept", f"x480s/single4 {state(2)}").returncode, 1)
        done = fetch("kept", f"x480s/single4 {state(1)}")
        self.assertEqual(done.stdout.count("SHA-256 right"), 2, done.stdout + done.stderr)
        self.assertEqual([p.name for p in here.rglob("*.nc")], [state(1)] * 2)
        for directory in (run, run / "cppmpas"):
            (directory / state(1)).unlink()
        (self.path / "cut").touch()
        threading.Timer(0.5, (self.path / "cut").unlink).start()
        done = fetch("kept", "x480s/single4")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        for name in (state(0), f"cppmpas/{state(0)}"):
            self.assertEqual((here / "work" / "x480s" / "single4" / name).read_bytes(), (run / name).read_bytes())
        (here / "work" / "x480s" / "single4" / state(0)).write_bytes(b"x" * 20000)  # of an earlier machine, or damaged
        (self.path / "sticky").touch()
        done = fetch("kept", "x480s/single4")
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertNotIn(f"single4/{state(0)}: 20000 bytes", done.stdout)
        (self.path / "sticky").unlink()
        done = fetch("kept", "x480s/single4")
        self.assertEqual(done.stdout.count("SHA-256 right"), 2)
        for path in (run / state(0), run / "cppmpas" / state(0)):
            sha = hashlib.sha256(path.read_bytes()).hexdigest()
            self.assertIn(f"{path.relative_to(machine / 'work')}: 20000 bytes, remote {sha} local {sha}", done.stdout)
        self.assertEqual((done.returncode, "has other bytes" in done.stdout), (0, True), done.stdout + done.stderr)
        self.assertEqual((here / "work" / "x480s" / "single4" / state(0)).read_bytes(), (run / state(0)).read_bytes())
        (self.path / "nosum").touch()  # what cannot be checked now is neither right nor deleted
        done = fetch("kept", "x480s/single4")
        self.assertEqual((done.returncode, "right" in done.stdout), (1, False))
        self.assertTrue((here / "work" / "x480s" / "single4" / state(0)).is_file())
        self.assertEqual(list(machine.glob("snapshot.*[!h]")), [])
        # A terminal success must have its own complete receipt, even with valid checksums.
        shutil.rmtree(results)
        self.complete().parent.rename(results)
        done = fetch("once", "x480d90 ../SOURCE")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        (results / "SOURCE").unlink()
        self.assertEqual(fetch("once", "x480d90 ../SOURCE").returncode, 1)
        self.assertEqual((here / "results/SOURCE").read_bytes(), (self.path / "SOURCE").read_bytes())

    def test_links(self):
        """A phase that writes through a link, replaces it, or removes what it leads to fails the job; one that only writes its own files does not"""
        def write_through(run):
            with (run / "restart.nc").open("r+b") as f:
                f.write(b"X")

        def replace(run):
            (run / "restart.nc").unlink()
            (run / "restart.nc").write_bytes(b"checkpoint")

        def elsewhere(run):
            (run / "restart.nc").unlink()
            (run / "restart.nc").symlink_to("../forecast/same.nc")

        def remove(run):
            (run / "in" / "table").resolve().unlink()

        def create(run):
            (run / "none.nc").write_bytes(b"new")

        def own(run):
            (run / "history.nc").write_bytes(b"new")
            (run / "namelist").write_bytes(b"changed")

        for change, name in ((write_through, "restart.nc"), (replace, "restart.nc"), (elsewhere, "restart.nc"), (remove, "in/table"), (create, "none.nc"), (own, None)):
            with self.subTest(change.__name__):
                root = self.path / change.__name__
                run = root / "restart"
                (run / "in").mkdir(parents=True)
                (root / "forecast").mkdir()
                (root / "forecast" / "restart.nc").write_bytes(b"checkpoint")
                (root / "forecast" / "same.nc").write_bytes(b"checkpoint")
                (root / "table").write_bytes(b"table")
                (run / "namelist").write_bytes(b"text")
                (run / "restart.nc").symlink_to("../forecast/restart.nc")
                (run / "in" / "table").symlink_to("../../table")
                (run / "none.nc").symlink_to("../forecast/none.nc")
                links = ref.linked(run)
                self.assertEqual(sorted(links), ["in/table", "none.nc", "restart.nc"])
                change(run)
                if name is None:
                    ref.unwritten(run, links)
                else:
                    with self.assertRaisesRegex(RuntimeError, f"lead to: {name}$"):
                        ref.unwritten(run, links)
        source = Path(ref.__file__).read_text()
        self.assertEqual(source.count("links = linked(trial_path / phase)"), 2)  # build_tables and every other phase
        self.assertEqual(source.count("unwritten(trial_path / phase, links)"), 2)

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
            self.assertLessEqual({f"{cases.make_mesh.SAME_MESH.get(case, case)}/{name}" for name in (cases.make_mesh.GRID, cases.make_mesh.GRAPH)}, pinned)
            dt, forecast, first, every = cases.FINE_CASES[case]
            self.assertEqual((forecast % (dt if case in cases.make_mesh.SAME_MESH else 3600), first % dt, every % dt, (forecast - first) % every), (0, 0, 0, 0), case)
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
        every, files = cases.SFC_CASES["RGSSTD11"]
        self.assertEqual((every, files), (cases.SFC_CASES["RGSST"][0], cases.SFC_CASES["RGSST"][1][:2]))
        self.assertGreaterEqual(cases.LONG_CASES["RGSSTD11"][0] // 660, -(-every // 660) + 2)  # the second surface read has a step after it

    def test_between_steps(self):
        """ci/rgbetween: config_dt alone differs from the base; the checkpoint lies between two calls of the radiation, one of which comes before and one after it"""
        inputs = (CI / "inputs.sh").read_text()
        for case, (base, dt, steps, first) in cases.BETWEEN_STEPS.items():
            self.assertNotIn(case, cases.NEW_STEPS)
            self.assertEqual(cases.LONG_CASES[case], (steps * dt,) * 2, case)
            self.assertEqual((cases.FORECAST_RESTART_SECONDS[case], cases.RESTART_CASES[case]), (first * dt, ((steps - first) * dt,) * 3), case)
            self.assertTrue(first * dt % 1800 or not dt % 1800, case)
            self.assertGreaterEqual(steps * dt, 1800 + dt, case)
            for table in ("CP_CASES", "THOMPSON_CASES", "RG_CASES", "NO_STEPS_CASES", "STATIC_CASES"):
                self.assertEqual(case in getattr(cases, table), base in getattr(cases, table), (case, table))
            for table in ("OPTION_CASES", "RG_PACKAGES", "CASES"):
                self.assertEqual(getattr(cases, table).get(case), getattr(cases, table).get(base), (case, table))
            without = lambda c: tuple(x for x in cases.INTERVAL_CASES.get(c, ()) if x[0] != "config_dt")
            self.assertEqual(without(case), without(base), case)
            if base in cases.MESH_CASES:
                self.assertEqual(cases.MESH_CASES[case], (cases.MESH_CASES[base][0], f"{dt}.0", cases.MESH_CASES[base][2]), case)
            else:
                self.assertEqual(dict(cases.INTERVAL_CASES[case])["config_dt"], f"{dt}.0", case)
            self.assertRegex(inputs, rf"[ |]{case}[|)]")
        self.assertEqual(cases.NCA_CASES["RGKFD15"], 1800)

    def test_finer_steps(self):
        """ci/rgbetween: the finer meshes' steps keep the base's mesh, area and boundaries of six hours; 60 km runs one trial a job; the blocks are RGCPF03P4's or sectors"""
        inputs = (CI / "inputs.sh").read_text()
        for case, (base, dt, steps, first) in cases.FINER_STEPS.items():
            self.assertEqual(cases.BETWEEN_STEPS[case], (base, dt, steps, first))
            self.assertLess(first * dt, 1800, case)  # the restart run has the radiation's second call
            own = cases.FINE_CASES[base][0] if base in cases.FINE_CASES else int(float(cases.REGION_DT[base])) if base in cases.REGION_DT else cases.set_step(base)
            self.assertNotEqual(own, dt, case)
            for table in ("FINE_CASES", "REGION_CASES", "LBC_CASES", "ONE_TRIAL_CASES"):
                self.assertEqual(case in getattr(cases, table), base in getattr(cases, table), (case, table))
            if base in cases.FINE_CASES:
                self.assertEqual(cases.make_mesh.SAME_MESH[case], base)
                self.assertEqual(cases.make_mesh.SPACING.get(case), cases.make_mesh.SPACING.get(base), case)
                self.assertEqual(cases.FINE_CASES[case][:3], (dt, steps * dt, first * dt), case)
            if base in cases.REGION_CASES:
                self.assertEqual((cases.REGION_CASES[case], cases.REGION_DT[case]), (cases.REGION_CASES[base], f"{dt}.0"), case)
            if base in cases.LBC_CASES:
                self.assertTrue(case in cases.LBC_SIX_HOURS and len(cases.LBC_CASES[case][1]) == 2, case)
        for case, base in cases.FINER_RANKS.items():
            self.assertEqual((cases.PARALLEL_CASES[case], cases.CASES[case]), ((base, 4), cases.CASES[base]), case)
            self.assertIn(base, cases.BETWEEN_STEPS)
            self.assertNotIn(case, cases.SIZED_PARTITIONS)
            self.assertEqual(cases.METIS_PARTITIONS.get(case), cases.METIS_PARTITIONS["RGCPF03P4"] if case == "RGCPF03S15P4" else None, case)
            self.assertRegex(inputs, rf"[ |]{case}[|)]")

    def test_between_ranks(self):
        """ci/rgbetween: blocks between the references', of the mesh's number of cells, with the remainders by 4; inputs are known"""
        inputs = (CI / "inputs.sh").read_text()
        cells = {"RGD12": 10242, "RGCPD12": 10242, "RGN": 10242, "RGCPN": 10242, "RGIV": 10242, "RGCPIV": 10242, "RGV48R": 30210, "RGCPV48": 30210, "RGLR": 3621,
                 "RGCPL": 3621, "RGCPLR": 3621, "RGCPF03": 4375, "RGCPF06": 4375, "RGLT15": 4375, "RGCPVL": 5743}
        for case, (base, sizes) in cases.BETWEEN_RANKS.items():
            ranks = len(sizes) if sizes else 4
            self.assertEqual((cases.PARALLEL_CASES[case], cases.CASES[case]), ((base, ranks), cases.CASES[base]), case)
            self.assertEqual(int(re.search(r"\d+$", case)[0]), ranks, case)
            self.assertRegex(inputs, rf"[ |]{case}[|)]")
            self.assertNotIn(case, cases.METIS_PARTITIONS)
            if sizes:
                self.assertEqual((sum(sizes), cases.SIZED_PARTITIONS[case]), (cells[base], sizes), case)
            if case not in ("RGCPLP3", "RG60LP4"):  # cold starts only
                self.assertIn(base, cases.RESTART_CASES)
        for case in ("RGD12P4", "RGCPD12P4", "RG60LP4"):  # longitude sectors, as RGP4 and RGCPP4 have
            self.assertFalse(case in cases.SIZED_PARTITIONS or case in cases.ARCHIVE_PARTITIONS, case)
            self.assertIn(cases.PARALLEL_CASES[case][0], cases.RG_CASES)
        for case in ("RGNP6", "RGCPNP6", "RGNP12", "RGIVP12", "RGCPIVP12", "RGV48RP6", "RGCPV48P6"):
            self.assertEqual({n % 4 for n in cases.SIZED_PARTITIONS[case]}, {0, 1, 2, 3}, case)
        for case in ("RGLT15B4", "RGLT15P10"):
            self.assertIn(0, {n % 4 for n in cases.SIZED_PARTITIONS[case]}, case)

    def test_ideal_cases(self):
        """ci/rgideal: what each case changes, its lengths, its inputs and its ranks."""
        inputs = (CI / "inputs.sh").read_text()
        steps = {"JW": 450, "JW642": 450, "MW": 6, "SC": 3, "SCLES": 3, "SCTKE": 3, "SCSED": 3}
        levels = {"JW642L4": 4, "JW642L256": 256, "MWNL4": 4, "MWNL25": 25, "MWNL256": 256, "SCSED129": 129}
        rain = {"SCSED90": 30, "SCSED129": 5, "SCLESSED": 20, "SCTKESED": 20}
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
            "JWDT3": 180, "JWDT750": 750, "JW30S180": 180, "MWDT1": 1, "MWDT2": 2, "MWDT7": 7, "SCDT1": 1, "SCDT2": 2, "SCDT6": 6, "SCLESDT6": 6, "SCTKEDT6": 6})
        for case, (base, ranks) in cases.IDEAL_PARALLEL.items():
            self.assertEqual((cases.PARALLEL_CASES[case], cases.CASES[case]), ((base, ranks), cases.CASES[base]), case)
            self.assertFalse(case in cases.SIZED_PARTITIONS or case in cases.METIS_PARTITIONS or case in cases.RANGE_PARTITIONS, case)
            self.assertRegex(inputs, rf"[ |]{case}[|)]")
        self.assertEqual(cases.PLANE_COPIES, {"SCY6": 6})
        # the explicit vertical diffusion of SCSED129, 500 m2/s over 20 km / 129, is stable (MPAS ended in NaN with 30 s)
        self.assertLess(500 * 3 * cases.RAIN_SCALES["SCSED129"] / (20000 / 129) ** 2, 0.5)
        self.assertEqual(cases.RAIN_RADIUS["SCSED129"] / cases.RAIN_SCALES["SCSED129"], 300.0e3 / cases.RAIN_SCALE)
        self.assertLessEqual(set(cases.JW_SPHERES), set(cases.ONE_TRIAL_CASES) & set(cases.SWAP_GIB) & set(cases.DISK_GIB))

    def test_layer_cases(self):
        """ci/sclev: the thicknesses, set-up, rain, ranks and inputs of the supercell cases with thin or uneven layers."""
        inputs = (CI / "inputs.sh").read_text()
        first = {"SCDZ20": (20, 980), "SCDZ": (500, 500), "SCSEDU": (400, 600), **{c: (250, 750) for c in ("SCLESDZ250", "SCTKEDZ250", "SCY2DZ250")},
                 **{c: (450, 550) for c in ("SCDZ450", "SCM2DZ450", "SCSEDDZ450")}}
        self.assertEqual(set(first), set(cases.LAYER_CASES))
        for case, (base, layers) in cases.LAYER_CASES.items():
            self.assertEqual((len(layers), sum(layers), layers[:2]), (40, 20000, first[case]), case)
            self.assertEqual((cases.CASES[case], cases.LONG_CASES[case]), (cases.CASES[base], (900, 300)), case)
            self.assertEqual(cases.LES_CASES.get(case), cases.LES_CASES.get(base), case)
            self.assertEqual(cases.PLANE_CASES.get(case), cases.PLANE_CASES.get(base), case)
            self.assertIn(case, cases.SUPERCELL_CASES)
            self.assertNotIn(case, cases.SC_LEVEL_CASES)
            self.assertEqual(case in cases.RAIN_CASES, base == "SCSED" or case in cases.THIN_RAIN, case)
        self.assertEqual(cases.LAYER_CASES["SCDZ"][1][18:22], (500, 250, 750, 500))
        self.assertEqual(cases.LAYER_CASES["SCSEDU"][1], (400, 600) * 20)
        for case in (*cases.LAYER_CASES, *cases.LAYER_PARALLEL):
            self.assertRegex(inputs, rf"[ |]{case}[|)][^\n]*ids=\(SC build\)")
        for case in cases.THIN_RAIN:
            self.assertEqual((cases.RAIN_SCALES[case], cases.RAIN_RADIUS[case]), (1, 15.0e3), case)
        for case, (base, ranks) in cases.LAYER_PARALLEL.items():
            self.assertEqual((cases.PARALLEL_CASES[case], ranks, case in cases.RANGE_PARTITIONS), ((base, 4), 4, base == "SCY2DZ250"), case)

    def test_level_heights(self):
        """The list of heights, and an initial file whose heights or metrics are not the list's."""
        for wrong in ((500,) * 39, (500,) * 39 + (501,), (0, 1000) + (500,) * 38, (250.5, 749.5) + (500,) * 38):
            self.assertRaises(ValueError, levels.interfaces, wrong)
        layers = (20, 980) + (500,) * 38
        levels.write_heights(self.path / "z.txt", layers)
        self.assertEqual([float(z) for z in (self.path / "z.txt").read_text().split()], [0, 20, *range(1000, 20001, 500)])
        path = self.path / "init.nc"
        for kind in ("f4", "f8"):
            for spoil in (None, "zgrid", "rdzw", "rdzu"):
                z, thick = np.array(levels.interfaces(layers), "f8"), np.array(layers, "f8")
                fields = {"zgrid": np.array([z, z]), "rdzw": 1 / thick, "rdzu": np.append(0, 2 / (thick[1:] + thick[:-1]))}
                if spoil:
                    fields[spoil].flat[-1] *= 1.0001
                with nc.Dataset(path, "w") as data:
                    for name, n in (("nCells", 2), ("nVertLevels", 40), ("nVertLevelsP1", 41)):
                        data.createDimension(name, n)
                    for name, value in fields.items():
                        data.createVariable(name, kind, ("nCells", "nVertLevelsP1") if value.ndim == 2 else ("nVertLevels",))[:] = value
                if spoil:
                    self.assertRaisesRegex(ValueError, spoil, levels.check_file, path, layers)
                else:
                    levels.check_file(path, layers)

    def test_level_build(self):
        """The build script of the patched init: ci/build.sh's, the patch before it, one core, another directory for the result."""
        text = (CI / "build.sh").read_text()
        ours = levels.build_script(text, "/work/levels/build")
        self.assertEqual(subprocess.run(["bash", "-n"], input=ours, text=True).returncode, 0)
        whole = text.splitlines()
        changed = [line for line in ours.splitlines() if line not in whole]
        self.assertEqual(changed, ["out=/work/levels/build", f'patch -d "$source" -p1 --fuzz=0 < "{levels.PATCH}"', "for core in init_atmosphere; do"])
        self.assertNotIn("zstd", ours)
        self.assertRaisesRegex(ValueError, "0 times", levels.build_script, text.replace("out=/work/build", "out=/work/b"), "/x")
        lines = levels.PATCH.read_text().splitlines()
        self.assertEqual([x for x in lines if x.startswith("-") and not x.startswith("---")], ["-            zc(k) = zt*(real(k-1)*dz/zt)**str "])

    def test_level_proof(self):
        """The proof runs both builds on even layers in the case's own directory and stops at any difference."""
        layers = [20, 980] + [500] * 38
        trial = self.path / "A"
        (trial / "package").mkdir(parents=True)
        (trial / "init").mkdir()
        (trial / "package" / "mesh").write_text("mesh")
        (trial / "init" / "mesh").symlink_to("../package/mesh")
        levels.write_heights(trial / "init" / levels.HEIGHTS, layers)
        for spoil in (False, True):
            seen = []

            def run(directory, binary):
                heights = directory / levels.HEIGHTS
                seen.append((binary, heights.read_text() if heights.exists() else None, (directory / "mesh").read_text()))
                (directory / "init.nc").write_text(binary if spoil else "same")

            def compare(left, right):
                return ["differs"] if left.read_text() != right.read_text() else []

            args = (trial, "init.nc", layers, run, {"published": "p", "patched": "q"}, compare, self.path / "proof")
            if spoil:
                self.assertRaisesRegex(ValueError, "differs from the published", levels.prove, *args)
            else:
                self.assertIn("bit for bit", levels.prove(*args))
                self.assertFalse((self.path / "proof").exists())
            self.assertEqual(seen, [("p", None, "mesh"), ("q", "".join(f"{500 * k}.0\n" for k in range(41)), "mesh")])
        self.assertIn("20.0", (trial / "init" / levels.HEIGHTS).read_text())

    def test_tile_plane(self):
        """A plane made again with its own size is itself; with another size every link goes both ways and no cell is its own neighbour."""
        def plane(path, columns, rows):
            n = columns * rows
            at = lambda c, r: c % columns * rows + r % rows + 1
            with nc.Dataset(path, "w") as data:
                data.on_a_sphere = "NO"
                for name, size in (("nCells", n), ("nEdges", 3 * n), ("nVertices", 2 * n), ("maxEdges", 6), ("TWO", 2)):
                    data.createDimension(name, size)
                c, r = (a.ravel() for a in np.meshgrid(np.arange(columns), np.arange(rows), indexing="ij"))
                near = [[at(c - 1, r + c % 2 - 1), at(c, r - 1), at(c + 1, r + c % 2 - 1), at(c + 1, r + c % 2), at(c, r + 1), at(c - 1, r + c % 2)]
                        for c, r in zip(c, r)]
                data.createVariable("xCell", "f8", ("nCells",))[:] = 2.0 * (c + 1)
                data.createVariable("yCell", "f8", ("nCells",))[:] = r + 0.5 * (c % 2) + 0.5
                data.createVariable("indexToEdgeID", "i4", ("nEdges",))[:] = np.arange(1, 3 * n + 1)
                data.createVariable("cellsOnCell", "i4", ("nCells", "maxEdges"))[:] = near
                data.createVariable("cellsOnEdge", "i4", ("nEdges", "TWO"))[:] = [(near[i][k], i + 1) for i in range(n) for k in range(3)]
                data.createVariable("dcEdge", "f8", ("nEdges",))[:] = 1.0
        path, want = self.path / "a.nc", self.path / "b.nc"
        for size in ((12, 10), (10, 13), (8, 7)):
            plane(path, 12, 10)
            plane(want, *size)
            levels.tile_plane(path, *size)
            with nc.Dataset(path) as a, nc.Dataset(want) as b:
                for name in b.variables:
                    self.assertTrue(np.allclose(a[name][:], b[name][:], rtol=0, atol=1e-10), (size, name))
        self.assertRaisesRegex(ValueError, "whole columns", levels.tile_plane, path, 9, 8)

    def test_falling_rain(self):
        """A case without a split must have rain in the thin layer and above it, and more on the ground at every record."""
        path = self.path / "output.nc"
        layers = [500, 250, 750]
        for rain, ground, good in (([0, 1e-3, 1e-3], [0, 1, 2], True), ([1e-3, 0, 1e-3], [0, 1, 2], False), ([1e-3, 1e-3, 0], [0, 1, 2], False),
                                   ([1e-3] * 3, [0, 0, 0], False), ([1e-3] * 3, [0, 1, 1], False), ([1e-3] * 3, [1], False)):
            with nc.Dataset(path, "w") as data:
                for name, n in (("Time", None), ("nCells", 2), ("nVertLevels", 3)):
                    data.createDimension(name, n)
                data.createVariable("rainnc", "f4", ("Time", "nCells"))[:] = [[0, g] for g in ground]
                data.createVariable("qr", "f4", ("Time", "nCells", "nVertLevels"))[:] = [[[0] * 3, rain if t == 0 else [0] * 3] for t in range(len(ground))]
            if good:
                cases.validate_fall(path, layers, "SCDZP4")
            else:
                self.assertRaisesRegex(ValueError, "no rain falls", cases.validate_fall, path, layers, "SCDZP4")
        self.assertLessEqual({case for case in cases.LAYER_CASES if case.startswith("SCDZ")} | {"SCDZP4", "SCDZ450P4"}, set(cases.CLOUD_CASES))
        self.assertLessEqual(set(cases.RAIN_WHOLE), set(cases.LAYER_CASES) | set(cases.LAYER_PARALLEL))
        self.assertFalse(set(cases.RAIN_WHOLE) - set(cases.LAYER_PARALLEL) - set(cases.THIN_RAIN))

    def test_thin_rain(self):
        """Rain that Kessler does not split is accepted only where the README says so."""
        path = self.path / "init.nc"
        with nc.Dataset(path, "w") as data:
            for name, n in (("Time", 1), ("nCells", 2), ("nVertLevels", 2), ("nVertLevelsP1", 3)):
                data.createDimension(name, n)
            data.createVariable("zgrid", "f8", ("nCells", "nVertLevelsP1"))[:] = [[0, 250, 1000]] * 2
            for name, value in (("rho", 1.1), ("qr", 0.015)):
                data.createVariable(name, "f8", ("Time", "nCells", "nVertLevels"))[:] = value
        for case in cases.RAIN_WHOLE:
            cases.check_rain(path, 3, case)
            self.assertRaisesRegex(ValueError, "splits", cases.check_rain, path, 30, case)
        self.assertRaisesRegex(ValueError, "less than 0.75", cases.check_rain, path, 3, "SCDZ20")
        with nc.Dataset(path, "a") as data:
            data["qr"][:] = 0
        self.assertRaisesRegex(ValueError, "no rain", cases.check_rain, path, 3, "SCDZ")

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
        """Cloud water must be in a record after the first; rain alone or cloud at the start does not do."""
        path = self.path / "output.nc"
        for qc, good in (([0, 0, 1e-4], True), ([0, 1e-4, 0], True), ([1e-4, 0, 0], False)):
            with nc.Dataset(path, "w") as data:
                for name, n in (("Time", 3), ("nCells", 3), ("nVertLevels", 2)):
                    data.createDimension(name, n)
                for name, values in (("qc", qc), ("qr", [1e-4] * 3)):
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

    def test_run_cases(self):
        """ci/rgruns: what each case changes, its lengths, its inputs, its ranks and the files of its streams."""
        inputs = (CI / "inputs.sh").read_text()
        lengths = {"RG12L240": "240000.0", "RG642L240": "240000.0", "RGCP642L240": "240000.0", "RGRE12L240": "240000.0", "RGLEN16": "16000.0", "RGCPLEN20": "20000.0"}
        steps = {"RGRE12L240": 1200, "RG60DT20": 1200, "RGV48S150": 150, "RGTHA120F12": 720}
        for case, (base, _, _) in cases.ONE_RUNS.items():
            dt = steps.get(case, 600)
            seconds = dt * (25 if "SND2" in case else 12)
            self.assertEqual((cases.LONG_CASES[case], cases.FORECAST_RESTART_SECONDS[case]), ((seconds, seconds), seconds), case)
            self.assertNotIn(case, cases.RESTART_CASES)
            mesh, options = cases.MESH_CASES.get(case), dict(cases.INTERVAL_CASES.get(case, ()))
            self.assertEqual((mesh[1] if mesh else options["config_dt"]), f"{dt}.0", case)
            self.assertEqual(mesh[2] if mesh else options.get("config_len_disp"), lengths.get(case, cases.MESH_CASES[base][2] if mesh else None), case)
            for table in ("CP_CASES", "THOMPSON_CASES", "RG_CASES"):
                self.assertEqual(case in getattr(cases, table), base in getattr(cases, table), (case, table))
            for table in ("OPTION_CASES", "CAM_CASES", "RG_PACKAGES", "CASES"):
                self.assertEqual(getattr(cases, table).get(case), getattr(cases, table).get(base), (case, table))
        for case, met in {"RGAPR": "FILE:2026-04-15_23", "RGCPSEP": "FILE:2026-09-22_23", "RGCAM1869": "FILE:1869-02-28_00"}.items():
            self.assertEqual((cases.RG_MET_NAMES[case], cases.START_CASES[case][:13]), (met, met[5:]))
        self.assertEqual([cases.LONG_CASES[case] for case in cases.LONGER_RUNS], [(21600, 10800), (259200, 10800), (259200, 10800)])
        window = int(21600 / 595 + 0.5)  # atm_iau: NINT(window / config_dt)
        last, first = cases.LONG_CASES["RGIAUD595"][0] // 595, cases.FORECAST_RESTART_SECONDS["RGIAUD595"] // 595
        self.assertTrue(first < window < last)
        self.assertEqual(cases.RESTART_CASES["RGIAUD595"][0] // 595, last - first)
        for case, (base, ranks) in cases.MORE_PARALLEL.items():
            self.assertEqual((cases.PARALLEL_CASES[case], cases.CASES[case]), ((base, ranks), cases.CASES[base]), case)
        for case in ("RGPOM720P2", "RGPOMTP4", "RGPOPTP4"):
            self.assertEqual(len(cases.CHECKED_STREAMS_CASES[case]), 1 if case in cases.STREAMS_COLD else 2)
        for base in ("RGNT4", "RGCPNT4"):
            self.assertEqual(sum(cases.SIZED_PARTITIONS[base]), 10242)
        unlisted = {"RGTHA120F12", "RGNT4", "RGCPNT4"}  # only the cases on them run
        for case in {*cases.ONE_RUNS, *cases.LONGER_RUNS, *cases.MORE_PARALLEL, "RGIAUD595", "RGPOM720P2", "RGPOMTP4", "RGPOPTP4"} - unlisted:
            self.assertRegex(inputs, rf"[ |]{case}[|)]")

    def test_rank0_aerosol(self):
        """The aerosol stays in the cells of rank 0 and goes everywhere else; a field that is zero on either side already is refused."""
        path, partition = self.path / "init.nc", self.path / "part"
        partition.write_text("0\n1\n0\n3\n")
        for held, good in (([1, 2, 3, 4], True), ([1, 0, 3, 0], False), ([0, 2, 0, 4], False)):
            with nc.Dataset(path, "w") as data:
                for name, n in (("Time", 1), ("nCells", 4), ("nVertLevels", 2)):
                    data.createDimension(name, n)
                data.createVariable("nifa", "f4", ("Time", "nCells", "nVertLevels"))[:] = np.array(held)[None, :, None]
            if not good:
                self.assertRaisesRegex(ValueError, "zero already", cases.keep_on_rank0, path, "nifa", partition)
                continue
            cases.keep_on_rank0(path, "nifa", partition)
            with nc.Dataset(path) as data:
                self.assertEqual(data["nifa"][0].tolist(), [[1, 1], [0, 0], [3, 3], [0, 0]])

    def test_input_cases(self):
        """ci/rginputs: what each case changes, its lengths and its inputs."""
        inputs = (CI / "inputs.sh").read_text()
        others = {*cases.BETWEEN_MESHES, *cases.WEATHER_CASES, "RGCPL30", *cases.THREE_STEPS}  # test_between_meshes, test_weather_cases
        for case in (case for case in cases.TWELVE_STEPS if case not in others):
            dt = 720 if case in (*cases.SWDNB_CASES, "RGNMPRUC", "RGNMTEXTRA", "RGNMTORDER", "RGNMTUNUSED") else 600
            want = (14400, 2880) if case in cases.SWDNB_CASES else (7200, 3600) if case == "RGLW14" else (12 * dt, 12 * dt)
            self.assertEqual((cases.LONG_CASES[case], cases.FORECAST_RESTART_SECONDS[case], dict(cases.INTERVAL_CASES[case])["config_dt"]), (want, want[0], f"{dt}.0"), case)
            self.assertNotIn(case, cases.RESTART_CASES)
            self.assertEqual(sum(case in table for table in (cases.INIT_CHANGES, cases.NOAHMP_TABLES, cases.SWDNB_CASES)), 1, case)
            self.assertEqual(case in cases.CP_CASES, case.startswith("RGCP"), case)
        self.assertEqual({case: cases.ZERO_AEROSOL[case] for case in ("RGCPTHAW", "RGCPTHAI")}, {"RGCPTHAW": cases.ZERO_AEROSOL["RGTHAW"], "RGCPTHAI": cases.ZERO_AEROSOL["RGTHAI"]})
        self.assertLessEqual({"RGCPTHAW", "RGCPTHAI"}, set(cases.GOCART_CASES))
        for case, (cold, first, again) in cases.STREAMS_RUNS.items():
            self.assertEqual((first < cold, bool(again)), (True, case not in cases.STREAMS_COLD), case)
        plan = {"steps_per_run": 12, "restart_steps": 5}
        self.assertEqual([ref.phase_steps(plan, phase) for phase in (cases.STREAMS_PHASE, cases.RESTART_PHASE)], [12, 5])
        for case in (*cases.TWELVE_STEPS, "RGCPTHAW", "RGCPTHAI", "RGPOHG", "RGPOHR", "RGPOK", "RGPOCU", "RGCPPOK", "RGCPPOCU", "RGPOM60", "RGPOPM120"):
            self.assertRegex(inputs, rf"[ |]{case}[|)]")

    def test_noahmp_table(self):
        """Each change of Noah-MP's table is what its name says; a table without the place, or with two, is refused."""
        group = lambda name, body: f"&{name}\n{body}\n/\n"
        rad, glob = group("noahmp_rad_parameters", " A = 1 / 2"), group("noahmp_global_parameters", " B = 2")
        soil = group("noahmp_stas_soil_categories", ' SLTYPE  = "STAS"  ! or "STAS_RUC"\n SLCATS = 19')
        stas, ruc = group("noahmp_soil_stas_parameters", " BB      =    2.790,    4.050,"), group("noahmp_soil_stas_ruc_parameters", " ! x\n BB      =    4.050,    4.050,")
        text = rad + "\n" + glob + soil + stas + ruc
        change = cases.table_text
        self.assertEqual(change(text, "ruc"), text.replace('= "STAS" ', '= "STAS_RUC" '))
        self.assertEqual(change(text, "unused"), text.replace("! x\n BB      =    4.050", "! x\n BB      =    4.125"))
        self.assertEqual(change(text, "order"), glob + "\n" + rad + soil + stas + ruc)
        self.assertEqual(change(text, "extra"), text + "\n&unused\n X = 1\n/\n")
        for name in ("ruc", "unused", "order"):
            self.assertRaisesRegex(ValueError, "0 places", change, stas, name)
        self.assertRaisesRegex(ValueError, "2 places", change, text + soil, "ruc")

    def test_rewrite_init(self):
        """The init file without a variable, in another format, or with more soil layers; everything else stays."""
        path = self.path / "init.nc"
        def write(layers=4, bottom=0):
            with nc.Dataset(path, "w", format="NETCDF3_64BIT_DATA") as data:
                data.file_id = "abc"
                for name, n in (("Time", None), ("nCells", 2), ("nSoilLevels", layers)):
                    data.createDimension(name, n)
                data.createVariable("sst", "f4", ("Time", "nCells"))[0] = [280, 290]
                data.createVariable("dz", "f4", ("Time", "nCells", "nSoilLevels"))[0] = np.full((2, layers), bottom)  # as in every init file of a published reference
                data.createVariable("dzs", "f4", ("Time", "nCells", "nSoilLevels"))[0] = [[0.1, 0.3, 0.6, 1.0][:layers]] * 2
                data.createVariable("zs", "f4", ("Time", "nCells", "nSoilLevels"))[0] = [[0.05, 0.25, 0.7, 1.5][:layers]] * 2
                data.createVariable("tslb", "f4", ("Time", "nCells", "nSoilLevels"))[0] = np.arange(2 * layers).reshape(2, layers)
        def read():
            with nc.Dataset(path) as data:
                return data.data_model, data.file_id, {name: v[:].tolist() for name, v in data.variables.items()}
        write()
        first = read()
        cases.rewrite_init(path, without="sst")
        self.assertEqual(read(), (*first[:2], {name: v for name, v in first[2].items() if name != "sst"}))
        self.assertRaisesRegex(ValueError, "has no sst", cases.rewrite_init, path, without="sst")
        for form, magic in (("NETCDF3_CLASSIC", b"CDF\x01"), ("NETCDF3_64BIT_OFFSET", b"CDF\x02")):
            (self.path / "init.nc.first").unlink(missing_ok=True)
            write()
            cases.rewrite_init(path, form=form)
            self.assertEqual((path.read_bytes()[:4], read()), (magic, (form, *first[1:])))
        write()
        cases.rewrite_init(path, soil=6)
        after = read()[2]
        self.assertEqual((after["sst"], after["tslb"]), (first[2]["sst"], [[[0, 1, 2, 3, 3, 3], [4, 5, 6, 7, 7, 7]]]))
        self.assertTrue(np.allclose(after["dzs"][0][1], [0.1, 0.3, 0.6, 1.0, 0.5, 0.5]) and np.allclose(after["zs"][0][1], [0.05, 0.25, 0.7, 1.5, 2.25, 2.75]))
        self.assertEqual(after["dz"], [[[0] * 6] * 2])
        self.assertRaisesRegex(ValueError, "6 soil layers", cases.rewrite_init, path, soil=8)
        (self.path / "init.nc.first").unlink()
        write(bottom=2)
        self.assertRaisesRegex(ValueError, "dz is not 0", cases.rewrite_init, path, soil=8)
        self.assertEqual([p.name for p in self.path.glob("*.first")], ["init.nc.first"])  # a refused file stays for a look

    def test_change_acted(self):
        """An sst that is there, a lowest soil layer that did not change or is not there, and a dark swdnb are refused."""
        init, start, end = (self.path / f"{name}.nc" for name in ("init", "start", "end"))
        def write(path, **fields):
            with nc.Dataset(path, "w") as data:
                for name, values in fields.items():
                    values = np.asarray(values, "f4")
                    for axis, n in enumerate(values.shape):
                        data.createDimension(f"{name}{axis}", n)
                    data.createVariable(name, "f4", [f"{name}{axis}" for axis in range(values.ndim)])[:] = values
        def check(case, good, message):
            if good:
                cases.validate_change(init, [start, end], end, case)
            else:
                self.assertRaisesRegex(ValueError, message, cases.validate_change, init, [start, end], end, case)
        for sst, good in ([0, 0], True), ([0, 280], False):
            write(start, sst=[sst])
            check("RGNOSST", good, "not 0 at the start")
        write(init, tslb=[[[1, 1, 1, 1, 1]] * 4], landmask=[1, 1, 1, 0])
        same, moved = [1, 1, 1, 1, 1], [2, 2, 2, 2, 2]
        for rows, good, message in (([moved, moved, same, same], True, ""), ([moved, same, same, moved], False, "half of the land"), ([[2, 2, 2, 2, 1]] * 4, False, "half of the land"),
                                    ([[2, 2, 2, 2]] * 4, False, "4 layers"), ([[2, 2, 2, 2, np.nan]] * 4, False, "not finite")):
            write(end, tslb=[rows])
            check("RGSOIL5", good, message)
        write(start, swdnb=[[0, 0]])
        for light, good in ([0, 5], True), ([0, 0], False):
            write(end, swdnb=[light])
            check("RGOVSW", good, "0 everywhere")
        write(init, tslb=[[[1] * 8] * 4], landmask=[1, 1, 1, 0])  # MPAS's four layers and the lowest one must change, the three between may stay
        for row, good in ([2, 2, 2, 2, 1, 1, 1, 2], True), ([2, 2, 2, 1, 2, 2, 2, 2], False), ([1, 2, 2, 2, 2, 2, 2, 2], False), ([2, 2, 2, 2, 2, 2, 2, 1], False):
            write(end, tslb=[[row] * 4])
            for case in "RGSOIL8", "RGCPSOIL8":
                check(case, good, "four soil layers or the lowest one")

    def test_outside_sets(self):
        """ci/rgone: the options of &damping are in that group, once and in every run of the case; the others in &nhyd_model."""
        inputs = (CI / "inputs.sh").read_text()
        base = (CI / "rg" / "namelist.atmosphere").read_text()
        for case in (*cases.DAMPING_CASES, "RGPDF", "MWRK3", "SCRK3", "RGLRK3", "SCMPT", "SCBUK", "SCTKESP", "RGLESV"):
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
        self.assertEqual(dict(cases.DYN_CASES["RGLESV"]), {"config_les_model": "'3d_smagorinsky'", "config_les_surface": "'varying'", "config_mix_scalars": "true"})
        self.assertEqual(cases.LES_CASES["SCTKESP"], cases.LES_CASES["SCTKE"])
        self.assertEqual({key: value for key, value, _ in cases.IDEAL_PHYSICS["SCTKESP"]}, {"config_split_dynamics_transport": "true", "config_dynamics_split_steps": "3"})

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
            if case in cases.ONE_RUNS or case in cases.WEATHER_CASES:  # test_run_cases, test_weather_cases
                continue
            if case in cases.SET_FORMS:
                continue
            self.assertEqual(cases.RG_MET_NAMES[case], f"FILE:{start[:13]}")
            if case == "RGSEP8":  # a base alone: a day whose month and day have one digit
                self.assertEqual(start, "2026-09-08_00:00:00")
                continue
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
                cases.RG_MET[0], cases.UGWP_NGW_FILE, cases.GOCART_FILE, cases.OFF_STATIC, cases.make_mesh.CUT_ARCHIVES[0]}:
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
        self.assertIn("RGL90", lbc)
        four = self.path / "four.part"  # the blocks of a restart run for the mesh of four cells
        four.write_text("0\n1\n2\n3\n")
        again = {case: (*row[:3], row[3] and str(four)) for case, row in cases.RESTART_BLOCKS.items()}
        order = {}
        phases = failed = 0
        with mock.patch.multiple(cases.make_mesh, make_mesh=fine, rotate_mesh=lambda *_: None), mock.patch.multiple(
                cases, RESTART_BLOCKS=again, cut_region=stand_in, graph_partition=blocks, one_cell_block=lambda _: "0\n1\n", rg_partition=even, extract_geog=lambda _: None, icosahedron=lambda *_: None):
            for case in sorted(lbc):
                archive, name = cases.CASES[case][1:]
                base = cases.PARALLEL_CASES.get(base := cases.STREAMS_CASES.get(case, case), (base,))[0]
                with tarfile.open(downloads / archive, "w:gz", compresslevel=1) as out:
                    out.add(mesh, cases.tiny_source(case) if case in cases.TINY_CASES else name)
                    out.add(mesh, cases.RG_PACKAGES[base][1])
                trial = self.path / "trial"
                with self.subTest(case):
                    if case in cases.SINGLE_ONLY and cases.FLAVOUR != "single" or case in cases.THREE_STEPS and cases.FLAVOUR != "double":
                        continue
                    cases.prepare(case, downloads, build, trial)
                    phases += 1
                    if case in cases.TINY_CASES:
                        order[case] = json.loads((trial / "plan.json").read_text())["phases"]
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
        self.assertEqual(order, {"RGL90": ["operators", "init", "lbc", "forecast"]})  # the init reads what the operators phase makes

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

    def test_dropped_states(self):
        """drop_states deletes a state that is not kept only when the second one after it is there; after_phase then accepts the rest, but not a lost file."""
        plan = {"case": "RG40", "bisection_template": cases.BISECTION_TEMPLATE, "state_steps": list(cases.OFF_STATES), "forecast_steps": 12, "dt_seconds": 240}
        run = self.path / "forecast"
        run.mkdir()
        (run / "namelist.atmosphere").write_text(f"    config_start_time = '{cases.stamp_of(START)}'\n")
        name = lambda n: cases.expand(cases.BISECTION_TEMPLATE, START + timedelta(seconds=240 * n))
        self.assertEqual(cases.DROP_STATES, ("RG40", "RGCPL30", *cases.THREE_STEPS))
        (self.path / "plan.json").write_text(json.dumps({**plan, "case": "RG384"}))
        for n in range(3):
            (run / name(n)).write_bytes(b"")
        cases.drop_states(self.path, "forecast")
        self.assertEqual(len(list(run.glob("*.nc"))), 3)  # another case keeps them until after_phase
        for n in range(3):
            (run / name(n)).unlink()
        (self.path / "plan.json").write_text(json.dumps(plan))
        for n in range(13):
            (run / name(n)).write_bytes(b"")
            cases.drop_states(self.path, "forecast")
            kept = {*(k for k in cases.OFF_STATES if k <= n), n, max(n - 1, 0)}
            self.assertEqual(sorted(p.name for p in run.glob("*.nc")), [name(k) for k in sorted(kept)], n)
        (run / name(10)).unlink()
        with self.assertRaisesRegex(ValueError, "steps 0 to 12"):
            cases.after_phase(self.path, "forecast")
        (run / name(10)).write_bytes(b"")
        cases.after_phase(self.path, "forecast")
        self.assertEqual(sorted(p.name for p in run.glob("*.nc")), [name(n) for n in cases.OFF_STATES])

    def test_one_cell_block(self):
        """The cell that rank 1 owns is an interior one, the first of some of its edges and the second of others."""
        with nc.Dataset(self.path / "m.nc", "w") as data:
            data.createDimension("nCells", 5)
            data.createDimension("nEdges", 6)
            data.createDimension("TWO", 2)
            data.createVariable("bdyMaskCell", "i4", ("nCells",))[:] = [0, 7, 0, 0, 0]
            data.createVariable("cellsOnEdge", "i4", ("nEdges", "TWO"))[:] = [[1, 2], [1, 3], [2, 4], [3, 0], [4, 5], [4, 3]]
        self.assertEqual(cases.one_cell_block(self.path / "m.nc"), "0\n0\n0\n1\n0\n")  # 1 and 3 are on one side only, 2 is in the boundary zone
        self.assertEqual(set(cases.ONE_CELL_BLOCKS), {case for case, sizes in cases.SIZED_PARTITIONS.items() if sizes == (74553, 1)})

    def test_io_tasks(self):
        """The cases of ci/rgpio: names, MPAS's rules for the derived values, and the log and attributes that validate_forms reads."""
        self.assertEqual([cases.io_tasks(*x) for x in ((0, 1, 4), (0, 3, 4), (2, 0, 8), (4, 0, 4), (2, 3, 8), (0, 3, 8))],
                         [(4, 1), (1, 3), (2, 4), (4, 1), (2, 3), (2, 3)])
        for wrong in ((0, 0, 4), (5, 1, 4), (0, 5, 4), (2, 3, 4), (5, 0, 4), (-1, 1, 4)):
            with self.assertRaises(ValueError):
                cases.io_tasks(*wrong)
        self.assertEqual(len(cases.IO_TASK_CASES), 53)
        table = (CI / "rgpio" / "README.md").read_text()
        for case, (base, tasks, stride) in cases.IO_TASK_CASES.items():
            ranks = cases.PARALLEL_CASES[base][1]
            self.assertTrue(case.endswith(f"PIO{tasks}S{stride}P{ranks}"), case)
            cases.io_tasks(tasks, stride, ranks)
            self.assertRegex(table, rf"(?m)^\| {ranks} \| {base} \| [^\n]*\b{tasks}/{stride}\b")
            self.assertEqual(cases.SWAP_GIB.get(case), cases.SWAP_GIB.get(base), case)
            self.assertFalse(case in cases.ONE_TRIAL_CASES or case in cases.DISK_GIB, case)
        case = "RGPIO2S0P8"
        (self.path / "package").mkdir()
        nml = f"    config_start_time = '{cases.stamp_of(START)}'\n"
        (self.path / "package" / "namelist.atmosphere").write_text(nml)
        (self.path / "plan.json").write_text(json.dumps({"case": case, "dt_seconds": 600, "mpi_ranks": 8}))
        log = "     I/O task count  = 2\n     I/O task stride = {}\n"
        for phase, steps in (("forecast", (0, 6, 12)), ("restart", (12,))):
            (self.path / phase).mkdir()
            (self.path / phase / "log.atmosphere.0000.out").write_text(log.format(4))
            for n in steps:
                moment = START + timedelta(seconds=600 * n)
                path = self.path / phase / f"history.{cases.stamp_of(moment).replace(':', '.')}.nc"
                write(path, [moment], ("u",))
                with nc.Dataset(path, "a") as data:
                    data.config_pio_num_iotasks, data.config_pio_stride = np.int32(2), np.int32(0)
        cases.validate_forms(self.path)
        (self.path / "restart" / "log.atmosphere.0000.out").write_text(log.format(1))
        with self.assertRaisesRegex(ValueError, "restart: MPAS has I/O tasks and stride"):
            cases.validate_forms(self.path)

    def test_kept_states_year_0(self):
        """The same for a case that starts in year 0, over the end of a day."""
        plan = {"bisection_template": cases.BISECTION_TEMPLATE, "state_steps": [1, 2], "forecast_steps": 3, "dt_seconds": 43200}
        (self.path / "plan.json").write_text(json.dumps(plan))
        run = self.path / "forecast"
        run.mkdir()
        (run / "namelist.atmosphere").write_text("    config_start_time = '0000-01-01_00:00:00'\n")
        names = [f"step.0000-01-{day}.00.00.nc" for day in ("01_00", "01_12", "02_00", "02_12")]
        for name in names:
            (run / name).write_bytes(b"")
        cases.after_phase(self.path, "forecast")
        self.assertEqual(sorted(p.name for p in run.glob("*.nc")), names[1:3])

    def test_convection_evidence(self):
        """rucuten_Edge and the convective rain as each scheme leaves them; the scheme comes from the suite or from its own option."""
        run = self.path / cases.STREAMS_PHASE
        run.mkdir()
        def check(suite, own, edges, rain):
            (run / "namelist.atmosphere").write_text(f"    config_physics_suite = '{suite}'\n" + (f"    config_convection_scheme = '{own}'\n" if own else ""))
            for name, field, values in (("pool", "rucuten_Edge", edges), ("fin", "rainc", rain)):
                with nc.Dataset(run / f"{name}.x.nc", "w") as data:
                    data.createDimension("Time", None)
                    data.createDimension("n", 2)
                    data.createVariable(field if values else "other", "f4", ("Time", "n"))[:] = [[0, x] for x in values or [1]]
            cases.check_convection(self.path, "RGPOK")
        low, high = "mesoscale_reference", "convection_permitting"
        for good in ((low, None, [0, 1, 1], [1]), (low, "suite", [0, -1, 1], [1]), (low, "cu_kain_fritsch", [0, 0, 0], [1]), (high, None, [0, 0, 0], [1]), (low, "off", [0, 0, 0], None)):
            check(*good)
        for bad, message in (((low, None, [0, 1, 0], [1]), "as cu_ntiedtke"), ((low, None, [1, 1, 1], [1]), "as cu_ntiedtke"), ((low, "cu_kain_fritsch", [0, 1, 0], [1]), "as cu_kain"),
                             ((low, "cu_kain_fritsch", [0, 0, 0], [0]), "0 cells"), ((high, "off", [0, 0, 0], [0]), "rainc is there"), ((low, "off", [0, 1, 1], None), "as off"), ((low, None, None, [1]), "no rucuten_Edge"), ((low, None, [0, 1], None), "no rainc")):
            with self.assertRaisesRegex(ValueError, message):
                check(*bad)

    def test_rank0_kept(self):
        """The first state of RGTHAIP4 and RGTHAWP4: a rank that decided by itself is refused, whichever aerosol it got wrong."""
        for name in ("package", "init", "steps"):
            (self.path / name).mkdir()
        (self.path / "package" / "part").write_text("0\n1\n2\n")
        plan = {"case": "RGTHAIP4", "base_case": "RGTHAI", "partition_file": "part", "init_file": "i.nc", "bisection_template": cases.BISECTION_TEMPLATE}
        def write_cells(path, **fields):
            with nc.Dataset(path, "w") as data:
                for name, n in (("Time", None), ("nCells", 3), ("nVertLevels", 2)):
                    data.createDimension(name, n)
                for name, values in fields.items():
                    data.createVariable(name, "f4", ("Time", "nCells", "nVertLevels"))[0] = np.array(values)[:, None]
        write_cells(self.path / "init" / "i.nc", nifa=[5, 0, 0], nwfa=[0, 0, 0])
        step = self.path / "steps" / cases.expand(cases.BISECTION_TEMPLATE, START)
        for nifa, nwfa, message in (([5, 0, 0], [1, 2, 3], None), ([5, 0, 7], [1, 2, 3], "rank 2 did not keep"), ([6, 0, 0], [1, 2, 3], "rank 0 did not keep"), ([5, 0, 0], [1, 0, 3], "rank 1 has no profile")):
            write_cells(step, nifa=nifa, nwfa=nwfa)
            if message:
                self.assertRaisesRegex(ValueError, message, cases.check_rank0, self.path, plan)
            else:
                cases.check_rank0(self.path, plan)

    def test_restart_blocks(self):
        """ci/rgranks: ranks and blocks of each run; a run with the blocks or the ranks of another is refused."""
        inputs = (CI / "inputs.sh").read_text()
        for case, (base, before, after, file) in cases.RESTART_BLOCKS.items():
            self.assertRegex(inputs, rf"[ |]{case}[|)]")
            (_, dt, first), (long, _) = cases.RESTART_STEPS[base], cases.LONG_CASES[base]
            steps = 36 if "SST" in case else 12
            self.assertEqual((long, cases.FORECAST_RESTART_SECONDS[base] + cases.RESTART_CASES[base][0]), (steps * dt, steps * dt), case)
            self.assertEqual(cases.PARALLEL_CASES[case], (base, before if before > 1 else after))
            self.assertEqual(first, 30 if "SST" in case else 6 if "MET" in case or (dt == 720 and "RGL" not in case) else 5, case)
            self.assertEqual(bool(first * dt % 1800), "SST" not in case and base != "RGLR5", case)
            self.assertTrue(before != after or file, case)
            if file:
                blocks = (CI / "rgranks" / file).read_text().split()
                cells = 3621 if base == "RGLR5" else 10242
                self.assertEqual((len(blocks), sorted(set(blocks))), (cells, [str(n) for n in range(after)]))
                if file.endswith(".moved"):  # the remainders by 4 of rg_partition's blocks
                    self.assertEqual({blocks.count(str(n)) % 4 for n in range(after)}, {(cells + r) // after % 4 for r in (0, after - 1)}, case)
        sets = [case for case, row in cases.RESTART_BLOCKS.items() if cases.RESTART_STEPS[row[0]][0] in cases.RESTART_SETS]
        self.assertEqual((len(sets), len(cases.RESTART_SETS)), (36, 18))
        for case in sets:
            base = cases.RESTART_BLOCKS[case][0]
            own, dt, _ = cases.RESTART_STEPS[base]
            package = (CI / cases.RG_PACKAGES[own][0] / "namelist.atmosphere").read_text()
            self.assertEqual(float(cases.nml_value(package, "config_dt")), dt, case)  # the set's own step
            self.assertEqual(cases.PARALLEL_CASES[own + "P4"], (own, 4))
            for table in ("CAM_CASES", "IAU_CASES", "OML_CASES", "GOCART_CASES", "SFC_CASES", "CP_CASES", "THOMPSON_CASES", "OPTION_CASES", "SURFACE_CASES", "SWITCH_CASES",
                          "CADENCE_CASES", "NOAHMP_CASES", "MYNN_CASES", "DYN_CASES", "UGWP_CASES", "SOUNDING_CASES"):
                self.assertEqual(base in getattr(cases, table), own in getattr(cases, table), (case, table))
        self.assertEqual(cases.NCA_CASES["RGKFR6"], 3600)
        for case in ("RGLS600", "RGLS360", "RGCPLS600", "RGCPLS360"):
            _, dt, first = cases.RESTART_STEPS[case]
            self.assertTrue(first * dt % 1800 and case in cases.LBC_SIX_HOURS and len(cases.LBC_CASES[case][1]) == 2, case)
            self.assertEqual(case in cases.CP_CASES, "CP" in case)
        for phase in ("package", "forecast", cases.RESTART_PHASE):
            (self.path / phase).mkdir()
        for name in ("g.graph.info.part.4", "g.graph.info.part.2"):
            (self.path / "package" / name).write_text("0\n")
        link, log = self.path / cases.RESTART_PHASE / "g.graph.info.part.2", self.path / cases.RESTART_PHASE / "log.atmosphere.0000.out"
        line = "Beginning MPAS-atmosphere Output Log File for task       0 of {:7}\n"
        (self.path / "forecast" / "log.atmosphere.0000.out").write_text(line.format(1))
        plan = {"case": "T", "phase_ranks": {"forecast": 1, cases.RESTART_PHASE: 2}, "partition_file": "g.graph.info.part.4", "restart_partition_file": "g.graph.info.part.2"}
        (self.path / "plan.json").write_text(json.dumps(plan))
        self.assertEqual([ref.plan_ranks(self.path, phase) for phase in plan["phase_ranks"]], [1, 2])
        log.write_text(line.format(2))
        self.assertRaisesRegex(ValueError, "2 ranks, but the blocks", cases.check_blocks, self.path, plan)
        link.symlink_to("../package/g.graph.info.part.4")
        self.assertRaisesRegex(ValueError, "2 ranks, but the blocks", cases.check_blocks, self.path, plan)
        link.unlink()
        link.symlink_to("../package/g.graph.info.part.2")
        cases.check_blocks(self.path, plan)
        log.write_text(line.format(4))
        self.assertRaisesRegex(ValueError, "not 2", cases.check_blocks, self.path, plan)
        log.write_text(line.format(2))
        (self.path / "forecast" / "g.graph.info.part.4").symlink_to("../package/g.graph.info.part.4")
        self.assertRaisesRegex(ValueError, "forecast: 1 ranks", cases.check_blocks, self.path, plan)

    def test_aux_field(self):
        """RGRAUX: the checkpoint gets the field, and an output that has it is refused. RGSTRSTAMP: the output counts as NetCDF, a text file of its name does not."""
        for phase in ("forecast", cases.RESTART_PHASE):
            (self.path / phase).mkdir()
        moments = [START + timedelta(seconds=600 * n) for n in range(0, 19, 6)]
        names = [f"{{}}.{cases.expand(cases.STAMP, m)}.nc" for m in moments]
        plan = {"case": "RGRAUX", "dt_seconds": 600, "input_restart": names[1].format("restart")}
        (self.path / "plan.json").write_text(json.dumps(plan))
        (self.path / "package").mkdir()
        (self.path / "package" / "namelist.atmosphere").write_text(f"    config_start_time = '{cases.stamp_of(START)}'\n")
        write(self.path / "forecast" / plan["input_restart"], [moments[1]], ["theta"])
        for n in (0, 1, 2):
            write(self.path / "forecast" / names[n].format("history"), [moments[n]], ["theta"])
        cases.stage_forms(self.path, cases.RESTART_PHASE)
        run = self.path / cases.RESTART_PHASE
        for n in (2, 3):
            write(run / names[n].format("history"), [moments[n]], ["theta"])
        self.assertRaisesRegex(ValueError, "wrote no checkpoint", cases.validate_forms, self.path)
        write(run / names[2].format("restart"), [moments[2]], ["theta"])
        cases.validate_forms(self.path)
        write(run / names[3].format("restart"), [moments[3]], ["theta", "soilcomp"])
        self.assertRaisesRegex(ValueError, "has soilcomp", cases.validate_forms, self.path)
        # every field whose package is off
        fields = cases.package_fields()
        self.assertEqual((len(fields), len({name for name, *_ in fields})), (203, 203))
        (run / names[3].format("restart")).unlink()
        plan["case"] = "RGRAUXF"
        (self.path / "plan.json").write_text(json.dumps(plan))
        with mock.patch.dict(cases.AUX_DIMS, nVertLevels=3, nSoilLevels=4):
            cases.stage_forms(self.path, cases.RESTART_PHASE)
        cases.validate_forms(self.path)
        write(run / names[3].format("restart"), [moments[3]], ["theta", "nwfa"])
        self.assertRaisesRegex(ValueError, r"has \['nwfa'\]", cases.validate_forms, self.path)
        stamp = self.path / "restart_timestamp"
        stamp.write_text("2026-10-12_01:00:00\n")
        self.assertEqual(ref.nc_same.is_netcdf(stamp), False)
        self.assertNotIn("restart_timestamp", ref.outputs(self.path))
        stamp.unlink()
        write(stamp, [START], ["theta"])
        self.assertTrue(ref.nc_same.is_netcdf(stamp))
        self.assertIn("restart_timestamp", ref.outputs(self.path))

    def test_between_meshes(self):
        """4002 and 10243 cells: closed, of even shape, and the case's set-up; 2562 cells are NCAR's own, not cut again."""
        sys.path.insert(0, str(CI / "rg12"))
        import icosahedron

        g = (1 + 5 ** 0.5) / 2
        corners = icosahedron.unit(np.array([p for a in (1, -1) for b in (g, -g) for p in ((0, a, b), (a, b, 0), (b, 0, a))], "f8"))
        self.assertEqual({case: row[1:] for case, row in cases.BETWEEN_MESHES.items()},
                         {"RG384": (4002, 600, 384000), "RG40": (368642, 240, 40000), "RG40S3": (368642, 240, 40000), "RGL90": (72252, 540, 90000), "RGCP160D11": (23042, 660, 160000), "RGN10243": (10243, 480, 240000)})
        for case, (_, cells, dt, length) in cases.BETWEEN_MESHES.items():
            self.assertEqual((cases.MESH_CASES[case], cases.TINY_CASES[case], cases.LONG_CASES[case]), ((f"x1.{cells}", f"{dt}.0", f"{length}.0"), cells, ((3 if case in cases.THREE_STEPS else 12) * dt,) * 2))
            self.assertEqual((cases.tiny_source(case), case in cases.TWELVE_STEPS, case in cases.INTERVAL_CASES), ("x1.10242.static.nc", True, False))
        self.assertRaisesRegex(ValueError, "other corners", icosahedron.one_more, corners)
        rows = [line.split() for line in (CI / "rg12" / "x1.10243.points").read_text().splitlines()]
        self.assertEqual(([int(row[0]) for row in rows[:12]], len(rows)), (list(range(12)), 295))
        corners = np.array([[float(x) for x in row[1:]] for row in rows[:12]])
        sizes = {"nCells": 12, "nEdges": 30, "nVertices": 20, "maxEdges": 5, "maxEdges2": 10, "TWO": 2, "vertexDegree": 3}
        source, out = self.path / "source.nc", self.path / "grid.nc"
        with nc.Dataset(source, "w") as data:
            for name, size in sizes.items():
                data.createDimension(name, size)
            for name, value in icosahedron.build(corners).items():
                dims = tuple("TWO" if name.endswith("OnEdge") and size == 2 else next(d for d, n in sizes.items() if n == size and d != "TWO") for size in np.shape(value))
                data.createVariable(name, "f8", dims)[...] = value
        for cells, degrees, least in (4002, [0] * 5 + [12, 3990], 0.35), (10243, [0] * 5 + [15, 10225, 3], 0.26):
            out.unlink(missing_ok=True)
            icosahedron.write_grid(source, out, cells)
            with nc.Dataset(out) as data:
                self.assertEqual((np.bincount(data["nEdgesOnCell"][:]).tolist(), len(data.dimensions["nEdges"])), (degrees, 3 * cells - 6))
                self.assertGreater((data["dvEdge"][:] / data["dcEdge"][:]).min(), least)
                self.assertAlmostEqual(data["areaCell"][:].sum(), 4 * np.pi, 9)
        out.unlink()
        self.assertRaises(ValueError, icosahedron.write_grid, source, out, 2562)  # NCAR's own cells, which this source lacks

    def test_hull_slab(self):
        """The triangles are those with no point beyond them, also where the points are so uneven that the slab does not hold a point's neighbours."""
        sys.path.insert(0, str(CI / "rg12"))
        import icosahedron

        g = (1 + 5 ** 0.5) / 2
        corners = icosahedron.unit(np.array([p for a in (1, -1) for b in (g, -g) for p in ((0, a, b), (a, b, 0), (b, 0, a))], "f8"))
        for factor in 1, 8:
            points = icosahedron.stretch(icosahedron.cut(corners, 14), factor)[0]
            dots = np.sort(points @ points.T, axis=1)[:, -61]
            self.assertEqual((2 - 2 * dots.min()) ** 0.5 > 64 / len(points) ** 0.5, factor == 8)  # a 60th neighbour further off than the slab reaches
            found = icosahedron.hull(points)
            self.assertEqual(len(found), 2 * len(points) - 4)
            self.assertEqual(icosahedron.hull(points, 0.1), found)  # a slab too thin for most points
            for a, b, c in found:
                side = (points - points[a]) @ np.cross(points[b] - points[a], points[c] - points[a])
                side[[a, b, c]] = 0
                self.assertTrue((side <= 0).all() or (side >= 0).all())

    def test_weather_cases(self):
        table = {case: (cases.START_CASES[case], cases.met_name(case), cases.RG_RELEASES[case]) for case in cases.WEATHER_CASES}
        storm, winter = ("2023-09-10_12:00:00", "FILE:2023-09-10_12", "rg-gfs-20230910T12.wps"), ("2025-01-25_00:00:00", "FILE:2025-01-25_00", "rg-gfs-20250125T00.wps")
        self.assertEqual(table, {"RG60STM": storm, "RGL60STM": storm, "RG60WIN": winter, "RGL60WINR": winter})
        self.assertEqual(cases.LBC_CASES["RGL60STM"], (21600, (storm[:0:-1], ("rg-gfs-20230910T18.wps", "FILE:2023-09-10_18"))))
        self.assertEqual(cases.LBC_CASES["RGL60WINR"], (21600, (winter[:0:-1], ("rg-gfs-20250125T06.wps", "FILE:2025-01-25_06"))))
        self.assertEqual((cases.LONG_CASES["RGL60WINR"], cases.FORECAST_RESTART_SECONDS["RGL60WINR"], cases.RESTART_CASES["RGL60WINR"]), ((4320, 4320), 2160, (2160,) * 3))
        for case, dt in {"RG60STM": 360, "RG60WIN": 360, "RGL60STM": 360, "RGCPL30": 180, "RGL90": 540}.items():
            self.assertEqual((cases.LONG_CASES[case], case in cases.CP_CASES, case in cases.THOMPSON_CASES), ((12 * dt,) * 2, "CP" in case, "CP" in case), case)
            self.assertTrue(case in cases.TWELVE_STEPS and case not in cases.RESTART_CASES, case)
        self.assertEqual(cases.REGION_CASES["RGCPL30"], cases.REGION_CASES["RGL30"])
        for case, base in cases.THREE_STEPS.items():  # the same set-up, 3 steps, no restart run
            dt = {"RGCPL30S3": 180, "RG40S3": 240}[case]
            self.assertEqual((cases.LONG_CASES[case], cases.FORECAST_RESTART_SECONDS[case], case in cases.RESTART_CASES), ((3 * dt,) * 2, 3 * dt, False), case)
            for table in (cases.CASES, cases.RG_PACKAGES, cases.SWAP_GIB, cases.DISK_GIB, cases.REGION_CASES, cases.REGION_DT, cases.LBC_CASES, cases.MESH_CASES):
                self.assertEqual(table.get(case), table.get(base), case)
            for table in (cases.RG_CASES, cases.CP_CASES, cases.THOMPSON_CASES, cases.ONE_TRIAL_CASES, cases.DROP_STATES):
                self.assertEqual(case in table, base in table, case)
        for case, row in cases.REGION_CASES.items():  # every cut is pinned but the one whose global mesh the job makes
            self.assertEqual([bool(re.fullmatch("[0-9a-f]{64}", str(digest))) for digest in row[2:]], [case != "RGL90"] * 2, case)
        init, first, last = (self.path / f"{name}.nc" for name in ("init", "first", "last"))
        places = np.radians([(32.0, 21.5), (21.75, -61.0), (0.0, 100.0)])

        def write(rain, cold=250.0, ice=1.0, land=1):
            for path in (init, first, last):
                path.unlink(missing_ok=True)
                with nc.Dataset(path, "w") as data:
                    data.createDimension("Time", 1)
                    data.createDimension("nCells", 3)
                    for name, value in (("latCell", places[:, 0]), ("lonCell", places[:, 1] % (2 * np.pi)), ("landmask", [land, 0, 1])):
                        data.createVariable(name, "f8", ("nCells",))[:] = value
                    for name, value in (("rainc", rain if path == last else [0] * 3), ("rainnc", [1] * 3), ("skintemp", [cold, 280, 280]), ("snow", [1, 0, 0]),
                                        ("xice", [0, ice, 0]), ("qi", [1e-5, 0, 0]), ("qs", [1e-5, 0, 0])):
                        data.createVariable(name, "f8", ("Time", "nCells"))[0] = value

        write([1, 1, 0])
        cases.validate_weather(init, [first, last], [], "RG60STM")
        for rain, storm in ([0, 1, 1], "Daniel"), ([1, 0, 1], "Lee"):
            write(rain)
            self.assertRaisesRegex(ValueError, f"no rain at {storm}", cases.validate_weather, init, [first, last], [], "RGL60STM")
        write([0] * 3, 240.0)
        cases.validate_weather(init, [first, last], [last], "RG60WIN")
        end = self.path / "end.nc"  # of the restarted run: each of the five alone gone at the end
        for name, value in ("skintemp", 280), ("snow", 0), ("xice", 0), ("qi", 0), ("qs", 0):
            shutil.copyfile(last, end)
            with nc.Dataset(end, "a") as data:
                data[name][:] = value
            for ends in [end], [last, end]:
                self.assertRaisesRegex(ValueError, "end.nc: not the cold day", cases.validate_weather, init, [first, last], ends, "RGL60WINR")
        for name, value in ("skintemp", 280), ("snow", 0), ("xice", 0):  # and each of the three gone at the start only
            write([0] * 3, 240.0)
            with nc.Dataset(init, "a") as data:
                data[name][:] = value
            self.assertRaisesRegex(ValueError, "init.nc: not the cold day", cases.validate_weather, init, [first, last], [last], "RG60WIN")
        for change in (250.0,), (240.0, 0.0), (240.0, 1.0, 0):
            write([0] * 3, *change)
            self.assertRaisesRegex(ValueError, "not the cold day", cases.validate_weather, init, [first, last], [last], "RGL60WINR")

    def test_kit_docker_is_pinned(self):
        """The kit's Docker programs run as root on the rented machine: another file than the pinned one stops the kit."""
        text = (CI / "large" / "kit.sh").read_text()
        self.assertIn("\nset -euo pipefail\n", text)
        lines = text.splitlines()
        at, = (i for i, line in enumerate(lines) if "download.docker.com" in line and line.startswith("curl "))
        self.assertRegex(lines[at + 1], r'^echo "[0-9a-f]{64}  \$out/docker-static\.tgz" \| sha256sum --strict -c -$')
        tool = self.path / "bin"
        tool.mkdir()
        (tool / "curl").write_text('#!/bin/bash\nwhile [[ $1 != -o ]]; do shift; done\nprintf other > "$2"\n')
        (tool / "curl").chmod(0o755)
        script = "\n".join(["set -euo pipefail", 'out=$1', *lines[at:at + 2], "echo went on"])
        made = subprocess.run(["bash", "-c", script, "kit", str(self.path)], capture_output=True, text=True,
                              env={**os.environ, "PATH": f"{tool}:{os.environ['PATH']}"})
        self.assertEqual((self.path / "docker-static.tgz").read_text(), "other")
        self.assertNotEqual(made.returncode, 0)
        self.assertNotIn("went on", made.stdout)

    def test_cut_made(self):
        """The tool of the package cuts the mesh the job made; another number of cells is refused, and the global file and the tool go."""
        tool = self.path / "MPAS-Limited-Area" / "create_region"
        tool.parent.mkdir()
        package = self.path / "package"
        package.mkdir()
        for cells in (20018, 20003):
            tool.write_text(f"import sys\nimport netCDF4 as nc\nassert 'radius: 6421000.0' in open(sys.argv[1]).read()\nassert open(sys.argv[2]).read() == 'mesh'\n"
                            f"nc.Dataset('rgl90.static.nc', 'w').createDimension('nCells', {cells})\nopen('rgl90.graph.info', 'w').write('g')\n")
            with tarfile.open(package / cases.REGION_TOOL, "w:gz") as out:
                out.add(tool.parent, tool.parent.name)
            (package / "x1.72252.static.nc").write_text("mesh")
            if cells == 20018:
                cases.cut_made(package, "RGL90")
                self.assertEqual(sorted(p.name for p in package.iterdir()), ["rgl90.graph.info", "rgl90.static.nc"])
            else:
                self.assertRaisesRegex(ValueError, "20003 cells", cases.cut_made, package, "RGL90")

    def test_scale_columns(self):
        """RGLW14: columns in balance stay so, the two ends get 1 and 4 added layers, and a target out of reach is refused."""
        self.assertEqual(cases.added_layers([1, 599, 601, 999, 1001, 1399, 1401, 1799, 1801]).tolist(), [1, 1, 2, 2, 3, 3, 4, 4, 5])
        path, cells, levels = self.path / "init.nc", 400, 60
        zgrid = np.linspace(0, 30000, levels + 1)
        z = 0.5 * (zgrid[1:] + zgrid[:-1])
        side = np.linspace(-1, 1, cells)
        temperature = 225 + 10 * side[:, None] + 30 * np.exp(-z / 5000)
        qv = 0.01 * np.exp(-z / 2500) * np.ones((cells, 1))
        virtual = temperature * (1 + cases.RV / cases.RD * qv) / (1 + qv)
        pressure = np.empty((cells, levels))
        pressure[:, 0] = 98000
        for k in range(1, levels):  # the discrete balance: p difference = g * dz * the mean total density
            a, b = (0.5 * cases.GRAVITY * (z[k] - z[k - 1]) / cases.RD / virtual[:, n] for n in (k - 1, k))
            pressure[:, k] = pressure[:, k - 1] * (1 - a) / (1 + b)
        rho = pressure / (cases.RD * virtual) / (1 + qv)
        theta = temperature * (1e5 / pressure) ** (cases.RD / cases.CP)
        again, warm = cases.column_state(theta, rho, qv)
        self.assertTrue(np.allclose(again, pressure, rtol=1e-12) and np.allclose(warm, temperature, rtol=1e-12))
        def make():
            path.unlink(missing_ok=True)
            with nc.Dataset(path, "w") as data:
                for name, n in (("Time", None), ("nCells", cells), ("nVertLevels", levels), ("nVertLevelsP1", levels + 1)):
                    data.createDimension(name, n)
                data.createVariable("zgrid", "f8", ("nCells", "nVertLevelsP1"))[:] = np.tile(zgrid, (cells, 1))
                data.createVariable("latCell", "f8", ("nCells",))[:] = np.arcsin(side)
                data.createVariable("surface_pressure", "f8", ("Time", "nCells"))[0] = 1e5
                for name, value in (("theta", theta), ("rho", rho), ("qv", qv)):
                    data.createVariable(name, "f8", ("Time", "nCells", "nVertLevels"))[0] = value
        make()
        cases.scale_columns(path, (590.0, 1410.0))
        with nc.Dataset(path) as data:
            held = {name: np.asarray(data[name][0]) for name in ("theta", "rho", "qv", "surface_pressure")}
        after, warm = cases.column_state(held["theta"], held["rho"], held["qv"])
        factor = held["surface_pressure"][:, None] / 1e5
        self.assertTrue(np.allclose(after, factor * pressure, rtol=1e-9) and np.allclose(warm, temperature, rtol=0.01))
        self.assertTrue(np.allclose(held["qv"] * np.maximum(factor, 1), qv, rtol=1e-12))
        top = cases.top_pressure(after, np.tile(zgrid, (cells, 1)))
        self.assertTrue(4 <= (top < 591).sum() <= 6 and 4 <= (top > 1409).sum() <= 6, (top.min(), top.max()))
        make()
        self.assertRaisesRegex(ValueError, "no factor", cases.scale_columns, path, (1.0, 14100.0))
        self.assertRaisesRegex(ValueError, "no cell with 1", cases.scale_columns, path, (700.0, 1410.0))
        for name, tops, good in ("a", (590, 1410), True), ("b", (610, 1410), False), ("c", (590, 1390), False):
            with nc.Dataset(self.path / name, "w") as data:
                data.createDimension("Time", 1)
                data.createDimension("nCells", 2)
                data.createVariable("plrad", "f8", ("Time", "nCells"))[:] = [tops]
            if good:
                cases.validate_change(path, [path, self.path / name], path, "RGLW14")
            else:
                self.assertRaisesRegex(ValueError, "no cell with 1", cases.validate_change, path, [path, self.path / name], path, "RGLW14")
        # 4 layers in the first hour alone, as MPAS leaves them, are enough
        cases.validate_change(path, [path, *(self.path / n for n in ("b", "c"))], path, "RGLW14")

    def test_pool_cases(self):
        """validate_streams takes the cases with ci/rgpop4's streams by the table, not by their names, and a restart run by its own length."""
        plan, dt = {"case": "RGCPPOK", "dt_seconds": 720, "steps_per_run": 12}, 720
        for phase, begin, steps in ((cases.STREAMS_PHASE, START, 12), (cases.RESTART_PHASE, START + timedelta(seconds=7 * dt), 5)):
            run = self.path / phase
            run.mkdir()
            text = "".join(f'<stream name="{n}" type="output" filename_template="{n}.{cases.STAMP}.nc" {one} output_interval="{every}"><var name="{field}"/></stream>'
                           for n, one, every, field in (("pool", 'filename_interval="none"', cases.duration(4 * dt), "rucuten_Edge"), ("fin", "", "final_only", "rainc")))
            (run / "streams.atmosphere").write_text(f"<streams>{text}</streams>")
            (run / "namelist.atmosphere").write_text(f"    config_start_time = '{cases.stamp_of(begin)}'\n    config_physics_suite = 'convection_permitting'\n")
            write(run / cases.expand(f"pool.{cases.STAMP}.nc", begin), [begin + timedelta(seconds=n * dt) for n in range(0, steps + 1, 4)], ["rucuten_Edge"])
            end = begin + timedelta(seconds=steps * dt)
            write(run / cases.expand(f"fin.{cases.STAMP}.nc", end), [end], ["rainc"])
        def check(**change):
            (self.path / "plan.json").write_text(json.dumps({**plan, **change}))
            cases.validate_streams(self.path)
        with self.assertRaisesRegex(ValueError, "rucuten_Edge is not as cu_grell_freitas"):  # it holds 1
            check()
        with nc.Dataset(next((self.path / cases.STREAMS_PHASE).glob("pool.*")), "a") as data:
            data["rucuten_Edge"][:] = 0
        check()
        check(case="RGPOHR", restart_steps=5)
        with self.assertRaisesRegex(ValueError, "was not written|holds"):
            check(case="RGPOHR", restart_steps=4)

    def test_depths_at_the_end(self):
        """validate_first_record: the optical depths after a run's last step, which pool's interval may miss."""
        for phase, begin in ((cases.STREAMS_PHASE, START), (cases.RESTART_PHASE, START + timedelta(seconds=840))):
            run = self.path / phase
            run.mkdir()
            (run / "namelist.atmosphere").write_text(f"    config_start_time = '{cases.stamp_of(begin)}'\n")
            write(run / "pool.x.nc", [begin, begin + timedelta(seconds=480)], ["taod5502d", "taod5503d"])
            write(run / "fin.x.nc", [begin + timedelta(seconds=600)], ["taod5502d", "taod5503d"])
        plan, end = {"case": "RGPOHR"}, self.path / cases.RESTART_PHASE / "fin.x.nc"
        cases.validate_first_record(self.path, plan)
        middle = self.path / cases.STREAMS_PHASE / "pool.x.nc"
        middle.unlink()
        write(middle, [START + timedelta(seconds=480 * n) for n in range(3)], ["taod5502d", "taod5503d"])
        with nc.Dataset(middle, "a") as data:
            data["taod5502d"][1] = 0  # between two records that have it
        self.assertRaisesRegex(ValueError, "zero after the first record", cases.validate_first_record, self.path, plan)
        with nc.Dataset(middle, "a") as data:
            data["taod5502d"][:2] = [[0], [1]]
        cases.validate_first_record(self.path, plan)
        with nc.Dataset(end, "a") as data:
            data["taod5503d"][:] = 0
        self.assertRaisesRegex(ValueError, "fin.x.nc taod5503d is missing", cases.validate_first_record, self.path, plan)
        end.unlink()
        write(end, [START], ["taod5502d"])
        self.assertRaisesRegex(ValueError, "fin.x.nc taod5503d is missing", cases.validate_first_record, self.path, plan)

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
        fits = {}
        for flavour in ("double", "single"):
            for case in ("RGCPL30", "RG40"):
                need = [int(subprocess.run([sys.executable, str(CI / "cases.py"), what, case], capture_output=True, text=True, check=True, env={**os.environ, "FLAVOUR": flavour}).stdout)
                        for what in ("swap", "disk")]
                fits[case, flavour] = sum(need) <= 118, sum(need) <= 121  # GiB free on the two kinds of runner
        self.assertEqual(fits, {("RGCPL30", "double"): (True, True), ("RGCPL30", "single"): (True, True), ("RG40", "double"): (False, False), ("RG40", "single"): (False, True)})

    def test_inputs_without_the_later_boundaries(self):
        """RGL30 and RGCPL30 fetch the first guess of 00 and 06 UTC only, which is what they read, and not RGL's static file; RGCPL60 as ever."""
        tool, got = self.path / "bin", self.path / "got"
        tool.mkdir()
        (tool / "gh").write_text('#!/bin/bash\nwhile (( $# )); do if [[ $1 == --pattern ]]; then echo "$2" >> "$GOT"; fi; shift; done\n')
        (tool / "sha256sum").write_text("#!/bin/bash\ncat > /dev/null\n")
        (tool / "curl").write_text('#!/bin/bash\necho "curl:${!#}" >> "$GOT"\n')
        for name in ("gh", "sha256sum", "curl"):
            (tool / name).chmod(0o755)

        def fetched(case):
            got.write_text("")
            subprocess.run(["bash", str(CI / "inputs.sh"), "cases", str(self.path / case), case], capture_output=True,
                           env={**os.environ, "PATH": f"{tool}:{os.environ['PATH']}", "GOT": str(got), "GITHUB_REPOSITORY": "a/b"})
            return set(got.read_text().split())

        for case in ("RGL30", "RGCPL30"):
            names = fetched(case)
            self.assertEqual({name for name in names if name.endswith(".wps")}, {name for name, _ in cases.LBC_CASES[case][1]}, case)
            self.assertTrue(cases.CASES[case][1] in names and "rgl_static.tar.gz" not in names, case)
        self.assertIn("rg-gfs-20261012T12.wps", fetched("RGCPL60"))

        # MPAS-Limited-Area has no licence: every case that reads it takes it from its own address, never from the release, and nothing else does so
        name = cases.make_mesh.CUT_ARCHIVES[0]
        address, = (line.split("\t")[2] for line in (CI / "upstream.tsv").read_text().splitlines() if line.split("\t")[1:2] == [name])
        self.assertEqual(address, "https://codeload.github.com/MPAS-Dev/MPAS-Limited-Area/tar.gz/657d8970f67b612b5085fce19380fadb1d3f3693")
        for case in ("RGL", "RGL30", "RGL60", "RGL90", "RGCPVL", "RGLBC3", "RGTUL60"):
            names = fetched(case)
            self.assertEqual({x for x in names if x.startswith("curl:")}, {"curl:" + address}, case)
            self.assertNotIn(name, names, case)
        self.assertFalse([x for x in fetched("RGTUT") if x.startswith("curl:")])


if __name__ == "__main__":
    os.environ.pop("MODEL_DEADLINE", None)
    unittest.main()
