#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""MPAS and CPPMPAS in one job (ci/pair/README.md). Runs inside the container that ci/pair/host.sh starts.

    pair.py run            every case of CASE_LIST, one after another, each in a process of its own; the exit status is 0 only if all are SAME
    pair.py case CASE      one case: ci/ref.py's own main (MPAS, trials A and B), then CPPMPAS on the inputs of trial A
    pair.py prepare CASE   only the inputs, for `port.py regress`: /work/trial
"""
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import tarfile
import time
import traceback
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import audit
import cases
import digest
import nc_same
import port
import ref
import receipt

WORK = ref.WORK
VERDICTS = ("SAME", "PLANTED", "DIFFERENT", "REFUSED", "CRASH", "TIMEOUT", "MPAS_INVALID", "NONDETERMINISTIC", "MPAS_CHANGED", "UNSUPPORTED", "INCOMPLETE", "NOT_RUN")
SPOILS = {"value": 3, "reference": 3, "without": 2, "lose": 1, "extra": 1, "short": 0}  # kinds of SPOIL: how many of file, variable, record they name
RESERVE = 300  # seconds a new case must find before the deadline


def names_in(path):
    """The first column of a list with comments: names of cases"""
    return {line.split()[0] for line in path.read_text().splitlines() if line.strip() and not line.startswith("#")}


def archived():
    """The cases whose full archive must exist: priority 1 and all that ever differed (CPPWRF's term d). Not a choice of the caller"""
    return names_in(HERE / "keep.tsv") | names_in(HERE / "differed.tsv")


def plant_of(text):
    """(case, phase, file, variable, record) of PLANT, or None. A malformed one is an error"""
    if not text:
        return None
    match = re.fullmatch(r"(\w+):(\w+)/([^:]+):(\w+):(\d+)(?::(\d+))?", text)
    if not match or match[1] not in cases.CASES:
        raise ValueError(f"PLANT {text!r} is not CASE:PHASE/FILE:VARIABLE:RECORD")
    return match[1], match[2], match[3], match[4], int(match[5]), int(match[6]) if match[6] else -1


def expect_of(text, precision):
    """{case: SHA-256 of the accepted manifest} of a replay (replay.py): of this precision and at the accepted commit of this repository"""
    if not text:
        return {}
    match = re.fullmatch(r"(\w+):(dbl|sgl):([0-9a-f]{64}):([0-9a-f]{40})", text)
    if not match or match[2] != precision or match[4] != os.environ.get("GITHUB_SHA"):
        raise ValueError(f"EXPECT: wrong request, precision or data commit {text!r}")
    return {match[1]: match[3]}


def flip(path, variable, record, element=-1):
    """The planted difference: the last bit of the last value of one record of one variable"""
    import netCDF4 as nc
    import numpy as np

    with nc.Dataset(path, "a") as data:
        data.set_auto_maskandscale(False)
        var = data.variables[variable]
        if not var.dimensions or var.dimensions[0] != "Time" or record >= var.shape[0]:
            raise ValueError("not a time record")
        shape = var.shape[1:]
        index = (record,) + np.unravel_index(element if element >= 0 else int(np.prod(shape)) - 1, shape)
        raw = bytearray(np.asarray(var[index]).tobytes())
        raw[0] ^= 1
        var[index] = np.frombuffer(bytes(raw), var.dtype)[0]


def spoils_of(text):
    """[(kind, case, phase, file, variable, record, element)] of SPOIL (README.md, Spoiled runs). What a kind does not name is None"""
    out = []
    for word in text.split():
        match = re.fullmatch(r"(\w+)@(\w+):(\w+)(?:/([^:]+)(?::(\w+)(?::(\d+)(?::(\d+))?)?)?)?", word)
        if not match or match[2] not in cases.CASES or sum(x is not None for x in match.groups()[3:6]) != SPOILS.get(match[1]):
            raise ValueError(f"SPOIL {word!r}")
        out.append((*match.groups()[:5], int(match[6] or 0), int(match[7]) if match[7] else -1))
    if len(set(out)) != len(out):
        raise ValueError("SPOIL: a change twice")
    return out


def shorten(run):
    """The run ends one step early: its namelist says so"""
    path = run / "namelist.atmosphere"
    text = path.read_text()
    _, length, dt = port.inventory.clock(port.inventory.options(text))
    rest = length - dt
    text, n = re.subn(r"(?m)^(\s*config_run_duration\s*=\s*).*$", rf"\g<1>'{rest // 3600:02d}:{rest // 60 % 60:02d}:{rest % 60:02d}'", text)
    if n != 1 or rest <= 0:
        raise ValueError("SPOIL: no config_run_duration of two steps")
    path.write_text(text)


def drop(path, variable):
    """The file without one variable; everything else as it was"""
    import netCDF4 as nc

    whole = path.with_name(path.name + ".whole")
    path.rename(whole)
    with nc.Dataset(whole) as a, nc.Dataset(path, "w", format=a.data_model) as b:
        for data in (a, b):
            data.set_auto_maskandscale(False)
            data.set_auto_chartostring(False)
        b.setncatts({k: a.getncattr(k) for k in a.ncattrs()})
        for name, dim in a.dimensions.items():
            b.createDimension(name, None if dim.isunlimited() else dim.size)
        if variable not in a.variables:
            raise ValueError(f"no variable {variable}")
        for name, x in a.variables.items():
            if name != variable:
                atts = {k: x.getncattr(k) for k in x.ncattrs()}
                y = b.createVariable(name, x.dtype, x.dimensions, fill_value=atts.pop("_FillValue", None))
                y.set_auto_maskandscale(False)
                y.setncatts(atts)
                y[...] = x[...]
    whole.unlink()


def inputs_before(run, names=None):
    paths = run.rglob("*") if names is None else (run / n for n in names)
    result = {}
    for path in paths:
        if path.is_dir() and not path.is_symlink():
            continue
        if not path.is_file():
            raise port.Failed("MPAS_INVALID", f"{path}: missing or invalid input")
        result[path.relative_to(run).as_posix()] = (path.lstat().st_ino, str(path.resolve()), ref.sha256(path))
    return result


class Pair(ref.Hooks):
    preload_header = HERE / "preload.h"

    def __init__(self, case, out, environ=os.environ):
        self.case, self.out, self.environ = case, out, environ
        self.listing, self.manifests = {}, {}
        self.frozen, self.staged_inputs, self.origins = {}, {}, {}
        self.precision = {"double": "dbl", "single": "sgl"}[ref.FLAVOUR]
        self.result = {"stage": "preparing"}
        self.spoils = [s for s in spoils_of(environ.get("SPOIL", "")) if s[1] == case]
        if environ.get("SPOIL"):  # the whole batch is a test, whatever happens to this case
            self.result["spoiled"] = []
        self.failed = WORK / "failed" / case
        self.planted, self.failure = 0, None
        self.difference, self.reasons = None, {}
        self.ledger = {}
        self.replayed = expect_of(environ.get("EXPECT", ""), self.precision).get(case)

    def stage(self, text):
        self.result["stage"] = text
        self.result.setdefault("times", {})[text] = round(time.time())

    def before(self, trial, phase):
        plan = json.loads((trial / "plan.json").read_text())
        inputs, models = port.phases_of(plan)
        if trial.name not in self.manifests:  # before anything runs: is this a case that can be compared as a whole?
            self.manifests[trial.name] = None
            for name in models:
                run = trial / name
                streams = (run / "streams.atmosphere").read_text()
                names = ["namelist.atmosphere", "streams.atmosphere", *(x.attrib["name"] for x in ET.fromstring(streams).iter("file"))]
                texts = {n: ref.sha256(run / n) for n in names}
                nml = port.inventory.options((run / "namelist.atmosphere").read_text())
                self.frozen[trial, name] = json.dumps([plan, texts, nml, streams, port.expected(run, plan, name), port.contents(run, plan, name)])
                port.command(Path("/"), trial / name, Path("/"), plan, name, Path("/"), lambda ranks: [])
        run = trial / phase
        saved = self.staged_inputs[trial, phase] = inputs_before(run)
        self.listing.setdefault(trial.name, {})[phase] = sorted(saved)
        if phase in models:
            self.definition(trial, phase)
            receipt.staged(trial, phase, plan, saved, WORK / "build")
            inputs = self.ledger[trial, phase] = {}
            for name, (_, target, value) in saved.items():
                path = Path(target)
                if path.suffix == ".nc" and path.is_relative_to(trial) and path.relative_to(trial).parts[0] in port_phases(plan) and (run / name).is_symlink():
                    value = "trial:" + str(path.relative_to(trial))
                inputs[name] = value
            self.origins[trial, phase] = digest.header(run / port.start_file(plan, phase))
        self.stage(f"MPAS {trial.name} {phase}")

    def definition(self, trial, phase):
        plan, texts, *values = json.loads(self.frozen[trial, phase])
        if json.loads((trial / "plan.json").read_text()) != plan or any(ref.sha256(trial / phase / n) != h for n, h in texts.items()):
            raise port.Failed("MPAS_INVALID", f"{phase}: plan or stream texts changed")
        return values

    def states(self, trial):
        return trial.parent / f"{trial.name}.states"

    def after(self, trial, phase):
        """cases.after_phase removes most states of a one-phase case. Here all of them are compared: a second name keeps them."""
        before = self.staged_inputs[trial, phase]
        if inputs_before(trial / phase, before) != before:
            raise port.Failed("MPAS_INVALID", f"{phase}: staged inputs changed")
        port.written(trial / phase, before)
        if phase == "forecast":
            self.states(trial).mkdir()
            for path in (trial / phase).glob("*.nc"):
                if not path.is_symlink() and path.name not in before:
                    os.link(path, self.states(trial) / path.name)

    def files(self, trial, phase):
        """What MPAS wrote in this phase, the removed states included"""
        found = port.written(trial / phase, self.listing[trial.name][phase])
        if phase == "forecast":
            found.update({path.name: path for path in self.states(trial).glob("*.nc") if path.name not in found})
        return dict(sorted(found.items()))

    def check(self, trial, plan, phase, files):
        """Names, records, times and headers of what one side wrote, against the case's own texts and MPAS's Registry"""
        nml, streams, wanted, fields = self.definition(trial, phase)
        return (port.check_inventory(files, wanted, plan, phase, streams)
                + port.check_contents(files, fields, nml, self.origins[trial, phase], self.precision, phase, ref.plan_ranks(trial, phase)))

    def validated(self, trial):
        self.stage(f"digests of MPAS {trial.name}")
        plan = json.loads((trial / "plan.json").read_text())
        for root, phase in self.frozen:
            if trial == root:
                self.definition(trial, phase)
        inputs, models = port.phases_of(plan)
        proof = self.result.setdefault("mpas_preload", {})[trial.name] = {}
        for phase in port_phases(plan):
            log = trial / phase / ("build_tables.log" if phase == "tables" else "mpiexec.log")
            proof[phase] = port.preload(log.read_text(errors="replace").splitlines(), *receipt.process(plan, phase))
        known, listed, lines = port.ancestors(trial, plan), [], []
        for phase in port_phases(plan):
            files = self.files(trial, phase)
            if phase in models:
                lines += self.check(trial, plan, phase, files)
            listed += port.entries(phase, files, known)
        if lines:
            raise port.Failed("MPAS_INVALID", "; ".join(lines))
        self.manifests[trial.name] = digest.manifest(self.case, self.precision, plan.get("mpi_ranks", 1), listed)
        print(f"digests of MPAS {trial.name}: {self.manifests[trial.name]['sha256']} {self.manifests[trial.name]['counts']}", flush=True)

    def staged(self, case, replicas, target):
        trials = sorted(self.manifests)
        if trials != (["A"] if case in cases.ONE_TRIAL_CASES else ["A", "B"]):
            raise port.Failed("INCOMPLETE", f"trials {trials}")
        expected = self.manifests["A"]
        if len(trials) == 2:
            lines = digest.compare(expected, self.manifests["B"])
            if lines:
                raise port.Failed("NONDETERMINISTIC", "; ".join(lines[:20]))
            shutil.rmtree(replicas / "B")
            shutil.rmtree(replicas / "B.states")
        digest.save(self.out / "mpas.json.gz", expected)  # before CPPMPAS runs
        self.result.update(manifest_sha256=expected["sha256"], counts=expected["counts"], trials=len(trials))
        try:
            self.candidate(replicas / "A", expected)
            spec = plant_of(self.environ.get("PLANT", ""))
            if spec and spec[0] == self.case and self.planted != 1:
                raise port.Failed("INCOMPLETE", f"the planted difference happened {self.planted} times")
        except Exception as error:  # raised again by one(): MPAS's side is good, and ci/ref.py must finish its receipt and the archive
            self.failure = error
            if self.difference:
                later = f" then {getattr(error, 'verdict', type(error).__name__)} {error}" if error is not self.difference else ""
                self.failure = port.Failed("DIFFERENT", self.difference.reason[:3000] + later)
            elif self.planted and (self.planted != 1 or getattr(error, "verdict", "") != "PLANTED"):
                self.failure = port.Failed("INCOMPLETE", f"plant happened {self.planted} times: {error}")
        if self.failure or self.replayed:
            self.keep()  # before ci/ref.py removes the trial
        if self.replayed and self.replayed != expected["sha256"]:
            self.result["port_verdict"] = getattr(self.failure, "verdict", "INCOMPLETE" if self.failure else "SAME")
            self.failure = port.Failed("MPAS_CHANGED", f"MPAS's files are {expected['sha256']}, accepted were {self.replayed}")

    def candidate(self, trial, expected):
        plan = json.loads((trial / "plan.json").read_text())
        _, models = port.phases_of(plan)
        work = WORK / "port"
        if work.exists():
            shutil.rmtree(work)
        reference = {phase: self.files(trial, phase) for phase in models}
        answers = {phase: self.files(trial, phase) for phase in port_phases(plan)}
        exe = Path("/cppmpas") / ref.FLAVOUR
        runner = {"exe_dir": exe, "rrtmg": Path("/cppmpas/rrtmg"), "launcher": lambda ranks: [] if ranks == 1 else list(ref.mpiexec(ranks)),
                  "env": lambda ranks: dict(ref.MPI_ENV if ranks == 1 else ref.MPI_ENV_RANKS), "preload": ref.MVEC_PRELOAD, "boxed": WORK,
                  "limit": ref.raise_stack_limit, "deadline": float(self.environ["MODEL_DEADLINE"])}
        known = audit.parents(trial, plan)
        self.result["cppmpas"] = {"commit": self.environ["CPPMPAS_COMMIT"], "isolated": bool(runner.get("boxed")),
                                  "executables_sha256": {p.name: ref.sha256(p) for p in sorted(exe.iterdir())}}
        self.result["preparation"] = {
            phase: {name: item[2] for name, item in files.items()}
            for (root, phase), files in self.staged_inputs.items() if root == trial and phase not in models}
        self.result["inputs"] = port.inputs_of(trial, plan, models, self.listing["A"])
        ledger = {k: self.ledger[trial, k] for k in models}
        if self.result["inputs"] != ledger:
            raise port.Failed("MPAS_INVALID", "inputs changed before the port ran")
        digest.save(WORK / "reference" / self.case / "inputs.json", ledger)
        self.result["preload_sha256"] = runner["preload_sha256"] = ref.sha256(ref.MVEC_PRELOAD)
        self.result["rrtmg"] = {p.name: ref.sha256(p) for p in (exe.parent / "rrtmg").iterdir()}
        said = self.result["cppmpas"]["said"] = port.program(runner, plan.get("mpi_ranks", 1), work)
        if said != {"precision": self.precision, "pending_runs": True}:
            raise port.Failed("INCOMPLETE", f"not the build for pending comparisons in {self.precision}: {said}")
        runner["change"] = self.shorten
        compared, by_phase, outputs = 0, {}, {}
        try:
            for phase in models:
                self.stage(f"CPPMPAS {phase}")
                files, odd = port.run_phase(runner, plan, phase, trial / phase, self.listing["A"][phase], work)
                outputs[phase] = files
                self.spoil(phase, files, ("value", "without", "lose", "extra"))
                self.stage(f"comparison {phase}")
                lines, count = port.compare_files(phase, reference[phase], files, nc_same.compare)
                self.note(lines + odd, phase)  # at once: what follows can fail
                compared += count
                by_phase[phase] = count
                lines += odd + self.check(trial, plan, phase, files)
                lines += audit.compare(expected, phase, files, known)
                self.note(lines, phase)
                self.spoil(phase, reference[phase], ("reference",))  # after the comparison of this phase
                print(f"{phase}: {count} NetCDF files compared directly and by digest, {len(lines)} differences", *lines[:100], sep="\n", flush=True)
        finally:
            self.result["cppmpas"].update(seconds=runner.get("seconds", {}), commands=runner.get("commands", {}))
            self.result["cppmpas"]["run_lines"] = {
                p: port.run_lines(log.read_text(errors="replace").splitlines())
                for p in models if (log := work / p / "cppmpas.log").is_file()}
            # the second reader: MPAS's files are still those of the digests made before CPPMPAS ran, else nothing said about CPPMPAS counts
            if changed := [line for phase, files in answers.items() for line in audit.compare(expected, phase, files, known)]:
                self.difference = None
                self.result.pop("differed", None)
                (self.out / "difference.json").unlink(missing_ok=True)
                raise port.Failed("MPAS_INVALID", "MPAS's files are not those of its digests: " + "; ".join(changed[:20]))
        if len(self.spoils) != len(self.result.get("spoiled", [])):
            raise port.Failed("INCOMPLETE", f"SPOIL: only {self.result['spoiled']} happened")
        if self.difference:
            raise self.difference
        if "spoiled" in self.result:
            raise port.Failed("INCOMPLETE", f"SPOIL: {self.result['spoiled']}, and no difference was seen")
        # once more over all phases: nothing was left out
        if set(outputs) != set(models) or compared != sum(name.endswith(".nc") for files in reference.values() for name in files):
            raise port.Failed("INCOMPLETE", f"{compared} files compared")
        self.result["compared"] = {"phases": models, "netcdf_files": compared, "by_phase": by_phase, "inputs": [p for p in port_phases(plan) if p not in models]}

        spec = plant_of(self.environ.get("PLANT", ""))
        if spec and spec[0] == self.case and spec[1] in outputs:
            self.plant(spec, outputs, reference, expected, known)

    def shorten(self, phase, run):
        if any((s[0], s[2]) == ("short", phase) for s in self.spoils):
            shorten(run)
            self.result["spoiled"].append(f"short {phase}")

    def spoil(self, phase, files, kinds):
        """A wrong port or a damaged reference, for the proof that this route sees them (README.md, Spoiled runs)"""
        for kind, _, where, name, variable, record, element in self.spoils:
            if where == phase and kind in kinds:
                if (name in files) == (kind == "extra"):
                    raise port.Failed("INCOMPLETE", f"SPOIL: {phase}/{name} is {'there' if kind == 'extra' else 'not there'}")
                if kind == "without":
                    drop(files[name], variable)
                elif kind == "lose":
                    files.pop(name).unlink()
                elif kind == "extra":
                    some = next(path for key, path in files.items() if key.endswith(".nc"))
                    files[name] = Path(shutil.copyfile(some, some.with_name(name)))
                else:
                    flip(files[name], variable, record, element)
                self.result["spoiled"].append(f"{kind} {phase}/{name}" + (f":{variable}" if variable else ""))

    def note(self, lines, phase):
        """The difference as far as it is known, by phase, also on disk for the parent if this process dies"""
        if lines:
            self.reasons[phase] = "; ".join(lines[:50])[:1000]
            self.difference = port.Failed("DIFFERENT", "; ".join(self.reasons.values()))
            self.result["differed"] = True
            digest.save(self.out / "difference.json", {"reason": self.difference.reason[:3000], "attempt": self.environ["ATTEMPT"]})

    def plant(self, spec, outputs, reference, expected, known):
        import netCDF4 as nc
        import numpy as np

        _, phase, name, var, record, element = spec
        if name not in outputs[phase]:
            raise port.Failed("INCOMPLETE", f"PLANT: no file {phase}/{name}")
        path = outputs[phase][name]
        flip(path, var, record, element)
        self.planted += 1
        direct, lines = [], []
        for key, files in outputs.items():
            direct += port.compare_files(key, reference[key], files, nc_same.compare)[0]
            lines += audit.compare(expected, key, files, known)
        label = f"{phase}/{name}: {var}"
        if self.planted != 1 or lines != [f"{label}: values of record {record}"] or len(direct) != 2 or not direct[0].startswith(label + " value bytes differ in "):
            raise port.Failed("INCOMPLETE", f"unexpected plant differences {lines}, {direct}")
        with nc.Dataset(reference[phase][name]) as a, nc.Dataset(path) as b:
            for data in (a, b):
                data.set_auto_maskandscale(False)
                data.set_auto_chartostring(False)
            x, y = (np.asarray(d[var][record]) for d in (a, b))
            delta = np.bitwise_xor(np.frombuffer(x.tobytes(), "u1"), np.frombuffer(y.tobytes(), "u1"))
            offset = (x.size - 1 if element == -1 else element) * x.itemsize
            if np.flatnonzero(delta).tolist() != [offset] or delta[offset] != 1:
                raise port.Failed("INCOMPLETE", "wrong planted bit")
            index = [record, *map(int, np.unravel_index(offset // x.itemsize, x.shape))]
            bits = [v.ravel()[element].tobytes()[::-1].hex() for v in (x, y)]
        self.result.update(planted=self.environ["PLANT"], change=dict(phase=phase, file=name, variable=var, index=index, bits=bits, count=self.planted))
        raise port.Failed("PLANTED", f"{lines[0]}; {direct[1]}")

    def keep(self):
        """Both sides of a case that is not SAME, for the artifact of 14 days"""
        self.failed.mkdir(parents=True, exist_ok=True)
        roots = [(WORK / "trials" / self.case, "mpas"), (WORK / "port", "cppmpas")]
        for root, name in roots:
            for path in sorted(root.rglob("*")) if root.is_dir() else ():
                if path.is_file() and not path.is_symlink():
                    copy = self.failed / name / path.relative_to(root)
                    copy.parent.mkdir(parents=True, exist_ok=True)
                    if not copy.exists():
                        os.link(path, copy)


def archive_tag(case):
    return f"mpas842-{'dbl' if ref.FLAVOUR == 'double' else 'sgl'}-{case.lower()}-{os.environ.get('ARCHIVE_NUMBER') or '000'}"


def port_phases(plan):
    return list(plan.get("phases", cases.PHASES))


def evidence(case, out):
    """The recipe of the case, small: namelists, streams, plan, logs, ci/ref.py's provenance with every hash"""
    reference = WORK / "reference"
    if (reference / "provenance.json").is_file():
        shutil.copyfile(reference / "provenance.json", out / "provenance.json")
    sources = [(reference / case, "mpas"), (WORK / "trials" / case, "mpas"), (WORK / "port", "cppmpas")]
    with tarfile.open(out / "recipe.tar.gz", "w:gz") as tar:
        names = set()
        for name in ("packages.tsv", "build-SHA256SUMS"):
            path = reference / "build-metadata" / name
            if path.is_file():
                tar.add(path, "build/" + name)
        for root, prefix in sources:
            lists = set()
            for stream in root.rglob("streams.*"):
                if stream.is_file() and not stream.is_symlink():
                    try:
                        lists.update(stream.parent / x.attrib["name"] for x in ET.parse(stream).iter("file"))
                    except ET.ParseError:
                        pass
            for path in sorted(root.rglob("*")) if root.is_dir() else ():
                name = f"{prefix}/{path.relative_to(root)}"
                if path.is_file() and not path.is_symlink() and name not in names and (
                        name in ("cppmpas/program/log0", "cppmpas/program/log1") or
                        name in {f"cppmpas/{p}/end/result" for p in port.MODEL_PHASES} or
                        path in lists or path.name.startswith(("namelist.", "streams.", "stream_list.", "log.")) or path.suffix in (".log", ".json", ".txt", ".diff", ".TBL")):
                    names.add(name)
                    tar.add(path, name)


def one(case):
    """Runs in a process of its own; its last act is to write result.json with the attempt's token."""
    out = WORK / "result" / case
    pair, verdict, reason = Pair(case, out), "INCOMPLETE", ""
    os.environ["CASE_LIST"] = case
    try:
        ref.main(pair)
        if pair.failure:
            raise pair.failure
        verdict, reason = "SAME", ""
        if "compared" not in pair.result:
            verdict, reason = "INCOMPLETE", "the comparison did not take place"
    except port.Failed as error:
        verdict, reason = error.verdict, error.reason
    except (port.Unsupported, port.inventory.Unknown, port.registry.Unknown) as error:
        verdict, reason = "UNSUPPORTED", str(error)
    except Exception as error:  # any other end is no result
        traceback.print_exc()
        reason = f"{type(error).__name__}: {error}"
        if pair.result["stage"].startswith("MPAS "):
            verdict = "NONDETERMINISTIC" if "The two trials differ" in reason else "MPAS_INVALID"
        elif "The two trials differ" in reason:
            verdict = "NONDETERMINISTIC"
    if verdict != "SAME":
        pair.keep()
    evidence(case, out)
    cpu = json.loads((WORK / "cpu.json").read_text())
    pair.result.update(case=case, precision=pair.precision, verdict=verdict, reason=reason[:4000], attempt=os.environ["ATTEMPT"],
                       cpu={"vendor_id": cpu["vendor_id"], "model name": cpu["model name"]},
                       workflow={k: os.environ.get(k, "") for k in ("GITHUB_REPOSITORY", "GITHUB_SHA", "GITHUB_RUN_ID", "GITHUB_RUN_ATTEMPT")})
    if pair.replayed:
        pair.result["replay"] = True
    digest.save(out / "result.json", pair.result)
    return 0


def judge(out, case, attempt, status):
    """The result of one attempt; anything but a complete result of this attempt is INCOMPLETE"""
    try:
        result = json.loads((out / "result.json").read_text())
        if (result["case"], result["attempt"]) != (case, attempt) or status or result["verdict"] not in VERDICTS:
            raise ValueError(f"exit status {status}")
        if result["verdict"] == "SAME":
            held = digest.check(digest.load(out / "mpas.json.gz"))
            if held["sha256"] != result["manifest_sha256"] or held["case"] != case or not result["compared"]["netcdf_files"]:
                raise ValueError("the manifest is not that of the result")
            if not (out / "provenance.json").is_file():
                raise ValueError("no provenance.json")
        return result
    except (OSError, ValueError, KeyError, TypeError, EOFError) as error:
        return {"case": case, "verdict": "INCOMPLETE", "reason": f"no result of this attempt: {error!r}", "attempt": attempt}


def run_all(selected, start=None):
    start = start or (lambda case, env, log: subprocess.run([sys.executable, str(Path(__file__).resolve()), "case", case], env=env, stdout=log,
                                                           stderr=subprocess.STDOUT).returncode)
    archive = set(os.environ.get("ARCHIVE_CASES", "").split()) | archived()
    plant_of(os.environ.get("PLANT", ""))
    spoils_of(os.environ.get("SPOIL", ""))
    replayed = expect_of(os.environ.get("EXPECT", ""), {"double": "dbl", "single": "sgl"}[ref.FLAVOUR])
    if replayed and list(replayed) != list(selected):
        raise ValueError("EXPECT: another case")
    summary = []
    for case in selected:
        out = WORK / "result" / case
        out.mkdir(parents=True)  # must be new
        attempt = secrets.token_hex(16)
        began = time.time()
        free = shutil.disk_usage(WORK).free / 1024 ** 3
        needed = cases.DISK_GIB.get(case, 6) * (2 if case in cases.DISK_GIB else 1)
        if float(os.environ["MODEL_DEADLINE"]) - began < RESERVE or free < needed:
            result = {"case": case, "verdict": "NOT_RUN", "reason": f"{float(os.environ['MODEL_DEADLINE']) - began:.0f} s and {free:.0f} GiB left"}
        else:
            print(f"::group::{case}", flush=True)
            with (out / "job.log").open("wb") as log:
                status = start(case, {**os.environ, "ATTEMPT": attempt, "CASE_LIST": case, "REF_TAG": archive_tag(case)}, log)
            result = judge(out, case, attempt, status)
            print((out / "job.log").read_text(errors="replace")[-60000:], "::endgroup::", sep="\n", flush=True)
        if result["verdict"] == "INCOMPLETE":
            Pair(case, out).keep()
            if (WORK / "reference").exists():
                shutil.copytree(WORK / "reference", WORK / "failed" / case / "reference", copy_function=os.link)
            marker = out / "difference.json"
            if marker.exists() and (saved := json.loads(marker.read_text()))["attempt"] == attempt:
                cpu = json.loads((WORK / "cpu.json").read_text())
                result.update(verdict="DIFFERENT", differed=True, reason=saved["reason"] + " then " + result["reason"], cpu=cpu,
                              precision=Pair(case, out).precision, workflow={"GITHUB_RUN_ID": os.environ["GITHUB_RUN_ID"]})
        if os.environ.get("SPOIL"):  # known before the case ran: a process that died cannot make its difference a real one
            result.setdefault("spoiled", [])
        result["wall_seconds"] = round(time.time() - began)
        reference = WORK / "reference"
        # never the archive of files that are no longer what MPAS wrote
        if (case in archive or result.get("differed") or result["verdict"] == "DIFFERENT") and result["verdict"] != "MPAS_INVALID" and "spoiled" not in result:
            result["archive_required"] = True
            if (reference / "SHA256SUMS").is_file():
                (WORK / "archive").mkdir(exist_ok=True)
                reference.rename(WORK / "archive" / case)
            elif result["verdict"] == "SAME":
                result.update(verdict="INCOMPLETE", reason="the archive that this case must have was not made")
        digest.save(out / "result.json", result)
        line = f"VERDICT {case} {ref.FLAVOUR} {result['verdict']} {result.get('manifest_sha256', '')} {result.get('reason', '')[:500]}".rstrip()
        with (out / "job.log").open("a") as log:
            log.write(line + "\n")
        summary.append(result)
        digest.save(WORK / "result" / "summary.json", summary)
        for path in (reference, WORK / "trials", WORK / "port"):
            if path.exists():
                shutil.rmtree(path)
    print(*(f"VERDICT {r['case']} {r['verdict']} {r['wall_seconds']} s {r.get('reason', '')[:300]}" for r in summary), sep="\n", flush=True)
    return 0 if len(summary) == len(selected) and summary and all(r["verdict"] == "SAME" for r in summary) else 1


def prepare(case):
    """The inputs alone: as ref.main stages them, with the phases of init_atmosphere_model and build_tables"""
    ref.build_preload(Pair.preload_header)
    trial, build = WORK / "trial", WORK / "build"
    cases.prepare(case, WORK / "downloads", build, trial)
    hooks = Pair(case, WORK)
    plan = json.loads((trial / "plan.json").read_text())
    inputs, models = port.phases_of(plan)
    for phase in port_phases(plan):
        if phase != "tables":
            cases.before_phase(trial, phase)
        if phase in models:
            hooks.listing.setdefault(trial.name, {})[phase] = sorted(str(p.relative_to(trial / phase)) for p in (trial / phase).rglob("*") if p.is_file() or p.is_symlink())
            continue
        hooks.before(trial, phase)
        if phase == "tables":
            ref.build_tables(trial / phase, build / "bin" / "build_tables")
        elif phase in inputs:
            ref.launch(trial / phase, build / "bin" / "init_atmosphere_model")
    (trial / "listing.json").write_text(json.dumps(hooks.listing[trial.name]))


def main(argv):
    if argv == ["run"]:
        return run_all(cases.parse_cases(os.environ["CASE_LIST"]))
    if len(argv) == 2 and argv[0] == "case":
        return one(argv[1])
    if len(argv) == 2 and argv[0] == "prepare":
        prepare(argv[1])
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
