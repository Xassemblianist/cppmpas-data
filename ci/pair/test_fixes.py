#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests of what an outside check of the pair route asked for (test_pair.py has the stand-ins)."""
import hashlib
import io
import json
from pathlib import Path
import shutil
import tarfile
import unittest
from unittest import mock

import history
import receipt
import test_pair as t
from test_pair import accept, digest, inventory, pair, port, registry

HERE = Path(__file__).resolve().parent
PLANT = "RG:forecast/diag.nc:qv:3"
JOB = {"id": "j", "cases": "RG", "flavour": "double", "vendor": "GenuineIntel"}


class Headers(unittest.TestCase):
    def test_source(self):
        with t.tempfile.TemporaryDirectory() as tmp:
            xml = Path(tmp) / "src/core_atmosphere/Registry.xml"
            xml.parent.mkdir(parents=True)
            xml.write_text('<registry><var_struct name="s"><var name="a" type="real" missing_value="-2.5"/></var_struct></registry>')
            self.assertEqual(registry.make(tmp)["fields"]["a"]["missing"], "-2.5")
        self.assertFalse([n for n, f in registry.load()["fields"].items() if f.get("missing") is None and "array" not in f and "ambiguous" not in f])

    def test_values(self):
        reader = t.Registry()
        reader.setUp()
        self.addCleanup(reader.doCleanups)
        data = json.loads((HERE / "headers.json").read_text())["mpas842-sgl-rgnmp-002/forecast"]
        texts = data["texts"]
        options = inventory.options(texts["namelist.atmosphere"])
        fields = registry.contents("restart", options, texts["streams.atmosphere"], texts.__getitem__)
        h = reader.header(data["files"]["restart"][1])
        start = reader.header(data["start"])
        check = lambda: registry.problems(h, fields, 5, start, options)
        self.assertEqual(check(), [])
        for name, attrs in [("", h.atts)] + [(n, a) for n, _, a, _, _ in h.vars]:
            for i, (key, typ, size, raw) in enumerate(attrs):
                if name == "Time" or key in ("config_dt", "config_urban_physics", "config_microp_scheme", "_FillValue"):
                    with self.subTest(field=name, key=key):
                        attrs[i] = key, typ, size, raw[:-1] + b"!"
                        self.assertTrue(check())
                    attrs[i] = key, typ, size, raw


class Fixes(unittest.TestCase):
    setUp = t.Pair.setUp
    stage = t.Pair.stage
    ref_main = t.Pair.ref_main
    start_file = t.Pair.start_file
    workflow = t.Pair.workflow
    run_one = t.Pair.run_one

    def test_frozen(self):
        trial = self.work / "A"
        self.stage(trial)
        hooks = pair.Pair("RG", self.work)
        hooks.before(trial, "init")
        self.start_file(trial)
        run = trial / "forecast"
        (run / "stream_list.output").write_text("xtime\ntheta\n")
        with self.assertRaisesRegex(port.Failed, "changed"):
            hooks.before(trial, "forecast")
            t.model(run, run, t.parent_of(run / "x.init.nc"))
            hooks.after(trial, "forecast")
            hooks.check(trial, json.loads((trial / "plan.json").read_text()), "forecast", hooks.files(trial, "forecast"))

    def test_files(self):
        trial = self.work / "A"
        for name in ("link", "earlier", "log.fake.nc", "deleted", "target"):
            with self.subTest(name=name):
                shutil.rmtree(trial, ignore_errors=True)
                self.stage(trial)
                run = trial / "init"
                (run / "input").write_text("old")
                (run / "in").symlink_to("input")
                hooks = pair.Pair("RG", self.work)
                hooks.before(trial, "init")
                if name == "link":
                    (run / name).symlink_to("input")
                elif name == "deleted":
                    (run / "input").unlink()
                else:
                    (run / {"earlier": "input", "target": "in"}.get(name, name)).write_text("new")
                try:
                    hooks.after(trial, "init")
                    self.assertIn(name, hooks.files(trial, "init"))
                except port.Failed as e:
                    self.assertEqual(e.verdict, "MPAS_INVALID")

    def test_parent(self):
        original = port.ancestors
        def wrong(trial, plan):
            return {k: "wrong/" + v for k, v in original(trial, plan).items()}
        with mock.patch.object(port, "ancestors", wrong):
            result = self.run_one()
        self.assertEqual(result["verdict"], "MPAS_INVALID")  # the second reader finds the writer's mistake
        self.assertIn("parent_id", result["reason"])

    def test_cancel(self):
        result = self.run_one("bit", env={"PLANT": "RG:restart/history.2026-10-12_00.48.00.nc:theta:0"})
        self.assertEqual(result["verdict"], "DIFFERENT")
        self.assertNotIn("planted", result)

    def test_twice(self):
        r = {"case": "RG", "precision": "dbl", "cpu": {"vendor_id": "GenuineIntel"}, "planted": PLANT,
             "verdict": "DIFFERENT", "reason": "forecast/diag.nc: qv: values of record 3", "workflow": {"GITHUB_RUN_ID": "7"}}
        jobs = [JOB, dict(JOB, id="k")]
        for j in jobs:
            root = self.work / ("pair-" + j["id"])
            root.mkdir()
            digest.save(root / "summary.json", [r])
        lines, ok = accept.collect(jobs, self.work, PLANT)
        self.assertFalse(ok)
        self.assertIn("2 planted differences", " ".join(lines))

    def test_plant_location(self):
        result = self.run_one(env={"PLANT": PLANT, "ARCHIVE_CASES": "RG"})
        self.assertEqual(result["verdict"], "PLANTED", result.get("reason"))
        self.assertTrue((self.work / "archive/RG/SHA256SUMS").exists())
        self.assertEqual(result["change"]["index"], [3, 4, 4])
        self.assertEqual(result["change"]["phase"], "forecast")
        manifest = digest.load(self.work / "result/RG/mpas.json.gz")
        accept.plant_at(result, manifest, PLANT)
        left = result["change"]["bits"][0]
        for change in ({"bits": [left, f"{int(left, 16) ^ 3:0{len(left)}x}"]}, {"index": [3, 4, 3]}, {"count": 2}):
            with self.subTest(change=change), self.assertRaisesRegex(accept.Refused, "location or bits"):
                accept.plant_at({**result, "change": {**result["change"], **change}}, manifest, PLANT)

    def test_dead(self):
        def die(case, env, log):
            for root in ("trials/RG/A", "port", "reference"):
                path = self.work / root
                path.mkdir(parents=True)
                (path / "proof").write_bytes(b"here")
            return 9
        self.assertEqual(self.run_one(start=die)["verdict"], "INCOMPLETE")
        self.assertEqual(len(list((self.work / "failed/RG").rglob("proof"))), 3)

    def test_later_crash(self):
        actual = port.run_phase
        def crash(runner, plan, phase, *args):
            if phase == "restart":
                raise port.Failed("CRASH", "later")
            return actual(runner, plan, phase, *args)
        with mock.patch.object(port, "run_phase", crash):
            result = self.run_one("extra")
        self.assertEqual(result["verdict"], "DIFFERENT")
        self.assertIn("CRASH", result["reason"])
        self.assertTrue((self.work / "archive/RG/SHA256SUMS").exists())

    def test_program(self):
        """The loader must take the preload library, and the program must say that it is the build for pending comparisons, in this precision"""
        for mode, text in (("no_preload", "preload"), ("normal", "pending"), ("other_precision", "sgl")):
            with self.subTest(mode=mode):
                result = self.run_one(mode)
                self.assertEqual(result["verdict"], "INCOMPLETE")
                self.assertIn(text, result["reason"])
        self.assertTrue(port.loaded("\t/a.so (0x7)\n\tlibc.so.6 => /lib/libc.so.6 (0x1)", "/a.so"))
        self.assertFalse(port.loaded("ERROR: ld.so: object '/a.so' from LD_PRELOAD cannot be preloaded: ignored.\n\tlibc.so.6 => /lib/libc.so.6 (0x1)", "/a.so"))

    def test_receipts(self):
        sides = []
        for vendor in accept.VENDORS:
            self.assertEqual(self.run_one(vendor=vendor)["verdict"], "SAME")
            sides.append(shutil.copytree(self.work / "result/RG", self.work / vendor))
        accept.judge(sides)
        made = json.loads((sides[1] / "provenance.json").read_text())  # every docker build has an id of its own
        made["environment"]["container_image_id"] = "sha256:" + "9" * 64
        digest.save(sides[1] / "provenance.json", made)
        accept.judge(sides)
        for text, name, both, new in (("another texts", "mpas/init/namelist.init_atmosphere", False, b"&a\n b = 1\n/\n"),
                                      ("package list", "build/packages.tsv", True, b"a\t1\n"),
                                      ("not the text MPAS ran with", "cppmpas/forecast/run/namelist.atmosphere", True, b"&a\n/\n")):
            with self.subTest(text=text):
                changed = [shutil.copytree(s, self.work / "changed" / s.name, dirs_exist_ok=True) for s in sides]
                for side in changed if both else changed[1:]:
                    replace_member(side / "recipe.tar.gz", name, new)
                    result = json.loads((side / "result.json").read_text())
                    if name.startswith("mpas/init/"):
                        result["preparation"]["init"]["namelist.init_atmosphere"] = hashlib.sha256(new).hexdigest()
                        digest.save(side / "result.json", result)
                with self.assertRaisesRegex(accept.Refused, text):
                    accept.judge(changed)
        for new in (None, "trial:forecast/restart.2026-10-12_00.24.00.nc"):  # the init file is in no ledger of either side, or another file stands for it
            changed = [shutil.copytree(s, self.work / "ledger" / s.name, dirs_exist_ok=True) for s in sides]
            for side in changed:
                result = json.loads((side / "result.json").read_text())
                result["inputs"]["restart"].pop("x.init.nc")
                if new:
                    result["inputs"]["restart"]["x.init.nc"] = new
                digest.save(side / "result.json", result)
                replace_member(side / "recipe.tar.gz", "mpas/inputs.json", json.dumps(result["inputs"]).encode())
            with self.subTest(new=new), self.assertRaisesRegex(accept.Refused, "restart/x.init.nc: missing"):
                accept.judge(changed)
        for filename, keys in [
                ("provenance", "build executables_sha256"), ("provenance", "environment apt"),
                ("provenance", "environment container_base"), ("result", "inputs forecast x.init.nc"),
                ("result", "inputs forecast stream_list.output"), ("result", "cppmpas executables_sha256 cppmpas_mpi"),
                ("result", "cppmpas commands forecast"), ("result", "cppmpas said"),
                ("result", "inputs forecast namelist.atmosphere"), ("result", "cppmpas executables_sha256 cppmpas")]:
            with self.subTest(keys=keys):
                paths = [s / (filename + ".json") for s in sides]
                saved = [p.read_bytes() for p in paths]
                for i, path in enumerate(paths):
                    obj = entry = json.loads(saved[i])
                    *parents, key = keys.split()
                    for k in parents:
                        entry = entry.setdefault(k, {})
                    if key in ("cppmpas", "container_base"):
                        if i:
                            entry[key] = ("debian@sha256:" if key != "cppmpas" else "") + "9" * 64
                    elif key == "namelist.atmosphere":
                        entry[key] = "8" * 64
                    elif "commands" in parents:
                        entry[key] = ["true"]
                    else:
                        entry.pop(key, None)
                    digest.save(path, obj)
                try:
                    with self.assertRaises(accept.Refused):
                        accept.judge(sides)
                finally:
                    for path, value in zip(paths, saved):
                        path.write_bytes(value)

    def test_collect_files(self):
        self.assertEqual(self.run_one()["verdict"], "SAME")
        root = shutil.copytree(self.work / "result", self.work / "pair-j")
        self.assertTrue(accept.collect([JOB], self.work)[1])
        for name in ("mpas.json.gz", "recipe.tar.gz", "result.json", "job.log", "provenance.json"):
            path = root / "RG" / name
            path.rename(root / name)
            with self.subTest(name=name):
                self.assertFalse(accept.collect([JOB], self.work)[1])
            (root / name).rename(path)

    def test_planted_evidence(self):
        result = self.run_one(env={"PLANT": PLANT})
        root = shutil.copytree(self.work / "result", self.work / "pair-j")
        check = lambda: accept.collect([JOB], self.work, PLANT)[1]
        self.assertTrue(check())
        for key, value in (("phase", "restart"), ("file", "other.nc"), ("variable", "theta"), ("count", 2),
                           ("index", [3, 4, 3]), ("index", [4, 4, 4]), ("bits", ["00", "00"])):
            changed = dict(result, change={**result["change"], key: value})
            digest.save(root / "summary.json", [changed])
            digest.save(root / "RG/result.json", changed)
            with self.subTest(key=key):
                self.assertFalse(check())

    def test_jobs(self):
        workflow = (HERE.parents[1] / ".github/workflows/pair.yml").read_text()
        self.assertNotIn("if-no-files-found: ignore", workflow)
        self.assertTrue(any("accept.py both" in p.read_text() for p in (HERE.parents[1] / ".github/workflows").glob("*.yml")))


    def test_two_real(self):
        token = PLANT + ":6"
        result = self.run_one(env={"PLANT": token})
        self.assertEqual(result["verdict"], "PLANTED")
        self.assertEqual(result["change"]["index"], [3, 1, 1])
        jobs = [JOB, dict(JOB, id="k")]
        for job in jobs:
            shutil.copytree(self.work / "result", self.work / ("pair-" + job["id"]))
        self.assertTrue(accept.collect([JOB], self.work, token)[1])
        self.assertFalse(accept.collect(jobs, self.work, token)[1])

    def test_refused_plant(self):
        result = self.run_one("refuse", env={"PLANT": PLANT, "ARCHIVE_CASES": "RG"})
        self.assertEqual(result["verdict"], "REFUSED")
        self.assertTrue((self.work / "archive/RG/SHA256SUMS").exists())
        self.assertFalse(accept.collect([JOB], self.work, PLANT)[1])


class Submit(unittest.TestCase):
    setUp = t.Scripts.setUp
    def test_commits(self):
        source = self.path / "source"
        source.mkdir()
        tool = self.path / "bin/git"
        tool.write_text('#!/bin/sh\necho ' + 'd' * 40 + '\n')
        tool.chmod(0o755)
        for port_sha, data_sha in (("a", "d"), ("d", "a")):
            proc = t.subprocess.run(["bash", str(self.ci / "pair/submit.sh"), "probe", str(source), "HEAD", str(self.path / "out"),
                                     "--vendor", "GenuineIntel", "--done", str(source), "--commits", port_sha * 40, data_sha * 40, "RGREML"],
                                    env={**self.env, "DRY": "1"}, capture_output=True, text=True)
            with self.subTest(port=port_sha):
                self.assertNotEqual(proc.returncode, 0)
                self.assertIn("--commits", proc.stderr)

    def test_history(self):
        gh = self.path / "bin/gh"
        gh.write_text('#!/bin/sh\ncase "$*" in *assets*) echo pair-difference-RG-dbl-GenuineIntel-7.tsv;; *) echo 42;; esac\n')
        git = self.path / "bin/git"
        git.write_text('#!/bin/sh\ncase "$*" in *show*) echo "# empty";; *) echo ' + 'd'*40 + ';; esac\n')
        git.chmod(0o755)
        proc = t.subprocess.run(["bash", str(self.ci / "pair/submit.sh"), "probe", "source", "HEAD", str(self.path / "out"),
                                 "--vendor", "GenuineIntel", "RGREML"], env={**self.env, "DRY": "1"}, capture_output=True, text=True)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("differed.tsv", proc.stderr)


class Authority(unittest.TestCase):
    def test_skipped_plant(self):
        with mock.patch.dict(t.os.environ, {"PLANT": PLANT}), mock.patch.object(t.cases, "SINGLE_ONLY", ("RG",)), \
                mock.patch.object(t.planner, "table", return_value={"RG": {}}), t.contextlib.redirect_stdout(t.io.StringIO()):
            with self.assertRaisesRegex(ValueError, "plant"):
                t.planner.main(["--vendor", "GenuineIntel", "--flavours", "double", "RG"])

    def test_pins(self):
        import inspect
        self.assertNotIn("pins", inspect.signature(port.pinned).parameters)

    def test_old_replay(self):
        with self.assertRaises(ValueError):
            pair.expect_of("RG:dbl:" + "a" * 64, "dbl")


class Replay(unittest.TestCase):
    setUp, stage, ref_main = Fixes.setUp, Fixes.stage, Fixes.ref_main
    start_file, workflow, run_one = Fixes.start_file, Fixes.workflow, Fixes.run_one
    def test_contract(self):
        import replay
        for vendor, run in zip(accept.VENDORS, ("1", "2")):
            self.assertEqual(self.run_one(vendor=vendor)["verdict"], "SAME")
            shutil.copytree(self.work / "result", self.work / run / "pair-j")
        with self.assertRaises(accept.Refused):
            accept.both(self.work, self.work / "other", "1", "2", "RG:dbl RG:sgl", "1", "1", "d" * 40, "a" * 40)
        accept.both(self.work, self.work / "kept", "1", "2", "RG:dbl", "1", "1", "d" * 40, "a" * 40)
        target = self.work / "kept/dbl/RG"
        pin = "RG dbl " + accept.sha(target / "acceptance.json")
        token = replay.request(target, [JOB], pin)
        with self.assertRaises(ValueError):
            replay.request(target, [JOB], pin + "1")
        with self.assertRaises(ValueError):
            self.run_one(env={"EXPECT": token, "GITHUB_SHA": "b" * 40})
        self.assertEqual(self.run_one(env={"EXPECT": token})["verdict"], "SAME")


def replace_member(path, name, new):
    """The tar file with other bytes in one member"""
    with tarfile.open(path) as tar:
        held = {m.name: tar.extractfile(m).read() for m in tar if m.isfile()}
    if name not in held:
        raise KeyError(name)
    with tarfile.open(path, "w:gz") as tar:
        for key, data in {**held, name: new}.items():
            info = tarfile.TarInfo(key)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))


class Independent(unittest.TestCase):
    def test_records(self):
        with t.tempfile.TemporaryDirectory() as d:
            path = Path(d) / "one.nc"
            t.write(path, ["a", "b"], "mesh")
            entry = digest.entry(path)
            var = entry["variables"][-1]
            var["records"].pop()
            var["sha256"] = digest.seal("variable", var)
            entry["sha256"] = digest.seal("file", entry)
            manifest = digest.manifest("RG", "dbl", 1, [("forecast", path.name, entry)])
            with self.assertRaisesRegex(digest.Bad, "record"):
                digest.check(manifest)

    def test_reader(self):
        import audit
        with t.tempfile.TemporaryDirectory() as d:
            path = Path(d) / "one.nc"
            t.write(path, ["a", "b"], "mesh")
            entry = digest.entry(path)
            with mock.patch.object(digest, "entry", return_value=entry):
                pair.flip(path, "qv", 1)
                self.assertEqual(list(audit.file_values(path, entry, {})), ["qv: values of record 1"])

    def test_large(self):
        """The step between records does not come from vsize, which CDF-2 cuts at 4 GiB"""
        import audit
        with t.tempfile.TemporaryDirectory() as d:
            path = Path(d) / "one.nc"
            t.write(path, ["a", "b"], "mesh")
            entry, data = digest.entry(path), bytearray(path.read_bytes())
            name = data.index(b"\0\0\0\0\0\0\0\2qv")  # name, dimids, attributes, type, vsize
            var = next(v for v in entry["variables"] if v["name"] == "qv")
            size = (var["records"][0][1] + 3) & ~3
            at = data.index(size.to_bytes(8, "big"), name + 10)
            data[at:at + 8] = (2 ** 32 - 1).to_bytes(8, "big")
            path.write_bytes(data)
            self.assertEqual(list(audit.file_values(path, entry, {})), [])
            import netCDF4 as nc
            with nc.Dataset(path, "w", format="NETCDF3_CLASSIC") as data:  # records of 3 and 5 bytes, each filled up to 4
                for name, size in (("Time", None), ("three", 3), ("five", 5)):
                    data.createDimension(name, size)
                for name in ("three", "five"):
                    data.createVariable(name, "i1", ("Time", name))[:] = [[i + k for k in range(data.dimensions[name].size)] for i in range(4)]
            self.assertEqual(list(audit.file_values(path, digest.entry(path), {})), [])


class Spoiled(unittest.TestCase):
    """A wrong port and a damaged reference, as the pilot makes them"""
    setUp, stage, ref_main = Fixes.setUp, Fixes.stage, Fixes.ref_main
    start_file, workflow, run_one = Fixes.start_file, Fixes.workflow, Fixes.run_one

    def spoiled(self, text, plant=""):
        result = self.run_one(env={"SPOIL": text, "PLANT": plant, "ARCHIVE_CASES": "RG"})
        self.assertFalse((self.work / "archive").exists())
        root = shutil.copytree(self.work / "result", self.work / "pair-j", dirs_exist_ok=True)
        rows = self.work / "rows.tsv"
        rows.write_text("")
        self.assertFalse(accept.collect([JOB], root.parent, plant, rows)[1])
        self.assertEqual(rows.read_text(), "")
        return result

    def test_value(self):
        result = self.spoiled("value@RG:forecast/diag.nc:qv:3")
        self.assertEqual(result["verdict"], "DIFFERENT")
        self.assertIn("forecast/diag.nc: qv: values of record 3", result["reason"])

    def test_two(self):
        result = self.spoiled("value@RG:forecast/diag.nc:qv:3 value@RG:restart/history.2026-10-12_00.48.00.nc:theta:0")
        self.assertEqual(result["verdict"], "DIFFERENT")
        self.assertEqual(len(result["spoiled"]), 2)
        self.assertIn("forecast/diag.nc: qv: values of record 3", result["reason"])
        self.assertIn("restart/history.2026-10-12_00.48.00.nc: theta: values of record 0", result["reason"])

    def test_without(self):
        result = self.spoiled("without@RG:forecast/diag.nc:qv")
        self.assertEqual(result["verdict"], "DIFFERENT")
        self.assertIn("qv", result["reason"])

    def test_reference(self):
        """One bit of MPAS's file changes after its comparison: no word about CPPMPAS, no archive"""
        result = self.spoiled("reference@RG:forecast/diag.nc:qv:3")
        self.assertEqual(result["verdict"], "MPAS_INVALID")
        self.assertIn("forecast/diag.nc: qv: values of record 3", result["reason"])
        result = self.spoiled("value@RG:forecast/diag.nc:qv:3 reference@RG:forecast/diag.nc:qv:3")
        self.assertEqual(result["verdict"], "MPAS_INVALID")
        self.assertNotIn("differed", result)

    def test_plant_over(self):
        """A plant on the bit that is wrong already would make it right"""
        result = self.spoiled("value@RG:" + PLANT[3:], PLANT)
        self.assertEqual(result["verdict"], "DIFFERENT")
        self.assertNotIn("planted", result)

    def test_accept(self):
        """Whatever its verdict, a spoiled run is no side of an acceptance"""
        self.assertEqual(self.run_one()["verdict"], "SAME")
        root = self.work / "result/RG"
        accept.side(root)
        result = json.loads((root / "result.json").read_text())
        digest.save(root / "result.json", {**result, "spoiled": ["value"]})
        with self.assertRaisesRegex(accept.Refused, "planted"):
            accept.side(root)

    def test_words(self):
        for bad in ("value@RG:forecast/diag.nc:qv", "without@RG:forecast/diag.nc:qv:1", "other@RG:forecast/diag.nc:qv:1", "value@NONE:forecast/diag.nc:qv:1"):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "SPOIL"):
                pair.spoils_of(bad)
        result = self.run_one(env={"SPOIL": "value@RG:forecast/none.nc:qv:3"})
        self.assertEqual(result["verdict"], "INCOMPLETE")
        result = self.run_one(env={"SPOIL": "value@RG:nowhere/diag.nc:qv:3"})
        self.assertEqual(result["verdict"], "INCOMPLETE")
        self.assertIn("SPOIL: only [] happened", result["reason"])
        for bad in ("lose@RG:forecast/diag.nc:qv", "short@RG:forecast/diag.nc", "extra@RG:forecast"):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "SPOIL"):
                pair.spoils_of(bad)
        with self.assertRaisesRegex(ValueError, "twice"):
            pair.spoils_of("value@RG:forecast/diag.nc:qv:3 value@RG:forecast/diag.nc:qv:3")

    def test_file_sets(self):
        """A file less, a file more, a run of one step less"""
        result = self.spoiled("lose@RG:forecast/diag.nc")
        self.assertEqual(result["verdict"], "DIFFERENT")
        self.assertIn("forecast/diag.nc: missing", result["reason"])
        result = self.spoiled("extra@RG:forecast/more.nc")
        self.assertEqual(result["verdict"], "DIFFERENT")
        self.assertIn("forecast/more.nc: not in the reference", result["reason"])
        for text, word in (("extra@RG:forecast/diag.nc", "is there"), ("lose@RG:forecast/none.nc", "is not there")):
            result = self.spoiled(text)
            self.assertEqual(result["verdict"], "INCOMPLETE")
            self.assertIn(word, result["reason"])
        result = self.spoiled("short@RG:forecast")
        self.assertEqual(result["verdict"], "CRASH")
        self.assertIn("complete steps 3 end 2026-10-12_00:36:00', expected 4 steps", result["reason"])
        self.assertEqual(result["spoiled"], ["short forecast"])

    def test_dead(self):
        """The process dies after it has noted the difference of a spoiled run: still a test, no receipt, no archive"""
        def die(case, env, log):
            for name in ("trials", "port", "reference"):
                (self.work / name).mkdir()
            (self.work / "reference/SHA256SUMS").write_text("x")
            digest.save(self.work / "result/RG/difference.json", {"reason": "theta", "attempt": env["ATTEMPT"]})
            return 9
        for text, uploads in (("", 1), ("value@RG:forecast/diag.nc:qv:3", 0)):
            with self.subTest(spoil=text):
                result = self.run_one(start=die, env={"SPOIL": text})
                self.assertEqual((result["verdict"], "spoiled" in result), ("DIFFERENT", bool(text)))
                self.assertEqual((self.work / "archive").exists(), not text)
                with mock.patch.object(history, "gh") as gh, mock.patch.dict(t.os.environ, {"GITHUB_RUN_ID": "1"}):
                    history.record(self.work, "o/r")
                self.assertEqual(gh.call_count, uploads)

    def test_unseen(self):
        """A batch with SPOIL has no good end, not even for a case that it does not name"""
        with mock.patch.dict(t.cases.CASES, {"OTHER": t.cases.CASES["RG"]}):
            result = self.spoiled("value@OTHER:forecast/diag.nc:qv:3")
        self.assertEqual((result["verdict"], result["spoiled"]), ("INCOMPLETE", []))

    def test_planned(self):
        def plan(spoil, *more):
            with mock.patch.dict(t.os.environ, {"SPOIL": spoil}), t.contextlib.redirect_stdout(t.io.StringIO()) as out:
                t.planner.main(["--vendor", "GenuineIntel", *more])
            return json.loads(out.getvalue())
        self.assertEqual(len(plan("value@RGREML:forecast/x.nc:qv:3", "RGREML")), 2)
        for spoil, more in (("value@RG:forecast/x.nc:qv:3", ("RGREML",)), ("value@RGREML:forecast/x.nc:qv:3", ("RGREML", "RGOMLML")),
                            ("value@RGREML:forecast/x.nc:qv:3", ("--done", ".", "--commits", "a" * 40, "b" * 40, "RGREML"))):
            with self.subTest(more=more), mock.patch.dict(t.os.environ, {"CPPMPAS_COMMIT": "a" * 40, "DATA_COMMIT": "b" * 40}), self.assertRaisesRegex(ValueError, "SPOIL"):
                plan(spoil, *more)
        with mock.patch.object(t.cases, "SINGLE_ONLY", ("RGREML",)), self.assertRaisesRegex(ValueError, "no job"):
            plan("value@RGREML:forecast/x.nc:qv:3", "RGREML")


class Handover(unittest.TestCase):
    def test_log(self):
        """The runner's user cannot write where the root of pair.py's container made a directory: the server leaves the log in the box, the request takes it"""
        with t.tempfile.TemporaryDirectory() as held:
            work = Path(held)
            for name in ("box", "run", "out", "end", "kit", "logs"):
                (work / name).mkdir()
            (work / "lib.so").write_text("x")
            spec = {"run": "/work/run", "out": "/work/out", "end": "/work/end", "preload": "/work/lib.so", "inputs": {}, "env": {}, "command": ["c"],
                    "log": "/work/logs/log", "timeout": 9}
            (work / "box/a.request").write_text(json.dumps(spec))
            (work / "box/stop").touch()
            with mock.patch.object(t.box, "command", lambda *a: ["echo", "said"]):
                t.box.serve(work, work / "kit", "image", [])
            self.assertEqual(json.loads((work / "box/a.done").read_text())["status"], 0)
            self.assertEqual(((work / "box/a.log").read_text(), list((work / "logs").iterdir())), ("said\n", []))
            with mock.patch.object(t.box.secrets, "token_hex", lambda n: "a"):
                self.assertEqual(t.box.request(work, {**spec, "log": str(work / "logs/log")}, 1)[0], 0)
            self.assertEqual((work / "logs/log").read_text(), "said\n")

    def test_order(self):
        """The receipt of a difference is made before the packing"""
        text = (HERE / "host.sh").read_text()
        self.assertLess(text.index("history.py record"), text.index("-cf - failed"))


class Needed(unittest.TestCase):
    def test_inputs(self):
        plan = {"init_file": "i.nc", "lbc": {"files": ["l.nc"]}, "sfc": {"file": "s.nc"}, "iau": {"file": "a.nc", "name": "b.nc", "restart_name": "c.nc"},
                "ugwp": {"oro_file": "o.nc"}, "thompson_tables": ["T.DBL"], "partition_file": "p.4", "restart_run": {"input_restart": "r.nc"}}
        case = {"thompson_tables_sha256": {"T.DBL": "1"}, "partition": {"sha256": "2"}}
        both = {"i.nc": "trial:init/i.nc", "l.nc": "trial:lbc/l.nc", "s.nc": "trial:sfc/s.nc", "o.nc": "trial:init/o.nc", "T.DBL": "1", "p.4": "2"}
        self.assertEqual(receipt.needed(plan, "forecast", case), {**both, "b.nc": "trial:iau/a.nc"})
        self.assertEqual(receipt.needed(plan, "restart", case), {**both, "c.nc": "trial:iau/a.nc", "r.nc": "trial:forecast/r.nc"})


if __name__ == "__main__":
    unittest.main()
