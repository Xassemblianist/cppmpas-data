# SPDX-License-Identifier: GPL-3.0-or-later
"""The NetCDF files a model run must write, from its namelist and streams.atmosphere alone, before it runs: {file name: [times]}.

Both programs can write the same too small set of files; then a comparison of the two finds nothing. What is not understood here is an error (Unknown),
never left out. MPAS 8.4.2: src/core_atmosphere/mpas_atm_core.F:660-900 (which streams write at the start), src/framework/xml_stream_parser.c:1131-1190
(filename_interval), src/core_atmosphere/mpas_atm_core_interface.F (the packages)."""
from datetime import datetime, timedelta
import math
import re
import xml.etree.ElementTree as ET

SHIFT = 4000  # the idealised cases run in year 0, which datetime lacks; both are leap years
PACKAGES = {"jedi_da": lambda on: on("config_jedi_da"), "iau": None, "limited_area": None,
            "ugwp_diags_stream": lambda on: on("config_ugwp_diags")}


class Unknown(ValueError):
    pass


def options(text):
    """{key in lower case: value without quotes} of a namelist"""
    return {k.lower(): v.strip().rstrip(",").strip().strip("'\"") for k, v in re.findall(r"^\s*(\w+)\s*=\s*([^!\n]*)", text, re.M)}


def moment(text):
    match = re.fullmatch(r"(\d{4})-(\d\d)-(\d\d)_(\d\d):(\d\d):(\d\d)", text.strip())
    if not match:
        raise Unknown(f"time {text!r}")
    y, *rest = map(int, match.groups())
    return datetime(y + SHIFT if y < 1000 else y, *rest)


def stamp(when):
    year = when.year - SHIFT if when.year >= SHIFT else when.year
    return f"{year:04d}-{when:%m-%d_%H:%M:%S}"


def seconds(text):
    """D_h:m:s, h:m:s, m:s or s"""
    match = re.fullmatch(r"(?:(\d+)_)?(?:(?:(\d+):)?(\d+):)?(\d+)", text.strip())
    if not match:
        raise Unknown(f"interval {text!r}")
    d, h, m, s = (int(x or 0) for x in match.groups())
    return ((d * 24 + h) * 60 + m) * 60 + s


def expand(template, when):
    text = stamp(when)
    for token, value in zip(("$Y", "$M", "$D", "$h", "$m", "$s"), re.split(r"[-_:]", text), strict=True):
        template = template.replace(token, value)
    if "$" in template:
        raise Unknown(f"file name {template!r}")
    return template


def clock(nml, begin=None):
    """(start, seconds to the end, time step) of a run; begin: the start time when the namelist says 'file'"""
    start = nml["config_start_time"]
    if start == "file":
        if begin is None:
            raise Unknown("the start time is in a file")
        start = begin
    start, dt = moment(start), float(nml["config_dt"].lower().replace("d", "e"))
    if dt != int(dt) or dt <= 0:
        raise Unknown(f"time step {dt}")
    if nml.get("config_run_duration", "none") != "none":
        length = seconds(nml["config_run_duration"])
    else:
        length = int((moment(nml["config_stop_time"]) - start).total_seconds())
    if length <= 0:
        raise Unknown(f"a run of {length} s")
    return start, length, int(dt)


def steps(namelist, begin=None):
    """(number of time steps, time after the last one): the step that passes the end is the last"""
    start, length, dt = clock(options(namelist), begin)
    n = math.ceil(length / dt)
    return n, stamp(start + timedelta(seconds=n * dt))


def expected(namelist, streams, begin=None):
    """{file: [times]}"""
    return {name: times for name, (_, times) in owned(namelist, streams, begin).items()}


def owned(namelist, streams, begin=None):
    """{file: (stream, [times])}"""
    nml = options(namelist)
    on = lambda key: nml.get(key, "false").lower().strip(".") in ("true", "t")
    start, length, dt = clock(nml, begin)
    last = math.ceil(length / dt) * dt  # the step that passes the end is the last
    restart_run = on("config_do_restart")
    files = {}
    for item in ET.fromstring(streams):
        if item.tag not in ("stream", "immutable_stream") or "output" not in item.get("type", "").split(";"):
            continue
        name, every, template = item.get("name"), item.get("output_interval", "none"), item.get("filename_template")
        packages = [p for p in (item.get("packages") or "").split(";") if p]
        if unknown := [p for p in packages if not PACKAGES.get(p)]:
            raise Unknown(f"stream {name}: packages {unknown}")
        if every == "none" or (packages and not any(PACKAGES[p](on) for p in packages)):
            continue
        for key in ("reference_time", "record_interval"):
            if item.get(key):
                raise Unknown(f"stream {name}: {key}")
        if item.get("clobber_mode", "never_modify") != "never_modify" or item.get("io_type", "pnetcdf,cdf5").split(",")[0] not in ("pnetcdf", "netcdf"):
            raise Unknown(f"stream {name}: its clobber_mode or io_type")
        at_start = name != "restart" and not (restart_run and name in ("output", "diagnostics"))
        if every == "initial_only":
            times, per_file = [0] if at_start else [], None
        elif every == "final_only":
            times, per_file = [last], None
            if length % dt and "$" in template:
                raise Unknown(f"stream {name}: final_only inside a step")
        else:
            step = seconds(every)
            if not step or step % dt:
                raise Unknown(f"stream {name}: every {every} with steps of {dt} s")
            times = list(range(0 if at_start else step, last + 1, step))
            per_file = item.get("filename_interval") or every
            if per_file in ("output_interval", every):
                per_file = step
            elif per_file == "none":
                per_file = None
            else:
                per_file = seconds(per_file)
                if per_file % step:
                    raise Unknown(f"stream {name}: a file every {per_file} s, a record every {step} s")
        for t in times:
            opened = t if per_file is None and every == "final_only" else 0 if per_file is None else t // per_file * per_file
            files.setdefault(expand(template, start + timedelta(seconds=opened)), (name, []))[1].append(stamp(start + timedelta(seconds=t)))
            if files[expand(template, start + timedelta(seconds=opened))][0] != name:
                raise Unknown("two streams write one file")
    if not files:
        raise Unknown("no output stream is active: the run would show nothing")
    return dict(sorted(files.items()))


def is_restart(streams, name):
    """The file is one of the stream `restart`, after which MPAS writes the time file (mpas_atm_core.F:890-902)"""
    template = next(item.get("filename_template") for item in ET.fromstring(streams) if item.get("name") == "restart")
    pattern = re.sub(r"\\\$[YMDhms]", lambda m: r"\d{4}" if m[0].endswith("Y") else r"\d\d", re.escape(template))
    return re.fullmatch(pattern, name) is not None


def problems(files, found, xtimes):
    """files: expected(); found: {name: number of records}; xtimes: {name: [times], None without the variable xtime (registry.py says whether that is right)}"""
    out = [f"{name}: not written" for name in files if name not in found]
    out += [f"{name}: no stream of the run writes it" for name in found if name not in files]
    for name, times in files.items():
        if name in found and found[name] != len(times):
            out.append(f"{name}: {found[name]} records, expected {len(times)}")
        elif name in found and xtimes.get(name) is not None and xtimes[name] != times:
            out.append(f"{name}: its times are {xtimes[name]}, expected {times}")
    return out
