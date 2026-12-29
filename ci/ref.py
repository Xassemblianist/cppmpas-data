#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Run each selected case twice on one MPI rank, require identical outputs, and stage /work/reference.

Runs inside the container started by ci/host.sh, with the verified build in /work/build and the
verified case packages in /work/downloads.
"""
import difflib
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import resource
import shutil
import signal
import subprocess
import traceback
import sys
import threading
import time

import cases
from cases import levels
import nc_same

MPAS_COMMIT = "f34984b2c89353cf31c235b08d3b4acd96b37bb3"
CORES = ("init_atmosphere", "atmosphere")
# One rank needs only the self transport; this keeps UCX and the network out of MPI_Init.
MPI_ENV = {"OMPI_MCA_pml": "ob1", "OMPI_MCA_btl": "self"}
MPIEXEC = ("mpiexec", "--allow-run-as-root", "-n", "1")
# More than one rank (ci/cases.py PARALLEL_CASES): the ranks talk through shared memory (Open MPI 5's sm transport)
# and may share cores (a runner has 4 logical CPUs, which Open MPI may count as 2 cores).
MPI_ENV_RANKS = {"OMPI_MCA_pml": "ob1", "OMPI_MCA_btl": "self,sm"}


def mpiexec(ranks):
    return MPIEXEC if ranks == 1 else ("mpiexec", "--allow-run-as-root", "--oversubscribe", "-n", str(ranks))
WORK = Path("/work")
LEVEL_WORK = WORK / "levels"  # ci/sclev: the patched init_atmosphere_model
LEVEL_INIT = LEVEL_WORK / "build" / "bin" / "init_atmosphere_model"
# glibc libmvec's SSE4 vector log and log10 take an approximate reciprocal (rcpps) whose bits the hardware defines,
# so physics loops gfortran vectorises give different last bits on Intel and AMD runners (rg-003 Intel vs rg-001/002
# AMD differed from the first step). As CPPWRF does for WRF's references, every MPAS run preloads CPPWRF's
# tests/phys/libmvec_intel.cpp (ci/mvec_intel, copied from CPPWRF 7fac5bf with its headers, SHA256SUMS there): those
# two functions as an Intel CPU computes them, on every x86-64 CPU. The idealized dycore cases are unaffected.
# The single-precision (PRECISION=single, real*4) build also calls libmvec's 4-lane float functions in its vectorised
# REAL loops; _ZGVbN4vv_powf takes rcpps as the double log does. Its references preload the newer copy in
# ci/mvec_intel_r4 (CPPWRF 492d33c9 tests/phys/libmvec_intel.cpp with its headers: Intel's _ZGVbN2v_log,
# _ZGVbN2v_log10, _ZGVbN4vv_powf and the rsqrtps / rcpps functions acos, asin, tan, acosf, asinf, tanf), so that
# they too are the same on AMD and Intel runners. The double flavour keeps ci/mvec_intel unchanged.
FLAVOUR = os.environ.get("FLAVOUR", "double")
MVEC_SOURCES = {
    "double": ("ci/mvec_intel (CPPWRF 7fac5bf)", "CPPWRF tests/phys/libmvec_intel.cpp (Intel's _ZGVbN2v_log, "
               "_ZGVbN2v_log10)"),
    "single": ("ci/mvec_intel_r4 (CPPWRF 492d33c9)", "CPPWRF tests/phys/libmvec_intel.cpp (Intel's _ZGVbN2v_log, "
               "_ZGVbN2v_log10, _ZGVbN4vv_powf, _ZGVbN2v_acos, _ZGVbN2v_asin, _ZGVbN2v_tan, _ZGVbN4v_acosf, "
               "_ZGVbN4v_asinf, _ZGVbN4v_tanf)"),
}[FLAVOUR]
MVEC_PRELOAD = WORK / "libmvec_intel.so"


def build_preload(header=None):
    src = Path("/repo") / MVEC_SOURCES[0].split()[0]
    subprocess.run(["sha256sum", "--quiet", "-c", "SHA256SUMS"], cwd=src, check=True)
    subprocess.run(["g++", "-std=c++20", "-O2", "-ffp-contract=off", "-fPIC", "-shared", "-I", str(src),
                    *(["-include", str(header)] if header else []), str(src / "tests" / "phys" / "libmvec_intel.cpp"), "-o", str(MVEC_PRELOAD)], check=True)


def sha256(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def linked(directory):
    """What the links of a run directory lead to: {name: (file, SHA-256 or None if there is no such file)}. An earlier phase, the package and
    the build are read through them."""
    return {path.relative_to(directory).as_posix(): (str(path.resolve()), sha256(path) if path.is_file() else None)
            for path in sorted(directory.rglob("*")) if path.is_symlink() and not path.is_dir()}


def unwritten(directory, before):
    """No phase may write through a link: MPAS opens an existing file of an output stream for writing, or makes it anew when it may
    clobber it (mpas_io.F:400-421), and the file behind the link is part of the reference or of the next trial's input."""
    after = linked(directory)
    changed = [name for name, was in before.items() if after.get(name) != was]
    if changed:
        raise RuntimeError(f"{directory}: the run changed what these links lead to: {', '.join(changed)}")
    print(f"{directory.name}: {len(before)} linked files unchanged", flush=True)


def raise_stack_limit():
    # gfortran places automatic arrays on the stack; use the hard limit rather than the 8 MiB default.
    _, hard = resource.getrlimit(resource.RLIMIT_STACK)
    resource.setrlimit(resource.RLIMIT_STACK, (hard, hard))


class _Alive:
    """The process as the watchdog sees it: Popen.poll would take the exit status that wait4 below needs."""

    def __init__(self, pid):
        self.pid = pid

    def poll(self):
        try:
            return None if Path(f"/proc/{self.pid}/stat").read_text().rsplit(")", 1)[1].split()[0] != "Z" else 0
        except OSError:
            return 0


def run_measured(args, watcher=None, **kwargs):
    """Run args to completion; return (exit status, peak resident set size in KiB). wait4's ru_maxrss is the
    largest of the child and every descendant it waited for, so under mpiexec it is the model process's peak."""
    process = subprocess.Popen(args, **kwargs)
    if watcher:
        waiter = threading.Thread(target=watcher, args=(_Alive(process.pid),), daemon=True)
        waiter.start()
    _, status, usage = os.wait4(process.pid, 0)
    process.returncode = os.waitstatus_to_exitcode(status)
    return process.returncode, usage.ru_maxrss


# MPAS's line after every step (mpas_atm_core.F:819)
STEP_TIME = re.compile(r"Timing for integration step:\s*([0-9.Ee+-]+)\s*s")


def too_late(log, steps, now, deadline):
    """Why a model run of `steps` steps with this log cannot end by `deadline` (both in seconds since the epoch), or None. The steps
    left are taken to last as long as the mean of those done, without the first (it reads tables and pages in); before the second step
    is done only the clock decides."""
    if now >= deadline:
        return "the time for the model runs is over"
    text = log.read_text(errors="replace") if log.is_file() else ""
    done = [float(x) for x in STEP_TIME.findall(text)]
    if len(done) < 2 or len(done) >= steps:
        return None
    mean = sum(done[1:]) / (len(done) - 1)
    left = (steps - len(done)) * mean
    if now + left <= deadline:
        return None
    return f"{len(done)} of {steps} steps done, {mean:.0f} s each: {left:.0f} s left to compute, {deadline - now:.0f} s to the deadline"


def watch(process, directory, steps, deadline, stopped):
    """Ends the model run (its process group) as soon as too_late says so, so that the job still reports what it measured."""
    while process.poll() is None:
        time.sleep(20)
        if directory.name == "forecast":
            cases.drop_states(directory.parent, directory.name)
        reason = too_late(directory / "log.atmosphere.0000.out", steps, time.time(), deadline)
        if reason and process.poll() is None:
            stopped.append(reason)
            print(f"{directory.name}: stopped, {reason}", flush=True)
            os.killpg(process.pid, signal.SIGTERM)
            time.sleep(20)
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            return


def phase_steps(plan, phase):
    """The time steps of a model phase, 0 when the plan does not say."""
    if phase in ("steps", cases.SUITE_PHASE):
        return plan.get("bisection_steps", cases.STEPS)
    if phase == "forecast":
        return plan["forecast_steps"]
    if phase == cases.RESTART_PHASE and "restart_steps" in plan:
        return plan["restart_steps"]
    if "steps_per_run" in plan:
        return plan["steps_per_run"]
    return plan["restart_run"]["run_seconds"] // plan["dt_seconds"] if plan.get("restart_run") else 0


def launch(directory, binary, ranks=1, allow_errors=False, steps=0):
    started = time.monotonic()
    deadline = float(os.environ.get("MODEL_DEADLINE") or 0)  # ci/host.sh; not set: no watchdog
    stopped = []
    with (directory / "mpiexec.log").open("wb") as log:
        returncode, peak_kib = run_measured(
            [*mpiexec(ranks), str(binary)], cwd=directory, stdout=log, stderr=subprocess.STDOUT,
            env={**os.environ, **(MPI_ENV if ranks == 1 else MPI_ENV_RANKS), "LD_PRELOAD": str(MVEC_PRELOAD)},
            preexec_fn=raise_stack_limit,
            **({"start_new_session": True, "watcher": lambda p: watch(p, directory, steps, deadline, stopped)}
               if deadline and steps else {}))
    if stopped:
        raise RuntimeError(f"{directory}: {stopped[0]}")
    print(f"{directory.name}: {time.monotonic() - started:.1f} s, peak RSS {peak_kib} KiB", flush=True)
    logs = sorted(directory.glob("log.*.out"))
    errors = sorted(directory.glob("log.*.err"))
    # MPAS writes log.*.err only for error messages; a non-critical error (e.g. a stream that could not
    # be written) does not stop the model, so any .err file fails the run.
    # A case whose plan allows it (cases.STREAMS_CASES) writes such messages on purpose; the logs stay in the reference.
    if returncode or len(logs) != 1 or (errors and not allow_errors):
        for path in (directory / "mpiexec.log", *logs, *errors):
            tail = path.read_text(errors="replace").splitlines()[-80:]
            print(f"--- {path}", *tail, sep="\n", file=sys.stderr)
        raise RuntimeError(f"MPAS failed in {directory}: exit code {returncode}, "
                           f"{len(logs)} log files, {len(errors)} error logs")
    return round(time.monotonic() - started, 3), peak_kib


def build_tables(directory, binary):
    """MPAS's build_tables (src/core_atmosphere/utils/build_tables.F) in directory, as a user runs it: one serial
    process, no MPI launcher, with the run's libmvec preload and stack limit. It writes the four Thompson tables
    there. It reports a table it cannot create on stderr and still stops with status 0
    (atmphys_build_tables_thompson.F:45-49), so the tables and its closing message are checked here."""
    started = time.monotonic()
    with (directory / cases.TABLES_LOG).open("wb") as log:
        returncode, peak_kib = run_measured(
            [str(binary)], cwd=directory, stdout=log, stderr=subprocess.STDOUT,
            env={**os.environ, "LD_PRELOAD": str(MVEC_PRELOAD)}, preexec_fn=raise_stack_limit)
    text = (directory / cases.TABLES_LOG).read_text(errors="replace")
    missing = [name for name in cases.THOMPSON_TABLES if not (directory / name).is_file()]
    if returncode or missing or "Finished building all tables." not in text:
        print(f"--- {directory / cases.TABLES_LOG}", *text.splitlines()[-80:], sep="\n", file=sys.stderr)
        raise RuntimeError(f"build_tables failed in {directory}: exit code {returncode}, missing {missing}")
    return round(time.monotonic() - started, 3), peak_kib


def plan_ranks(trial, phase):
    """The ranks of a model phase: a case of cases.RESTART_BLOCKS restarts on others than it began."""
    plan = json.loads((trial / "plan.json").read_text())
    return plan["phase_ranks"][phase] if "phase_ranks" in plan else plan.get("mpi_ranks", 1)


def outputs(directory):
    return {path.relative_to(directory).as_posix(): path for path in directory.rglob("*")
            if path.is_file() and not path.is_symlink() and nc_same.is_netcdf(path)}


def compare_trials(first, second, receipt, phases):
    """Write every comparison to the receipt and raise if anything differs."""
    failures = files = 0
    with receipt.open("w") as log:
        def report(line):
            print(line, file=log, flush=True)

        for phase in phases:
            left, right = outputs(first / phase), outputs(second / phase)
            for name in sorted(left.keys() ^ right.keys()):
                report(f"DATA-DIFF {phase}/{name} written by one trial only")
                failures += 1
            for name in sorted(left.keys() & right.keys()):
                differences = list(nc_same.compare(left[name], right[name]))
                for difference in differences:
                    report(f"DATA-DIFF {phase}/{name} {difference}")
                report(f"DATA-SAME {phase}/{name}" if not differences else f"DATA-DIFF {phase}/{name}")
                failures += bool(differences)
                files += 1
            def texts(trial):
                return {p.name: p.read_bytes() for p in (trial / phase).iterdir() if p.is_file()
                        and not p.is_symlink() and not nc_same.is_netcdf(p) and not p.name.startswith(
                            ("log.", "mpiexec.log"))}
            left_text, right_text = texts(first), texts(second)
            for name in sorted(left_text.keys() | right_text.keys()):
                if left_text.get(name) != right_text.get(name):
                    report(f"TEXT-DIFF {phase}/{name}")
                    failures += 1
        report(f"{files} NetCDF files compared, {failures} differences")
    if failures or not files:
        raise RuntimeError(f"The two trials differ; see {receipt}")


def package_files(package):
    """The package's files; a case of ci/cases.py PARTITION_DIR_CASES keeps its partition file in a directory."""
    return sorted(path for path in package.rglob("*") if path.is_file())


def stage_trial(trial, target):
    package = trial / "package"
    shutil.copyfile(trial / "plan.json", target / "plan.json")
    (target / "package").mkdir()
    plan = json.loads((trial / "plan.json").read_text())
    # the limited-area cases' first-guess files (4 GB) are inputs of the `inputs` release, whose SHA-256 the receipt
    # lists (lbc_first_guess_sha256), and so are the SST-update cases' surface files (sfc_first_guess_sha256) and the
    # IAU cases' second analysis (iau_first_guess_sha256), the GOCART cases' aerosol climatology (gocart_sha256); the
    # package holds the rest
    skip = {plan["mesh"], *plan.get("lbc", {}).get("first_guess", []), *plan.get("sfc", {}).get("first_guess", []),
            *plan.get("iau", {}).get("first_guess", []), *([plan["gocart"]["file"]] if plan.get("gocart") else [])}
    for path in package_files(package):
        if path.name not in skip:
            copy = target / "package" / path.relative_to(package)
            copy.parent.mkdir(exist_ok=True)
            shutil.copyfile(path, copy)
    patches = []
    for phase in cases.plan_phases(plan):
        directory = target / phase
        directory.mkdir()
        for path in sorted((trial / phase).rglob("*")):  # RGDIR's streams write into directories
            if path.is_file() and not path.is_symlink():
                copy = directory / path.relative_to(trial / phase)
                copy.parent.mkdir(parents=True, exist_ok=True)
                os.link(path, copy)
                original = package / path.name
                if path.name.startswith(cases.PACKAGE_PREFIXES) and original.is_file():
                    patches.extend(difflib.unified_diff(
                        original.read_text().splitlines(keepends=True), path.read_text().splitlines(keepends=True),
                        f"package/{path.name}", f"{phase}/{path.name}"))
    (target / "configuration.diff").write_text("".join(patches))


def command(*args):
    return subprocess.run(args, check=True, capture_output=True, text=True).stdout.strip()


def apt_snapshot():
    text = Path("/repo/ci/Dockerfile").read_text()
    snapshot = re.search(r"snapshot\.debian\.org/archive/debian/(\w+)/", text)
    release = re.search(r"\b([0-9a-f]{64})\s+/var/lib/apt/lists/\S+_InRelease", text)
    return {"snapshot": snapshot[1], "inrelease_sha256": release[1]}


def level_init(trial, plan, build):
    """Build the patched init_atmosphere_model once a job and prove it on this case's mesh; what the receipt says of it."""
    if not LEVEL_INIT.exists():
        levels.build(LEVEL_WORK, FLAVOUR, build / "metadata")
    published = build / "bin" / "init_atmosphere_model"
    proof = levels.prove(trial, plan["init_file"], plan["layers"], launch, {"published": published, "patched": LEVEL_INIT}, nc_same.compare, WORK / "level-proof")
    return {"patch_sha256": sha256(levels.PATCH), "executable_sha256": sha256(LEVEL_INIT), "phase": "init", "proof": proof}


class Hooks:
    """What ci/pair/pair.py adds between the steps of main; the reference itself does not change."""

    preload_header = None

    def before(self, trial, phase):
        """The run directory is staged, nothing has run in it."""

    def after(self, trial, phase):
        """The phase has ended well; cases.after_phase has not yet removed anything."""

    def validated(self, trial):
        """cases.validate has passed."""

    def staged(self, case, replicas, target):
        """The trials agree and trial A is staged in `target`; both are deleted afterwards."""


def main(hooks=Hooks()):
    downloads, build, target = WORK / "downloads", WORK / "build", WORK / "reference"
    selected = cases.parse_cases(os.environ["CASE_LIST"])
    generated = [cases.GENERATED[name] for name in selected if name in cases.GENERATED]
    for case in generated:
        if case.base not in selected:
            raise ValueError(f"{case.name}: include witness base {case.base} in CASE_LIST")
    if generated:
        from spec import witness
        target = WORK / "pending-reference"
    target.mkdir()
    build_preload(hooks.preload_header)
    meta = target / "build-metadata"
    shutil.copytree(build / "metadata", meta, ignore=shutil.ignore_patterns("*.build.log"))
    for core in CORES:
        subprocess.run(["zstd", "-q", "-19", str(build / "metadata" / f"{core}.build.log"),
                        "-o", str(meta / f"{core}.build.log.zst")], check=True)
    shutil.copyfile(build / "SHA256SUMS", meta / "build-SHA256SUMS")
    recipe = target / "recipe"
    shutil.copytree("/repo/ci", recipe / "ci", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree("/repo/.github/workflows", recipe / "workflows")
    packages = dict(line.split("\t", 1) for line in (meta / "packages.tsv").read_text().splitlines())
    receipt = {
        "tag": os.environ["REF_TAG"],
        "mpas": {"version": "8.4.2", "commit": MPAS_COMMIT, "precision": FLAVOUR},
        "build": {
            "asset": os.environ["BUILD_ASSET"], "asset_sha256": os.environ["BUILD_SHA256"],
            "recipe_sha256": os.environ["RECIPE_SHA256"],
            "make_commands": {core: (meta / f"{core}.command.txt").read_text().strip() for core in CORES},
            "make_options": {core: (meta / f"{core}.rebuild-options.txt").read_text() for core in CORES},
            "link_commands": {core: (meta / f"{core}.link.txt").read_text().strip() for core in CORES},
            "executables_sha256": {**{core: sha256(build / "bin" / f"{core}_model") for core in CORES},
                                   "build_tables": sha256(build / "bin" / "build_tables")},
        },
        "run": {
            "launcher": " ".join(MPIEXEC), "mpi_ranks": 1, "openmp": False, "openacc": False,
            "mpi_environment": MPI_ENV, "mpi_version": command("ompi_info", "--version"),
            "stack_limit": "raised to the hard limit",
            "ld_preload": {"library": MVEC_SOURCES[1], "sources": MVEC_SOURCES[0], "sha256": sha256(MVEC_PRELOAD)},
            "environment": {key: os.environ.get(key, "") for key in ("LC_ALL", "TZ", "OMP_NUM_THREADS")},
            "io": "SMIOL with PnetCDF (CDF-5)", "glibc_tunables": os.environ.get("GLIBC_TUNABLES", ""),
            "glibc": platform.libc_ver()[1],
        },
        "environment": {
            "container_base": os.environ["BASE_IMAGE"], "container_image_id": os.environ["IMAGE_ID"],
            "apt": apt_snapshot(), "package_versions": packages,
            "kernel": platform.release(), "docker_server": os.environ["DOCKER_SERVER"],
            "runner": {key: os.environ.get(key, "") for key in (
                "RUNNER_ENVIRONMENT", "RUNNER_OS", "RUNNER_ARCH", "ImageOS", "ImageVersion")},
            "cpu": json.loads((WORK / "cpu.json").read_text()),
        },
        "workflow": {key: os.environ[key] for key in (
            "GITHUB_REPOSITORY", "GITHUB_SHA", "GITHUB_RUN_ID", "GITHUB_RUN_ATTEMPT")},
        "comparison": {
            "trials": min(1 if case in cases.ONE_TRIAL_CASES else 2 for case in selected),
            # one trial, compared with nothing: no reference before ci/acceptance.py has made a record of it and a second release
            "provisional_cases": [case for case in selected if case in cases.ONE_TRIAL_CASES],
            "rule": "same NetCDF format, dimensions, variables, attributes and value bytes, in file order",
            "random_global_attributes": ["file_id", "parent_id (its leading file_id lines)"],
        },
        "cases": {},
    }
    for case in selected:
        case_path = target / case
        case_path.mkdir()
        replicas = WORK / "trials" / case
        timings, peaks = {}, {}
        trials = ("A",) if case in cases.ONE_TRIAL_CASES else ("A", "B")
        for trial in trials:
            trial_path = replicas / trial
            cases.prepare(case, downloads, build, trial_path)
            timings[trial], peaks[trial] = {}, {}
            plan = json.loads((trial_path / "plan.json").read_text())
            phases = cases.plan_phases(plan)
            if "layers" in plan and trial == "A":  # an init with level heights of our own (ci/sclev)
                level_receipt = level_init(trial_path, plan, build)
            for phase in phases:
                if phase == "tables":
                    hooks.before(trial_path, phase)
                    print(f"{case}/{trial}/{phase}: build_tables", flush=True)
                    links = linked(trial_path / phase)
                    timings[trial][phase], peaks[trial][phase] = build_tables(
                        trial_path / phase, build / "bin" / "build_tables")
                    unwritten(trial_path / phase, links)
                    hooks.after(trial_path, phase)
                    continue
                core = "init_atmosphere" if phase in cases.INIT_CORE_PHASES else "atmosphere"
                cases.before_phase(trial_path, phase)
                hooks.before(trial_path, phase)
                # a multi-rank case runs its model phases on plan["mpi_ranks"] ranks, its init on one
                ranks = 1 if core == "init_atmosphere" else plan_ranks(trial_path, phase)
                print(f"{case}/{trial}/{phase} on {ranks} MPI rank{'s' if ranks > 1 else ''}", flush=True)
                links = linked(trial_path / phase)
                timings[trial][phase], peaks[trial][phase] = launch(
                    trial_path / phase, LEVEL_INIT if phase == "init" and "layers" in plan else build / "bin" / f"{core}_model", ranks,
                    phase in json.loads((trial_path / "plan.json").read_text()).get("allow_errors", []),
                    0 if core == "init_atmosphere" else phase_steps(json.loads((trial_path / "plan.json").read_text()), phase))
                unwritten(trial_path / phase, links)
                hooks.after(trial_path, phase)
                cases.after_phase(trial_path, phase)
            cases.validate(trial_path)
            hooks.validated(trial_path)

        if len(trials) == 2:
            compare_trials(replicas / "A", replicas / "B", case_path / "determinism.txt", phases)
        else:
            (case_path / "determinism.txt").write_text(cases.ONE_TRIAL_NOTE)
        if cases.PARALLEL_CASES.get(case, (case, 1))[0] in cases.RESTART_CASES:
            # MPAS's restarted run against its own uninterrupted forecast, recorded (cases.continuity; a multi-rank
            # case's restart phase is its one-rank case's)
            lines = cases.continuity(replicas / "A")
            (case_path / "continuity.txt").write_text("\n".join(lines) + "\n")
            print(*[line for line in lines if not line.startswith("DIFF ")], sep="\n", flush=True)
        stage_trial(replicas / "A", case_path)
        plan = json.loads((case_path / "plan.json").read_text())
        input_asset = downloads / cases.CASES[case][1]
        receipt["cases"][case] = {
            "input_asset": input_asset.name, "input_sha256": sha256(input_asset),
            "mesh": plan["mesh"], "mesh_sha256": sha256(replicas / "A" / "package" / plan["mesh"]),
            "partition": ("none (one rank reads no graph partition file)" if plan.get("mpi_ranks", 1) == 1 else {
                "file": plan["partition_file"], "sha256": sha256(case_path / "package" / plan["partition_file"]),
                "mpi_ranks": plan["mpi_ranks"], "launcher": " ".join(mpiexec(plan["mpi_ranks"])),
                "mpi_environment": MPI_ENV_RANKS,
                **({"phase_ranks": plan["phase_ranks"]} if "phase_ranks" in plan else {}),
                **({"restart_file": plan["restart_partition_file"], "restart_sha256": sha256(case_path / "package" / plan["restart_partition_file"])}
                   if "restart_partition_file" in plan else {}),
                "one_rank_phases": [p for p in ("static", "init") if p in cases.plan_phases(plan)]}),
            "package_files_sha256": {
                p.relative_to(case_path / "package").as_posix(): sha256(p) for p in package_files(case_path / "package")},
            "trials": len(trials), "seconds": timings, "peak_rss_kib": peaks, "plan": plan,
        }
        if "layers" in plan:
            receipt["cases"][case]["level_init"] = level_receipt
        # a multi-rank case's inputs are its one-rank case's
        base = cases.FORM_CASES[case][0] if case in cases.FORM_CASES else cases.STREAMS_CASES.get(case, case)
        base = cases.PARALLEL_CASES.get(base, (base, 1))[0]
        if base in cases.LBC_CASES:
            receipt["cases"][case]["lbc_first_guess_sha256"] = {
                release_name: sha256(downloads / release_name) for release_name, _ in cases.LBC_CASES[base][1]}
            receipt["cases"][case]["region_tool_sha256"] = {
                name: sha256(downloads / name)
                for name in ((cases.CASES[base][1],) if base in cases.FINE_CASES and base not in cases.make_mesh.CUT_POINTS else ("mpas-limited-area-657d897.tar.gz",))}
        if base in cases.JW_GRIDS:
            receipt["cases"][case]["grid_source_sha256"] = {cases.TINY_SOURCE[0]: sha256(downloads / cases.TINY_SOURCE[0])}
        if base in cases.make_mesh.ROTATED:
            tool = cases.make_mesh.TOOLS_ARCHIVE
            receipt["cases"][case]["region_tool_sha256"] = {tool: sha256(downloads / tool)}
        if base in cases.SFC_CASES:
            receipt["cases"][case]["sfc_first_guess_sha256"] = {
                release_name: sha256(downloads / release_name) for release_name, _ in cases.SFC_CASES[base][1]}
        if base in cases.IAU_CASES:
            release_name = cases.IAU_CASES[base]["analysis"][0]
            receipt["cases"][case]["iau_first_guess_sha256"] = {release_name: sha256(downloads / release_name)}
        if plan.get("geog_datasets"):
            receipt["cases"][case]["geog_sha256"] = {
                f"{name}.tar.bz2": sha256(downloads / f"{name}.tar.bz2") for name in plan["geog_datasets"]}
        if plan.get("ugwp"):
            # NCAR's topo_ugwp data set (the init's GSL orography) and, with the non-stationary drag, ugwp_limb_tau.nc
            receipt["cases"][case]["ugwp_inputs_sha256"] = {
                name: sha256(downloads / name)
                for name in [plan["ugwp"]["topo"]] + ([plan["ugwp"]["ngw_file"]] if plan["ugwp"].get("ngw_file") else [])}
        if plan.get("gocart"):
            # NCAR's GOCART aerosol climatology, read by the init (ci/cases.py GOCART_CASES)
            receipt["cases"][case]["gocart_sha256"] = {plan["gocart"]["file"]: sha256(downloads / plan["gocart"]["file"])}
        if plan.get("thompson_tables"):
            receipt["cases"][case]["thompson_tables_sha256"] = {
                name: sha256(case_path / "tables" / name) for name in plan["thompson_tables"]}
        print((case_path / "determinism.txt").read_text().rstrip(), flush=True)
        hooks.staged(case, replicas, case_path)
        shutil.rmtree(replicas)

    (target / "provenance.json").write_text(json.dumps(receipt, indent=2) + "\n")
    if generated:
        failures = []
        for case in generated:
            directory = target / case.name
            try:
                if receipt["cases"][case.name]["plan"]["case"] != case.name:
                    raise ValueError("wrong witness plan")
                lines = witness.compare(directory, target / case.base)
                if not lines or not any(line.strip() for line in lines):
                    raise ValueError("empty witness")
            except Exception as e:
                if not isinstance(e, (ValueError, OSError)):  # the checker itself failed
                    traceback.print_exc()
                # Finish the other comparisons even if this case cannot be read.
                lines = [f"WITNESS FAILED: {e}"]
                failures.append(f"{case.name}: {e}")
            print(case.name, *lines, sep="\n", flush=True)
            try:
                (directory / "witness.txt").write_text("\n".join(lines) + "\n")
            except OSError as e:
                failures.append(f"{case.name}: {e}")
        if failures:
            raise ValueError("; ".join(failures))
    with (target / "SHA256SUMS").open("w") as manifest:
        for path in sorted(target.rglob("*")):
            if path.is_file() and path.name != "SHA256SUMS":
                manifest.write(f"{sha256(path)}  {path.relative_to(target).as_posix()}\n")

    if generated:
        target.rename(WORK / "reference")


if __name__ == "__main__":
    main()
