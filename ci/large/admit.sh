#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Read on the machine, before upload and again with the real container.
set -euo pipefail
session=$1 disk=$2
stop() { echo "$*" >&2; exit 1; }
space() {
    df -B1 "$1"; df -i "$1"
    (( $(df --output=avail -B1 "$1" | tail -1) >= $2 )) || stop "too few bytes in $1"
    inodes=$(df --output=iavail "$1" | tail -1)
    [[ $inodes =~ ^[[:space:]]*[0-9]+$ ]] && (( inodes >= 10000 )) || stop "too few or unknown inodes in $1"
    options=$(findmnt -no OPTIONS -T "$1")
    echo "$options"
    if [[ $options == *quota* && $options != *noquota* ]]; then
        quota -s || true
        stop "check filesystem quota in $1"
    fi
}
allowance() {
    cpus=$(python3 -c 'import os,sys; print(len(os.sched_getaffinity(int(sys.argv[1]))))' "$1")
    echo "affinity $cpus CPUs"
    (( cpus >= 48 )) || stop "affinity below 48"
    group=$(sed -n 's/^0:://p' "/proc/$1/cgroup")
    [[ $group == /* ]] || stop "cannot read cgroup v2"
    # The host root has no quota. Every child and its parents count.
    while :; do
        base=/sys/fs/cgroup$group
        [ -d "$base" ] && [ -x "$base" ] || stop "cannot inspect cgroup $group"
        quota=max period=0 memory=max
        [ ! -e "$base/cpu.max" ] || read -r quota period < "$base/cpu.max"
        [ ! -e "$base/memory.max" ] || memory=$(cat "$base/memory.max")
        echo "$group cpu.max $quota $period memory.max $memory"
        [[ $quota == max ]] || (( quota >= 48 * period )) || stop "CPU quota below 48"
        [[ $memory == max ]] || (( memory >= 425 * 1073741824 )) || stop "memory quota below 425 GiB"
        [ "$group" != / ] || break
        group=$(dirname "$group")
    done
}
if [ "$#" = 2 ]; then
    . /etc/os-release
    [[ $ID == ubuntu && $VERSION_ID == 24.04 ]] || stop "expected Ubuntu 24.04"
    command -v zstd
    lscpu
    grep -q 'AuthenticAMD' /proc/cpuinfo || stop "expected AMD"
    flags=$(grep -m1 '^flags' /proc/cpuinfo)
    for flag in avx2 fma sse4_1; do grep -qw "$flag" <<< "$flags" || stop "no $flag"; done
    grep -E '^Mem(Total|Available)' /proc/meminfo
    awk '/^MemTotal:/ {t=$2} /^MemAvailable:/ {a=$2} END {exit !(t>=435*1048576 && a>=425*1048576)}' /proc/meminfo || stop "short of RAM"
    allowance $$
    space . "$disk"
    if root=$(docker info -f '{{.DockerRootDir}}'); then space "$root" $((5 << 30))
    else echo "expect the bundled daemon under kit"; fi
    exit 0
fi
cd kit
lock=/run/cppmpas-large.lock
export PATH="$PWD/docker:$PATH"
while :; do
    status=$(cat results/STATUS 2>/dev/null || true)
    [[ $status != *" ended with "* ]] || stop "$status"
    if [[ $status == *" $session running;"* ]]; then
        ready=yes
        for flavour in ${5}; do
            grep -qs "init_$flavour: 1 ranks, each with libmvec_$flavour.so" "results/$6/session.log" || ready=no
        done
        [ "$ready" = no ] || break
    fi
    sleep 2
done
cat "$lock/owner" "$lock/container" results/STATUS LIMIT_END
read -r _ pid home name < "$lock/owner"
[[ $name == "$session" && $home == "$(pwd -P)" ]] && kill -0 "$pid" || stop "wrong owner"
id=$(cat "$lock/container")
info=$(docker inspect -f '{{.Id}} {{.State.Running}} {{.State.Pid}}' "$id")
echo "$info"
read -r actual running pid <<< "$info"
[[ $actual == "$id" && $running == true ]] && grep -Fq "container $id runs" results/run.log || stop "wrong container"
end=$(cat LIMIT_END)
[[ $status == *" limit $end "* ]] && (( end >= $3 && end <= $3 + 120 && end <= $4 - 1800 )) || stop "wrong deadline or too little provider time"
allowance "$pid"
space . "$disk"
space "$(docker info -f '{{.DockerRootDir}}')" $((5 << 30))
for sample in 1 2; do
    docker stats --no-stream "$id"
    docker top "$id" -eo pid,comm,pcpu,rss
    grep MemAvailable /proc/meminfo
    du -sb work
    [ "$sample" = 2 ] || sleep 3
done
