"""Read the review lists. Never evaluate expressions or infer fields from prose."""
from collections import Counter, defaultdict
from decimal import DecimalException
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from spec.facts import HERE, need


def reviews(folder):
    found = defaultdict(list)
    for path in sorted(folder.glob("*.md")):
        blocks = re.findall(r"```(?:json)?\s*(\[\s*\{\s*\"line\".*?\])\s*```", path.read_text(), re.S)
        need(blocks, f"{path}: missing JSON list")
        block = blocks[-1]
        try:
            for obj in json.loads(block):
                found[obj["line"]].append(obj)
        except json.JSONDecodeError:
            # One list contains an expression. Read only complete JSON objects.
            for part in re.split(r",\s*(?=\{\s*\"line\"\s*:)", block[1:-1]):
                line = int(re.match(r'\s*\{\s*"line"\s*:\s*(\d+)', part)[1])
                try:
                    found[line].append(json.loads(part))
                except json.JSONDecodeError:
                    found[line].append(None)
    return found


def convert(obj):
    need(obj is not None, "invalid JSON object")
    verdict = obj["verdict"]
    if verdict == "CHANGE":
        need(obj["kind"] == "NAME", "CHANGE/" + str(obj["kind"]))
    else:
        need(verdict == "RIGHT", verdict)
    need(obj["duplicate_of"] is None, "shared definition or observations")
    need(obj["needs_code"] is False, "needs code or unknown")
    need(obj.get("witness"), "missing witness")
    need(obj["inputs"] == [], "input requirements not verified")
    need(obj["needs_script_code"] is False and obj["missing_port_code"] is False, "script or port work")
    need(isinstance(obj["changes"], dict), "unstructured changes")
    changes = obj["changes"].copy()
    dt = changes.pop("config_dt")
    streams = changes.pop("streams")
    need(all(k.startswith("config_") for k in changes), "unsupported changes")
    edits = " ".join(f"{k}={str(v).lower() if isinstance(v, bool) else v}" for k, v in changes.items())
    restart = obj["restart"]
    restart = "none" if restart is None else f"{restart['checkpoint']}+{restart['continue']}"

    def field(v):
        return ",".join(map(str, v)) if isinstance(v, list) else str(v)

    return list(map(field, (obj["name"], obj["base"], edits or "-", streams, dt, obj["steps"],
                            "-" if obj["keep"] == [] else obj["keep"], obj["history"], restart, obj["ranks"], obj["partition"],
                            obj["precisions"], obj["device"], obj["witness"], obj["line"])))


def main():
    import cases
    from spec import spec
    if not spec.SOURCE.exists():
        sys.exit(f"missing {spec.SOURCE}")
    src = spec.sources()
    found = reviews(spec.SOURCE.parent / "spec2")
    made, refused = [], []
    runs, seen = spec.index(cases, {cases.CASES.get(o.get("base")) for group in found.values()
                                   for o in group if o and o.get("witness")})
    names = set(cases.GENERATED)
    for case in cases.GENERATED.values():
        spec.remember(seen, case.run, case.name)
    for n in sorted(set(range(155, 950)) | set(found)):
        try:
            need(found[n], "no review")
            need(len(found[n]) == 1, "multiple reviews")
            row = convert(found[n][0])
            case = spec.checked(cases, row, runs, seen, names, src)
            names.add(case.name)
            made.append("\t".join(row))
        except (ValueError, KeyError, TypeError, OverflowError, DecimalException) as e:
            reason = f"missing {e.args[0]}" if isinstance(e, KeyError) else str(e)
            columns = src.get(n, "").split("\t")
            refused.append((n, columns[2] if len(columns) > 2 else "?", reason))
    (HERE / "imported.tsv").write_text("\t".join(spec.HEADER) + "\n" + "".join(s + "\n" for s in made))
    (HERE / "skipped.tsv").write_text("source\tname\treason\n" + "".join(
        f"{n}\t{name}\t{why}\n" for n, name, why in refused))
    print(len(made), "made,", len(refused), "skipped")
    for reason, count in Counter(why for _, _, why in refused).most_common():
        print(count, reason)


if __name__ == "__main__":
    main()
