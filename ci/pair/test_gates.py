# SPDX-License-Identifier: GPL-3.0-or-later
"""Cases that used to get through with the same mistake on both sides."""
import json
import os
import shutil
import subprocess
import sys
import unittest
from unittest import mock

import test_pair as t
from test_fixes import JOB, replace_member
from test_pair import accept, digest, pair, port, registry


class Gates(unittest.TestCase):
    setUp, stage, ref_main = t.Pair.setUp, t.Pair.stage, t.Pair.ref_main
    start_file, workflow, run_one = t.Pair.start_file, t.Pair.workflow, t.Pair.run_one

    def test_globals(self):
        trial = self.work / "A"
        self.stage(trial)
        self.start_file(trial)
        run = trial / "forecast"
        start = digest.header(run / "x.init.nc")
        nml = port.inventory.options((run / "namelist.atmosphere").read_text())
        fields = port.contents(run, {}, "forecast")["diag.nc"]
        path = self.work / "diag.nc"
        t.write_stream(path, ["t"], t.parent_of(run / "x.init.nc"), fields)
        h = digest.header(path)
        self.assertFalse(registry.problems(h, fields, 6, start, nml))
        for i, (name, kind, size, raw) in enumerate(h.atts):
            if name in registry.GLOBAL:
                with self.subTest(name=name):
                    h.atts[i] = name, kind, size, raw[:-1] + b"!"
                    self.assertTrue(registry.problems(h, fields, 6, start, nml))
                    h.atts[i] = name, kind, size, raw

    def test_staged(self):
        for wrong_link in (False, True):
            trial = self.work / str(wrong_link)
            self.stage(trial)
            hooks = pair.Pair("RG", self.work)
            hooks.before(trial, "init")
            self.start_file(trial)
            run = trial / "forecast"
            shutil.copyfile(run / "x.init.nc", trial / "old.nc")
            if wrong_link:
                (run / "x.init.nc").unlink()
                (run / "x.init.nc").symlink_to("../old.nc")
            else:
                shutil.copyfile(trial / "old.nc", run / "old.nc")
            with self.subTest(link=wrong_link), self.assertRaisesRegex(port.Failed, "input"):
                hooks.before(trial, "forecast")

    def test_layers(self):
        stage = self.stage
        def noahmp(trial):
            stage(trial)
            path = trial / "forecast/namelist.atmosphere"
            path.write_text(path.read_text().replace("&physics", "&physics\n    config_lsm_scheme = 'sf_noahmp'"))
        self.stage = noahmp
        start = self.start_file
        for soil, snow in ((5, 3), (4, 2)):
            def layers(trial):
                start(trial)
                path = trial / "init/x.init.nc"
                header = digest.header(path)
                # Change just the dimension that MPAS reads from the input.
                with t.nc.Dataset(path, "a") as data:
                    for name, n in (("nSoilLevels", soil), ("nSnowLevels", snow)):
                        if name in dict(header.dims):
                            data.renameDimension(name, "old" + name)
                        data.createDimension(name, n)
            self.start_file = layers
            with self.subTest(soil=soil, snow=snow):
                self.assertEqual(self.run_one()["verdict"], "REFUSED")

    def test_preload(self):
        with self.subTest(side="port"):
            self.assertEqual(self.run_one("lost_preload")["verdict"], "INCOMPLETE")
        original = pair.Pair.validated
        def lose(hooks, trial):
            (trial / "forecast/mpiexec.log").write_text("pair-preload mpiexec serial\n")
            original(hooks, trial)
        with self.subTest(side="MPAS"), mock.patch.object(pair.Pair, "validated", lose):
            self.assertEqual(self.run_one()["verdict"], "INCOMPLETE")

    def test_rank(self):
        with self.assertRaises(port.Failed):
            port.preload(["pair-preload atmosphere_model 0"] * 2, "atmosphere_model", 2)

    def test_lines(self):
        result = self.run_one("lines")
        for phase in ("forecast", "restart"):
            self.assertEqual(result["cppmpas"].get("run_lines", {}).get(phase), ["run-key-v2 k 1", "run-facts-v1 x  y"])

    def test_receipt(self):
        self.assertEqual(self.run_one()["verdict"], "SAME")
        root = self.work / "result/RG"
        accept.side(root)
        wrong = shutil.copytree(root, self.work / "launcher")
        replace_member(wrong / "recipe.tar.gz", "mpas/forecast/mpiexec.log", b"pair-preload mpiexec serial\n")
        with self.assertRaisesRegex(accept.Refused, "preload"):
            accept.side(wrong)
        wrong = shutil.copytree(root, self.work / "trial")
        replace_member(wrong / "recipe.tar.gz", "mpas/determinism.txt", b"0 NetCDF files compared, 0 differences\n")
        with self.assertRaisesRegex(accept.Refused, "trial comparison"):
            accept.side(wrong)
        for name, bad in (("program/log0", b"/port/preload.so => not found"), ("program/log1", b"precision float32\npending runs open\n"),
                          ("forecast/end/result", b"complete steps 3 end 2026-10-12_00:48:00\n"), ("restart/cppmpas.log", b"")):
            with self.subTest(name=name):
                wrong = shutil.copytree(root, self.work / "bad", dirs_exist_ok=True)
                try:
                    replace_member(wrong / "recipe.tar.gz", "cppmpas/" + name, bad)
                except KeyError:
                    self.fail(f"{name} was not kept")
                with self.assertRaises(accept.Refused):
                    accept.side(wrong)

    def test_selection(self):
        for vendor, run in zip(accept.VENDORS, ("1", "2")):
            self.assertEqual(self.run_one(vendor=vendor)["verdict"], "SAME")
            shutil.copytree(self.work / "result", self.work / run / "pair-j")
        env = dict(os.environ, RUN_ID="1", GITHUB_RUN_ATTEMPT="1", INTEL_ATTEMPT="1", AMD_ATTEMPT="1",
                   CPPMPAS_COMMIT="d" * 40, DATA_COMMIT="a" * 40)
        for key in ("GITHUB_RUN_ATTEMPT", "INTEL_ATTEMPT", "AMD_ATTEMPT", "CPPMPAS_COMMIT", "DATA_COMMIT"):
            args = ["both", self.work, self.work / key, "1", "2", "RG:dbl"]
            if key == "GITHUB_RUN_ATTEMPT":
                args = ["collect", json.dumps([JOB]), self.work / "1"]
            wrong = "b" * 40 if key.endswith("COMMIT") else "2"
            with self.subTest(key=key):
                done = subprocess.run([sys.executable, accept.__file__, *args], env={**env, key: wrong}, capture_output=True, text=True)
                self.assertNotEqual(done.returncode, 0)
                self.assertIn("wrong commits" if len(wrong) == 40 else "wrong run attempt", done.stdout + done.stderr)

    def test_inventory(self):
        sides = []
        for vendor in accept.VENDORS:
            self.assertEqual(self.run_one(vendor=vendor)["verdict"], "SAME")
            sides.append(shutil.copytree(self.work / "result/RG", self.work / vendor))
        self.stage(self.work / "texts")
        for plant in ("file", "variable", "records", "timestamp"):
            with self.subTest(plant=plant):
                for side in sides:
                    self.thin(side, plant)
                with self.assertRaisesRegex(accept.Refused, "wrong (output files|variables|record count)"):
                    accept.judge(sides)

    def thin(self, side, plant):
        # Recompute all totals, hashes and verdicts so only the recipe gives the omission away.
        root = self.work / "result/RG"
        files = digest.load(root / "mpas.json.gz")["files"]
        result = json.loads((side / "result.json").read_text())
        result["compared"] = json.loads((root / "result.json").read_text())["compared"]
        name = "restart_timestamp" if plant == "timestamp" else "diag.nc"
        item = next(f for f in files if f["phase"] == "forecast" and f["path"] == name)
        if plant in ("file", "timestamp"):
            files.remove(item)
            if plant == "file":
                result["compared"]["by_phase"]["forecast"] -= 1
                result["compared"]["netcdf_files"] -= 1
        else:
            fields = port.contents(self.work / "texts/forecast", {}, "forecast")["diag.nc"]
            path = self.work / "thin.nc"
            t.write_stream(path, ["x"] * (item["numrecs"] - (plant == "records")), "parent", fields, ("qv",) if plant == "variable" else ())
            item.update(digest.entry(path))
        manifest = digest.manifest("RG", "dbl", 1, [(f.pop("phase"), f.pop("path"), f) for f in files])
        digest.save(side / "mpas.json.gz", digest.check(manifest))
        result.update(counts=manifest["counts"], manifest_sha256=manifest["sha256"])
        digest.save(side / "result.json", result)
        (side / "job.log").write_text(f"VERDICT RG double SAME {manifest['sha256']}\n")


if __name__ == "__main__":
    unittest.main()
