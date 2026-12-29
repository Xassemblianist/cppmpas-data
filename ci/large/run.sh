#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# run.sh SESSION         on the rented machine (Ubuntu 24.04, x86, root), in the directory with the kit's files (kit.sh): those of the
#                        workflow artifact large-SESSION, which GitHub deletes after 7 days.
# run.sh SESSION again   after a session that was cut off or whose evidence failed: the comparisons that are missing, from the files in work
# run.sh limit SECONDS   moves the time limit of the running session to so many seconds from now, and waits until it has taken it
# This script never stops the machine: whoever rented it has a timer of their own at the provider. NO_STOP=1 says that this is known.
# results/STATUS has one line: what the session does now, or how it ended, and its limit. results/run.log and session.log have all of it.
#   LIMIT_SECONDS   the session is ended after this time (default: 18000; x15 24000, x30i 10200, x442a 23700, x442b 19500). The end stands in the file
#                   LIMIT_END beside this script, in epoch seconds: the only deadline here, read every LOOK_SECONDS (default 10)
#   GUARD_GIB       another limit of the memory guard than the session's; GUARD_FROM=PROGRAM: it looks only from this program on (rehearsal)
#   INIT_RANKS      init_atmosphere_model on so many ranks (README.md: not yet)
#   REQUIRE_CPU_VENDOR   GenuineIntel or AuthenticAMD: stop before any work on another one (default of x30i: GenuineIntel)
#   LOCK            the lock directory, one for the machine (default /run/cppmpas-large.lock)
# Ends with 0 every file the same, 1 not, 2 wrong call, 3 refused (nothing was started or changed), 4 a damaged kit, 5 Docker, 6 the time limit,
# 7 stopped by a signal, 8 the container was ended from outside. Nothing is installed from a package server.
set -uo pipefail
trap '' PIPE  # a log that nobody reads any more ends nothing
session=${1:?session} mode=${2:-run}
here=$(cd "$(dirname "$0")" && pwd -P)
cd "$here" || exit 2
exec < /dev/null  # nothing here may read the rest of a script or of a loop that starts this one
RESULTS=$here/results LIMIT_END=$here/LIMIT_END LOCK=${LOCK:-/run/cppmpas-large.lock} LOOK=${LOOK_SECONDS:-10}
epoch='^[1-9][0-9]{9}$'

put() {  # put FILE TEXT: whole or not at all
    printf '%s\n' "$2" > "$1.new" && sync "$1.new" && mv -f "$1.new" "$1"
}
if [ "$session" = limit ]; then
    [[ "$mode" =~ ^[1-9][0-9]*$ ]] || { echo "run.sh limit SECONDS" >&2; exit 2; }
    runs() {
        local pid
        read -r _ pid _ 2>/dev/null < "$LOCK/owner" && grep -qsF " $here " "$LOCK/owner" && [ -n "$pid" ] && [ -d "/proc/$pid" ]
    }
    runs || { echo "NOT TAKEN: no session of $here holds $LOCK" >&2; exit 1; }
    new=$(($(date +%s) + mode))
    put "$LIMIT_END" "$new" || { echo "$LIMIT_END cannot be written" >&2; exit 1; }
    for ((n = 0; n < 150; n++)); do
        if grep -qs "limit $new " "$RESULTS/STATUS"; then echo "The session ends at $(date -u -d "@$new" +%FT%TZ)"; exit 0; fi
        runs || break
        sleep 1
    done
    echo "NOT TAKEN: $(cat "$RESULTS/STATUS" 2>&1)" >&2
    exit 1
fi
limit=18000 memory=0 disk=0 cpus=0
case $session in
    x15) limit=24000 memory=770 ;;  # GiB: the guard's 760 and some room
    x442a) limit=23700 memory=435 disk=150 cpus=48 ;;  # x15s, x15s1: 15 km in FP32 on 48 ranks, then on one
    x442b) limit=19500 memory=435 disk=600 cpus=48 ;;  # x30cp, x30ml: 30 km, either suite, 12 steps on 48 ranks
    x30i) limit=10200 memory=215 REQUIRE_CPU_VENDOR=${REQUIRE_CPU_VENDOR:-GenuineIntel} ;;
    x480|x480d90|x480pa|x480pb|x30) ;;
    *) echo "No session $session (the kit x442 has x442a and x442b, x480p has x480pa and x480pb)" >&2; exit 2 ;;
esac
[[ "$mode" =~ ^(run|again)$ ]] || { echo "run.sh SESSION [again]" >&2; exit 2; }
[ "${NO_STOP:-0}" = 1 ] || { echo "This script does not stop the machine. Set NO_STOP=1 when a timer at the provider will." >&2; exit 2; }
limit=${LIMIT_SECONDS:-$limit}
[[ "$limit" =~ ^[1-9][0-9]{0,6}$ ]] || { echo "LIMIT_SECONDS=$limit" >&2; exit 2; }

# From here on this start owns the machine's lock, or it ends without having touched anything.
if ! mkdir "$LOCK" 2> /dev/null; then
    echo "REFUSED, nothing was changed: another session holds $LOCK: $(cat "$LOCK"/* 2> /dev/null | tr '\n' ' ')" >&2
    echo "The lock may be stale. Only if its run.sh and its container are gone: rm -r $LOCK" >&2
    exit 3
fi
refuse() { echo "REFUSED, nothing was started: $1" >&2; rm -rf "$LOCK"; exit 3; }
trap 'refuse "stopped by a signal"' TERM INT HUP
echo "run.sh $$ $here $session" > "$LOCK/owner" || refuse "$LOCK cannot be written"
if [ "$mode" = run ]; then
    # an earlier start that ended before any program ran leaves its reasons in results and an empty work: they make room
    if [ -f "$here/results/STATUS" ] && [ ! -e "$here/results/session.log" ] && { [ ! -e "$here/work" ] || rmdir "$here/work" 2> /dev/null; }; then
        mv "$here/results" "$here/results.before.$(date +%s)" || refuse "$here/results cannot be moved"
    fi
    for old in results work; do [ ! -e "$here/$old" ] || refuse "$here/$old is there from an earlier session: move it away first"; done
else
    for old in results work kit; do [ -d "$here/$old" ] || refuse "$here/$old is not there"; done
    for old in STATUS container.log; do  # how the session was interrupted stays
        [ ! -e "$RESULTS/$old" ] || mv "$RESULTS/$old" "$RESULTS/$old.before.$(date +%s)" || refuse "$RESULTS/$old cannot be moved"
    done
fi
mkdir -p "$RESULTS" "$here/work" || refuse "$here cannot be written"

id='' over='' daemon='' step='' phase=preparing end=0 trouble=''
say() { local line; line="$(date -u +%T) $1"; echo "$line" 2> /dev/null; echo "$line" 2> /dev/null >> "$RESULTS/run.log"; }
status() { put "$RESULTS/STATUS" "$(date -u +%FT%TZ) $session $phase; limit $end $(date -u -d "@$end" +%FT%TZ)${1:+; $1}" 2> /dev/null || say "STATUS cannot be written"; }
# finish WHY CODE: ends the container that THIS start made, and no other, unless it is known to have ended (over); the lock goes only when it is gone.
finish() {
    trap '' TERM INT HUP
    local gone=1
    [ -z "$step" ] || kill "$step" 2> /dev/null
    if [ -n "$id" ]; then
        [ -n "$over" ] || timeout -k 5 60 docker kill "$id" > /dev/null 2>&1
        [[ "$(running)" == no* ]] || gone=0
        timeout -k 5 20 docker inspect -f 'container {{.Id}}: exit {{.State.ExitCode}}, out of memory: {{.State.OOMKilled}}, {{.State.Error}}' "$id" >> "$RESULTS/run.log" 2>&1
        timeout -k 5 60 docker logs --tail 200 "$id" > "$RESULTS/container.log" 2>&1
        [ "$gone" = 0 ] || timeout -k 5 60 docker rm "$id" > /dev/null 2>&1
    fi
    [ -z "$daemon" ] || [ "$gone" = 0 ] || kill "$daemon" 2> /dev/null
    awk '$2 > m {m = $2} END {printf "Peak memory in use: %.1f GiB\n", m / 1048576}' "$RESULTS/memory.log" >> "$RESULTS/run.log" 2> /dev/null
    say "the end: $1"
    [ "$2" -le 1 ] || say "What is on the disk can still be compared: sudo env NO_STOP=1 bash run.sh $session again"
    phase="ended with $2"
    status "$1; $(tail -n 1 "$RESULTS/verdicts.txt" 2> /dev/null | cut -c 1-2000)"
    sync -f "$RESULTS" 2> /dev/null
    if [ "$gone" = 1 ]; then rm -rf "$LOCK"; else say "WARNING: the container $id is still there, and so is $LOCK"; fi
    exit "$2"
}
running() {  # yes; no and the exit status; or unknown: Docker does not answer, or says anything else than that this very container is not there
    local answer code
    answer=$(timeout -k 5 30 docker inspect -f '{{.State.Running}} {{.State.ExitCode}}' "$id" 2>&1); code=$?
    case $code:$answer in
        0:true\ *) echo yes ;;
        0:false\ *) echo "no ${answer#false }" ;;
        *"o such object: $id"*|*"o such container: $id"*) echo "no gone" ;;
        *) echo unknown ;;
    esac
}
trap 'finish "stopped by a signal" 7' TERM INT HUP
# The limit: `end` holds the last good value. A file that is missing, empty or not readable, or a time that is over or more than two days away,
# changes nothing, and a line says so.
follow_limit() {
    local text now why=''
    text=$(timeout -k 1 5 head -c 64 "$LIMIT_END" 2> /dev/null); now=$(date +%s)
    if [ "$text" = "$end" ]; then :
    elif [[ ! "$text" =~ $epoch ]]; then why="LIMIT_END is missing, empty or no time"
    elif [ "$text" -le "$now" ]; then why="LIMIT_END says $text, which is over"
    elif [ "$text" -gt $((now + 172800)) ]; then why="LIMIT_END says $text, more than two days from now"
    else end=$text; say "The limit is moved to $(date -u -d "@$end" +%FT%TZ)"; status; fi
    [ -z "$why" ] || [ "$why" = "$trouble" ] || say "WARNING: $why: the last good limit stays, $(date -u -d "@$end" +%FT%TZ)"
    trouble=$why
    [ "$now" -lt "$end" ]
}
end=$(($(date +%s) + limit))
put "$LIMIT_END" "$end" && [ "$(cat "$LIMIT_END")" = "$end" ] || finish "LIMIT_END cannot be written" 3
status
say "session $session ($mode), limit $limit s"
{ grep -m1 vendor_id /proc/cpuinfo; grep -m1 'model name' /proc/cpuinfo; nproc; grep MemTotal /proc/meminfo; df -h "$here"; } 2>&1 | tee -a "$RESULTS/run.log"
gib() { awk -v k="$1:" '$1 == k {print int($2 / 1048576)}' /proc/meminfo; }
space() {  # space WHERE GIB WHEN: free bytes and inodes; what cannot be read is too little
    local free inodes
    free=$(df --output=avail -B1 "$1" 2> /dev/null | tail -1 | tr -dc 0-9); inodes=$(df --output=iavail "$1" 2> /dev/null | tail -1 | tr -dc 0-9)
    [ "${free:-0}" -ge $(($2 * 1073741824)) ] || finish "Less than $2 GiB free in $1 $3: nothing was run" 3
    [ "${inodes:-0}" -ge 10000 ] || finish "Fewer than 10000 inodes free in $1: nothing was run" 3
}
if [ "$mode" = run ]; then
    if [ -n "${REQUIRE_CPU_VENDOR:-}" ] && ! grep -q "$REQUIRE_CPU_VENDOR" /proc/cpuinfo; then finish "Not $REQUIRE_CPU_VENDOR: nothing was run" 3; fi
    [ "$(gib MemTotal)" -ge "$memory" ] || finish "Less than $memory GiB of memory: nothing was run" 3
    [ "$(gib MemAvailable)" -ge $((memory - 10)) ] || [ "$memory" = 0 ] || finish "Other programs use the memory: $(gib MemAvailable) GiB are free, nothing was run" 3
    [ "$(nproc)" -ge "$cpus" ] || finish "Fewer than $cpus CPUs: nothing was run" 3
    [ "$disk" = 0 ] || space "$here" $((disk + 30)) "before unpacking"
    for flag in avx2 fma sse4_1; do
        grep -m1 '^flags' /proc/cpuinfo | grep -qw "$flag" || finish "No $flag: glibc would take other functions" 3
    done
    command -v zstd > /dev/null || finish "No zstd on this image" 3
fi
prepare() {  # each step of the preparation is over after half an hour, and the session's limit holds here too
    timeout -k 10 1800 "$@" >> "$RESULTS/run.log" 2>&1 & step=$!
    while kill -0 "$step" 2> /dev/null; do follow_limit || finish "the time limit" 6; sleep 0.3; done
    wait "$step"; local code=$?; step=''; return "$code"
}
prepare sha256sum --strict -c SHA256SUMS || finish "SHA256SUMS: a damaged or missing file" 4
cat SOURCE | tee -a "$RESULTS/run.log"; cp SOURCE "$RESULTS/" || finish "SOURCE cannot be copied" 4
if [ "$mode" = run ]; then
    prepare bash -o pipefail -c 'cat large-*.tar.zst.part* | zstd -q -dc | tar -xf -' || finish "The kit cannot be unpacked" 4
fi
prepare bash -c 'cd kit && sha256sum --quiet --strict -c SHA256SUMS' || finish "kit/SHA256SUMS: a damaged or missing file" 4
answers() { timeout -k 5 20 docker info > /dev/null 2>&1; }
if ! answers; then
    tar -xzf docker-static.tgz && export PATH=$here/docker:$PATH
    setsid dockerd --data-root "$here/docker-data" > "$RESULTS/dockerd.log" 2>&1 & daemon=$!
    for _ in $(seq 60); do answers && break; sleep 1; done
    answers || finish "No Docker, and the kit's own does not answer (dockerd.log)" 5
fi
prepare docker load -i kit/image.tar || finish "The image cannot be loaded" 5
if [ "$mode" = run ] && [ "$disk" != 0 ]; then
    space "$here" "$disk" "after unpacking"
    space "$(docker info -f '{{.DockerRootDir}}')" 5 "for Docker"
fi
[ "$mode" = again ] && program=again || program=session
# create, then start: the container's id is known, and in the lock, before anything runs in it
id=$(timeout -k 5 120 docker create --init --network none --shm-size 8g --ulimit stack=-1:-1 --ulimit fsize=-1:-1 -e GUARD_GIB="${GUARD_GIB:-}" \
    -e GUARD_FROM="${GUARD_FROM:-}" -e INIT_RANKS="${INIT_RANKS:-}" -v "$here/kit:/kit:ro" -v "$here/work:/work" -v "$RESULTS:/results" \
    cppmpas-large python3 /kit/repo/ci/large/large.py "$program" "$session" /kit /work /results 2>> "$RESULTS/run.log") || { id=''; finish "docker create failed" 5; }
echo "$id" > "$LOCK/container"
timeout -k 5 120 docker start "$id" >> "$RESULTS/run.log" 2>&1 || finish "docker start failed" 5
phase=running
status
say "container $id runs"
while :; do
    state=$(running)
    [[ "$state" != no* ]] || { over=1; break; }
    [ "$state" = yes ] || say "WARNING: Docker does not answer; the session is left alone"
    follow_limit || finish "the time limit" 6
    awk -v t="$(date -u +%T)" '/^MemTotal:/ {m = $2} /^MemAvailable:/ {a = $2} END {print t, m - a}' /proc/meminfo 2> /dev/null >> "$RESULTS/memory.log"
    sleep "$LOOK" & wait $!
done
code=${state#no }
case $code in
    0|1) finish "session $session ended with $code" "$code" ;;
    137|143|gone) finish "the container was ended from outside ($code)" 8 ;;
    *) finish "session $session ended with $code" 1 ;;
esac
