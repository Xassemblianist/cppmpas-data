#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# snapshot.sh              on the rented machine, called by fetch.sh: a tar of results as it is now, with MANIFEST (SHA-256 of every file in it)
# snapshot.sh kept [RUN]   "bytes path" of every state file that is kept in work
# snapshot.sh sum PATH     its SHA-256;  snapshot.sh file PATH   its bytes. PATH as `kept` prints it
# Reads only; the copy that it sends lies in a directory of its own, which it deletes.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
inside() { [[ "$1" != /* && "$1" != *..* && "$1" == *state.*.nc ]] || { echo "Not a state file: $1" >&2; exit 2; }; }
manifest() {
    LC_ALL=C find . -type f ! -name MANIFEST ! -name '*.new' -print0 | LC_ALL=C sort -z | xargs -0 -r sha256sum
}
case ${1:-} in
    manifest) cd "${2:-$here/results}"; manifest ;;
    kept) cd "$here/work" && find "${2:-.}" -name 'state.*.nc' -type f -printf '%s %P\n' | sed "s| | ${2:+$2/}|" | sort -k 2 ;;
    sum) inside "$2"; cd "$here/work" && sha256sum < "$2" | cut -d' ' -f1 ;;
    file) inside "$2"; exec cat "$here/work/$2" ;;
    '')
        copy=$(mktemp -d "$here/snapshot.XXXXXX")
        trap 'rm -rf "$copy"' EXIT
        # STATUS first: run.sh writes its last one when all else is there, so a copy that says `ended` has the rest. Whole or an error: a file may be
        # renamed meanwhile, so it is tried again.
        for n in 1 2 3 4 5; do
            rm -rf "$copy/results" "$copy/STATUS"; mkdir "$copy/results"
            [ -d "$here/results" ] || break
            [ ! -e "$here/results/STATUS" ] || cp "$here/results/STATUS" "$copy/STATUS"
            if cp -a "$here/results/." "$copy/results/"; then
                rm -f "$copy/results/STATUS"
                [ ! -e "$copy/STATUS" ] || mv "$copy/STATUS" "$copy/results/STATUS"
                break
            fi
            [ "$n" -lt 5 ] || { echo "results could not be copied" >&2; exit 1; }
            sleep 1
        done
        cd "$copy/results"
        find . -name '*.new' -type f -delete
        manifest > ../MANIFEST
        mv ../MANIFEST MANIFEST
        tar -cf - . ;;
    *) exit 2 ;;
esac
