#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""IO1 and A2 (ci/forced/README.md): the published atmosphere_model with one enormous field. atm.py absnxt[-CAMDIM1], in the container of forced.sh.
absnxt (nVertLevels, cam_dim1, nCells) belongs to the CAM radiation, which is off; its middle dimension is the namelist's camdim1. For one step of
the case RG a second input stream reads it from a file with pattern.h's values and a second output stream writes it after the step. Nothing in
MPAS is changed. verify.c compares every value of the written file. Exit status 1 if a value differs, a mutant lives or a run fails."""
from datetime import datetime, timedelta
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import threading
import time

import netCDF4 as nc
import numpy as np

import cases
import ref

HERE = Path(__file__).resolve().parent
WORK = Path("/work")
WIDTH = 8 if os.environ["FLAVOUR"] == "double" else 4
CELLS, LEVELS = 10242, 55
# camdim1: a pilot; two of SMIOL's pieces of INT_MAX bytes; more than 2^31 elements (A2; in double precision the two files do not fit the disk);
# six pieces
SIZES = (8, 512, 2560) if WIDTH == 8 else (8, 1024, 4096, 5120)
STREAMS = """
<stream name="pattern_in" type="input" filename_template="pattern.nc" filename_interval="none" input_interval="{step}">
	<var name="absnxt"/>
</stream>
<stream name="pattern_out" type="output" filename_template="written.$Y-$M-$D_$h.$m.$s.nc" filename_interval="output_interval" io_type="pnetcdf,cdf5" output_interval="{step}">
	<var name="absnxt"/>
</stream>
</streams>"""
rows, failed = [], []


def note(name, good, detail):
    rows.append(f"{name}\t{'ok' if good else 'NOT AS EXPECTED'}\t{detail}")
    print(rows[-1], flush=True)
    if not good:
        failed.append(name)


def tool(name):
    program = WORK / name
    subprocess.run(["gcc", "-O2", "-Wall", "-Wextra", "-o", program, HERE / f"{name}.c", "-lnetcdf"], check=True)
    return program


def small_model(trial):
    """Stage RG, run its init phases; the directory of its first model phase and the time step in seconds."""
    cases.prepare("RG", WORK / "downloads", WORK / "build", trial)
    plan = json.loads((trial / "plan.json").read_text())
    for phase in cases.plan_phases(plan):
        cases.before_phase(trial, phase)
        if phase not in cases.INIT_CORE_PHASES:
            return trial / phase
        ref.launch(trial / phase, WORK / "build/bin/init_atmosphere_model")
    raise ValueError("no model phase")


def one_step(run, second):
    """The namelist and the streams for one step with camdim1 = `second`."""
    namelist, streams = run / "namelist.atmosphere", run / "streams.atmosphere"
    text = namelist.read_text()
    step = round(float(cases.nml_value(text, "config_dt")))
    clock = f"{step // 3600:02}:{step // 60 % 60:02}:{step % 60:02}"
    text = cases.set_nml(text, "config_run_duration", f"'{clock}'")
    text, n = re.subn(r"(?m)^&physics\s*$", f"&physics\n    camdim1 = {second}", text)
    assert n == 1
    xml = streams.read_text()
    assert xml.count("</streams>") == 1
    xml = re.sub(r'output_interval="[^"]*"', 'output_interval="none"', xml)  # only absnxt is written
    for path, new in ((namelist, text), (streams, xml.replace("</streams>", STREAMS.format(step=clock)))):
        path.unlink()  # it may be a link into the package
        path.write_text(new)
    start = cases.nml_value(text, "config_start_time")
    first = datetime.strptime(start, "%Y-%m-%d_%H:%M:%S")
    return start, *(run / f"written.{t:%Y-%m-%d_%H.%M.%S}.nc" for t in (first, first + timedelta(seconds=step)))


def free_disk(run, files, ended):
    """MPAS writes every output stream at the start too. That copy and the file it has read are deleted as soon as the log says that it was read;
    the space is free when MPAS closes them."""
    log = run / "log.atmosphere.0000.out"
    while not ended.wait(1):
        if log.is_file() and "Read 'pattern_in' input stream" in log.read_text(errors="replace"):
            for path in files:
                path.unlink(missing_ok=True)
            return


def absnxt(sizes):
    field, verify = tool("field"), tool("verify")
    base = small_model(WORK / "trials" / "absnxt")
    for second in sizes:
        run = base.with_name(f"camdim1_{second}")
        shutil.copytree(base, run, symlinks=True)
        start, at_start, written = one_step(run, second)
        values = CELLS * second * LEVELS
        name = f"camdim1 = {second}: {values} values, {values * WIDTH} bytes"
        pattern = run / "pattern.nc"
        subprocess.run([field, pattern, str(WIDTH), str(CELLS), str(second), str(LEVELS), start], check=True)
        shape = f"absnxt:1r,{CELLS},{second},{LEVELS}"

        def check(path, what, expect=0, says=" 0 wrong"):
            r = subprocess.run([verify, path, str(WIDTH), "0", shape], capture_output=True, text=True)
            said = " ".join((r.stdout + r.stderr).split())
            note(f"{what}, {name}", r.returncode == expect and says in said, said)
        check(pattern, "the file to read")
        began, ended = time.monotonic(), threading.Event()
        helper = threading.Thread(target=free_disk, args=(run, (pattern, at_start), ended), daemon=True)
        helper.start()
        try:
            _, peak = ref.launch(run, WORK / "build/bin/atmosphere_model")
        except RuntimeError as error:
            note(f"atmosphere_model, {name}", False, str(error)[:300])
            shutil.rmtree(run)
            continue
        finally:
            ended.set()
            helper.join()
        log = (run / "log.atmosphere.0000.out").read_text(errors="replace")
        read = re.findall(r"Read '(pattern_in)' input stream valid at (\S+)", log)
        note(f"atmosphere_model, {name}", len(read) == 1 and re.search(r"Critical error messages = +0\b", log) is not None,
             f"{time.monotonic() - began:.0f} s, {peak / 1048576:.1f} GiB resident at most, read: {read}")
        pattern.unlink(missing_ok=True)
        check(written, "what MPAS read and wrote")
        if second == sizes[0] and second < 1000:  # the last value moved by one bit: verify must see it
            with nc.Dataset(written, "a") as data:
                data.set_auto_maskandscale(False)
                last = data["absnxt"][-1, -1, -1, -1]
                data["absnxt"][-1, -1, -1, -1] = np.nextafter(last, last.dtype.type(0))
            check(written, "control, one changed bit", 1, " 1 wrong")
        shutil.rmtree(run)


if __name__ == "__main__":
    os.umask(0o022)
    ref.build_preload()
    what, _, only = sys.argv[1].partition("-")
    assert what == "absnxt" and (not only or int(only) in SIZES), sys.argv[1]
    absnxt(tuple(sorted({SIZES[0], int(only)})) if only else SIZES)  # one size, after the pilot: a lost runner takes its log with it
    (WORK / "result").mkdir(exist_ok=True)
    (WORK / "result" / "result.tsv").write_text("step\tverdict\tsaid\n" + "\n".join(rows) + "\n")
    print(f"{len(rows)} steps, {len(failed)} not as expected", *failed, sep="\n  ")
    sys.exit(bool(failed))
