#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""R1 (ci/forced/README.md): clouds in the first radiation call. clouds.py CPPMPAS RRTMG, in the container of forced.sh.
MPAS makes the 12:10 checkpoints of RGR24 (mesoscale_reference) and RGCPR (convection_permitting); the published atmosphere_model and CPPMPAS
restart from the same file for one step, whose first act is the radiation. The stream `clouds` writes the cloud fraction, the heating rates, the
all-sky and clear-sky fluxes and the state. Every value is compared, and the clouds must have changed the fluxes. Mutant: CPPMPAS from a copy of
the checkpoint without cloud water, ice and snow. Exit status 1 if a value differs, the evidence is missing or the mutant lives."""
from datetime import datetime, timedelta
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

import netCDF4 as nc
import numpy as np

import cases
from init import compare
import ref

WORK = Path("/work")
HOURS = "12:10:00"  # the checkpoint's time after the start
SCALARS = {"RGR24": "qv,qc,qr,qi,qs,qg", "RGCPR": "qv,qc,qr,qi,qs,qg,ni,nr"}
FLUXES = [f"{band}{way}{place}{sky}" for band in ("sw", "lw") for way in ("dn", "up") for place in ("b", "t") for sky in ("", "c")]
FIELDS = ["xtime", "cldfrac", "rthratensw", "rthratenlw", "swcf", "lwcf", *FLUXES, "u", "w", "theta", "rho", "surface_pressure", "skintemp", "hfx", "lh"]
rows, failed = [], []


def note(name, good, detail):
    rows.append(f"{name}\t{'ok' if good else 'NOT AS EXPECTED'}\t{detail}")
    print(rows[-1], flush=True)
    if not good:
        failed.append(name)


def rewrite(path, text):
    path.unlink()  # it may be a link into the package
    path.write_text(text)


def checkpoint(case, trial):
    """MPAS's run to the checkpoint; the restart phase's directory and the checkpoint."""
    cases.prepare(case, WORK / "downloads", WORK / "build", trial)
    plan = json.loads((trial / "plan.json").read_text())
    for phase in cases.plan_phases(plan):
        if phase == "tables":
            ref.build_tables(trial / phase, WORK / "build/bin/build_tables")
            continue
        cases.before_phase(trial, phase)
        run = trial / phase
        if phase == cases.RESTART_PHASE:
            found = [p for p in (trial / "forecast").glob("restart.*.nc") if p.is_file()]
            assert len(found) == 1, found
            return run, found[0]
        core = "init_atmosphere" if phase in cases.INIT_CORE_PHASES else "atmosphere"
        if core == "atmosphere":
            nml = run / "namelist.atmosphere"
            rewrite(nml, cases.set_nml(nml.read_text(), "config_run_duration", f"'{HOURS}'"))
        ref.launch(run, WORK / f"build/bin/{core}_model")
    raise ValueError(f"{case} has no restart phase")


def one_step(run):
    nml, streams = run / "namelist.atmosphere", run / "streams.atmosphere"
    text = nml.read_text()
    step = round(float(cases.nml_value(text, "config_dt")))
    assert cases.nml_value(text, "config_do_restart") == "true"
    rewrite(nml, cases.set_nml(text, "config_run_duration", f"'{cases.duration(step)}'"))
    xml = re.sub(r'output_interval="[^"]*"', 'output_interval="none"', streams.read_text())
    assert xml.count("</streams>") == 1
    fields = "".join(f'\t<var name="{name}"/>\n' for name in FIELDS)
    rewrite(streams, xml.replace("</streams>", f"""
<stream name="clouds" type="output" filename_template="clouds.$Y-$M-$D_$h.$m.$s.nc" filename_interval="output_interval" output_interval="{cases.duration(step)}">
{fields}\t<var_array name="scalars"/>
</stream>
</streams>"""))
    start = datetime.strptime(cases.nml_value(text, "config_start_time"), "%Y-%m-%d_%H:%M:%S")
    return [f"clouds.{t:%Y-%m-%d_%H.%M.%S}.nc" for t in (start, start + timedelta(seconds=step))]


def cppmpas(case, trial, run, file, out):
    program, rrtmg = sys.argv[1:3]
    out.mkdir()
    command = [program, "run", file, out, "--namelist", run / "namelist.atmosphere", "--streams", run / "streams.atmosphere", "--scalars", SCALARS[case],
               "--every", "0", "--tables", WORK / "build/tables", "--rrtmg", rrtmg]
    if case == "RGCPR":
        command += ["--thompson", trial / "tables"]
    began = time.monotonic()
    r = subprocess.run(command, cwd=out, env={**os.environ, "LD_PRELOAD": str(ref.MVEC_PRELOAD)}, capture_output=True, text=True)
    if r.returncode:
        print((r.stdout + r.stderr)[-4000:], flush=True)
    return r.returncode, time.monotonic() - began


def field(data, name):
    return np.asarray(data[name][0])


def evidence(file, after):
    """What the first radiation call saw and did, from MPAS's own files. (enough, text)"""
    with nc.Dataset(file) as before, nc.Dataset(after) as data:
        before.set_auto_maskandscale(False)
        data.set_auto_maskandscale(False)
        water, ice = field(before, "qc").max(1) > 1e-6, np.maximum(field(before, "qi"), field(before, "qs")).max(1) > 1e-6
        cover = field(data, "cldfrac")
        partial, full = ((cover > 0) & (cover < 1)).any(1), (cover == 1).any(1)
        day = field(data, "swdnt") > 0
        # the cloud effect at the top: clear-sky minus all-sky upward flux
        sw, lw = field(data, "swuptc") - field(data, "swupt"), field(data, "lwuptc") - field(data, "lwupt")
        counts = {"clear": ~(cover > 0).any(1), "water only": water & ~ice, "ice only": ice & ~water, "both": water & ice, "partial cover": partial,
                  "full cover": full, "day": day, "night": ~day, "day, SW effect above 1 W/m2": day & (np.abs(sw) > 1), "LW effect above 1 W/m2": np.abs(lw) > 1,
                  "LW effect above 1 W/m2 at night": ~day & (np.abs(lw) > 1)}
        counts = {name: int(mask.sum()) for name, mask in counts.items()}
        effect = f"SW effect {sw.min():.4g} to {sw.max():.4g}, LW {lw.min():.4g} to {lw.max():.4g} W/m2"
    return all(counts.values()), f"columns of {len(day)}: " + ", ".join(f"{name} {n}" for name, n in counts.items()) + "; " + effect


def without_clouds(file, copy):
    shutil.copyfile(file, copy)
    with nc.Dataset(copy, "a") as data:
        data.set_auto_maskandscale(False)
        for name in ("qc", "qi", "qs"):
            data[name][:] = 0


def main():
    for case in SCALARS:
        trial = WORK / "trials" / case
        run, file = checkpoint(case, trial)
        names = one_step(run)
        try:
            seconds, peak = ref.launch(run, WORK / "build/bin/atmosphere_model")
        except RuntimeError as error:
            note(f"{case}, MPAS", False, str(error)[:300])
            continue
        note(f"{case}, MPAS", all((run / name).is_file() for name in names), f"{seconds:.0f} s, {peak / 1048576:.1f} GiB")
        note(f"{case}, clouds in the first radiation call", *evidence(file, run / names[1]))
        status, seconds = cppmpas(case, trial, run, file, trial / "cppmpas")
        note(f"{case}, CPPMPAS", status == 0, f"exit {status}, {seconds:.0f} s")
        if status:
            continue
        for name in names:
            if not (trial / "cppmpas" / name).is_file():
                note(f"{case}, {name}", False, "CPPMPAS did not write it")
                continue
            count, lines = compare(run / name, trial / "cppmpas" / name)
            note(f"{case}, {name}", not lines and count >= len(FIELDS), f"{len(lines)} of {count} variables differ " + " / ".join(lines))
        blind = trial / file.name
        without_clouds(file, blind)
        status, _ = cppmpas(case, trial, run, blind, trial / "blind")
        lines = compare(run / names[1], trial / "blind" / names[1])[1] if status == 0 else []
        seen = {line.split(":")[0] for line in lines}
        note(f"{case}, mutant without clouds", {"cldfrac", "lwcf", "swupt", "rthratenlw"} <= seen,
             f"exit {status}, {len(lines)} variables differ: " + " / ".join(lines[:3]))
        shutil.rmtree(trial)


if __name__ == "__main__":
    os.umask(0o022)
    ref.build_preload()
    main()
    (WORK / "result").mkdir(exist_ok=True)
    (WORK / "result" / "result.tsv").write_text("step\tverdict\tsaid\n" + "\n".join(rows) + "\n")
    print(f"{len(rows)} steps, {len(failed)} not as expected", *failed, sep="\n  ")
    sys.exit(bool(failed))
