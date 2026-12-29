"""Compare an archived or staged pair of case directories."""
from datetime import datetime, timedelta
import json
from pathlib import Path
import sys

import netCDF4 as nc
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import cases
from spec import verify
from spec.facts import need, written
from spec.spec import check_writer


class Output:
    def __init__(self, path, plan, name, base, run, edits, precision):
        self.path = path
        self.run = run
        self.index = {}
        verify.trial(cases, path, plan, name, base, run, edits, precision)
        self.start = datetime.fromisoformat(run.values["config_start_time"])
        self.load("history", "forecast", plan["history_template"], range(0, run.steps + 1, run.every // run.dt))
        if run.keep:
            separate = run.keep == ("steps",)
            self.load("state", "steps" if separate else "forecast", plan["bisection_template"],
                      range(11) if separate else run.keep)

    def load(self, stream, phase, template, allowed):
        for path in cases.files_at(self.path / phase, template):
            stamps = cases.records(path)
            need(len(stamps) == 1, f"{path}: expected one {stream} record")
            moment = datetime.fromisoformat(stamps[0])
            step, remainder = divmod(moment - self.start, timedelta(seconds=self.run.dt))
            need(stamps[0] == moment.isoformat("_") and not remainder and step in allowed
                 and cases.expand(template, moment) == path.name,
                 f"{path}: unexpected {stream} record 0 at {stamps[0]} (step {step})")
            need((stream, step) not in self.index, f"{path}: duplicate {stream} step {step}")
            self.index[stream, step] = path

    def record(self, stream, step, names):
        need((stream, step) in self.index, f"{self.path}: missing {stream} step {step} for {names or 'same'}")
        return self.index[stream, step]


def schema(data):
    return {k: (v.dtype, v.dimensions, v.shape) for k, v in data.variables.items()}


def samples(var, where):
    values = np.asarray(var[0])
    need(values.size and np.isfinite(values).all(), f"empty or nonfinite {where}")
    fill = getattr(var, "_FillValue", nc.default_fillvals.get(var.dtype.str[1:]))
    for marker in (fill, getattr(var, "missing_value", None)):
        if marker is not None:
            need(not np.isin(values, marker).any(), f"missing values in {where}")
    return values


def compare(case_dir, base_dir):
    plan, ref = [json.loads((p / "plan.json").read_text()) for p in (case_dir, base_dir)]
    case = cases.GENERATED[plan["case"]]
    base = written(cases, case.base)
    precision = cases.FLAVOUR
    need(precision in case.precisions, f"{case.name}: wrong precision")
    left = Output(case_dir, plan, case.name, case.base, case.run, case.changes, precision)
    right = Output(base_dir, ref, case.base, case.base, base, {}, precision)
    need(verify.receipt(case_dir, plan, precision) == verify.receipt(base_dir, ref, precision),
         "different provenance or mesh")
    for filename in (case.run.inputs[2], *plan.get("thompson_tables", [])):
        folder = "package" if filename == case.run.inputs[2] else "tables"
        x, y = case_dir / folder / filename, base_dir / folder / filename
        if folder == "package" or x.exists() or y.exists():
            need(verify.digest(x) == verify.digest(y), f"different input {filename}")
    need(left.start == right.start and case.points, "different start or empty witness")
    same = case.witness == "same"
    if same:
        common = {key for key in left.index.keys() & right.index.keys() if key[1] > 0}
        requested = {(kind, step) for kind, step, _, _ in case.points}
        missing = requested - common
        need(not missing, f"missing common records {sorted(missing)}")
        need(common == requested, "unexpected common records")
    else:
        fields, step = case.witness.split(":")[1].split("@")
        first = fields == "STATE"
        expected = ["u", "w", "rho_zz", "theta_m"] if first else fields.split(",")
        need([n for _, _, _, names in case.points for n in names] == expected, "wrong witness variables")
        for _, i, j, _ in case.points:
            need(i == int(step) and (j == 1 if first else i * case.run.dt == j * base.dt),
                 "wrong witness time")
    changed, compared = [], []
    count = 0
    for stream, step, other, names in case.points:
        a = left.record(stream, step, names)
        b = right.record(stream, other, names)
        where = (f"{stream} step {step} {a.parent.name}/{a.name} record 0 vs "
                 f"step {other} {b.parent.name}/{b.name} record 0")
        with nc.Dataset(a) as x, nc.Dataset(b) as y:
            x.set_auto_maskandscale(False)
            y.set_auto_maskandscale(False)
            xs, ys = schema(x), schema(y)
            xf = case.run.fields(verify.STATE if stream == "state" else case.run.history)
            yf = base.fields(verify.STATE if stream == "state" else base.history)
            unexpected = ((xs.keys() - ys.keys()) ^ (xf - yf)) | ((ys.keys() - xs.keys()) ^ (yf - xf))
            need(not unexpected, f"{where}: field sets differ, missing or extra {sorted(unexpected)}")
            dx, dy = ({k: len(d) for k, d in data.dimensions.items()} for data in (x, y))
            for dims, other_dims, variables, extra in ((dx, dy, xs, xf - yf), (dy, dx, ys, yf - xf)):
                allowed = {dim for key in extra for dim in variables[key][1]}
                need(dims.keys() - other_dims.keys() <= allowed, f"incompatible dimensions at {where}")
                need(dims.get("nCells", case.run.cells) == case.run.cells, f"wrong mesh size at {where}")
                for key, (dtype, _, _) in variables.items():
                    if dtype.kind == "f":
                        need(dtype.itemsize == cases.FLOAT_BYTES, f"incompatible precision {key} at {where}")
            need(all(dx[k] == dy[k] for k in dx.keys() & dy.keys()), f"incompatible dimensions at {where}")
            for key in xs.keys() & ys.keys():
                need(xs[key] == ys[key], f"incompatible {key} at {where}")
            fields = {k for k, (dtype, dims, _) in xs.items()
                      if k != "Time" and dims[:1] == ("Time",) and dtype.kind in "fiu"}
            if same:
                need(xf <= fields, f"{where}: missing {stream} fields {sorted(xf - fields)}")
                names = sorted(fields)
            for name in names:
                tag = f"{name}@{step} {where}"
                need(name in fields, f"missing {tag}")
                if not same:
                    check_writer(case.run, name, step)
                    check_writer(base, name, other)
                p, q = samples(x[name], tag), samples(y[name], tag)
                count += p.size
                compared.append(f"{tag} ({p.size} values)")
                if p.tobytes() != q.tobytes():
                    changed.append(compared[-1])
    need(count, "empty witness")
    if same:
        need(not changed, f"{case.name} differs from {case.base} in " + ", ".join(changed))
        changed = [f"same {count} values", *compared]
        if case.changes:
            changed.insert(0, "equality only, no activity shown for: " + ", ".join(case.changes))
    else:
        need(changed, f"{case.name} equal to {case.base} in " + ", ".join(compared))
    if case.witness == "differs:STATE@1":
        changed.insert(0, f"first step only ({case.run.dt} vs {base.dt} seconds)")
    if not same and len(case.changes) > 1:
        changed.insert(0, "combined change, not attributed: " + ", ".join(case.changes))
    if not (case_dir.parent / "provenance.json").is_file():
        changed.insert(0, "LOCAL ONLY: executables not compared, not acceptance evidence")
    return changed


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("usage: witness.py CASE_DIR BASE_DIR")
    try:
        print(*compare(*map(Path, sys.argv[1:])), sep="\n")
    except (ValueError, KeyError, OSError) as e:
        sys.exit(str(e))
