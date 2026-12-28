#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# The results of a session on a rented machine, copied here and checked here. HOST is user@address; the kit lies in its directory `kit`.
#   fetch.sh once HOST DIR          one copy: DIR/results is replaced only by one whose every SHA-256 is right. Try it before the session starts
#   fetch.sh mirror HOST DIR        the same every EVERY seconds (240) until the session has ended and its last state is here; an outage is waited out
#   fetch.sh kept HOST DIR [RUN]    the state files that a mismatch or a failure left, one by one with their SHA-256; may be repeated: it goes on
# The machine must not be deleted before `once` or `mirror` has printed the end of the session ("ended with") and, if results/KEPT is not empty,
# you have decided about those files. SSH: another command than ssh (tests).
set -uo pipefail
what=${1:?once, mirror or kept} host=${2:?user@address} dir=${3:?directory} run=${4:-}
mkdir -p "$dir" || exit 1
remote() { timeout -k 10 "$1" ${SSH:-ssh -o BatchMode=yes -o ConnectTimeout=20 -o ServerAliveInterval=15 -o ServerAliveCountMax=4} "$host" "$2" < /dev/null; }
once() {
    local new=$dir/.incoming
    rm -rf "$new"; mkdir "$new"
    remote 900 'sudo -n bash kit/snapshot.sh' | tar -xf - -C "$new" || return 1
    [ -f "$new/MANIFEST" ] || return 1
    [ ! -s "$new/MANIFEST" ] || (cd "$new" && sha256sum --quiet --strict -c MANIFEST) || return 1
    rm -rf "$dir/results.before"
    [ ! -e "$dir/results" ] || mv "$dir/results" "$dir/results.before"
    mv "$new" "$dir/results"
    echo "$(date +%T) RECEIVED: $(wc -l < "$dir/results/MANIFEST") files, all SHA-256 right; $(cat "$dir/results/STATUS" 2> /dev/null || echo 'no session yet')"
    [ ! -s "$dir/results/KEPT" ] || { echo "FILES OF A MISMATCH OR FAILURE ARE KEPT THERE:"; cat "$dir/results/KEPT"; }
    grep -rhs '^[0-9:]* WARNING' "$dir/results" --include=session.log --include=run.log | tail -n 3
    return 0
}
case $what in
    once) once || { echo "NOT RECEIVED"; exit 1; } ;;
    mirror)
        while :; do
            if once; then
                ! grep -qs ' ended with ' "$dir/results/STATUS" || exit 0
                sleep "${EVERY:-240}"
            else
                echo "$(date +%T) NOT RECEIVED; the last good copy stays: $(cat "$dir/results/STATUS" 2> /dev/null)"
                sleep "${AGAIN:-30}"
            fi
        done ;;
    kept)
        list=$(remote 120 "sudo -n bash kit/snapshot.sh kept $run") || { echo "NOT RECEIVED"; exit 1; }
        [ -n "$list" ] || { echo "Nothing is kept"; exit 0; }
        need=$(awk '{s += $1} END {printf "%.0f", s}' <<< "$list") free=$(df --output=avail -B1 "$dir" | tail -1)
        here=$(find "$dir/work" -name 'state.*.nc' -printf '%s\n' 2> /dev/null | awk '{s += $1} END {printf "%.0f", s}')
        [ $((need - here)) -lt "$free" ] || { echo "$((need >> 30)) GiB are kept, $((free >> 30)) are free in $dir: give a RUN or another directory"; exit 1; }
        bad=0
        while read -r size path; do
            file=$dir/work/$path
            mkdir -p "$(dirname "$file")"
            for _ in $(seq 60); do  # half an hour of an outage
                [ ! -f "$file" ] || break
                sum=$(remote 3600 "sudo -n bash kit/snapshot.sh sum $path") && remote 36000 "sudo -n bash kit/snapshot.sh file $path" > "$file.part" \
                    && [ "$(sha256sum < "$file.part" | cut -d' ' -f1)" = "$sum" ] && mv "$file.part" "$file" || sleep "${AGAIN:-30}"
            done
            if [ -f "$file" ]; then echo "$path: $size bytes, SHA-256 right"; else echo "$path: NOT RECEIVED"; bad=1; fi
        done <<< "$list"
        exit "$bad" ;;
    *) exit 2 ;;
esac
