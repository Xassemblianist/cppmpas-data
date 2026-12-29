"""Check the files the reference run will read."""
from collections import Counter
from datetime import datetime, timedelta
import hashlib
import json
import xml.etree.ElementTree as ET

from .facts import OPTIONS, REG, canonical, need, normal, reading

STAMP = "$Y-$M-$D_$h.$m.$s.nc"
STATE = "xtime Time u w rho_zz theta_m rho theta pressure_p scalars".split()


def check_blocks(path, run):
    lines = path.read_text().splitlines()
    need(len(lines) == run.cells, f"{path}: expected {run.cells} partition entries")
    counts = Counter(int(line) for line in lines)
    need(set(counts) == set(range(run.ranks)), f"{path}: wrong partition labels")
    sizes = tuple(counts[i] for i in range(run.ranks))
    if run.partition != "archive":
        size, extra = divmod(run.cells, run.ranks)
        expected = (tuple(size + (i < extra) for i in range(run.ranks))
                    if run.partition == "sectors" else run.partition)
        need(sizes == expected, f"{path}: partition counts {sizes}, expected {expected}")


def check_line(c, row, actual):
    # Read the original columns again, independently of the parsed case.
    name, base, changes, streams, dt, steps, keep, history, restart, ranks, part = row[:11]
    dt, ranks = int(dt), int(ranks)
    checkpoint, count = (0, 0) if restart == "none" else map(int, restart.split("+"))
    need(c.LONG_CASES[name] == (dt * int(steps), int(history))
         and c.FORECAST_RESTART_SECONDS[name] == checkpoint * dt
         and actual.restart == ((count * dt,) * 3 if count else ())
         and (",".join(map(str, actual.keep)) or "-") == keep, "installed schedule differs from line")
    if part == "even" and ranks > 1:
        size, extra = divmod(int(c.CASES[base][2].split(".")[1]), ranks)
        part = ",".join(map(str, (size+1,) * extra + (size,) * (ranks-extra)))
    block = actual.partition
    need(actual.ranks == ranks and (block if isinstance(block, str) else ",".join(map(str, block))) == part,
         "installed layout differs from line")
    edits = {} if changes == "-" else dict(pair.split("=") for pair in changes.split())
    values = controls(c, base, edits)
    values.pop("config_run_duration")
    values["config_dt"] = dt
    for k, v in values.items():
        need(actual.values[k] == v, f"installed {k} differs from line or base")
    directory = c.CI_DIR / c.RG_PACKAGES[base][0]
    history = set((directory / "stream_list.atmosphere.output").read_text().split())
    if streams == "diag" or base in c.DIAG_CASES:
        history.update("cldfrac_low_UPP cldfrac_high_UPP cldfrac_tot_UPP dtheta_dt_mix tend_u_phys".split())
    if streams == "swdnb":
        history = {"xtime", "swdnb"}
    need(history == actual.history, "installed history fields differ from line")


def namelist(path):
    values = {}
    group = None
    for line in path.read_text().splitlines():
        line = line.partition("!")[0].strip()
        if line.startswith("&"):
            group = line[1:].lower()
        elif line == "/":
            group = None
        elif line:
            k, _, value = line.partition("=")
            k = k.strip()
            need(k in OPTIONS and OPTIONS[k][0].lower() == group and k not in values,
                 f"{path}: unexpected or repeated {k}")
            values[k] = normal(k, value.rstrip(","))
    return values


def controls(c, base, edits):
    # Read the written definition directly, without staging or configure_rg.
    directory = c.CI_DIR / c.RG_PACKAGES[base][0]
    values = namelist(directory / "namelist.atmosphere")
    for table in (c.OPTION_CASES, c.DYN_CASES, c.DAMPING_CASES):
        for k, v, *_ in table.get(base, ()):
            values[k] = normal(k, v)
    if base in c.MESH_CASES:
        mesh, dt, length = c.MESH_CASES[base]
        key = "config_block_decomp_file_prefix"
        values[key] = values[key].replace("x1.163842", mesh)
        values["config_dt"] = normal("config_dt", dt)
        values["config_len_disp"] = normal("config_len_disp", length)
    for k, v in c.INTERVAL_CASES.get(base, ()):
        values[k] = normal(k, v)
    if base in c.CP_CASES:
        values["config_physics_suite"] = "convection_permitting"
    values.update({k: normal(k, v) for k, v in edits.items()})
    return values


def check_namelist(path, expected, precision):
    actual = namelist(path)
    need(actual.keys() == expected.keys(), f"{path}: missing or extra {actual.keys() ^ expected.keys()}")
    for k in expected:
        if k == "config_run_duration" and isinstance(expected[k], int):
            need(canonical(k, actual[k]) == expected[k], f"{path}: wrong duration")
            continue
        need(reading(k, actual, precision) == reading(k, expected, precision), f"{path}: wrong {k}")


def stream(root, name):
    found = root.findall(f"./*[@name='{name}']")
    need(len(found) == 1, f"missing or repeated {name} stream")
    return found[0]


def interval(item, seconds):
    value = item.get("output_interval")
    need(value == "none" if not seconds else canonical("output_interval", value) == seconds,
         f"wrong {item.get('name')} interval {value}")


def trial(c, path, plan, name, base, run, edits, precision):
    separate = run.keep == ("steps",)
    expected = dict(case=name, mesh=c.CASES[base][2], dt_seconds=run.dt, forecast_steps=run.steps,
                    forecast_seconds=run.steps * run.dt, history_interval_seconds=run.every,
                    restart_seconds=run.checkpoint * run.dt, history_template="history." + STAMP,
                    restart_template="restart." + STAMP)
    if base in c.THOMPSON_CASES:
        expected["thompson_tables"] = list(c.THOMPSON_TABLES)
    if run.keep:
        expected.update(bisection_template="step." + STAMP, bisection_fields=STATE)
    for key, value in expected.items():
        need(plan.get(key) == value, f"{path}: wrong plan {key}")
    need(plan.get("bisection_steps") == (10 if separate else None)
         and plan.get("state_steps") == (list(run.keep) if run.keep and not separate else None),
         f"{path}: wrong state schedule")
    need(plan.get("mpi_ranks", 1) == run.ranks, f"{path}: wrong ranks")
    values = controls(c, base, edits)
    check_namelist(path / "package/namelist.atmosphere", values, precision)
    if run.ranks > 1:
        part = values["config_block_decomp_file_prefix"] + str(run.ranks)
        need(plan["partition_file"] == part and plan["partition_cells"] == run.cells
             and plan["base_case"] == base, f"{path}: wrong partition plan")
        check_blocks(path / "package" / part, run)
    phases = ["steps", "forecast"] if separate else ["forecast"]
    if run.restart:
        phases.append("restart")
        duration, every, checkpoint = run.restart
        rr = plan["restart_run"]
        need((rr["start_seconds"], rr["run_seconds"], rr["output_interval_seconds"], rr["restart_seconds"])
             == (run.dt * run.checkpoint, duration, every, checkpoint or (duration // (2*run.dt)+1)*run.dt),
             f"{path}: wrong continuation")
    else:
        need("restart_run" not in plan, f"{path}: unexpected restart")
    first = (["tables"] if base in c.THOMPSON_CASES else []) + (["static"] if base in c.STATIC_CASES else [])
    need(plan.get("phases", ["init", "steps", "forecast"]) == first + ["init"] + phases, f"{path}: wrong phases")
    for phase in phases:
        folder = path / phase
        if run.ranks > 1 and (path / "package" / plan["mesh"]).exists():
            need((folder / part).resolve() == (path / "package" / part).resolve(), f"{folder}: wrong partition link")
        seconds, history, restart = run.steps * run.dt, run.every, run.checkpoint * run.dt
        if phase == "steps":
            seconds, history, restart = 10 * run.dt, 0, 0
        if phase == "restart":
            seconds, history, restart = duration, every, rr["restart_seconds"]
            start = datetime.fromisoformat(values["config_start_time"]) + timedelta(seconds=run.dt * run.checkpoint)
            values.update(config_do_restart=True, config_start_time=start.isoformat("_"))
            need(rr["start_time"] == values["config_start_time"], "wrong restart start")
        values["config_run_duration"] = seconds
        check_namelist(folder / "namelist.atmosphere", values, precision)
        root = ET.parse(folder / "streams.atmosphere").getroot()
        for key, period in (("output", history), ("restart", restart)):
            item = stream(root, key)
            template = "history_template" if key == "output" else "restart_template"
            need(item.get("filename_template") == expected[template], f"{folder}: wrong {key} template")
            interval(item, period)
        item = stream(root, "output")
        need([v.get("name") for v in item] == ["stream_list.atmosphere.output"], "wrong output list")
        need(set((folder / item[0].get("name")).read_text().split()) == run.history, "wrong history fields")
        if phase == ("steps" if separate else "forecast") and run.keep:
            item = stream(root, "bisection")
            interval(item, run.dt)
            need(item.get("filename_template") == expected["bisection_template"]
                 and item.get("precision") == precision and item.get("filename_interval") == "output_interval"
                 and [(v.tag, v.get("name")) for v in item] ==
                 [("var_array" if k == "scalars" else "var", k) for k in STATE], f"{folder}: wrong state stream")
        else:
            need(root.find("./*[@name='bisection']") is None, f"{folder}: unexpected state stream")


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def receipt(path, plan, precision):
    file = path.parent / "provenance.json"
    if not file.exists():
        mesh = path / "package" / plan["mesh"]
        need(mesh.is_file(), f"{path}: archive lacks provenance")
        return digest(mesh)
    info = json.loads(file.read_text())
    case = info["cases"][plan["case"]]
    need(case["plan"] == plan and info["mpas"]["commit"] == REG["commit"], f"{path}: wrong provenance")
    need(info["mpas"]["precision"] == precision, f"{path}: wrong receipt precision")
    for name, sha in case["package_files_sha256"].items():
        if name.startswith(("namelist.", "streams.", "stream_list.")) or name.endswith(".TBL"):
            need(digest(path / "package" / name) == sha, f"{path}: wrong package file {name}")
    if "partition_file" in plan:
        need(digest(path / "package" / plan["partition_file"]) == case["partition"]["sha256"],
             f"{path}: wrong partition digest")
    need(set(case.get("thompson_tables_sha256", {})) == set(plan.get("thompson_tables", [])),
         f"{path}: missing table receipt")
    for name, sha in case.get("thompson_tables_sha256", {}).items():
        need(digest(path / "tables" / name) == sha, f"{path}: wrong table {name}")
    return (info["mpas"], info["build"]["executables_sha256"], info["run"], info["environment"],
            case["input_sha256"], case["mesh_sha256"], case.get("thompson_tables_sha256"))
