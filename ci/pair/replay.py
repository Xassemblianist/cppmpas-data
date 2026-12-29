#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""EXPECT of a replay: MPAS again for an accepted reference, at the commit of this repository that made it. That commit fixes the recipe, the image and the
packages; whether MPAS still writes the same is what the digests say.

    replay.py ACCEPTED_DIRECTORY JOBS CPPMPAS_REPOSITORY COMMIT     the reference must be pinned in tests/digests/accepted.tsv of COMMIT"""
import json
from pathlib import Path
import subprocess
import sys

import accept


def request(directory, jobs, pins):
    record = accept.check(directory)
    case, precision = record["case"], record["precision"]
    wanted = [case, precision, accept.sha(directory / "acceptance.json")]
    if [row.split() for row in pins.splitlines() if row.split()[:2] == wanted[:2]] != [wanted]:
        raise ValueError("not pinned by the requested port commit")
    if [(j["cases"], j["flavour"]) for j in jobs] != [(case, accept.FLAVOURS[precision])]:
        raise ValueError("a replay is one job of the recorded case and precision")
    return ":".join([case, precision, record["manifest_sha256"], record["data_commit"]])


if __name__ == "__main__":
    directory, jobs, repo, commit = sys.argv[1:]
    pins = subprocess.check_output(["git", "-C", repo, "show", commit + ":tests/digests/accepted.tsv"], text=True)
    print(request(Path(directory), json.loads(jobs), pins))
