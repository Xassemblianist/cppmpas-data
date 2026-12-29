"""Extract the Registry for the atmosphere build with physics."""
import hashlib
import json
from pathlib import Path
import re
import sys
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent


def extract(src):
    hashes = {}

    def read(path):
        data = path.read_bytes()
        hashes[str(path.relative_to(src))] = hashlib.sha256(data).hexdigest()
        return data.decode()

    def expand(path):
        lines = []
        active = [True]
        for line in read(path).splitlines():
            if line.startswith(("#ifdef ", "#ifndef ")):
                enabled = line.split()[1] == "DO_PHYSICS"
                active.append(active[-1] and enabled == line.startswith("#ifdef "))
            elif line.startswith("#endif"):
                active.pop()
            elif active[-1]:
                if line.startswith("#include"):
                    line = expand(path.parent / line.split('"')[1])
                elif line.startswith("#"):
                    raise ValueError(line)
                lines.append(line)
        if len(active) != 1:
            raise ValueError(path)
        return "\n".join(lines)

    core = src / "core_atmosphere"
    atm = ET.fromstring(expand(core / "Registry.xml"))
    init = ET.fromstring(expand(src / "core_init_atmosphere/Registry.xml"))
    options = {v.get("name"): [g.get("name"), v.get("type"), v.get("default_value"), v.get("possible_values")]
               for g in atm.iter("nml_record") for v in g.findall("nml_option")}
    fields = sorted({v.get("name") for v in atm.iter("var")
                     if v.get("type") in ("real", "integer") and "Time" in v.get("dimensions", "").split()})
    packages = {v.get("name"): v.get("packages").split(";") for v in atm.iter("var")
                if v.get("name") in fields and v.get("type") and v.get("packages")}
    scalars = {v.get("name"): v.get("packages", "").split(";")
               for v in atm.findall(".//var_array[@name='scalars']/var") if v.get("array_group")}
    soil = sorted({v.get("name") for v in init.iter("var") if "nSoilLevels" in v.get("dimensions", "").split()})
    control = read(core / "physics/mpas_atmphys_control.F")
    suites = {}
    for name, body in re.findall(r"trim\(config_physics_suite\) == '(\w+)'\) then(.*?)\n else", control, re.S):
        suites[name] = dict(re.findall(r"== 'suite'\) (config_\w+)\s*= '(\w+)'", body))
    if len(suites) != 3 or any(len(s) != 9 for s in suites.values()):
        raise ValueError("unknown suite table")
    pin = (HERE.parent / "upstream.tsv").read_text().splitlines()[1].split("/")[-1]
    head = src.parent / ".git/HEAD"
    if head.exists():
        commit = head.read_text().strip()
        if commit.startswith("ref: "):
            commit = (head.parent / commit[5:]).read_text().strip()
        if commit != pin:
            raise ValueError(f"source {commit} differs from {pin}")
    return dict(commit=pin, sha256=hashes, options=options, suites=suites, fields=fields,
                packages=packages, scalars=scalars, init_soil=soil)


if __name__ == "__main__":
    data = extract(Path(sys.argv[1]).expanduser())
    (HERE / "registry.json").write_text(json.dumps(data, sort_keys=True, indent=1) + "\n")
