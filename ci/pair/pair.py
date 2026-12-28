#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""MPAS and CPPMPAS in one job (ci/pair/README.md). Runs inside the container that ci/pair/host.sh starts.

    pair.py run            every case of CASE_LIST, one after another, each in a process of its own; the exit status is 0 only if all are SAME
    pair.py case CASE      one case: ci/ref.py's own main (MPAS, trials A and B), then CPPMPAS on the inputs of trial A
    pair.py prepare CASE   only the inputs, for `port.py regress`: /work/trial
"""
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

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import cases
import digest
import nc_same
import port
import ref

WORK = ref.WORK
VERDICTS = ("SAME", "DIFFERENT", "REFUSED", "CRASH", "TIMEOUT", "MPAS_INVALID", "NONDETERMINISTIC", "MPAS_CHANGED", "UNSUPPORTED", "INCOMPLETE", "NOT_RUN")
RESERVE = 300  # seconds a new case must find before the deadline


def signature(files):
    return {str(path): (s.st_ino, s.st_size, s.st_mtime_ns) for path in files for s in (path.stat(),)}


def names_in(path):
    """The first column of a list with comments: names of cases"""
    return {line.split()[0] for line in path.read_text().splitlines() if line.strip() and not line.startswith("#")}


def archived():
    """The cases whose full archive must exist: priority 1 and all that ever differed (CPPWRF's term d). Not a choice of the caller"""
    return names_in(HERE / "keep.tsv") | names_in(HERE / "differed.tsv")


def plant_of(text, selected=None):
    """(case, phase, file, variable, record) of PLANT, or None. A malformed one is an error"""
    if not text:
        return None
    match = re.fullmatch(r"(\w+):(\w+)/([^:]+):(\w+):(\d+)", text)
    if not match or match[1] not in cases.CASES:
        raise ValueError(f"PLANT {text!r} is not CASE:PHASE/FILE:VARIABLE:RECORD")
    return match[1], match[2], match[3], match[4], int(match[5])


def expect_of(text, precision):
    """{case: SHA-256 of the accepted manifest} for this precision, of EXPECT: `CASE:dbl:SHA256 ...`"""
    out = {}
    for item in text.split():
        match = re.fullmatch(r"(\w+):(dbl|sgl):([0-9a-f]{64})", item)
        if not match:
            raise ValueError(f"EXPECT {item!r}")
        if match[2] == precision:
            out[match[1]] = match[3]
    return out


def flip(path, variable, record):
    """The planted difference: the last bit of the last value of one record of one variable"""
    import netCDF4 as nc
    import numpy as np

    with nc.Dataset(path, "a") as data:
        data.set_auto_maskandscale(False)
        var = data.variables[variable]
        index = (record,) + tuple(n - 1 for n in var.shape[1:])
        raw = bytearray(np.asarray(var[index]).tobytes())
        raw[0] ^= 1
        var[index] = np.frombuffer(bytes(raw), var.dtype)[0]


class Pair(ref.Hooks):
    def __init__(self, case, out, environ=os.environ):
        self.case, self.out, self.environ = case, out, environ
        self.listing, self.manifests = {}, {}
        self.precision = {"double": "dbl", "single": "sgl"}[ref.FLAVOUR]
        self.result = {"stage": "preparing"}
        self.failed = WORK / "failed" / case
        self.planted, self.failure = 0, None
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
                port.expected(trial / name, plan, name)
                port.contents(trial / name, plan, name)
                port.command(Path("/"), trial / name, Path("/"), plan, name, Path("/"), lambda ranks: [])
        names = sorted(p.relative_to(trial / phase).as_posix() for p in (trial / phase).rglob("*") if p.is_symlink() or p.is_file())
        self.listing.setdefault(trial.name, {})[phase] = names
        self.stage(f"MPAS {trial.name} {phase}")

    def states(self, trial):
        return trial.parent / f"{trial.name}.states"

    def after(self, trial, phase):
        """cases.after_phase removes most states of a one-phase case. Here all of them are compared: a second name keeps them."""
        if phase == "forecast":
            self.states(trial).mkdir()
            for path in (trial / phase).glob("*.nc"):
                if not path.is_symlink():
                    os.link(path, self.states(trial) / path.name)

    def files(self, trial, phase):
        """What MPAS wrote in this phase, the removed states included"""
        found = port.written(trial / phase, self.listing[trial.name][phase])
        if phase == "forecast":
            found.update({path.name: path for path in self.states(trial).glob("*.nc") if path.name not in found})
        return dict(sorted(found.items()))

    def check(self, trial, plan, phase, files):
        """Names, records, times and headers of what one side wrote, against the case's own texts and MPAS's Registry"""
        run = trial / phase
        return (port.check_inventory(files, port.expected(run, plan, phase), plan, phase, (run / "streams.atmosphere").read_text())
                + port.check_contents(files, port.contents(run, plan, phase), run, run / port.start_file(plan, phase), self.precision, phase))

    def validated(self, trial):
        self.stage(f"digests of MPAS {trial.name}")
        plan = json.loads((trial / "plan.json").read_text())
        inputs, models = port.phases_of(plan)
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
        if self.failure or self.replayed:
            self.keep()  # before ci/ref.py removes the trial
        if self.replayed and self.replayed != expected["sha256"] and not isinstance(self.failure, port.Failed):
            self.failure = port.Failed("MPAS_CHANGED", f"MPAS's files are {expected['sha256']}, accepted were {self.replayed}")

    def candidate(self, trial, expected):
        plan = json.loads((trial / "plan.json").read_text())
        _, models = port.phases_of(plan)
        work = WORK / "port"
        if work.exists():
            shutil.rmtree(work)
        reference = {phase: self.files(trial, phase) for phase in models}
        guard = signature(path for phase in port_phases(plan) for path in self.files(trial, phase).values())
        exe = Path("/cppmpas") / ref.FLAVOUR
        runner = {"exe_dir": exe, "rrtmg": Path("/cppmpas/rrtmg"), "launcher": lambda ranks: [] if ranks == 1 else list(ref.mpiexec(ranks)),
                  "env": lambda ranks: dict(ref.MPI_ENV if ranks == 1 else ref.MPI_ENV_RANKS), "preload": ref.MVEC_PRELOAD, "boxed": WORK,
                  "limit": ref.raise_stack_limit, "deadline": float(self.environ["MODEL_DEADLINE"])}
        known = port.ancestors(trial, plan)
        self.result["cppmpas"] = {"commit": self.environ["CPPMPAS_COMMIT"], "pending_runs": True, "isolated": bool(runner.get("boxed")),
                                  "executables_sha256": {p.name: ref.sha256(p) for p in sorted(exe.iterdir())}}
        self.result["inputs"] = port.inputs_of(trial, plan, models, self.listing["A"])
        self.result["preload_sha256"] = ref.sha256(ref.MVEC_PRELOAD)
        listed, problems, compared, by_phase = [], [], 0, {}
        try:
            for phase in models:
                self.stage(f"CPPMPAS {phase}")
                files, odd = port.run_phase(runner, plan, phase, trial / phase, self.listing["A"][phase], work)
                self.plant(phase, files)
                self.stage(f"comparison {phase}")
                lines, count = port.compare_files(phase, reference[phase], files, nc_same.compare)
                compared += count
                by_phase[phase] = count
                lines += odd + self.check(trial, plan, phase, files)
                items = port.entries(phase, files, known)
                if any(name.endswith(".nc") for name in files):  # without one, compare_files has said so
                    lines += digest.compare(expected, digest.manifest(self.case, self.precision, expected["ranks"], items), [phase])
                listed += items
                problems += lines
                print(f"{phase}: {count} NetCDF files compared directly and by digest, {len(lines)} differences", *lines[:100], sep="\n", flush=True)
        finally:
            self.result["cppmpas"].update(seconds=runner.get("seconds", {}), commands=runner.get("commands", {}))
            if signature(map(Path, guard)) != guard:
                raise port.Failed("INCOMPLETE", "MPAS's files changed while CPPMPAS ran")
        if problems:
            raise port.Failed("DIFFERENT", "; ".join(problems[:50]))
        # once more over all phases: nothing was left out
        lines = digest.compare(expected, digest.manifest(self.case, self.precision, expected["ranks"], listed), models)
        if lines or compared != sum(name.endswith(".nc") for files in reference.values() for name in files):
            raise port.Failed("INCOMPLETE", f"{compared} files compared; {lines[:5]}")
        self.result["compared"] = {"phases": models, "netcdf_files": compared, "by_phase": by_phase, "inputs": [p for p in port_phases(plan) if p not in models]}

    def plant(self, phase, files):
        """PLANT=CASE:PHASE/FILE:VARIABLE:RECORD: one flipped bit in CPPMPAS's file, which the comparison must find and name"""
        spec = plant_of(self.environ.get("PLANT", ""))
        if not spec or spec[:2] != (self.case, phase):
            return
        if spec[2] not in files:
            raise port.Failed("INCOMPLETE", f"PLANT: no file {phase}/{spec[2]}")
        flip(files[spec[2]], *spec[3:])
        self.planted += 1
        self.result["planted"] = self.environ["PLANT"]
        print(f"PLANTED {self.environ['PLANT']}", flush=True)

    def keep(self):
        """Both sides of a case that is not SAME, for the artifact of 14 days"""
        if self.failed.exists():
            return
        self.failed.mkdir(parents=True)
        roots = [(WORK / "trials" / self.case, "mpas"), (WORK / "port", "cppmpas")]
        for root, name in roots:
            for path in sorted(root.rglob("*")) if root.is_dir() else ():
                if path.is_file() and not path.is_symlink() and "package" not in path.relative_to(root).parts:
                    copy = self.failed / name / path.relative_to(root)
                    copy.parent.mkdir(parents=True, exist_ok=True)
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
        for root, prefix in sources:
            for path in sorted(root.rglob("*")) if root.is_dir() else ():
                name = f"{prefix}/{path.relative_to(root)}"
                if path.is_file() and not path.is_symlink() and name not in names and path.stat().st_size < 4 * 1024 ** 2 and (
                        path.name.startswith(("namelist.", "streams.", "stream_list.", "log.")) or path.suffix in (".log", ".json", ".txt", ".diff", ".TBL")):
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
    if verdict not in ("SAME", "UNSUPPORTED"):
        pair.keep()
    evidence(case, out)
    cpu = json.loads((WORK / "cpu.json").read_text())
    pair.result.update(case=case, precision=pair.precision, verdict=verdict, reason=reason[:4000], attempt=os.environ["ATTEMPT"],
                       cpu={"vendor_id": cpu["vendor_id"], "model name": cpu["model name"]},
                       workflow={k: os.environ.get(k, "") for k in ("GITHUB_REPOSITORY", "GITHUB_SHA", "GITHUB_RUN_ID", "GITHUB_RUN_ATTEMPT")})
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
    except (OSError, ValueError, KeyError) as error:
        return {"case": case, "verdict": "INCOMPLETE", "reason": f"no result of this attempt: {error!r}", "attempt": attempt}


def run_all(selected, start=None):
    start = start or (lambda case, env, log: subprocess.run([sys.executable, str(Path(__file__).resolve()), "case", case], env=env, stdout=log,
                                                           stderr=subprocess.STDOUT).returncode)
    archive = set(os.environ.get("ARCHIVE_CASES", "").split()) | archived()
    plant_of(os.environ.get("PLANT", ""))
    replayed = expect_of(os.environ.get("EXPECT", ""), {"double": "dbl", "single": "sgl"}[ref.FLAVOUR])
    summary = []
    for case in selected:
        out = WORK / "result" / case
        out.mkdir(parents=True)  # must be new
        attempt = secrets.token_hex(16)
        began = time.time()
        free = shutil.disk_usage(WORK).free / 1024 ** 3
        needed = cases.DISK_GIB.get(case, 6) * (1.5 if case in cases.DISK_GIB else 1)
        if float(os.environ["MODEL_DEADLINE"]) - began < RESERVE or free < needed:
            result = {"case": case, "verdict": "NOT_RUN", "reason": f"{float(os.environ['MODEL_DEADLINE']) - began:.0f} s and {free:.0f} GiB left"}
        else:
            print(f"::group::{case}", flush=True)
            with (out / "job.log").open("wb") as log:
                status = start(case, {**os.environ, "ATTEMPT": attempt, "CASE_LIST": case, "REF_TAG": archive_tag(case)}, log)
            result = judge(out, case, attempt, status)
            print((out / "job.log").read_text(errors="replace")[-60000:], "::endgroup::", sep="\n", flush=True)
        result["wall_seconds"] = round(time.time() - began)
        reference = WORK / "reference"
        # MPAS's side of a difference is archived whoever asked for what; that of a planted difference or of a replay is no new reference
        if (case in archive or result["verdict"] == "DIFFERENT") and "planted" not in result and case not in replayed:
            if (reference / "SHA256SUMS").is_file():
                (WORK / "archive").mkdir(exist_ok=True)
                reference.rename(WORK / "archive" / case)
            elif result["verdict"] == "SAME":
                result.update(verdict="INCOMPLETE", reason="the archive that this case must have was not made")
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
    ref.build_preload()
    trial, build = WORK / "trial", WORK / "build"
    cases.prepare(case, WORK / "downloads", build, trial)
    hooks = Pair(case, WORK)
    plan = json.loads((trial / "plan.json").read_text())
    inputs, models = port.phases_of(plan)
    for phase in port_phases(plan):
        if phase != "tables":
            cases.before_phase(trial, phase)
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
