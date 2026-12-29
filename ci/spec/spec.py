"""Check case lines and register them in the reference tables."""
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from decimal import Decimal, DecimalException
from functools import lru_cache
import re
import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path[0] = str(Path(__file__).resolve().parents[1])
    from spec import spec
    snapshot = sys.argv[1:] == ["--snapshot"]
    if len(sys.argv) > 2:
        sys.exit("usage: spec.py [cases.tsv | --snapshot]")
    if len(sys.argv) == 2 and not snapshot:
        spec.TABLE = Path(sys.argv[1])
    try:
        import cases
    except (ValueError, OSError) as e:
        sys.exit(str(e))
    if snapshot:
        if not spec.SOURCE.exists():
            sys.exit(f"missing {spec.SOURCE}")
        rows = spec.SOURCE.read_text().splitlines()
        used = sorted((int(v.source), v.name) for v in cases.GENERATED.values())
        (spec.HERE / "sources.tsv").write_text("".join(f"{n}\t{name}\t{rows[n-1]}\n" for n, name in used))
    print(f"{len(cases.GENERATED)} cases checked")
    sys.exit()

from .verify import check_blocks, check_line
from .facts import ALARMS, inactive, reading
from .facts import HERE, OPTIONS, REG, STATE, Run, canonical, comparable, effective, need, normal, written

HEADER = "name base namelist streams config_dt steps keep history restart ranks partition precisions device witness source".split()
TABLE = HERE / "cases.tsv"
SOURCE = (HERE / "../../../../in/NEW_CASES.tsv").resolve()


def positive(value):
    need(re.fullmatch("[1-9][0-9]*", value), f"expected positive integer, got {value!r}")
    return int(value)


def option(k, value):
    need(k in OPTIONS, f"unknown Registry option {k}")
    group, kind, _, rule = OPTIONS[k]
    need(group in ("nhyd_model", "damping", "physics", "physics_lsm_noahmp") and k.startswith("config_")
         and k not in ("config_dt", "config_start_time", "config_stop_time", "config_calendar_type",
                       "config_run_duration", "config_physics_suite", "config_num_halos",
                       "config_sst_update", "config_ngw_scheme", "config_ugwp_diags", "config_les_model"),
         f"{k} needs a separate setup")
    # The pinned drivers accept more than the Registry descriptions list.
    if k == "config_noahmp_iopt_tdrn":
        rule = "0 or 1"
    if k == "config_noahmp_iopt_rad":
        rule = "1,2,3"
    if k == "config_sfclayer_scheme":
        rule += ",`sf_monin_obukhov_rev'"
    if kind == "logical":
        ok = value in ("true", "false")
    elif kind == "character":
        if "HH:MM:SS" in rule:
            ok = value == "none" or (re.fullmatch(r"(?:\d+_)?\d\d:[0-5]\d:[0-5]\d", value)
                                      and any(int(s) for s in re.split("[_:]", value)))
        else:
            ok = value in re.findall(r"`'?([\w.]+)['`]", rule) and value != "suite"
    else:
        pattern = r"[+-]?\d+" if kind == "integer" else r"[+-]?(?:\d+\.?\d*|\.\d+)(?:[eEdD][+-]?\d+)?"
        need(re.fullmatch(pattern, value), f"{k} expects {kind}")
        x = normal(k, value)
        need(x.copy_abs() <= (2147483647 if kind == "integer" else Decimal("3.4e38")), f"{k} out of range")
        if "even integer" in rule:
            ok = x > 0 and x % 2 == 0
        elif "between 0 and 1" in rule:
            ok = 0 < x <= 1
        elif "leq" in rule:
            ok = 0 <= x <= 1
        elif rule.startswith("Positive"):
            ok = x > 0 or k == "config_len_disp" and x == 0
        elif rule.startswith("Non-negative"):
            ok = x >= 0
        elif rule.startswith(("real number", "Real values")):
            ok = True
        elif rule == "1 to 6":
            ok = 1 <= x <= 6
        else:
            ok = re.fullmatch(r"\d[\d., or]+|\d", rule) and x in map(Decimal, re.findall(r"\d+\.?\d*", rule))
    need(ok, f"{k}={value} violates {kind}: {rule}")
    return f"'{value}'" if kind == "character" else value


def partition(c, run, ranks, text):
    need(ranks <= run.cells, "more ranks than cells")
    if ranks == 1:
        need(text == "even", "use even on one rank")
        return text
    if text == "archive":
        need(any(c.CASES[n] == run.inputs[0] and c.PARALLEL_CASES[n][1] == ranks
                 for n in c.ARCHIVE_PARTITIONS), "no known archive partition for mesh and ranks")
        return text
    if text == "sectors":
        return text
    if text == "even":
        size, extra = divmod(run.cells, ranks)
        return tuple(size + (i < extra) for i in range(ranks))
    sizes = tuple(positive(s) for s in text.split(","))
    need(len(sizes) == ranks and sum(sizes) == run.cells, f"expected {ranks} counts totalling {run.cells} cells")
    return sizes


def writer(run, name, step):
    v = effective(run.values)
    if name == "sst":
        return v["config_sst_update"] or v["config_oml1d"]
    if name == "xice":
        return v["config_sst_update"]
    if name in ("i_rainc", "i_rainnc", "i_acswdnt"):
        bucket = canonical("config_bucket_update", v["config_bucket_update"])
        if bucket == "none" or (step - 1) * run.dt < bucket:
            return False
    # The manager tests the shared rain alarm only with convection enabled.
    if name in ("rainc", "i_rainc", "cuprec", "i_rainnc") and v["config_convection_scheme"] == "off":
        return False
    if name in ("rainnc", "i_rainnc", "precipw") and v["config_microp_scheme"] == "off":
        return False
    if name == "cldfrac":
        return v["config_radt_cld_scheme"] != "off" and (
            v["config_radt_sw_scheme"] != "off" or v["config_radt_lw_scheme"] != "off")
    if name in ("acswdnb", "i_acswdnt") and (v["config_bucket_update"] == "none" or v["config_bucket_radt"] <= 0):
        return False
    if name in ("gsw", "swdnb", "acswdnb", "i_acswdnt"):
        return v["config_radt_sw_scheme"] != "off"
    if name in ("glw", "olrtoa"):
        return v["config_radt_lw_scheme"] != "off"
    if name in ("kpbl", "hpbl"):
        return v["config_pbl_scheme"] != "off" and v["config_sfclayer_scheme"] != "off"
    if name in ("smois", "sh2o", "tslb", "snow", "snowh", "acsnow"):
        return v["config_lsm_scheme"] != "off"
    if name in {"hfx", "qfx", "cd", "cda", "ck", "cka", "lh", "u10", "v10", "q2", "t2m", "th2m"}:
        return v["config_sfclayer_scheme"] != "off"
    if name in REG["scalars"] or name in {
        "u", "w", "theta", "rho", "rho_zz", "theta_m", "pressure_p", "pressure", "surface_pressure",
        "divergence", "vorticity", "ke", "relhum", "uReconstructZonal", "uReconstructMeridional",
        "rainc", "i_rainc", "cuprec", "rainnc", "i_rainnc", "precipw", "skintemp", "vegfra",
    }:
        return True
    return None  # Unreviewed field.


def check_writer(run, name, step):
    active = writer(run, name, step)
    need(active is not None, f"writer not known to the checker for {name}")
    need(active, f"no active writer for {name} at step {step}")


def witness_points(c, run, base, text):
    """Return pairs of state or history records and the fields to compare."""
    if text == "same":
        need(run.dt == base.dt, "same needs equal time steps")
        points = [("state", i, i, None) for i in sorted(set(run.states()).intersection(base.states()))]
        end = min(run.steps, base.steps) * run.dt
        points += [("history", t // run.dt, t // run.dt, None)
                   for t in range(run.every, end + 1, run.every) if t % base.every == 0]
        need(points, "empty witness: no common records")
        for stream in {p[0] for p in points}:
            def fields(r):
                return r.fields(r.history if stream == "history" else (*c.BISECTION_FIELDS, "scalars"))
            need(fields(run) == fields(base), f"{stream} field sets differ")
        return points
    m = re.fullmatch(r"differs:(\w+(?:,\w+)*)@([1-9]\d*)", text)
    need(m, f"empty or invalid witness {text!r}")
    names, step = m[1].split(","), int(m[2])
    if names == ["STATE"]:
        need(step == 1 and run.dt != base.dt, "STATE@1 requires a change of dt")
        names, other = STATE, 1
    else:
        other, remainder = divmod(step * run.dt, base.dt)
        need(not remainder, "witness has no equal base time")
    need(all(i <= r.steps or i in r.states() for r, i in ((run, step), (base, other))),
         "witness after end of run")
    need(len(set(names)) == len(names), "repeated witness field")
    points = []
    for name in names:
        if all(i in r.states() and name in r.fields((*c.BISECTION_FIELDS, "scalars"))
               for r, i in ((run, step), (base, other))):
            stream = "state"
        elif all(i <= r.steps and i * r.dt % r.every == 0 and name in r.fields(r.history)
                 for r, i in ((run, step), (base, other))):
            stream = "history"
        else:
            raise ValueError(f"witness {name} not written by both cases at step {step}")
        check_writer(run, name, step)
        check_writer(base, name, other)
        points.append((stream, step, other, (name,)))
    return points


@dataclass
class Case:
    name: str
    base: str
    changes: dict
    streams: str
    run: Run
    precisions: tuple
    device: str
    witness: str
    source: str
    points: list


def rings(step, dt, every):
    # The alarm is tested at the start of the step.
    return step == 0 or step * dt // every > (step - 1) * dt // every


def radiation(values, dt, steps, keep):
    periods = {}
    for band in ("lw", "sw"):
        if values[f"config_radt_{band}_scheme"] != "off":
            every = reading(f"config_radt{band}_interval", values, "double")
            need((steps - 2) * dt >= every, f"need second {band} radiation call and a following step")
            periods[band] = every
    if values["config_radt_lw_scheme"] == "rrtmg_lw":
        need("sw" in periods, "RRTMG LW without SW")
        # Each phase starts its alarms at zero. The continuation fits inside the forecast.
        lw, sw = periods["lw"], periods["sw"]
        if lw % sw and sw > dt:
            end = max(steps, 10 if keep == ("steps",) else 0)
            for i in range(1, end):
                need(not rings(i, dt, lw) or rings(i, dt, sw), f"LW without SW at {i * dt} s")


def parse(c, row, base):
    name, parent, changes, streams, dt, steps, keep, history, restart, ranks, part, prec, device, proof, source = row
    dt, steps, history, ranks = map(positive, (dt, steps, history, ranks))
    need(prec in ("64", "32", "64,32"), "expected 64, 32 or 64,32")
    precisions = tuple("double" if p == "64" else "single" for p in prec.split(","))
    need(device in ("CPU", "GPU", "CPU,GPU"), "unknown device")
    need(dt <= 2147483647, "config_dt out of range")
    need(steps * dt % history == 0 and history % dt == 0, "history misses a step boundary or the last step")
    if keep == "steps":
        keep = ("steps",)
    else:
        keep = () if keep == "-" else tuple(map(positive, keep.split(",")))
        need(tuple(sorted(set(keep))) == keep and (not keep or keep[-1] <= steps), "invalid retained steps")
    checkpoint, again = 0, ()
    if restart != "none":
        need(re.fullmatch(r"[1-9]\d*\+(0|[1-9]\d*)", restart), "expected checkpoint+steps")
        checkpoint, count = map(int, restart.split("+"))
        need(checkpoint + count <= steps, "restart exceeds forecast")
        if count:
            need((checkpoint + count) * dt % history == 0, "restart end has no forecast history")
            again = (count * dt,) * 3
    run = replace(base, values=base.values.copy(), steps=steps, every=history, keep=keep,
                  checkpoint=checkpoint, restart=again, ranks=ranks, partition=partition(c, base, ranks, part))
    edits = {}
    if changes != "-":
        for pair in changes.split():
            key, sep, value = pair.partition("=")
            need(sep and key not in edits, f"bad or repeated assignment {pair}")
            edits[key] = option(key, value)
            run.values[key] = normal(key, value)
    run.values["config_dt"] = Decimal(dt)
    old, values = effective(base.values), effective(run.values)
    old["config_dt"] = values["config_dt"]
    for key in edits:
        reason = inactive(key, values)
        need(not reason, f"{key} inactive: {reason}")
        forced = key == "config_dynamics_split_steps" and not values["config_split_dynamics_transport"]
        need(not forced and values[key] == run.values[key], f"{key} overridden by physics or coupled dynamics")
        for precision in precisions:
            need(reading(key, values, precision) != reading(key, old, precision),
                 f"{key} unchanged from {parent} in {precision}")
    if dt != base.dt:
        edits["config_dt"] = f"{dt}.0"
    if values["config_lsm_scheme"] == "sf_noahmp":
        for suffix in ("crop", "irr", "irrm", "tdrn"):
            need(not values["config_noahmp_iopt_" + suffix], f"Noah-MP forbids {suffix}")
        need(values["config_noahmp_iopt_soil"] != 4, "Noah-MP forbids soil 4")
    need(values["config_epssm_minimum"] <= values["config_epssm_maximum"], "reversed epssm range")
    need(values["config_epssm_transition_bottom_z"] <= values["config_epssm_transition_top_z"], "reversed transition")
    need(not (values["config_monotonic"] and values["config_positive_definite"]), "conflicting transport options")
    need((values["config_microp_scheme"] in ("mp_thompson", "mp_thompson_aerosols")) == base.inputs[3],
         "change requires different Thompson tables")
    need(values["config_gwdo_scheme"] != "bl_ugwp_gwdo", "missing orography input")
    need(values["config_pbl_scheme"] != "off" or values["config_gwdo_scheme"] == "off",
         "gravity wave drag needs PBL height")
    if values["config_pbl_scheme"] == "bl_ysu":
        need(values["config_sfclayer_scheme"] in ("sf_monin_obukhov", "sf_monin_obukhov_rev"),
             "YSU needs a compatible surface layer")
    need(values["config_lsm_scheme"] == "off" or values["config_sfclayer_scheme"] != "off",
         "land surface needs a surface layer")
    if streams == "swdnb":
        need(values["config_radt_sw_scheme"] != "off", "swdnb needs shortwave radiation")
    radiation(values, dt, steps, keep)
    start = datetime.strptime(values["config_start_time"], "%Y-%m-%d_%H:%M:%S")
    start + timedelta(seconds=steps * dt)
    need(streams in ("base", "diag", "swdnb"), f"unsupported streams {streams}")
    if streams == "swdnb":
        need(parent not in c.DIAG_CASES, "swdnb replaces the diagnostic fields")
        need(checkpoint, "swdnb check requires a checkpoint")
        run.history = frozenset(("xtime", "swdnb"))
    if streams == "diag":
        need(not run.history.intersection(c.DIAG_HISTORY_FIELDS), "diagnostics already added")
        run.history |= set(c.DIAG_HISTORY_FIELDS)
        xml, lists = run.streams
        run.streams = xml, tuple((k, tuple(sorted((*v, *c.DIAG_DIAGNOSTICS_FIELDS))) if k.endswith(".diagnostics") else v)
                                 for k, v in lists)
    points = witness_points(c, run, base, proof)
    if proof != "same":
        need(edits, "difference needs a numerical change")
        need((run.ranks, run.partition) == (base.ranks, base.partition), "difference needs the same partition")
        need("config_dt" not in edits or len(edits) == 1, "setting and dt change together")
        if edits.keys() <= {*ALARMS, "config_greeness_update"}:
            pairs = [(reading(k, old, "double"), reading(k, values, "double")) for k in edits]
            label = "greenness" if edits.keys() == {"config_greeness_update"} else ", ".join(edits)
            need(any(rings(i, dt, a) != rings(i, dt, b) for a, b in pairs if "none" not in (a, b)
                     for i in range(1, points[0][1])),
                 f"witness before {label} alarms differ")
    return Case(name, parent, edits, streams, run, precisions, device, proof, source, points)


def install(c, case, base):
    name, parent, run = case.name, case.base, case.run
    c.same_set_up(name, parent)
    for table in (c.MESH_CASES, c.TINY_CASES, c.DYN_CASES, c.DAMPING_CASES, c.DISK_GIB, c.RG_MET_NAMES):
        if parent in table:
            table[name] = table[parent]
    for table in ("STATIC_CASES", "ONE_TRIAL_CASES", "DIAG_CASES"):
        if parent in getattr(c, table):
            setattr(c, table, getattr(c, table) + (name,))
    if case.streams == "diag":
        c.DIAG_CASES += (name,)
    if case.streams == "swdnb":
        c.SWDNB_CASES[name] = parent
    if not run.keep:
        c.NO_STEPS_CASES += (name,)
    elif run.keep != ("steps",):
        c.RETAINED[name] = run.keep
    else:
        c.NO_STEPS_CASES = tuple(n for n in c.NO_STEPS_CASES if n != name)
    c.LONG_CASES[name] = run.steps * run.dt, run.every
    c.FORECAST_RESTART_SECONDS[name] = run.checkpoint * run.dt
    c.RESTART_CASES.pop(name, None)
    if run.restart:
        c.RESTART_CASES[name] = run.restart
    text = (c.CI_DIR / c.RG_PACKAGES[name][0] / "namelist.atmosphere").read_text()
    for key, value in case.changes.items():
        group = OPTIONS[key][0]
        if group == "damping" and not c.assignment(text, key):
            prev = [x for x in c.DAMPING_CASES.get(name, ()) if x[0] != key]
            c.DAMPING_CASES[name] = (*prev, (key, value, "config_xnutr"))
            continue
        if key in ("config_dt", "config_len_disp") or group.startswith("physics") and (
                c.assignment(text, key) or key in dict(c.INTERVAL_CASES.get(name, ()))):
            table = c.INTERVAL_CASES
        elif group == "physics":
            table = c.OPTION_CASES
        else:
            table = c.DYN_CASES
        table[name] = tuple({**dict(table.get(name, ())), key: value}.items())
    if run.ranks > 1:
        # A rank-only change uses the original one-rank plan verbatim.
        plain = replace(run, ranks=1, partition="even").key() == base.key()
        c.PARALLEL_CASES[name] = (parent if plain else name, run.ranks)
        if isinstance(run.partition, tuple):
            c.SIZED_PARTITIONS[name] = run.partition
        if run.partition == "archive":
            c.ARCHIVE_PARTITIONS += (name,)


def remember(seen, run, name):
    for precision in ("double", "single"):
        seen.setdefault((precision, run.key(precision)), name)


def index(c, meshes):
    runs, seen = {}, {}
    for name in sorted(c.WRITTEN):
        if c.CASES[name] in meshes and comparable(c, name):
            runs[name] = written(c, name)
            remember(seen, runs[name], name)
    for name, (parent, ranks) in c.PARALLEL_CASES.items():
        if parent in runs and name in c.WRITTEN:
            part = "archive" if name in c.ARCHIVE_PARTITIONS else c.SIZED_PARTITIONS.get(name, "sectors")
            remember(seen, replace(runs[parent], ranks=ranks, partition=part), name)
    return runs, seen


def input_id(c, name):
    if name not in c.GENERATED:
        return name
    base = c.GENERATED[name].base
    # Some one-rank helpers have no release of their own.
    if base in c.RANK_CASES:
        return c.RANK_CASES[base]
    if c.CASES[base][2] == c.OFF_STATIC:
        return "RGV48B"
    return {"RGDT20H": "RGDT20", "RGTHA120F12": "RGTHA120", "RGNMPSHORT": "RGNMP"}.get(base, base)


def sources():
    if SOURCE.exists():
        return dict(enumerate(SOURCE.read_text().splitlines(), 1))
    return {int(n): line for n, _, line in snapshot_rows()}


def snapshot_rows():
    return [s.split("\t", 2) for s in (HERE / "sources.tsv").read_text().splitlines()]


@lru_cache(None)
def renames(source):
    if not source.exists():
        return {int(n): name for n, name, _ in snapshot_rows()}
    from .import_spec2 import reviews
    return {n: group[0]["name"] for n, group in reviews(source.parent / "spec2").items()
            if len(group) == 1 and group[0] and group[0]["verdict"] == "CHANGE" and group[0]["kind"] == "NAME"}


def check_source(case, lines):
    n = positive(case.source)
    need(n > 1 and n in lines, f"missing NEW_CASES.tsv line {n}")
    src = lines[n].split("\t")
    need(len(src) >= 9, f"bad source line {n}")
    need(src[3] == case.base and (src[2] == case.name or renames(SOURCE).get(n) == case.name),
         f"wrong name or base for NEW_CASES.tsv line {n}")
    if m := re.fullmatch(r"F(\d+)", src[5]):
        need(int(m[1]) == case.run.steps, f"forecast length disagrees with source {n}")
    prec = {"B": ("double", "single"), "64/32": ("double", "single"), "64": ("double",), "32": ("single",)}
    devices = {"C": "CPU", "G": "GPU", "CG": "CPU,GPU", "C+G": "CPU,GPU"}
    need(prec.get(src[6]) == case.precisions and devices.get(src[8]) == case.device
         and src[7] == str(case.run.ranks), f"precision, device or ranks disagree with source {n}")
    change = src[4]
    edits, part = {}, "even"
    if re.fullmatch(r"[1-9]\d*(?:/[1-9]\d*)+", change):
        part = tuple(map(int, change.split("/")))
    elif change in ("sectors", "archive", "even"):
        part = change
    elif change != "-":
        for pair in change.split(","):
            k, sep, v = pair.partition("=")
            k = "config_" + k.removeprefix("config_")
            need(sep and k in OPTIONS and k not in edits, f"unreviewed source change {n}")
            edits[k] = normal(k, v)
    if part == "even" and case.run.ranks > 1:
        q, r = divmod(case.run.cells, case.run.ranks)
        part = (q+1,) * r + (q,) * (case.run.ranks-r)
    need(case.run.partition == part, f"partition disagrees with source {n}")
    need(set(case.changes) == set(edits) and all(
        reading(k, case.run.values, p) == reading(k, {**case.run.values, **edits}, p)
        for k in edits for p in case.precisions), f"edits disagree with source {n}")


def checked(c, row, runs, seen, names, src, replay=False):
    need(len(row) == len(HEADER) and all(s.strip() == s and s for s in row), "missing or extra field")
    name, parent = row[:2]
    need(re.fullmatch("[A-Z][A-Z0-9]*", name), f"invalid name {name}")
    need(name not in c.CASES and name not in names, f"case {name} already exists")
    need(parent in c.WRITTEN, f"unknown written base {parent}")
    need(parent not in c.STREAMS_CASES, f"{parent} uses separate stream validation")
    need(parent not in c.INIT_CHANGES, f"{parent} rewrites init fields")
    for table, why in ((c.make_mesh.ROTATED, "rotated mesh"), (c.NOAHMP_TABLES, "table rewrite"),
                       (c.LAYER_CASES, "custom layers"), (c.FORM_CASES, "file forms"),
                       (c.FINE_LEVELS, "fine levels"), (c.ZERO_AEROSOL, "aerosol rewrite"),
                       (c.RAIN_CASES, "rain rewrite"), (c.LBC_CASES, "limited area"),
                       (c.SINGLE_ONLY, "single precision only")):
        need(parent not in table, f"{parent} uses {why}")
    need(c.CASES[parent][0] == 7, "idealized clock (year 0000) is unsupported")
    need(parent in runs and not any(parent in table for table in (
        c.OFF_CASES, c.SET_FORMS, c.START_CASES, c.END_CASES, c.SWDNB_CASES, c.CADENCE_CASES,
        c.SWITCH_CASES, c.SURFACE_CASES, c.MYNN_CASES, c.NOAHMP_CASES, c.PRINT_CASES,
        c.CAM_CASES, c.OML_CASES, c.PARTITION_DIR_CASES, c.SINGLE_ONLY)), f"unsupported base setup {parent}")
    case = parse(c, row, runs[parent])
    if not replay:
        check_source(case, src)
    for precision in case.precisions:
        key = precision, case.run.key(precision)
        need(key not in seen, f"same configuration as {seen.get(key)} in {precision}")
    remember(seen, case.run, name)
    return case


def load(c, path=None, *, replay=False):
    path = path or TABLE
    need(REG["commit"] in (c.CI_DIR / "upstream.tsv").read_text(), f"{path}:1: stale Registry pin")
    lines = path.read_text().splitlines()
    need(lines and lines[0].split("\t") == HEADER, f"{path}:1: wrong column names")
    rows = [line.split("\t") for line in lines[1:]]
    runs, seen = index(c, {c.CASES.get(r[1]) for r in rows if len(r) == len(HEADER)})
    for k, v in getattr(c, "GENERATED", {}).items():
        remember(seen, v.run, k)
    result, src = {}, sources()
    for i, row in enumerate(rows, 2):
        try:
            case = checked(c, row, runs, seen, result, src, replay)
            result[case.name] = case
        except (ValueError, OverflowError, DecimalException) as e:
            raise ValueError(f"{path}:{i}: {row[0]}: {e}") from e
    for i, case in enumerate(result.values(), 2):
        try:
            install(c, case, runs[case.base])
            actual = written(c, case.name)
            check_line(c, rows[i-2], actual)
            need(actual == case.run, "installed package, schedule or layout differs from line")
        except (KeyError, ValueError) as e:
            raise ValueError(f"{path}:{i}: {case.name}: {e}") from e
    return result
