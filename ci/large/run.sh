#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# run.sh SESSION   on the rented machine (Ubuntu 24.04, x86, root), in the directory with the kit's files (kit.sh): those of the
# workflow artifact large-SESSION, which GitHub deletes after 7 days.
#   LIMIT_SECONDS   the machine is stopped after this time whatever happens (default 18000)
#   STOP_COMMAND    ends the machine for good (the provider's delete command); after it, or without it, the machine is powered off
#   SAVE_COMMAND    copies the directory $RESULTS away; called after every run and at the end
#   NO_STOP=1       a rehearsal: the machine is left running
#   REQUIRE_CPU_VENDOR   GenuineIntel or AuthenticAMD: stop before any work on another one
# The results also stay in ./results. Nothing is installed from a package server.
set -uo pipefail
session=${1:?session}
here=$(cd "$(dirname "$0")" && pwd)
cd "$here"
export RESULTS=$here/results
limit=${LIMIT_SECONDS:-18000}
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
if [ "${NO_STOP:-0}" != 1 ]; then
    # a second timer of its own: the machine goes off even when this script is gone
    LATEST=$((limit + 900)) setsid bash -c 'sleep "$LATEST"; [ -z "${STOP_COMMAND:-}" ] || bash -c "$STOP_COMMAND"; shutdown -h now || poweroff -f' \
        > /dev/null 2>&1 < /dev/null &
fi
(sleep "$limit"; echo "The time limit of $limit s"; kill -TERM $$) & helpers+=($!)
echo "$(date -u +%FT%TZ) session $session"
grep -m1 vendor_id /proc/cpuinfo; grep -m1 'model name' /proc/cpuinfo; nproc; grep MemTotal /proc/meminfo; df -h "$here"
if [ -n "${REQUIRE_CPU_VENDOR:-}" ] && ! grep -q "$REQUIRE_CPU_VENDOR" /proc/cpuinfo; then
    echo "Not $REQUIRE_CPU_VENDOR: nothing was run"; exit 3
fi
for flag in avx2 fma sse4_1; do
    grep -m1 '^flags' /proc/cpuinfo | grep -qw "$flag" || { echo "No $flag: glibc would take other functions"; exit 3; }
done
command -v zstd > /dev/null || { echo "No zstd on this image"; exit 3; }
sha256sum --strict -c SHA256SUMS || exit 4
cat SOURCE; cp SOURCE "$RESULTS/"  # the commit, and where its source is
cat "large-$session.tar.zst.part"* | zstd -q -dc | tar -xf - || exit 4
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
docker run --rm --name cppmpas-large --network none --shm-size 8g -e SESSION_SECONDS=$((limit - SECONDS - 300)) \
    -v "$here/kit:/kit:ro" -v "$here/work:/work" -v "$RESULTS:/results" \
    cppmpas-large python3 /kit/repo/ci/large/large.py session "$session" /kit /work /results & wait $!
code=$?
awk '$2 > m {m = $2} END {printf "Peak memory in use: %.1f GiB\n", m / 1048576}' "$RESULTS/memory.log"
stop "session $session ended with $code" "$code"
