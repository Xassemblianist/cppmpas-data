#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""The rules of the reference scripts on made-up files, without MPAS: python3 ci/test_scripts.py (needs netCDF4)."""
import copy
from datetime import datetime, timedelta
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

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
        self.assertEqual(set(cases.DISK_GIB), set(cases.ONE_TRIAL_CASES))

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
        self.assertEqual({(f, 1) for f in ("double", "single")} - set(large.SESSIONS["x30"][5][:2]), set())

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

    def test_sets(self):
        """The 120 option sets on 48 ranks: their definitions, and what validate_set accepts as evidence."""
        self.assertEqual(len(cases.SET_CASES), 120)
        for case, base in cases.SET_CASES.items():
            short, ranks = cases.PARALLEL_CASES[case]
            self.assertEqual((ranks, len(cases.SIZED_PARTITIONS[case])), (48, 48), case)
            self.assertTrue(set(cases.SET_EVIDENCE.get(case, ("suite",))), case)
            if short in cases.RESTART_CASES and short in cases.FORECAST_RESTART_SECONDS and short in cases.LONG_CASES:
                self.assertEqual(cases.FORECAST_RESTART_SECONDS[short] + cases.RESTART_CASES[short][0], cases.LONG_CASES[short][0], case)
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

    def test_disk_and_vendor_named_for_one_trial_cases(self):
        out = lambda *a: subprocess.run([sys.executable, str(CI / "cases.py"), *a], capture_output=True, text=True, check=True).stdout.strip()
        self.assertEqual(out("one-trial", "RG30"), "RG30")
        self.assertEqual(out("one-trial", "RG480"), "")
        self.assertEqual(out("disk", "RG480"), "0")
        self.assertGreater(int(out("disk", "RGL30")), 0)


if __name__ == "__main__":
    os.environ.pop("MODEL_DEADLINE", None)
    unittest.main()
