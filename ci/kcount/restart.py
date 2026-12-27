#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""restart.py CASE_DIRECTORY RUN_DIRECTORY: the counting build restarted from the checkpoint of the case's forecast, to the
forecast's end. No published reference has this run; how its last record of the history compares with the forecast's is printed. Runs in
the container after ci/ref.py (ci/kcount/count.sh), whose build and preloaded libmvec it uses."""
import json
from pathlib import Path
import shutil
import sys
import xml.etree.ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import cases
import ref


def stage(case, run):
    plan = json.loads((case / "plan.json").read_text())
    forecast = case / "forecast"
    checkpoint, = cases.files_at(forecast, plan["restart_template"])
    seconds = plan["forecast_seconds"] - plan["restart_seconds"]
    stamp, = cases.records(checkpoint)
    run.mkdir()
    for path in forecast.iterdir():  # tables, stream lists and the namelist; no output of the forecast
        if path.is_file() and path.suffix != ".nc" and not path.name.startswith(("log.", "mpiexec.log", "kessler_count", "restart_timestamp")):
            shutil.copyfile(path, run / path.name)
    (run / checkpoint.name).symlink_to(checkpoint.resolve())
    text = (run / "namelist.atmosphere").read_text()
    for key, value in (("config_do_restart", "true"), ("config_start_time", f"'{stamp}'"), ("config_run_duration", f"'{cases.duration(seconds)}'")):
        text = cases.set_nml(text, key, value)
    (run / "namelist.atmosphere").write_text(text)
    tree = ET.parse(run / "streams.atmosphere")
    cases.stream(tree.getroot(), "restart").set("output_interval", "none")
    cases.stream(tree.getroot(), "output").set("output_interval", cases.duration(seconds))  # counted from the restart: at the end
    tree.write(run / "streams.atmosphere", encoding="unicode")
    return plan, seconds // plan["dt_seconds"]


def compare_ends(case, run, plan):
    """The last record of the restarted run's history against the forecast's."""
    import netCDF4 as nc
    import numpy as np

    end = {}
    for name, directory in (("forecast", case / "forecast"), ("restart", run)):
        path = cases.files_at(directory, plan["history_template"])[-1]
        with nc.Dataset(path) as data:
            data.set_auto_maskandscale(False)
            data.set_auto_chartostring(False)
            end[name] = {v: np.asarray(x[-1]).tobytes() for v, x in data.variables.items() if x.dimensions[:1] == ("Time",)}
    left, right = end["forecast"], end["restart"]
    if left["xtime"] != right["xtime"]:
        raise ValueError("The restarted run does not end at the forecast's time")
    differ = sorted(v for v in left if left[v] != right.get(v))
    print(f"restart: at the forecast's end {len(differ)} of {len(left)} variables differ from the forecast's {differ or ''}")


if __name__ == "__main__":
    case_directory, run_directory = Path(sys.argv[1]), Path(sys.argv[2])
    the_plan, steps = stage(case_directory, run_directory)
    ref.launch(run_directory, ref.WORK / "build" / "bin" / "atmosphere_model", steps=steps)
    compare_ends(case_directory, run_directory, the_plan)
