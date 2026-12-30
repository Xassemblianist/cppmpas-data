#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""What each stream of MPAS-Atmosphere must hold, from MPAS's Registry and the run's namelist and streams: variables, types, dimensions, attributes.

    registry.py make MPAS_SOURCE > registry.json     once, from the pinned source (MPAS 8.4.2, built with DO_PHYSICS and without MUSICA)

contents() uses only registry.json and the texts of the run, never a file that a model wrote. MPAS 8.4.2: src/tools/registry/gen_inc.c
(packages), src/framework/xml_stream_parser.c:1700-1850 (stream lists), src/core_atmosphere/mpas_atm_core_interface.F and
physics/mpas_atmphys_packages.F, mpas_atmphys_control.F (which packages are active)."""
import json
from pathlib import Path
import re
import sys
import struct
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
DEFINED = {"DO_PHYSICS"}
# gen_inc.c:30-60: attributes of a <var> that the generator uses itself; it writes every other one into the files
KNOWN = {"name", "type", "dimensions", "persistence", "default_value", "array_group", "packages", "name_in_code", "streams", "time_levs", "missing_value"}
# mpas_stream_manager.F and the mesh: the global attributes that are no namelist option
GLOBAL = {"Conventions", "core_name", "file_id", "git_version", "history", "is_periodic", "mesh_spec", "model_name", "on_a_sphere", "parent_id", "source",
          "sphere_radius", "version", "x_period", "y_period"}
KINDS = {"text": 2, "integer": 4}
SUITES = {  # mpas_atmphys_control.F physics_namelist_check
    "mesoscale_reference": {"microp": "mp_wsm6", "convection": "cu_ntiedtke", "pbl": "bl_ysu", "lsm": "sf_noah", "gwdo": "bl_ysu_gwdo"},
    "convection_permitting": {"microp": "mp_thompson", "convection": "cu_grell_freitas", "pbl": "bl_mynn", "lsm": "sf_noah", "gwdo": "bl_ysu_gwdo"},
    "none": dict.fromkeys(("microp", "convection", "pbl", "lsm", "gwdo"), "off")}


class Unknown(ValueError):
    pass


def preprocess(path):
    out, keep = [], [True]
    for line in path.read_text().splitlines():
        if match := re.match(r"#\s*(\w+)\s*(.*)", line):
            word, rest = match[1], match[2].strip()
            if word in ("ifdef", "ifndef"):
                keep.append(keep[-1] and (rest in DEFINED) == (word == "ifdef"))
            elif word == "else":
                keep[-1] = keep[-2] and not keep[-1]
            elif word == "endif":
                keep.pop()
            elif word == "include" and keep[-1]:
                out.append(preprocess((path.parent if (path.parent / rest.strip('"')).exists() else path.parents[1]) / rest.strip('"')))
            elif keep[-1]:
                raise Unknown(f"{path}: {line}")
        elif keep[-1]:
            out.append(line)
    return "\n".join(out)


def make(source):
    root = ET.fromstring(re.sub(r"<\?xml[^>]*\?>", "", preprocess(Path(source) / "src/core_atmosphere/Registry.xml")))
    split = lambda text: [p for p in (text or "").split(";") if p]
    fields, structs = {}, {}

    def struct(item, above):
        packages, members = split(item.get("packages")) or above, structs.setdefault(item.get("name"), [])
        for x in item:
            if x.tag == "var_struct":
                struct(x, packages)
            elif x.tag == "var":
                field(x, x.get("name"), x.get("type"), x.get("dimensions", "").split(), split(x.get("packages")) or packages, members)
            elif x.tag == "var_array":
                own, names = split(x.get("packages")) or packages, []
                for y in x.iter("var"):
                    field(y, y.get("name"), x.get("type"), x.get("dimensions", "").split(), split(y.get("packages")) or own, None)
                    names.append(y.get("name"))
                fields.setdefault(x.get("name"), {"array": names})
                members.append(x.get("name"))

    def field(x, name, kind, dims, packages, members):
        texts = {"long_name" if k == "description" else k: v for k, v in x.attrib.items() if k not in KNOWN}
        new = {"type": kind, "dims": dims, "packages": packages, "texts": texts, "missing": x.get("missing_value") or False}
        if name in fields and fields[name] != new:
            fields[name] = {"ambiguous": True} if name not in ("xtime",) else fields[name]
        else:
            fields[name] = new
        if members is not None:
            members.append(name)

    for item in root.findall("var_struct"):
        struct(item, [])
    streams = {}
    for item in root.iter("stream"):
        if item.get("type"):
            streams[item.get("name")] = {"immutable": item.get("immutable") == "true", "packages": split(item.get("packages")),
                                         "members": [[x.tag, x.get("name"), split(x.get("packages"))] for x in item]}
    options = {o.get("name"): {"type": o.get("type"), "default": o.get("default_value")} for r in root.findall("nml_record") for o in r.findall("nml_option")}
    dims = {d.get("name"): d.get("definition") for d in root.iter("dim")}
    return {"mpas": "8.4.2", "dims": dims, "options": options, "structs": structs, "fields": fields, "streams": streams}


def active(table, nml, streams):
    """The packages that are on"""
    value = lambda key: nml.get(key.lower(), (table["options"][key]["default"] or "").strip("'"))
    on = lambda key: value(key).lower().strip(".") in ("true", "t")
    suite = value("config_physics_suite")
    if suite not in SUITES:
        raise Unknown(f"physics suite {suite!r}")
    scheme = {k: SUITES[suite][k] if value(f"config_{k}_scheme") == "suite" else value(f"config_{k}_scheme") for k in SUITES[suite]}
    layer = value("config_sfclayer_scheme")
    invariant = next((s for s in streams if s.get("name") == "invariant"), None)
    flags = {"mp_kessler_in": scheme["microp"] == "mp_kessler", "mp_thompson_in": scheme["microp"] == "mp_thompson",
             "mp_thompson_aers_in": scheme["microp"] == "mp_thompson_aerosols", "mp_wsm6_in": scheme["microp"] == "mp_wsm6",
             "cu_grell_freitas_in": scheme["convection"] == "cu_grell_freitas", "cu_kain_fritsch_in": scheme["convection"] == "cu_kain_fritsch",
             "cu_ntiedtke_in": scheme["convection"] in ("cu_tiedtke", "cu_ntiedtke"), "bl_ysu_in": scheme["pbl"] == "bl_ysu", "bl_mynn_in": scheme["pbl"] == "bl_mynn",
             "sf_noahmp_in": scheme["lsm"] == "sf_noahmp", "iau": value("config_IAU_option") != "off", "limited_area": on("config_apply_lbcs"),
             "jedi_da": on("config_jedi_da"), "no_invariant_stream": invariant is None or invariant.get("input_interval") != "initial_only",
             "ugwp_orog_stream": scheme["gwdo"] == "bl_ugwp_gwdo", "ugwp_ngw_stream": on("config_ngw_scheme"), "ugwp_diags_stream": on("config_ugwp_diags"),
             "les": value("config_les_model") != "none",
             "sfclayer": suite != "none" and layer == "suite" or layer in ("sf_monin_obukhov", "sf_monin_obukhov_rev", "sf_mynn")}
    return {name for name, is_on in flags.items() if is_on}


def contents(name, namelist, streams, read, table=None):
    """{variable: field} of the output stream `name`. namelist: {option in lower case: value}; streams: the text; read(file): the text of a stream list"""
    table = table or load()
    root = ET.fromstring(streams)
    item = next((s for s in root if s.get("name") == name), None)
    if item is None:
        raise Unknown(f"no stream {name}")
    on, out = active(table, namelist, root), {}
    is_on = lambda packages: not packages or any(p in on for p in packages)

    def add(field, packages=()):
        if not is_on(packages):
            return
        if field not in table["fields"]:
            raise Unknown(f"stream {name}: {field} is not in the Registry")
        what = table["fields"][field]
        if what.get("ambiguous"):
            raise Unknown(f"stream {name}: the Registry has two fields {field}")
        if "array" in what:
            for member in what["array"]:
                add(member)
        elif is_on(what["packages"]):
            out[field] = what

    def members(items, packages=()):
        for tag, member, own in items:
            if not is_on(own) or not is_on(packages):
                continue
            if tag in ("var", "var_array"):
                add(member)
            elif tag == "var_struct":
                for x in table["structs"][member]:
                    add(x)
            elif tag == "stream":
                inner = next((s for s in root if s.get("name") == member), None)
                members(listed(inner) if inner is not None and inner.tag == "stream" else table["streams"][member]["members"])
            else:
                raise Unknown(f"stream {name}: <{tag}>")

    def listed(stream):
        items = []
        for x in stream:
            packages = [p for p in (x.get("packages") or "").split(";") if p]
            items += [["var", line.strip(), packages] for line in read(x.get("name")).splitlines() if line.strip()] if x.tag == "file" else [[x.tag, x.get("name"), packages]]
        return items

    members(table["streams"][name]["members"] if item.tag == "immutable_stream" else listed(item))
    if not out:
        raise Unknown(f"stream {name} holds nothing")
    return out


def attributes(table, namelist, real):
    """Raw global values from the Registry, with the scheme choices made at startup."""
    values = {k: namelist.get(k.lower(), opt["default"].strip("'")) for k, opt in table["options"].items()}
    suite = values["config_physics_suite"]
    schemes = dict(SUITES[suite], radt_lw="rrtmg_lw", radt_sw="rrtmg_sw", radt_cld="cld_fraction",
                   sfclayer="sf_mynn" if suite == "convection_permitting" else "sf_monin_obukhov_rev")
    for scheme, value in schemes.items():
        key = f"config_{scheme}_scheme"
        if values[key] == "suite":
            values[key] = "off" if suite == "none" else value
    if values["config_pbl_scheme"] == "bl_mynn":
        values["config_sfclayer_scheme"] = "sf_mynn"
    if values["config_radt_cld_scheme"] == "off" and any(values[f"config_radt_{k}_scheme"] != "off" for k in ("lw", "sw")):
        values["config_radt_cld_scheme"] = "cld_incidence"
    for key, value in values.items():
        kind = table["options"][key]["type"]
        if kind == "logical":
            value = {"true": "YES", "t": "YES", "false": "NO", "f": "NO"}[value.lower().strip(".")]
        if kind in ("logical", "character"):
            data = value.rstrip().encode()
            yield key, (2, len(data), data)
        elif kind == "integer":
            yield key, (4, 1, struct.pack(">i", int(value)))
        else:
            yield key, (real, 1, struct.pack(">f" if real == 5 else ">d", float(value.lower().replace("d", "e"))))


FIXED = dict(model_name="mpas", core_name="atmosphere", version="8.4.2", git_version="v8.4.2", source="MPAS", Conventions="MPAS")


def problems(header, wanted, real, start, namelist, table=None, ranks=1):
    """What the header of a file (digest._Header) has or lacks against contents(). real: 5 or 6.
    start: the header of the file the run started from: sizes of the mesh, and the texts of a field that was read stay those of that file"""
    table = table or load()
    sizes = dict(start.dims)
    read = {(name, a[0]): a[3].decode("latin-1") for name, _, atts, _, _ in start.vars for a in atts if a[1] == 2}
    out, found = [], {name: (dims, atts, typ) for name, dims, atts, typ, _ in header.vars}
    out += [f"{name}: missing, the stream holds it" for name in wanted if name not in found]
    out += [f"{name}: not a variable of the stream" for name in found if name not in wanted]
    used = set()
    for name, field in wanted.items():
        if name not in found:
            continue
        dims, atts, typ = found[name]
        dims = [header.dims[i][0] for i in dims]
        want = ["Time"] * ("Time" in field["dims"]) + [d for d in field["dims"][::-1] if d != "Time"] + ["StrLen"] * (field["type"] == "text")
        used |= set(want)
        if dims != want:
            out.append(f"{name}: dimensions {dims}, expected {want}")
        if typ != KINDS.get(field["type"], real):
            out.append(f"{name}: type {typ}, expected {KINDS.get(field['type'], real)}")
        names = {*field["texts"], *["_FillValue"] * bool(field["missing"]), *["standard_name"] * (name == "Time")}
        if {a[0] for a in atts} != names:
            out.append(f"{name}: attributes {sorted(a[0] for a in atts)}, expected {sorted(names)}")
        for key, kind, count, data in atts:
            if key == "_FillValue":
                number = float(field["missing"])
                raw = struct.pack({4: ">i", 5: ">f", 6: ">d"}[typ], int(number) if typ == 4 else number)
                if (kind, count, data) != (typ, 1, raw):
                    out.append(f"{name}: wrong _FillValue")
            elif key in field["texts"]:
                text = field["texts"][key].rstrip()
                if name == "Time" and key == "units":
                    text = read.get(("Time", "units"), "seconds since " + namelist["config_start_time"].replace("_", " "))
                elif name != "Time":
                    text = read.get((name, key), text)
                if (kind, count, data) != (2, len(text.encode()), text.encode()):
                    out.append(f"{name}: {key} {data!r}, expected {text!r}")
    held = dict(header.dims)
    if held.keys() != used:
        out.append(f"dimensions {sorted(held)}, expected {sorted(used)}")

    def value(name):
        rule = table["dims"].get(name) or ""
        if name == "Time":
            want = 0
        elif rule.isdigit() or name == "StrLen":
            want = int(rule or 64)
        elif rule.startswith("namelist:"):
            want = int(namelist.get(rule[9:].lower(), table["options"][rule[9:]]["default"]))
        elif rule:  # nVertLevels+1, nSoilLevels+nSnowLevels
            parts = [int(x) if x.isdigit() else value(x) for x in rule.split("+")]
            want = None if None in parts else sum(parts)
        else:
            want = sizes.get(name)
        return want

    for name, size in held.items():
        want = value(name)
        if want is None:
            out.append(f"dimension {name} is neither in the start file nor in the Registry's rules")
        elif size != want:
            out.append(f"dimension {name} = {size}, expected {want}")
    names = {a[0] for a in header.atts}
    actual = {key: (kind, size, data) for key, kind, size, data in header.atts}
    # The model sets these texts. The mesh comes from the cold start or checkpoint.
    for key, text in dict(FIXED, history=f"mpirun -n {ranks} ./atmosphere_model").items():
        if actual.get(key) != (2, len(text), text.encode()):
            out.append(f"{key}: expected {text}")
    mesh = {k: (t, n, data) for k, t, n, data in start.atts}
    for key in ("mesh_spec", "on_a_sphere", "sphere_radius", "is_periodic", "x_period", "y_period"):
        if key not in mesh or actual.get(key) != mesh[key]:
            out.append(f"{key}: missing or unlike the start file")
    # Only the new identifier is random. The parent chain comes from the input.
    fid = actual.get("file_id", ())
    if fid[:2] != (2, 10) or not re.fullmatch(rb"[0-9a-z]{10}", fid[2]):
        out.append("invalid file_id")
    if "file_id" in mesh and "parent_id" in mesh:
        parent = mesh["file_id"][2] + b"\n" + mesh["parent_id"][2]
        if actual.get("parent_id") != (2, len(parent), parent):
            out.append("wrong parent_id")
    for key, expected in attributes(table, namelist, real):
        if actual.get(key) != expected:
            out.append(f"{key}: expected {expected!r}, got {actual.get(key)!r}")
    if lost := sorted((GLOBAL | table["options"].keys()) - names):
        out.append(f"global attributes missing: {lost}")
    if more := sorted(names - GLOBAL - table["options"].keys()):
        out.append(f"global attributes that MPAS does not write: {more}")
    return out


_table = None


def load():
    global _table
    _table = _table or json.loads((HERE / "registry.json").read_text())
    return _table


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] != "make":
        sys.exit(__doc__)
    json.dump(make(sys.argv[2]), sys.stdout, indent=0, sort_keys=True)
    print()
