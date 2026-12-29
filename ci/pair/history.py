#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Every real difference leaves a receipt on the release `jobs`, so that no checkout forgets it.

    history.py record WORK     in the job, after the runs (host.sh)
    history.py check REPO      before a submission: every receipt is a committed line of differed.tsv (submit.sh)"""
import json
import os
from pathlib import Path
import re
import subprocess
import sys


def gh(*args):
    return subprocess.check_output(["gh", *args], text=True).strip()


def check(repo):
    release = gh("api", f"repos/{repo}/releases/tags/jobs", "--jq", ".id")
    assets = gh("api", f"repos/{repo}/releases/{release}/assets", "--paginate", "--jq", ".[].name")
    rows = subprocess.check_output(["git", "-C", str(Path(__file__).parent), "show", "HEAD:./differed.tsv"], text=True).splitlines()
    for name in assets.splitlines():
        if name.startswith("pair-difference-"):
            match = re.fullmatch(r"pair-difference-(\w+)-(dbl|sgl)-(GenuineIntel|AuthenticAMD)-(\d+)\.tsv", name)
            if not match or "\t".join(match.groups()) not in rows:
                sys.exit(f"commit {name} in ci/pair/differed.tsv before submitting")


def record(work, repo):
    for r in json.loads((work / "result" / "summary.json").read_text()):
        if (r.get("differed") or r["verdict"] == "DIFFERENT") and "spoiled" not in r:
            fields = [r["case"], r["precision"], r["cpu"]["vendor_id"], os.environ["GITHUB_RUN_ID"]]
            path = work / ("pair-difference-" + "-".join(fields) + ".tsv")
            path.write_text("\t".join(fields) + "\n")
            gh("release", "upload", "jobs", str(path), "--repo", repo, "--clobber")


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] not in ("check", "record"):
        sys.exit(__doc__)
    if sys.argv[1] == "check":
        check(sys.argv[2])
    else:
        record(Path(sys.argv[2]), os.environ["GITHUB_REPOSITORY"])
