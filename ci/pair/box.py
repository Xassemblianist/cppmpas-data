#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""CPPMPAS in a container of its own, which holds its inputs and nothing of MPAS's answers.

    box.py serve WORK KIT IMAGE [docker options]     on the runner, beside the container of pair.py, until WORK/box/stop exists

pair.py runs inside a container and cannot start another one. It leaves a request in WORK/box; this program starts CPPMPAS and leaves the exit status and the log.
The container has no network and sees: /port/run (read only: copies of the small files, each large input mounted read only by itself), /port/out and /port/end
(empty, writable), /cppmpas (read only) and the preload library. When it is gone, every process of the run is gone."""
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import time

INSIDE = Path("/work")  # the work directory as pair.py sees it
RUN, OUT, END, KIT, PRELOAD = map(Path, ("/port/run", "/port/out", "/port/end", "/cppmpas", "/port/preload.so"))


class Error(RuntimeError):
    pass


def request(work, spec, wait):
    """Asks for a run and waits for its end: (exit status, None after the timeout; seconds)"""
    token = secrets.token_hex(16)
    box = work / "box"
    draft = box / f"{token}.draft"
    draft.write_text(json.dumps(spec))
    draft.rename(box / f"{token}.request")
    done, limit = box / f"{token}.done", time.monotonic() + wait + 180
    while not done.is_file():
        if time.monotonic() > limit:
            raise Error("the runner side gave no answer")
        time.sleep(0.2)
    answer = json.loads(done.read_text())
    if "error" in answer:
        raise Error(answer["error"])
    os.replace(box / f"{token}.log", spec["log"])  # here: the runner's user may not write into the directories of this container's root
    return answer["status"], answer["seconds"]


def command(spec, work, kit, image, options, name):
    """The docker command line. Paths of the request are those of pair.py's container, where the runner's WORK is /work."""
    def host(path):
        path = Path(path)
        if ".." in path.parts or not path.is_relative_to(INSIDE):
            raise Error(f"{path} is not below {INSIDE}")
        real = (work / path.relative_to(INSIDE)).resolve(strict=True)
        if not real.is_relative_to(work.resolve()):
            raise Error(f"{path} leads out of the work directory")
        return real

    mounts = [(host(spec["run"]), RUN, "ro"), (host(spec["out"]), OUT, "rw"), (host(spec["end"]), END, "rw"), (kit.resolve(strict=True), KIT, "ro"),
              (host(spec["preload"]), PRELOAD, "ro")]
    for path in (spec["out"], spec["end"]):
        if any(host(path).iterdir()):
            raise Error(f"{path} is not empty")
    for name_in_run, source in sorted(spec["inputs"].items()):
        target = RUN / name_in_run
        if ".." in target.parts or not host(source).is_file():
            raise Error(f"bad input {name_in_run}")
        mounts.append((host(source), target, "ro"))
    line = ["docker", "run", "--rm", "--name", name, "--network", "none", "--platform", "linux/amd64", "--read-only", "--tmpfs", "/tmp", "--shm-size", "1g",
            "--ulimit", "stack=-1", *options, "--workdir", str(RUN)]
    for source, target, mode in mounts:
        line += ["--volume", f"{source}:{target}:{mode}"]
    for key, value in sorted(spec["env"].items()):
        line += ["--env", f"{key}={value}"]
    return [*line, image, *spec["command"]]


def serve(work, kit, image, options, poll=0.2):
    box = work / "box"
    box.mkdir(exist_ok=True)
    while True:
        for path in sorted(box.glob("*.request")):
            token = path.stem
            began = time.monotonic()
            try:
                spec, name = json.loads(path.read_text()), f"pair-{token}"
                line = command(spec, work, kit, image, options, name)
                with (box / f"{token}.log").open("wb") as log:
                    process = subprocess.Popen(line, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT)
                    try:
                        status = process.wait(spec["timeout"])
                    except subprocess.TimeoutExpired:
                        status = None
                        subprocess.run(["docker", "kill", name], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                        process.wait(120)
                answer = {"status": status, "seconds": round(time.monotonic() - began, 1)}
            except Exception as error:  # the request must be answered
                answer = {"error": f"{type(error).__name__}: {error}"}
            path.unlink()
            (box / f"{token}.answer").write_text(json.dumps(answer))
            (box / f"{token}.answer").rename(box / f"{token}.done")
        if (box / "stop").exists():
            return
        time.sleep(poll)


if __name__ == "__main__":
    if len(sys.argv) < 5 or sys.argv[1] != "serve":
        sys.exit(__doc__)
    serve(Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4], sys.argv[5:])
