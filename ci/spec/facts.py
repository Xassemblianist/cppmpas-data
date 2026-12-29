"""Read the same package text and case tables as dry staging."""
from dataclasses import dataclass
from decimal import Decimal
from functools import lru_cache
import json
from pathlib import Path
import re
import struct
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
REG = json.loads((HERE / "registry.json").read_text())
OPTIONS = REG["options"]
STATE = ("u", "w", "rho_zz", "theta_m")


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def normal(key, value):
    value = value.strip()
    if value[:1] in ("'", '"') and value.endswith(value[0]):
        value = value[1:-1].rstrip()
    kind = OPTIONS.get(key, [None, None])[1]
    if kind in ("real", "integer"):
        return Decimal(value.lower().replace("d", "e"))
    if kind == "logical":
        word = value.lower().strip(".")
        need(word in ("true", "false", "t", "f"), f"bad logical {key}")
        return word in ("true", "t")
    return value


def assignments(text):
    return dict(re.findall(r"(?m)^\s*(\w+)\s*=\s*([^!,\n]+)", text))


def effective(values):
    suite = REG["suites"][values["config_physics_suite"]]
    resolved = {k: suite[k] if v == "suite" and k in suite else v for k, v in values.items()}
    if resolved["config_pbl_scheme"] == "bl_mynn":
        resolved["config_sfclayer_scheme"] = "sf_mynn"
    if not resolved["config_split_dynamics_transport"]:
        resolved["config_dynamics_split_steps"] = 1
    return resolved


def inactive(k, v):
    if k == "config_epssm":
        return "only prints a warning"
    if k == "config_n_microp":
        return "microphysics substeps computed internally"
    if k.startswith("config_mynn_") and v["config_pbl_scheme"] != "bl_mynn":
        return "MYNN disabled"
    if k.startswith("config_oml_") and not v["config_oml1d"]:
        return "ocean mixed layer disabled"
    if k.startswith("config_noahmp_") and v["config_lsm_scheme"] != "sf_noahmp":
        return "Noah-MP disabled"
    if k == "config_microphysics_top" and v["config_microp_scheme"] == "off":
        return "microphysics disabled"
    if k.startswith("config_bucket_") and k != "config_bucket_update" and v["config_bucket_update"] == "none":
        return "buckets disabled"
    if k in ALARMS and v[ALARMS[k]] == "off":
        return f"{ALARMS[k]} disabled"


ALARMS = {"config_conv_interval": "config_convection_scheme", "config_pbl_interval": "config_pbl_scheme",
          "config_radtsw_interval": "config_radt_sw_scheme", "config_radtlw_interval": "config_radt_lw_scheme"}


@lru_cache(None)
def rounded(value, precision):
    return struct.unpack("f", struct.pack("f", float(str(value))))[0] if precision == "single" else float(value)


def reading(k, values, precision):
    value = values[k]
    if k in ALARMS and value == "none":
        return int(values["config_dt"])
    if OPTIONS.get(k, (None, None))[1] == "real":
        return rounded(value, precision)
    return canonical(k, value)


def canonical(k, value):
    if k.endswith(("_interval", "_update", "_duration")) and isinstance(value, str) and ":" in value:
        days, _, clock = value.rpartition("_")
        h, m, s = map(int, clock.split(":"))
        return ((int(days or 0) * 24 + h) * 60 + m) * 60 + s
    return value


@lru_cache(None)
def files(directory):
    return {p.name: p.read_text() for p in directory.iterdir()
            if p.name.startswith(("namelist.", "streams.", "stream_list."))}


# configure_rg only needs text files here. Do not write to the checkout.
@dataclass(order=True)
class Text:
    value: str

    def read_text(self):
        return self.value

    def write_text(self, text):
        self.value = text


class Package(dict):
    def __truediv__(self, name):
        return self.setdefault(name, Text(""))

    def glob(self, pattern):
        return [v for k, v in self.items() if k.startswith(pattern[:-1])]


@dataclass
class Run:
    inputs: tuple
    values: dict
    streams: tuple
    history: frozenset
    steps: int
    every: int
    keep: tuple
    checkpoint: int
    restart: tuple
    ranks: int
    partition: object

    @property
    def dt(self):
        return int(self.values["config_dt"])

    @property
    def cells(self):
        return int(self.inputs[0][2].split(".")[1])

    def key(self, precision="double"):
        values = effective(self.values)
        nml = frozenset((k, reading(k, values, precision)) for k in values if not inactive(k, values))
        return (self.inputs, nml, self.streams, self.history, self.steps,
                self.every, self.keep, self.checkpoint, self.restart, self.ranks, self.partition)

    def fields(self, names):
        schemes = effective(self.values)
        packages = {v.replace("mp_thompson_aerosols", "mp_thompson_aers") + "_in"
                    for k, v in schemes.items() if k.endswith("_scheme") and isinstance(v, str)}
        if schemes["config_sfclayer_scheme"] != "off":
            packages.add("sfclayer")
        fields = {n for n in set(names).intersection(REG["fields"]) - {"Time"}
                  if n not in REG["packages"] or packages.intersection(REG["packages"][n])}
        if "scalars" in names:
            fields.update(k for k, p in REG["scalars"].items() if p == [""] or packages.intersection(p))
        return fields

    def states(self):
        return range(1, 11) if self.keep == ("steps",) else self.keep


def comparable(c, name):
    # Other inputs, phases or extra streams cannot match an ordinary global run.
    return (name in c.RG_PACKAGES and re.fullmatch(r"x[15]\.\d+\.(static|grid)\.nc", c.CASES[name][2])
            and not any(name in table for table in (
                c.make_mesh.ROTATED, c.LAYER_CASES, c.FORM_CASES, c.ZERO_AEROSOL, c.RAIN_CASES,
                c.FINE_CASES, c.REGION_CASES, c.LBC_CASES, c.SFC_CASES, c.IAU_CASES, c.UGWP_CASES, c.GOCART_CASES, c.SOUNDING_CASES,
                c.INIT_CHANGES, c.NOAHMP_TABLES, c.CYCLE_CASES, c.SHORT_ENDS, c.SHORT_CASES,
                c.CLOCK_CASES, c.STOP_CASES, c.NCA_CASES, c.WARM_CASES, c.STRETCHED)))


def written(c, name):
    package = Package({k: Text(v) for k, v in files(c.CI_DIR / c.RG_PACKAGES[name][0]).items()})
    c.configure_rg(name, None, package)
    values = {k: normal(k, v[2]) for k, v in OPTIONS.items() if v[2] is not None}
    raw = assignments(package["namelist.atmosphere"].value)
    values.update({k: normal(k, v) for k, v in raw.items()})
    values.pop("config_run_duration")
    dt = int(values["config_dt"])
    root = ET.fromstring(package["streams.atmosphere"].value)
    output = c.stream(root, "output")
    restart = c.stream(root, "restart")
    every = c.interval(output.attrib.pop("output_interval"))
    seconds, every = c.LONG_CASES.get(name, (max(2 * every, (c.STEPS + 1) * dt), every))
    default = c.interval(restart.attrib.pop("output_interval")) if name in c.DEFAULT_STREAM_CASES else (seconds // (2 * dt) + 1) * dt
    checkpoint = c.FORECAST_RESTART_SECONDS.get(name, default)
    one = any(name in t for t in (c.SET_FORMS, c.NEW_STEPS, c.ONE_RUNS, c.TWELVE_STEPS)) or (
        name in c.OFF_CASES and name not in (*c.OFF_ALL_PHASES, *c.YE_DAY))
    keep = c.OFF_STATES if one else () if name in c.NO_STEPS_CASES else ("steps",)
    keep = getattr(c, "RETAINED", {}).get(name, keep)
    _, ranks = c.PARALLEL_CASES.get(name, (name, 1))
    part = "even"
    if ranks > 1:
        part = "archive" if name in c.ARCHIVE_PARTITIONS else c.SIZED_PARTITIONS.get(name, "sectors")
    hist = output.find("file").get("name")
    fields = {"xtime", "swdnb"} if name in c.SWDNB_CASES else set(package[hist].value.split())
    extra = tuple((k, tuple(sorted(v.value.split()))) for k, v in sorted(package.items())
                  if k.startswith("stream_list.") and k != hist)
    streams = (ET.canonicalize(ET.tostring(root), strip_text=True), extra)
    init = tuple((k, tuple(sorted(assignments(v.value).items())) if k.startswith("namelist") else v.value)
                 for k, v in sorted(package.items()) if "init_atmosphere" in k)
    inputs = (c.CASES[name], init, c.met_name(name), name in c.THOMPSON_CASES, name in c.STATIC_CASES,
              c.make_mesh.ROTATED.get(name))
    return Run(inputs, values, streams, frozenset(fields), seconds // dt, every, keep,
               checkpoint // dt, c.RESTART_CASES.get(name, ()), ranks, part)
