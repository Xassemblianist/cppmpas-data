"""Short checks with the repository packages and a stand-in mesh."""
from contextlib import contextmanager, redirect_stdout
from io import StringIO
from datetime import datetime, timedelta
import json
import os
import re
from pathlib import Path
import xml.etree.ElementTree as ET
import shutil
import sys
import tarfile
import tempfile
import unittest
from unittest import mock

import netCDF4 as nc
import numpy as np

CI = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CI))
import cases as c
from spec import spec, extract, import_spec2, verify, witness
from spec.facts import HERE, REG, inactive, normal, written


class Cases(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)

    def inputs(self, run=None):
        run = run or written(c, "RG")
        (self.path / "tables").mkdir(exist_ok=True)
        (self.path / c.RG_MET[0]).touch()
        _, archive, mesh = run.inputs[0]
        with nc.Dataset(self.path / mesh, "w") as data:
            n = run.cells
            data.createDimension("nCells", n)
            data.createDimension("maxEdges", 2)
            data.createVariable("lonCell", "f8", ("nCells",))[:] = np.arange(n)
            data.createVariable("nEdgesOnCell", "i4", ("nCells",))[:] = 2
            cells = data.createVariable("cellsOnCell", "i4", ("nCells", "maxEdges"))
            cells[:] = (np.arange(n)[:, None] + [-1, 1]) % n + 1
        with tarfile.open(self.path / archive, "w:gz") as out:
            out.add(self.path / mesh, mesh)
            if run.partition == "archive":
                name = run.values["config_block_decomp_file_prefix"] + str(run.ranks)
                (self.path / name).write_text("".join(f"{i % run.ranks}\n" for i in range(n)))
                out.add(self.path / name, name)

    def stage(self, name, directory):
        trial = self.path / directory / name
        c.prepare(name, self.path, self.path, trial)
        return {p.relative_to(trial): os.readlink(p) if p.is_symlink() else p.read_bytes()
                for p in trial.rglob("*") if p.is_symlink() or p.is_file()}

    def compare_replay(self, n, before, after):
        self.assertIn(Path("plan.json"), after)
        self.assertEqual(before.keys(), after.keys())
        for path in after:
            self.assertEqual(before[path], after[path], f"{n}/{path}")
        case = c.GENERATED[n]
        for side in ("written", "generated"):
            trial = self.path / side / n
            plan = json.loads((trial / "plan.json").read_text())
            try:
                verify.trial(c, trial, plan, n, case.base, case.run, case.changes, c.FLAVOUR)
            except ValueError as e:
                self.fail(f"{n}/{side}: {e}")

    def test_replay(self):
        self.inputs()
        header, *rows = (HERE / "replay.tsv").read_text().splitlines()
        self.assertEqual(len(rows), 15)
        # RGN and RGCPN are themselves bases in the first group.
        for group in (rows[:-2], rows[-2:]):
            names = [line.split("\t")[0] for line in group]
            before = {n: self.stage(n, "written") for n in names}
            path = self.path / "replay.tsv"
            path.write_text("\n".join([header, *group]))
            tables = {}
            for k, values in vars(c).items():
                if k.isupper() and isinstance(values, dict):
                    tables[k] = {n: v for n, v in values.items() if n not in names}
                if k.isupper() and isinstance(values, tuple):
                    tables[k] = tuple(n for n in values if n not in names)
            with mock.patch.multiple(c, **tables, WRITTEN=c.WRITTEN.difference(names)):
                # Reproduce RGDYA's historical warning-only assignment for byte comparison only.
                def historical(key, values):
                    if key == "config_epssm" and values[key] == normal(key, "0.0775"):
                        return None
                    return inactive(key, values)
                with mock.patch.object(spec, "inactive", historical):
                    c.GENERATED.update(spec.load(c, path, replay=True))
                for n in names:
                    with self.subTest(case=n):
                        after = self.stage(n, "generated")
                        self.compare_replay(n, before[n], after)
                        print(n, len(after), "files identical")
                        if n == "RGNP6":
                            part = Path("package") / json.loads(after[Path("plan.json")])["partition_file"]
                            xml = Path("steps/streams.atmosphere")
                            nml = Path("forecast/namelist.atmosphere")
                            for file, old, new in [(part, b"0\n", b"1\n"), (xml, b'<var name="w" />', b""),
                                                   (nml, b"config_smdiv = 0.1", b"config_smdiv = 0.2")]:
                                self.assertIn(old, after[file])
                                broken = after.copy()
                                broken[file] = after[file].replace(old, new, 1)
                                for pair in ((before[n], broken), (broken, after)):
                                    with self.assertRaisesRegex(AssertionError, str(file)):
                                        self.compare_replay(n, *pair)
                            # Equal bad XML must fail the independent stream check.
                            for side in ("written", "generated"):
                                path = self.path / side / n / xml
                                path.write_bytes(after[xml].replace(b'<var name="w" />', b""))
                            broken = {**after, xml: path.read_bytes()}
                            with self.assertRaisesRegex(AssertionError, "wrong state stream"):
                                self.compare_replay(n, broken, broken)


    def test_staging(self):
        for name, case in c.GENERATED.items():
            if c.FLAVOUR not in case.precisions:
                continue
            self.inputs(case.run)
            with self.subTest(case=name):
                files = self.stage(name, "actual")
                plan = json.loads(files[Path("plan.json")])
                verify.trial(c, self.path / "actual" / name, plan, name, case.base, case.run, case.changes, c.FLAVOUR)
                if case.run.keep and case.run.keep != ("steps",):
                    self.assertEqual(plan["state_steps"], list(case.run.keep))
                self.assertEqual(plan.get("mpi_ranks", 1), case.run.ranks)
                self.assertEqual(spec.input_id(c, name), case.base)
                text = files[Path("forecast/namelist.atmosphere")].decode()
                for key, value in case.changes.items():
                    self.assertEqual(c.nml_value(text, key), value.strip("'"))
                self.assertEqual(written(c, name).values, case.run.values)
                if isinstance(case.run.partition, tuple):
                    path = self.path / "actual" / name / "package" / plan["partition_file"]
                    self.assertEqual(tuple(np.bincount(np.loadtxt(path, dtype=int))), case.run.partition)

    def row(self, **changes):
        template = next(line for line in (HERE / "cases.tsv").read_text().splitlines() if line.startswith("RGDS9\t"))
        fields = dict(zip(spec.HEADER, template.split("\t")))
        fields.update(name="TEST")
        fields.update(changes)
        return list(fields.values())

    @contextmanager
    def table(self, tags):
        rows = {line[:2]: line.split("\t", 2)[2] for line in (HERE / "probes.tsv").read_text().splitlines()[1:]}
        table = self.path / "lines.tsv"
        table.write_text("\n".join(["\t".join(spec.HEADER), *(rows[t] for t in tags)]))
        tables = {k: v.copy() if isinstance(v, dict) else v for k, v in vars(c).items()
                  if k.isupper() and isinstance(v, (dict, tuple))}
        for name in c.GENERATED:
            for k, v in tables.items():
                if isinstance(v, dict):
                    v.pop(name, None)
                else:
                    tables[k] = tuple(x for x in v if x != name)
        with mock.patch.multiple(c, **tables):
            c.GENERATED = spec.load(c, table, replay=rows[tags[-1]].endswith("\t-"))
            yield c.GENERATED[rows[tags[-1]].split("\t")[0]]

    def test_probes(self):
        lines = (HERE / "probes.tsv").read_text().splitlines()[1:]
        self.assertEqual(len(lines), 77)
        pairs = {"22": "21", "23": "21", "66": "65"}
        self.inputs()
        runs, seen = spec.index(c, {c.CASES[l.split("\t")[3]] for l in lines})
        for line in lines:
            tag, reason, row = line.split("\t", 2)
            tags = [pairs[tag], tag] if tag in pairs else [tag]
            with self.subTest(tag=tag), mock.patch.object(spec, "index", return_value=(runs, seen.copy())):
                if reason == "accept":
                    with self.table(tags) as case:
                        if c.FLAVOUR in case.precisions:
                            files = self.stage(case.name, tag)
                            verify.trial(c, self.path / tag / case.name, json.loads(files[Path("plan.json")]),
                                         case.name, case.base, case.run, case.changes, c.FLAVOUR)
                        else:
                            with self.assertRaisesRegex(ValueError, "not requested"):
                                self.stage(case.name, tag)
                else:
                    with self.assertRaises(ValueError) as error, self.table(tags):
                        self.fail(row)
                    self.assertIn(f"lines.tsv:{1 + len(tags)}:", str(error.exception))
                    self.assertIn(reason, str(error.exception))

    def test_independent_controls(self):
        configure = c.configure_rg
        def wrong(name, downloads, package):
            configure(name, downloads, package)
            path = package / "namelist.atmosphere"
            path.write_text(c.set_nml(path.read_text(), "config_smdiv", "0.23"))
        with mock.patch.object(c, "configure_rg", wrong), self.assertRaisesRegex(ValueError, "installed config_smdiv"):
            with self.table(["57"]):
                self.fail("both definitions inherited a broken default")

    def test_readback(self):
        install = spec.install
        def changed(module, case, base):
            install(module, case, base)
            module.LONG_CASES[case.name] = (7200, 3600)
        with mock.patch.object(spec, "install", changed), self.assertRaisesRegex(ValueError, "schedule"), self.table(["57"]):
            self.fail("accepted changed history")
        self.inputs()
        graph = c.graph_partition
        def moved(mesh, sizes, zones):
            return graph(mesh, (3408, 17, 3408, 3409), zones)
        with mock.patch.object(c, "graph_partition", moved), self.assertRaisesRegex(ValueError, "partition counts"):
            self.stage("RGCPNMPTINYP4", "wrong")

    def test_refusals(self):
        base = written(c, "RG")
        self.assertEqual(base.dt, 600)
        self.assertEqual(normal("config_lsm_scheme", "'sf_noah   '"), "sf_noah")
        self.assertNotEqual(written(c, "RGKFR48").key(), written(c, "RGKFV48").key())
        self.assertIn("swdnb", REG["fields"])
        self.assertNotIn("swdnb", base.history)
        self.assertIn("RGCPPOK", c.POOL_RANK_CASES)
        self.assertIn("JW30", c.JW_SPHERES)
        self.assertIn("dz", REG["init_soil"])
        self.assertIn("soil", c.INIT_CHANGES["RGSOIL5"])
        self.assertEqual(c.STREAMS_RUNS["RGPOHR"], (12, 7, 5))
        bad = [
            (dict(base="JW30"), "year 0000"),
            (dict(base="SCDZ20"), "custom layers"),
            (dict(base="RGCPTHAI"), "aerosol rewrite"),
            (dict(base="RGCPF06L80"), "fine levels"),
            (dict(namelist="config_radt_sw_scheme=off"), "LW without SW"),
            (dict(namelist="config_lsm_scheme=sf_noahmp config_noahmp_iopt_irr=1"), "forbids irr"),
            (dict(namelist="config_lsm_scheme=sf_noahmp config_noahmp_iopt_irrm=1"), "forbids irrm"),
            (dict(namelist="config_lsm_scheme=sf_noahmp config_noahmp_iopt_tdrn=1"), "forbids tdrn"),
            (dict(base="RGCPPOK"), "separate stream validation"),
            (dict(base="RGSOIL5"), "rewrites init"),
            (dict(steps="5", history="2400", restart="none"), "last step"),
            (dict(witness="differs:@1"), "empty"),
            (dict(witness="differs:swdnb@12"), "not written"),
            (dict(witness="differs:rho_zz@12"), "not written"),
            (dict(witness="differs:ni@1"), "not written"),
            (dict(namelist="config_number_of_sub_steps=3"), "even"),
            (dict(namelist="config_dt=300"), "separate"),
            (dict(namelist="config_smdiv=NaN"), "real"),
            (dict(namelist="config_monotonik=false"), "unknown"),
            (dict(namelist="config_pbl_scheme=bl_mynn config_sfclayer_scheme=sf_monin_obukhov"), "overridden"),
            (dict(namelist="config_smdiv=1d-1"), "unchanged"),
            (dict(namelist="config_lsm_scheme=sf_noah"), "unchanged"),
            (dict(namelist="config_convection_scheme=random"), "violates"),
            (dict(namelist="config_coef_3rd_order=1.2"), "violates"),
            (dict(namelist="config_radtlw_interval=02:00:00"), "second lw"),
            (dict(config_dt="300", history="3600", witness="differs:u@1"), "equal base time"),
            (dict(keep="1,2,13"), "retained"),
            (dict(restart="7+6"), "restart"),
            (dict(partition="5121,5120", ranks="2"), "10242"),
            (dict(partition="archive", ranks="4"), "archive"),
            (dict(precisions="16"), "64"),
            (dict(device="X"), "device"),
            (dict(streams="pool"), "unsupported streams")]
        for update, reason in bad:
            with self.subTest(update=update), self.assertRaisesRegex(ValueError, reason):
                spec.checked(c, self.row(**update), {"RG": base}, {}, {}, {}, replay=True)

    def test_registry_soil(self):
        path = self.path / "init.nc"
        with nc.Dataset(path, "w") as data:
            data.createDimension("nSoilLevels", 4)
            data.createVariable("dz", "f8", ("nSoilLevels",))[:] = [.1, .4, 1., 2.]
        with self.assertRaisesRegex(ValueError, "dz"):
            c.rewrite_init(path, soil=5)

    def test_duplicates(self):
        runs, seen = spec.index(c, {c.CASES["RG"]})
        def check(**fields):
            return spec.checked(c, self.row(**fields), runs, seen, {}, {}, replay=True)
        with self.assertRaisesRegex(ValueError, "RGDT3"):
            check(namelist="-", config_dt="180", history="2160", witness="differs:STATE@1")
        with self.assertRaisesRegex(ValueError, "RGP4"):
            check(namelist="-", keep="steps", history="3600", restart="7+0", ranks="4",
                  partition="sectors", witness="same")
        check(namelist="config_smdiv=0.19 config_visc4_2dsmag=.03")
        with self.assertRaisesRegex(ValueError, "same configuration as TEST"):
            check(name="OTHER", namelist="config_visc4_2dsmag=3e-2 config_smdiv=.190")
        path = self.path / "bad.tsv"
        path.write_text("\t".join(spec.HEADER) + "\n" + "\t".join(self.row(source="2")))
        with self.assertRaisesRegex(ValueError, "bad.tsv:2: TEST: .*line 2"):
            spec.load(c, path)

    def test_source(self):
        if "MPAS_SRC" not in os.environ:
            self.skipTest("MPAS_SRC does not name MPAS's source")
        src = Path(os.environ["MPAS_SRC"]) / "src"
        self.assertEqual(REG, extract.extract(src))
        with mock.patch.object(spec, "SOURCE", self.path / "absent"):
            for case in c.GENERATED.values():
                spec.check_source(case, spec.sources())

    def test_activity(self):
        base = written(c, "RG")
        for edits, dt, proof, reason in [
            ("config_epssm=0.2 config_smdiv=.16", "600", "u@10", "only prints"),
            ("config_smdiv=.16", "300", "u@2", "dt change"),
            ("config_smdiv=.16", "300", "STATE@1", "dt change"),
            ("config_radtlw_interval=01:00:00", "600", "u@2", "alarms differ"),
            ("config_smdiv=.16", "600", "xland@12", "writer not known"),
        ]:
            with self.subTest(edits=edits, proof=proof), self.assertRaisesRegex(ValueError, reason):
                spec.parse(c, self.row(namelist=edits, config_dt=dt, history="3600", witness="differs:"+proof), base)
        spec.parse(c, self.row(namelist="config_radtlw_interval=01:00:00", witness="differs:u@10"), base)

    def test_joint_alarms(self):
        base = written(c, "RG")
        edits = "config_radtlw_interval=01:00:00 config_radtsw_interval=01:00:00"
        with self.assertRaisesRegex(ValueError, "alarms differ"):
            spec.parse(c, self.row(namelist=edits, witness="differs:u@2"), base)
        spec.parse(c, self.row(namelist=edits, witness="differs:u@10"), base)

    def test_writers(self):
        run = written(c, "RG")
        run.values["config_bucket_update"] = "02:00:00"
        for name in ("i_rainc", "i_rainnc", "i_acswdnt"):
            with self.subTest(name=name):
                self.assertFalse(spec.writer(run, name, 12))
                self.assertTrue(spec.writer(run, name, 13))
        for name in ("cldfrac", "olrtoa", "acswdnb"):
            with self.subTest(name=name):
                self.assertTrue(spec.writer(run, name, 12))
        with mock.patch.dict(run.values, config_radt_cld_scheme="off"):
            self.assertFalse(spec.writer(run, "cldfrac", 13))
        run.values["config_convection_scheme"] = "off"
        self.assertFalse(spec.writer(run, "i_rainnc", 13))
        run.values["config_radt_sw_scheme"] = "off"
        self.assertFalse(spec.writer(run, "i_acswdnt", 13))
        run.values["config_radt_lw_scheme"] = "off"
        self.assertFalse(spec.writer(run, "cldfrac", 13))

    def test_bucket_boundary(self):
        base = written(c, "RGOV")
        row = self.row(base="RGOV", config_dt="720", steps="60", history="21600",
                       namelist="config_bucket_update=06:00:00", witness="differs:i_rainnc@30")
        with self.assertRaisesRegex(ValueError, "no active writer"):
            spec.parse(c, row, base)
        row[spec.HEADER.index("witness")] = "differs:i_rainnc@60"
        spec.parse(c, row, base)

    def test_source_layouts(self):
        base = written(c, "RG")
        for change in ("-", "smdiv=.16"):
            with self.subTest(change=change):
                row = self.row(ranks="2", namelist="-" if change == "-" else "config_"+change, witness="same")
                case = spec.parse(c, row, base)
                spec.check_source(case, {995: f"3\tdyn\tTEST\tRG\t{change}\tF12\tB\t2\tG"})
        for streams in ("diag", "swdnb"):
            with self.subTest(streams=streams):
                case = spec.parse(c, self.row(name="RGDS9", streams=streams), base)
                spec.check_source(case, spec.sources())

    def test_missing_source(self):
        source = self.path / "NEW_CASES.tsv"
        source.touch()
        with mock.patch.object(spec, "SOURCE", source), mock.patch.object(import_spec2, "HERE", self.path), \
                mock.patch.object(import_spec2, "reviews", return_value={n: [None] for n in range(155, 951)}):
            import_spec2.main()
        self.assertIn("950\t?\t", (self.path / "skipped.tsv").read_text())
        self.assertTrue((self.path / "imported.tsv").exists())

    def test_package_change(self):
        self.inputs()
        base = written(c, "RG")
        case = spec.parse(c, self.row(namelist="config_convection_scheme=off", witness="differs:u@12"), base)
        tables = {k: v.copy() if isinstance(v, dict) else v for k, v in vars(c).items()
                  if k.isupper() and isinstance(v, (dict, tuple))}
        with mock.patch.multiple(c, **tables):
            spec.install(c, case, base)
            c.GENERATED[case.name] = case
            pair = self.path/"outputs"/case.name, self.path/"outputs"/case.base
            for n, run in ((case.name, case.run), (case.base, base)):
                self.stage(n, "outputs")
                self.record(n, 12, run.fields(run.history) - {"xtime"}, int(n == case.name), history=True)
            self.assertIn("u@12", " ".join(witness.compare(*pair)))
            self.record(case.name, 12, base.fields(base.history) - {"xtime"}, 1, history=True)
            with self.assertRaisesRegex(ValueError, "field sets differ"):
                witness.compare(*pair)

    def test_combined(self):
        self.inputs()
        for name in ("RGFIX", "RG"):
            self.stage(name, "outputs")
            self.record(name, 10, ["u", "theta"], int(name == "RGFIX"), "steps" if name == "RG" else "forecast")
        lines = witness.compare(self.path/"outputs/RGFIX", self.path/"outputs/RG")
        self.assertIn("combined change", " ".join(lines))
        self.assertIn("LOCAL ONLY", " ".join(lines))

    def test_cadence(self):
        base = written(c, "RG")
        def parse(**edits):
            return spec.parse(c, self.row(**edits), base)
        self.assertEqual(parse(namelist="-", config_dt="300", history="3600", witness="differs:u@2").points,
                         [("state", 2, 1, ("u",))])
        self.assertEqual(parse(witness="differs:rainc@12").points, [("history", 12, 12, ("rainc",))])
        with self.assertRaisesRegex(ValueError, "not written"):
            parse(namelist="config_convection_scheme=off", witness="differs:rainc@12")
        with self.assertRaisesRegex(ValueError, "unchanged"):
            parse(namelist="config_radtlw_interval=0_00:30:00")
        with self.assertRaisesRegex(ValueError, "following step"):
            parse(config_dt="15", steps="121", history="1815", witness="differs:STATE@1")
        fine = written(c, "RGCPV48")
        self.assertEqual(spec.partition(c, fine, 8, "archive"), "archive")
        self.assertEqual(spec.partition(c, base, 4, "even"), (2561, 2561, 2560, 2560))

    def test_staging_variants(self):
        tables = {k: v.copy() if isinstance(v, dict) else v for k, v in vars(c).items()
                  if k.isupper() and isinstance(v, (dict, tuple))}
        with mock.patch.multiple(c, **tables):
            c.GENERATED = {}
            for name, keep, prec in (("LIST", "1,3,10", "64"), ("NONE", "-", "32"), ("PHASE", "steps", "64,32")):
                base = written(c, "RG120")
                row = self.row(name=name, base="RG120", config_dt="720", namelist="-", keep=keep,
                               steps="15", history="3600", ranks="2", partition="sectors",
                               precisions=prec, witness="same")
                case = spec.parse(c, row, base)
                spec.install(c, case, base)
                c.GENERATED[name] = case
            self.test_staging()

    def test_streams(self):
        self.inputs()
        tables = {k: v.copy() for k, v in vars(c).items() if k.isupper() and isinstance(v, dict)}
        tables.update({k: v for k, v in vars(c).items() if k.isupper() and isinstance(v, tuple)})
        with mock.patch.multiple(c, **tables):
            base = written(c, "RG")
            for stream, restart in (("diag", "none"), ("swdnb", "12+0")):
                name = stream.upper()
                row = self.row(name=name, streams=stream, restart=restart, keep="1,3,10")
                case = spec.parse(c, row, base)
                spec.install(c, case, base)
                c.GENERATED[name] = case
                files = self.stage(name, "streams")
                self.assertEqual(json.loads(files[Path("plan.json")])["state_steps"], [1, 3, 10])
                history = files[Path("forecast/stream_list.atmosphere.output")].decode().split()
                self.assertEqual(set(history), case.run.history)
                root = ET.fromstring(files[Path("forecast/streams.atmosphere")])
                self.assertEqual(c.stream(root, "restart").get("output_interval"),
                                 "none" if restart == "none" else c.duration(7200))

    def test_import(self):
        obj = dict(line=995, name="RGDS9", base="RG", verdict="RIGHT", kind=None, needs_code=False,
                   duplicate_of=None, inputs=[], needs_script_code=False, missing_port_code=False,
                   changes=dict(config_dynamics_split_steps=9, config_dt=600, streams="base"),
                   steps=12, history=7200, keep=[1, 2, 10], restart={"checkpoint": 12, "continue": 0},
                   ranks=1, partition="even", precisions=[64, 32], device="GPU", witness="differs:w,theta_m@10")
        self.assertEqual(import_spec2.convert(obj), self.row(name="RGDS9"))
        for change in (dict(needs_code=True), dict(missing_port_code=True), dict(needs_script_code=True),
                       dict(inputs=["new"]), dict(verdict="CHANGE", kind="INPUT"), dict(witness=None)):
            with self.assertRaises(ValueError):
                import_spec2.convert({**obj, **change})

        source = self.path / "NEW_CASES.tsv"
        source.write_text("\n" * 154 + "3\tdyn\tBADREAL\tRG\tsmdiv=0.1 or 0.2\tF12\tB\t1\tG\n"
                          "3\tdyn\tGOODREAL\tRG\tsmdiv=0.164\tF12\tB\t1\tG\n")
        reviews = {n: [None] for n in range(155, 950)}
        for n, name in ((155, "BADREAL"), (156, "GOODREAL")):
            reviews[n] = [dict(obj, line=n, name=name, changes=dict(config_smdiv=0.164, config_dt=600, streams="base"))]
        with mock.patch.object(spec, "SOURCE", source), mock.patch.object(import_spec2, "HERE", self.path), \
                mock.patch.object(import_spec2, "reviews", return_value=reviews):
            import_spec2.main()
        self.assertIn("155\tBADREAL\t", (self.path / "skipped.tsv").read_text())
        self.assertIn("GOODREAL\tRG", (self.path / "imported.tsv").read_text())

    def test_proposals(self):
        folder = spec.SOURCE.parent / "spec2"
        if not folder.is_dir():
            self.skipTest("review files absent")
        reviews = import_spec2.reviews(folder)
        ids = {int(line.split("\t")[0]) for line in (HERE / "skipped.tsv").read_text().splitlines()
               if line.endswith("\tmissing witness")}
        right = {n: reviews[n][0]["name"] for n in ids if reviews[n][0]["verdict"] == "RIGHT"}
        rows = (HERE / "witness_proposed.tsv").read_text().splitlines()[1:]
        self.assertEqual(len(rows), len(right))
        for row in rows:
            source, name, field, step, use, ref, sentence = row.split("\t")
            self.assertEqual(name, right.pop(int(source)))
            filename, line = ref.split(":")
            lines = (folder / filename).read_text().splitlines()
            i = int(line) - 1
            self.assertIn(sentence, lines[i])
            heading = next(l for l in reversed(lines[:i]) if re.match(r"^#+ +(Line +)?[0-9]{3}\b", l))
            self.assertIn(source, heading)
            self.assertIn(name, heading)
            if use == "no single case":
                self.assertIn(source, ("328", "330"))
            else:
                self.assertTrue(field.isidentifier() and int(step) > 0)

    def record(self, name, step, fields, value=0.0, phase="forecast", history=False, dt=600):
        directory = self.path / "outputs" / name / phase
        moment = datetime(2026, 10, 12) + timedelta(seconds=step * dt)
        template = "history.$Y-$M-$D_$h.$m.$s.nc" if history else "step.$Y-$M-$D_$h.$m.$s.nc"
        path = directory / c.expand(template, moment)
        with nc.Dataset(path, "w") as data:
            data.createDimension("Time", 1)
            data.createDimension("StrLen", 19)
            data.createDimension("nCells", 10242)
            xtime = data.createVariable("xtime", "S1", ("Time", "StrLen"))
            xtime[0] = np.frombuffer(c.stamp_of(moment).encode(), "S1")
            for field in fields:
                data.createVariable(field, f"f{c.FLOAT_BYTES}", ("Time", "nCells"))[:] = value
        return path

    def test_witness(self):
        self.inputs()
        for name in ("RG", "RGDS9"):
            self.stage(name, "outputs")
        pair = self.path / "outputs/RGDS9", self.path / "outputs/RG"
        fields = ("w", "theta_m")
        self.record("RGDS9", 10, fields)
        with self.assertRaisesRegex(ValueError, "RG: missing state step 10"):
            witness.compare(*pair)
        self.record("RG", 10, fields, phase="steps")
        self.record("RGDS9", 10, fields)
        with self.assertRaisesRegex(ValueError, "equal"):
            witness.compare(*pair)
        self.record("RGDS9", 10, fields, -0.0)
        result = witness.compare(*pair)
        self.assertIn("LOCAL ONLY", result.pop(0))
        self.assertEqual([line.split()[0] for line in result], ["w@10", "theta_m@10"])
        self.assertIn("record 0", result[1])
        path = self.record("RGDS9", 10, ("w",), -0.0)
        with self.assertRaisesRegex(ValueError, "missing .*theta_m"):
            witness.compare(*pair)
        path.unlink()
        with self.assertRaisesRegex(ValueError, "missing state step"):
            witness.compare(*pair)

    def test_files(self):
        self.inputs()
        for name in ("RG", "RGDS9"):
            self.stage(name, "outputs")
        pair = self.path / "outputs/RGDS9", self.path / "outputs/RG"
        fields = ("w", "theta_m")
        a = self.record("RGDS9", 10, fields, 1)
        b = self.record("RG", 10, fields, phase="steps")
        for file, old, new, reason in [
            (pair[0]/"plan.json", "step.$Y", "history.$Y", "bisection_template"),
            (pair[0]/"forecast/streams.atmosphere", '<var name="w" />', "", "state stream"),
            (pair[1]/"steps/namelist.atmosphere", "config_smdiv = 0.1", "config_smdiv = .23", "config_smdiv"),
            (pair[0]/"forecast/namelist.atmosphere", "config_dynamics_split_steps = 9", "", "missing"),
        ]:
            with self.subTest(file=file):
                text = file.read_text()
                self.assertIn(old, text)
                file.write_text(text.replace(old, new))
                with self.assertRaisesRegex(ValueError, reason):
                    witness.compare(*pair)
                file.write_text(text)
        for path in (a, b):
            with nc.Dataset(path, "a") as data:
                data["w"].missing_value = np.array([-9999, -998], dtype=data["w"].dtype)
                data["w"][0, 0] = -998
            with self.assertRaisesRegex(ValueError, "missing values in w@10"):
                witness.compare(*pair)
            with nc.Dataset(path, "a") as data:
                data["w"][0, 0] = 0
        for value, reason in [(np.nan, "nonfinite"), (np.inf, "nonfinite"),
                              (nc.default_fillvals["f8"], "missing values")]:
            self.record("RGDS9", 10, fields, value)
            with self.assertRaisesRegex(ValueError, reason):
                witness.compare(*pair)
        self.record("RGDS9", 10, fields, 1)
        for path, kind in [(a, "f4"), (b, "f8")]:
            with nc.Dataset(path, "a") as data:
                data.createVariable("u", kind, ("Time", "nCells"))[:] = 0
        with self.assertRaisesRegex(ValueError, "incompatible.*u"):
            witness.compare(*pair)
        with nc.Dataset(b, "a") as data:
            data.createVariable("extra", "i4", ("Time",))[:] = 1
        with self.assertRaisesRegex(ValueError, "field sets differ"):
            witness.compare(*pair)
        b.rename(b.with_name(b.name.replace("01.40", "01.30")))
        with self.assertRaisesRegex(ValueError, "unexpected state record"):
            witness.compare(*pair)

    def test_history(self):
        self.inputs()
        with self.table(["69"]) as case:
            pair = self.path/"outputs"/case.name, self.path/"outputs"/case.base
            for n in (case.name, case.base):
                self.stage(n, "outputs")
                self.record(n, 12, ["unrelated"], history=True)
            with self.assertRaisesRegex(ValueError, "missing history fields"):
                witness.compare(*pair)
            for n in (case.name, case.base):
                self.record(n, 12, case.run.fields(case.run.history), history=True)
            self.assertIn("rainc@12 history", " ".join(witness.compare(*pair)))

    def test_short_steps(self):
        self.inputs()
        with self.table(["70"]) as case:
            fields = "u w theta_m rho_zz theta rho pressure_p qv qc qi qr qs qg".split()
            for n in (case.name, case.base):
                self.stage(n, "outputs")
                self.record(n, 6, case.run.fields(case.run.history), history=True)
                for step in range(1, 11):
                    self.record(n, step, fields, int(n == case.name and step == 10), "steps")
            with self.assertRaisesRegex(ValueError, "differs.*u@10 state step 10"):
                witness.compare(self.path/"outputs"/case.name, self.path/"outputs"/case.base)

    def test_witness_import(self):
        import ref
        with mock.patch.dict(os.environ, CASE_LIST="RGDS9,RG"), mock.patch.object(ref, "WORK", self.path), \
                mock.patch.dict(sys.modules, spec=None), self.assertRaises(ImportError):
            ref.main()
        self.assertFalse((self.path / "pending-reference").exists())

    def test_reference_run(self):
        import ref
        self.inputs()
        for name in ("RGDS9", "RG"):
            self.stage(name, "outputs")
        self.record("RG", 10, ["w", "theta_m"], phase="steps")

        def run(label, selection):
            root = self.path / label
            meta = root / "build/metadata"
            meta.mkdir(parents=True)
            (root / "downloads").symlink_to(self.path)
            (root / "cpu.json").write_text("{}")
            (root / "build/SHA256SUMS").touch()
            (meta / "packages.tsv").touch()
            for core in ref.CORES:
                for suffix in ("command", "rebuild-options", "link"):
                    (meta / f"{core}.{suffix}.txt").touch()
            env = dict.fromkeys(("REF_TAG BUILD_ASSET BUILD_SHA256 RECIPE_SHA256 BASE_IMAGE IMAGE_ID "
                                 "DOCKER_SERVER GITHUB_REPOSITORY GITHUB_SHA GITHUB_RUN_ID GITHUB_RUN_ATTEMPT").split(), "x")
            copy = shutil.copytree
            def prepare(name, downloads, build, trial):
                copy(self.path / "outputs" / name, trial, symlinks=True)
            def compare(a, b, path, phases):
                path.write_text("identical")
            with mock.patch.dict(os.environ, CASE_LIST=selection, **env), \
                    mock.patch.multiple(ref, WORK=root, build_preload=mock.Mock(), command=lambda *a: "",
                                        apt_snapshot=dict, launch=lambda *a: (0, 0), compare_trials=compare,
                                        sha256=lambda p: verify.digest(p) if p.is_file() else "digest"), \
                    mock.patch.object(ref.subprocess, "run"), \
                    mock.patch.object(shutil, "copytree", lambda src, dst, *args, **kw:
                                      None if str(src).startswith("/repo/") else copy(src, dst, *args, **kw)), \
                    mock.patch.multiple(c, prepare=prepare, before_phase=mock.Mock(), after_phase=mock.Mock(),
                                        validate=mock.Mock()):
                ref.main()
            return root / "reference"

        self.record("RGDS9", 10, ["w", "theta_m"])
        with self.subTest("equal"), self.assertRaisesRegex(ValueError, "equal"):
            run("equal", "RGDS9,RG")
        self.assertFalse((self.path / "equal/reference").exists())
        with self.assertRaisesRegex(ValueError, "include witness base"):
            run("missing", "RGDS9")
        with mock.patch.object(witness, "compare", return_value=[]) as check:
            with self.assertRaisesRegex(ValueError, "empty witness"):
                run("empty", "RG,RGDS9")
            check.reset_mock()
            legacy = run("legacy", "RG")
            check.assert_not_called()
            self.assertFalse((legacy / "RG/witness.txt").exists())
        self.stage("RGFIX", "outputs")
        fields = ["w", "theta_m", "u", "theta"]
        self.record("RG", 10, fields, phase="steps")
        self.record("RGDS9", 10, fields, 1)
        self.record("RGFIX", 10, fields)
        with self.assertRaisesRegex(ValueError, "RGFIX equal"):
            run("second", "RGDS9,RGFIX,RG")
        self.assertFalse((self.path / "second/reference").exists())
        with redirect_stdout(StringIO()) as log, self.assertRaisesRegex(ValueError, "RGFIX equal"):
            run("first", "RGFIX,RGDS9,RG")
        pending = self.path / "first/pending-reference"
        for name, detail in (("RGFIX", "WITNESS FAILED"), ("RGDS9", "w@10")):
            result = (pending / name / "witness.txt").read_text()
            self.assertIn(detail, result)
            self.assertIn(name + "\n" + result, log.getvalue())
        self.assertFalse((pending / "SHA256SUMS").exists())
        self.assertFalse((pending.parent / "reference").exists())
        workflow = (CI.parent / ".github/workflows/mpasref.yml").read_text()
        self.assertIn(".ci-work/pending-reference/", workflow.split("if: failure()")[1])
        with mock.patch.object(witness, "compare", side_effect=[ValueError("one"), OSError("two")]), \
                self.assertRaisesRegex(ValueError, "RGFIX: one.*RGDS9: two"):
            run("both", "RGFIX,RGDS9,RG")
        self.record("RGFIX", 10, fields, 1)
        def blocked(directory, base):
            if directory.name == "RGFIX":
                (directory / "witness.txt").mkdir()
            return ["compared"]
        with mock.patch.object(witness, "compare", side_effect=blocked), self.assertRaisesRegex(ValueError, "RGFIX"):
            run("blocked", "RGFIX,RGDS9,RG")
        self.assertEqual((self.path / "blocked/pending-reference/RGDS9/witness.txt").read_text(), "compared\n")
        target = run("passed", "RGDS9,RGFIX,RG")
        self.assertIn("combined change", (target / "RGFIX/witness.txt").read_text())
        evidence = (target / "RGDS9/witness.txt").read_text()
        self.assertIn("w@10", evidence)
        self.assertNotIn("LOCAL ONLY", evidence)
        digest = verify.digest(target / "RGDS9/witness.txt")
        self.assertIn(f"{digest}  RGDS9/witness.txt", (target / "SHA256SUMS").read_text())

    def test_receipt(self):
        self.inputs()
        pair = []
        for name in ("RGDS9", "RG"):
            files = self.stage(name, "outputs")
            folder = self.path / "outputs" / name
            self.record(name, 10, ["w", "theta_m"], int(name == "RGDS9"),
                        "steps" if name == "RG" else "forecast")
            root = self.path / name
            root.mkdir()
            folder.rename(root / name)
            pair.append(root / name)
            info = dict(mpas=dict(commit=REG["commit"], precision=c.FLAVOUR),
                        build=dict(executables_sha256={"atmosphere": "a"}), run={}, environment={},
                        cases={name: dict(plan=json.loads(files[Path("plan.json")]), input_sha256="input",
                                          mesh_sha256="mesh", package_files_sha256={})})
            receipt = root / "provenance.json"
            receipt.write_text(json.dumps(info))
        self.assertEqual(len(witness.compare(*pair)), 2)
        for key in ("run", "environment"):
            info[key]["different"] = True
            receipt.write_text(json.dumps(info))
            with self.assertRaisesRegex(ValueError, "different provenance"):
                witness.compare(*pair)
            info[key].clear()
        info["build"]["executables_sha256"]["atmosphere"] = "b"
        receipt.write_text(json.dumps(info))
        with self.assertRaisesRegex(ValueError, "different provenance"):
            witness.compare(*pair)

    def test_first_step(self):
        self.inputs()
        with self.table(["64"]) as case:
            self.stage(case.name, "outputs")
            self.stage(case.base, "outputs")
            self.record(case.name, 1, spec.STATE, 301, dt=301)
            self.record(case.base, 1, spec.STATE, 600, phase="steps")
            result = witness.compare(self.path/"outputs"/case.name, self.path/"outputs"/case.base)
            self.assertIn("LOCAL ONLY", result.pop(0))
            self.assertEqual(result[0], "first step only (301 vs 600 seconds)")
            self.assertEqual(len(result), 5)

    def test_same_edit(self):
        self.inputs()
        case = spec.parse(c, self.row(name="RGDS9", witness="same"), written(c, "RG"))
        with mock.patch.dict(c.GENERATED, RGDS9=case):
            for name in (case.name, case.base):
                self.stage(name, "outputs")
                for stream, step, _, _ in case.points:
                    history = stream == "history"
                    fields = case.run.fields(case.run.history if history else verify.STATE) - {"xtime"}
                    phase = "steps" if name == case.base and not history else "forecast"
                    self.record(name, step, fields, phase=phase, history=history)
            result = witness.compare(self.path / "outputs/RGDS9", self.path / "outputs/RG")
        self.assertIn("no activity shown for: config_dynamics_split_steps", result[1])

    def test_same(self):
        self.inputs()
        name, parent = "RGCPNMPTINYP4", "RGCPNMP"
        fields = "u w theta_m rho_zz theta rho pressure_p qv qc qi qr qs qg ni nr".split()
        for n in (name, parent):
            self.stage(n, "outputs")
            for step in (1, 2, 10):
                self.record(n, step, fields, phase="forecast" if n == name else "steps")
        pair = self.path / "outputs" / name, self.path / "outputs" / parent
        result = witness.compare(*pair)
        self.assertIn("LOCAL ONLY", result.pop(0))
        self.assertEqual(result[0], f"same {45 * 10242} values")
        self.assertTrue(any("ni@10 state step 10" in line for line in result))
        plan = json.loads((pair[0] / "plan.json").read_text())
        part = pair[0] / "package" / plan["partition_file"]
        blocks = part.read_text()
        part.write_text(blocks.translate(str.maketrans("0123", "1230")))
        with self.assertRaisesRegex(ValueError, "partition counts"):
            witness.compare(*pair)
        part.write_text(blocks)
        for n in (name, parent):
            self.record(n, 2, spec.STATE, phase="forecast" if n == name else "steps")
        with self.assertRaisesRegex(ValueError, "missing state fields"):
            witness.compare(*pair)
        self.record(parent, 2, fields, phase="steps")
        self.record(name, 2, fields, 2.0)
        with self.assertRaisesRegex(ValueError, "differs.*u@2.*record 0"):
            witness.compare(*pair)
        for n in (name, parent):
            self.record(n, 12, ["u"], history=True)
        with self.assertRaisesRegex(ValueError, "unexpected history record"):
            witness.compare(*pair)


if __name__ == "__main__":
    unittest.main()
