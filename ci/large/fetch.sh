#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# The results of a session on a rented machine, copied here and checked here. HOST is user@address; the kit lies in its directory `kit`.
#   fetch.sh once HOST DIR SESSION SOURCE    one copy: DIR/results is replaced only by one whose every SHA-256 is right and, when the session has ended with 0,
#                                   in which inventory.py finds all of its evidence. Try it before the session starts
#   fetch.sh mirror HOST DIR SESSION SOURCE  the same every EVERY seconds (240) until the session has ended and its last state is here; an outage is waited out
#   fetch.sh kept HOST DIR [RUN [STATE]]    the state files that a mismatch or a failure left, one by one with their SHA-256; may be repeated: it goes on
# The machine must not be deleted before `once` or `mirror` has printed the end of the session ("ended with") and, if results/KEPT is not empty,
# you have decided about those files. SSH: another command than ssh (tests).
set -uo pipefail
export LC_ALL=C  # [a-z] of a pattern has no q, w, x in a Turkish locale
what=${1:?once, mirror or kept} host=${2:?user@address} dir=${3:?directory} run=${4:-}
mkdir -p "$dir" || exit 1
tools=$(cd "$(dirname "$0")" && pwd)
remote() { timeout -k 10 "$1" ${SSH:-ssh -o BatchMode=yes -o ConnectTimeout=20 -o ServerAliveInterval=15 -o ServerAliveCountMax=4} "$host" "$2" < /dev/null; }
replace() {
    local dest=$2
    rm -rf "$dest.before" || return 1
    if [ -e "$dest" ]; then mv "$dest" "$dest.before" || return 1; fi
    if ! mv "$1" "$dest"; then
        [ ! -e "$dest.before" ] || mv "$dest.before" "$dest"
        return 1
    fi
}
refused() {
    echo "DO NOT DELETE THE MACHINE. $2"
    replace "$1" "$dir/refused" && echo "Refused copy in $dir/refused"
    return 1
}
once() {
    local new=$dir/.incoming
    # Keep the last verified copy while receiving its replacement.
    if [ -d "$dir/results" ]; then rm -rf "$dir/results.before" || return 1; fi
    rm -rf "$new" && mkdir "$new" || return 1
    remote 900 'sudo -n bash kit/snapshot.sh' | tar -xf - -C "$new" || return 1
    bash "$tools/snapshot.sh" manifest "$new" | cmp - "$new/MANIFEST" || return 1
    local words=''
    if [ -s "$new/MANIFEST" ]; then
        words=$(python3 "$tools/inventory.py" "$run" "$new" "$source" 2>&1) || {
            refused "$new" "$words"; return 1
        }
        # At the end, check the copy against the live directory, including STATUS.
        if grep -q ' ended with ' "$new/STATUS"; then
            remote 900 'sudo -n bash kit/snapshot.sh manifest' | cmp - "$new/MANIFEST" || {
                refused "$new" "Cannot confirm terminal manifest"; return 1
            }
            echo "Terminal manifest matches the machine"
        fi
    elif [ -s "$dir/results/MANIFEST" ]; then
        return 1
    fi
    if grep -qs ' running;' "$new/STATUS" && grep -qs ' running;' "$dir/results/STATUS" &&
            { [ ! -s "$new/memory.log" ] || cmp -s "$new/memory.log" "$dir/results/memory.log"; }; then
        echo "WARNING: STATUS says running but memory.log has not advanced. Check run.sh and the machine."
    fi
    replace "$new" "$dir/results" || return 1
    echo "$(date +%T) RECEIVED: $(wc -l < "$dir/results/MANIFEST") files, all SHA-256 right; $(cat "$dir/results/STATUS" 2> /dev/null || echo 'no session yet')"
    [ -z "$words" ] || echo "$words"
    [ ! -s "$dir/results/KEPT" ] || { echo "FILES OF A MISMATCH OR FAILURE ARE KEPT THERE:"; cat "$dir/results/KEPT"; }
    grep -rhs '^[0-9:]* WARNING' "$dir/results" --include=session.log --include=run.log | tail -n 3
    return 0
}
if [ "$what" != kept ]; then
    exec 9>"$dir/.lock" || exit 1
    source=${5:?give the approved SOURCE after SESSION}
    [ -n "$run" ] && [ -s "$source" ] || exit 2
else
    # A kept transfer can run alongside the mirror, but shares .part files with other kept transfers.
    exec 9>"$dir/.kept.lock" || exit 1
fi
flock -n 9 || { echo "NOT STARTED: another fetch.sh, or a transfer that a killed one left, still uses $dir. See: fuser -v $dir/.lock $dir/.kept.lock. Then start this again" >&2; exit 1; }
case $what in
    once) once || { echo "NOT RECEIVED"; exit 1; } ;;
    mirror)
        while :; do
            if once; then
                ! grep -qs ' ended with ' "$dir/results/STATUS" || exit 0
                sleep "${EVERY:-240}" 9>&-
            else
                echo "$(date +%T) NOT RECEIVED; the last good copy stays: $(cat "$dir/results/STATUS" 2> /dev/null)"
                sleep "${AGAIN:-30}" 9>&-
            fi
        done ;;
    kept)
        [[ -z "$run" || "$run" =~ ^[a-zA-Z0-9_]+(/[a-zA-Z0-9_]+)*$ ]] || exit 2
        list=$(remote 120 "sudo -n bash kit/snapshot.sh kept $run") || { echo "NOT RECEIVED"; exit 1; }
        if (( $# > 4 )); then
            [[ $# == 5 && -n "$run" && $5 =~ ^state[.][0-9_.-]+[.]nc$ ]] || exit 2
            list=$(awk -v a="$run/$5" -v b="$run/cppmpas/$5" '$2 == a || $2 == b' <<< "$list")
            [ "$(grep -c . <<< "$list")" = 2 ] || { echo "No such pair: $run/$5"; exit 1; }
        fi
        [ -n "$list" ] || { echo "Nothing is kept"; exit 0; }
        check() {
            local sum here
            sum=$(remote 3600 "sudo -n bash kit/snapshot.sh sum $path") || return 2
            here=$(sha256sum < "$file" | cut -d' ' -f1) || return 2
            [ "$sum" = "$here" ] && [ "$(stat -c %s "$file")" = "$size" ] || return 1
            echo "$path: $size bytes, remote $sum local $here SHA-256 right"
        }
        need=0 bad=0
        missing=()
        while read -r size path; do
            file=$dir/work/$path
            if [ -f "$file" ]; then
                check
                case $? in
                    0) continue ;;
                    1) echo "$path: the file here has other bytes, it goes"; rm -f "$file" || exit 1 ;;
                    2) echo "NOT RECEIVED"; exit 1 ;;
                esac
            fi
            missing+=("$size $path")
            need=$((need + size))
        done <<< "$list"
        free=$(df --output=avail -B1 "$dir" | tail -1)
        [ "$need" -lt "$free" ] || { echo "$((need >> 30)) GiB are to come, $((free >> 30)) are free in $dir: give a RUN or another directory"; exit 1; }
        for entry in "${missing[@]}"; do
            read -r size path <<< "$entry"
            file=$dir/work/$path
            mkdir -p "$(dirname "$file")" || exit 1
            for _ in $(seq 60); do
                if [ ! -f "$file" ] && remote 36000 "sudo -n bash kit/snapshot.sh file $path" > "$file.part" && [ "$(stat -c %s "$file.part")" = "$size" ]; then
                    mv "$file.part" "$file" || exit 1
                fi
                if [ -f "$file" ]; then
                    check
                    case $? in
                        0) continue 2 ;;
                        1) rm -f "$file" || exit 1 ;;
                    esac
                fi
                sleep "${AGAIN:-30}" 9>&-
            done
            echo "$path: NOT RECEIVED"; bad=1
        done
        exit "$bad" ;;
    *) exit 2 ;;
esac
