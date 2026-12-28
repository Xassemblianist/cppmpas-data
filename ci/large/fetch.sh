#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# The results of a session on a rented machine, copied here and checked here. HOST is user@address; the kit lies in its directory `kit`.
#   fetch.sh once HOST DIR          one copy: DIR/results is replaced only by one whose every SHA-256 is right and, when the session has ended with 0,
#                                   in which inventory.py finds all of its evidence. Try it before the session starts
#   fetch.sh mirror HOST DIR        the same every EVERY seconds (240) until the session has ended and its last state is here; an outage is waited out
#   fetch.sh kept HOST DIR [RUN]    the state files that a mismatch or a failure left, one by one with their SHA-256; may be repeated: it goes on
# The machine must not be deleted before `once` or `mirror` has printed the end of the session ("ended with") and, if results/KEPT is not empty,
# you have decided about those files. SSH: another command than ssh (tests).
set -uo pipefail
what=${1:?once, mirror or kept} host=${2:?user@address} dir=${3:?directory} run=${4:-}
mkdir -p "$dir" || exit 1
tools=$(cd "$(dirname "$0")" && pwd)
remote() { timeout -k 10 "$1" ${SSH:-ssh -o BatchMode=yes -o ConnectTimeout=20 -o ServerAliveInterval=15 -o ServerAliveCountMax=4} "$host" "$2" < /dev/null; }
once() {
    local new=$dir/.incoming
    rm -rf "$new"; mkdir "$new"
    remote 900 'sudo -n bash kit/snapshot.sh' | tar -xf - -C "$new" || return 1
    [ -f "$new/MANIFEST" ] || return 1
    [ ! -s "$new/MANIFEST" ] || (cd "$new" && sha256sum --quiet --strict -c MANIFEST) || return 1
    local state session words=''
    state=$(cat "$new/STATUS" 2> /dev/null); session=$(cut -d' ' -f2 <<< "$state")
    if [[ "$state" == *" ended with "* ]] && ! words=$(python3 "$tools/inventory.py" "$session" "$new" 2>&1) && [[ "$state" == *" ended with 0;"* ]]; then
        echo "THE COPY LACKS EVIDENCE of a session that ended with 0: DO NOT DELETE THE MACHINE. $words"; return 1
    fi
    rm -rf "$dir/results.before"
    if [ -e "$dir/results" ]; then mv "$dir/results" "$dir/results.before" || return 1; fi
    if ! mv "$new" "$dir/results"; then
        [ ! -e "$dir/results.before" ] || mv "$dir/results.before" "$dir/results"
        return 1
    fi
    echo "$(date +%T) RECEIVED: $(wc -l < "$dir/results/MANIFEST") files, all SHA-256 right; $(cat "$dir/results/STATUS" 2> /dev/null || echo 'no session yet')"
    [ -z "$words" ] || echo "$words"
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
        # what is here already counts only with the SHA-256 of the machine's file; anything else goes
        right() {  # 1: other bytes; 2: the machine did not answer
            local sum; sum=$(remote 3600 "sudo -n bash kit/snapshot.sh sum $1") || return 2; [ "$(sha256sum < "$2" | cut -d' ' -f1)" = "$sum" ]
        }
        need=0 bad=0
        while read -r size path; do
            file=$dir/work/$path
            if [ -f "$file" ]; then
                right "$path" "$file"
                case $? in 1) echo "$path: the file here has other bytes, it goes"; rm -f "$file" ;; 2) echo "NOT RECEIVED"; exit 1 ;; esac
            fi
            [ -f "$file" ] || need=$((need + size))
        done <<< "$list"
        free=$(df --output=avail -B1 "$dir" | tail -1)
        [ "$need" -lt "$free" ] || { echo "$((need >> 30)) GiB are to come, $((free >> 30)) are free in $dir: give a RUN or another directory"; exit 1; }
        while read -r size path; do
            file=$dir/work/$path
            mkdir -p "$(dirname "$file")"
            for _ in $(seq 60); do  # half an hour of an outage
                [ ! -f "$file" ] || break
                remote 36000 "sudo -n bash kit/snapshot.sh file $path" > "$file.part" && right "$path" "$file.part" && mv "$file.part" "$file" || sleep "${AGAIN:-30}"
            done
            if [ -f "$file" ]; then echo "$path: $size bytes, SHA-256 right"; else echo "$path: NOT RECEIVED"; bad=1; fi
        done <<< "$list"
        exit "$bad" ;;
    *) exit 2 ;;
esac
