#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# run.sh SESSION   on the rented machine (Ubuntu 24.04, x86, root), in the directory with the kit's files (kit.sh): those of the
# workflow artifact large-SESSION, which GitHub deletes after 7 days.
#   LIMIT_SECONDS   the machine is stopped after this time whatever happens (default: 18000; x15 24000, x30i 10200, x442a 21600, x442b 18000).
#                   It can be moved while the session runs: the file LIMIT_END beside this script holds its end in epoch seconds and is read every 20 s
#                   (README.md). Never stop a sleep of this script: that would end nothing or everything
#   GUARD_EXTRA_SECONDS   so much later if large.py's memory guard has stopped a program (default 0)
#   GRACE_SECONDS   the second timer, which needs nothing of this script, after the limit (default: 900; x15 1800, x30i, x442a and x442b 600); it moves with LIMIT_END
#   LOOK_SECONDS    how often LIMIT_END is read (default 20; the tests take 1)
#   GUARD_GIB       another limit of the memory guard than the session's
#   STOP_COMMAND    ends the machine for good (the provider's delete command); after it, or without it, the machine is powered off
#   SAVE_COMMAND    copies the directory $RESULTS away; called after every run and at the end
#   NO_STOP=1       a rehearsal: the machine is left running
#   REQUIRE_CPU_VENDOR   GenuineIntel or AuthenticAMD: stop before any work on another one (default of x30i: GenuineIntel)
# The results also stay in ./results. Nothing is installed from a package server.
set -uo pipefail
session=${1:?session}
here=$(cd "$(dirname "$0")" && pwd)
cd "$here"
export RESULTS=$here/results
exec < /dev/null  # nothing here may read the rest of a script or of a loop that starts this one
extra=0 grace=900 limit=18000 memory=0
case $session in
    x15) limit=24000 grace=1800 memory=770 ;;  # GiB: the guard's 760 and some room
    x442a) limit=21600 grace=600 memory=435 ;;  # x15s, x15s1: 15 km in FP32 on 48 ranks, then on one
    x442b) limit=18000 grace=600 memory=435 ;;  # x30cp, x30ml: 30 km, either suite, 12 steps on 48 ranks
    x30i) limit=10200 grace=600 memory=215 REQUIRE_CPU_VENDOR=${REQUIRE_CPU_VENDOR:-GenuineIntel} ;;
esac
limit=${LIMIT_SECONDS:-$limit} extra=${GUARD_EXTRA_SECONDS:-$extra} grace=${GRACE_SECONDS:-$grace}
helpers=()
mkdir -p "$RESULTS"
exec > >(tee -a "$RESULTS/run.log") 2>&1
stop() {  # stop WHY CODE
    trap - EXIT TERM INT
    echo "$(date -u +%T) the end: $1"
    for helper in "${helpers[@]}"; do  # the helper first, then its sleep: the timer must not go on
        children=$(pgrep -P "$helper")
        kill -KILL "$helper" 2> /dev/null
        [ -z "$children" ] || kill $children 2> /dev/null
    done
    docker kill cppmpas-large > /dev/null 2>&1
    if [ -n "${SAVE_COMMAND:-}" ]; then timeout 600 bash -c "$SAVE_COMMAND" || echo "SAVE_COMMAND failed"; fi
    sync
    [ "${NO_STOP:-0}" != 1 ] || exit "$2"
    if [ -n "${STOP_COMMAND:-}" ]; then timeout 120 bash -c "$STOP_COMMAND" || echo "STOP_COMMAND failed"; fi
    shutdown -h now || poweroff -f
}
trap 'stop "exit" $?' EXIT
trap 'stop "stopped" 1' TERM INT
# until_end EXTRA GRACE: returns when the time in LIMIT_END is over, EXTRA more if the guard has struck, and GRACE. A file that is gone or holds
# no number (it is being written) changes nothing.
until_end() {
    local end=$first_end now struck
    while :; do
        read -r now 2> /dev/null < "$LIMIT_END" || true
        if [[ "$now" =~ ^[0-9]{10}$ && "$now" != "$end" ]]; then
            end=$now
            echo "$(date -u +%T) The limit is moved to $(date -u -d "@$end" +%FT%TZ)"
        fi
        struck=0; [ ! -e "$RESULTS/GUARD" ] || struck=$1
        [ "$(date +%s)" -lt $((end + struck + $2)) ] || return 0
        sleep "$LOOK"
        now=''
    done
}
export LIMIT_END=$here/LIMIT_END first_end=$(($(date +%s) + limit)) LOOK=${LOOK_SECONDS:-20}
echo "$first_end" > "$LIMIT_END"
if [ "${NO_STOP:-0}" != 1 ]; then
    # a second timer of its own: the machine goes off even when this script is gone
    export -f until_end
    EXTRA=$extra GRACE=$grace setsid bash -c 'until_end "$EXTRA" "$GRACE"; [ -z "${STOP_COMMAND:-}" ] || bash -c "$STOP_COMMAND"; shutdown -h now || poweroff -f' \
        > /dev/null 2>&1 < /dev/null &
fi
(until_end "$extra" 0
[ ! -e "$RESULTS/GUARD" ] || echo "$(date -u +%T) The memory guard has struck: $extra s more were given"
echo "The time limit"; kill -TERM $$) & helpers+=($!)
echo "$(date -u +%FT%TZ) session $session, limit $limit s, $extra s more if the memory guard strikes, the second timer $grace s later"
grep -m1 vendor_id /proc/cpuinfo; grep -m1 'model name' /proc/cpuinfo; nproc; grep MemTotal /proc/meminfo; df -h "$here"
if [ -n "${REQUIRE_CPU_VENDOR:-}" ] && ! grep -q "$REQUIRE_CPU_VENDOR" /proc/cpuinfo; then
    echo "Not $REQUIRE_CPU_VENDOR: nothing was run"; exit 3
fi
if [ "$(awk '/^MemTotal:/ {print int($2 / 1048576)}' /proc/meminfo)" -lt "$memory" ]; then
    echo "Less than $memory GiB of memory: nothing was run"; exit 3
fi
for flag in avx2 fma sse4_1; do
    grep -m1 '^flags' /proc/cpuinfo | grep -qw "$flag" || { echo "No $flag: glibc would take other functions"; exit 3; }
done
command -v zstd > /dev/null || { echo "No zstd on this image"; exit 3; }
sha256sum --strict -c SHA256SUMS || exit 4
cat SOURCE; cp SOURCE "$RESULTS/"  # the commit, and where its source is
cat large-*.tar.zst.part* | zstd -q -dc | tar -xf - || exit 4
(cd kit && sha256sum --quiet --strict -c SHA256SUMS) || exit 4
if ! docker info > /dev/null 2>&1; then
    tar -xzf docker-static.tgz && export PATH=$here/docker:$PATH
    dockerd --data-root "$here/docker-data" > "$RESULTS/dockerd.log" 2>&1 & helpers+=($!)
    for _ in $(seq 60); do docker info > /dev/null 2>&1 && break; sleep 1; done
fi
docker load -i kit/image.tar || exit 5
(while sleep 10; do
    awk -v t="$(date -u +%T)" '/^MemTotal:/ {m = $2} /^MemAvailable:/ {a = $2} END {print t, m - a}' /proc/meminfo
done > "$RESULTS/memory.log") & helpers+=($!)
(had=0; while sleep 20; do  # after every run
    n=$(find "$RESULTS" -name '*.json' | wc -l)
    if [ "$n" != "$had" ] && [ -n "${SAVE_COMMAND:-}" ]; then had=$n; timeout 600 bash -c "$SAVE_COMMAND" || echo "SAVE_COMMAND failed"; fi
done) & helpers+=($!)
docker run --rm --name cppmpas-large --network none --shm-size 8g -e GUARD_GIB="${GUARD_GIB:-}" \
    -v "$here/kit:/kit:ro" -v "$here/work:/work" -v "$RESULTS:/results" \
    cppmpas-large python3 /kit/repo/ci/large/large.py session "$session" /kit /work /results & wait $!
code=$?
awk '$2 > m {m = $2} END {printf "Peak memory in use: %.1f GiB\n", m / 1048576}' "$RESULTS/memory.log"
stop "session $session ended with $code" "$code"
