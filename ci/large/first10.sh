#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# From the collector. START and END are the rental start and confirmed provider cutoff in epoch seconds.
set -uo pipefail
stop() { echo "STOP $*"; exit 1; }
[ "$#" = 7 ] || stop "first10.sh SESSION HOST KIT NEW_DIRECTORY DATA_COMMIT START END"
[[ $6 =~ ^[0-9]{10}$ && $7 =~ ^[0-9]{10}$ ]] || stop "give rental start and provider cutoff"
now=$(date +%s)
left=$(($6 + 595 - now))
(( left > 0 && left <= 595 )) || stop "outside the first ten minutes"
case $1 in
    x442a) limit=23700; disk=150; part=x15s; flavours=single ;;
    x442b) limit=19500; disk=600; part=x30cp; flavours='double single' ;;
    *) stop "choose x442a or x442b" ;;
esac
(( $7 >= now + limit + 1800 )) || stop "set the provider timer first and allow 30 minutes after the run"
mkdir "$4" || stop "give a fresh collection directory"
export limit disk part flavours
here=$(cd "$(dirname "$0")" && pwd)
export here
log=$4/first10.log
# Only the intended session and its mirror continue past the ten minutes.
timeout -k 2 "$left" bash -euo pipefail -s -- "$@" > "$log" 2>&1 <<'CHECK'
session=$1 host=$2 kit=$3 got=$4 data=$5 start=$6 end=$7
stage() { step=$1; echo "$step"; }
trap 'echo "failed while $step"' ERR
remote() { ssh -o BatchMode=yes -o ConnectTimeout=15 "$host" "$@"; }
fetch() { bash "$here/fetch.sh" once "$host" "$got" "$session" "$kit/SOURCE"; }
rate() { awk -v n="$1" -v t="$(($(date +%s%N) - began))" '{print $0, n*8000/t, "Mbit/s"}' <<< "$2"; }
stage "checking approved kit and collector capacity"
[[ $data =~ ^[0-9a-f]{40}$ ]]
grep -Fx "headSha $data" "$kit/evidence/workflow.txt"
grep -Fx "cppmpas-data $data" "$kit/SOURCE"
grep -Fx "CPPMPAS f5b29137b95126535afb9a04baee1d2a5d3a34df" "$kit/SOURCE"
cmp "$kit/evidence/SOURCE" "$kit/SOURCE"
df -B1 "$got"
df --output=avail -B1 "$got" | tail -1 | python3 "$here/inventory.py" collector "$session"
bytes=$(du -sb "$kit" | cut -f1)
stage "checking host, sudo, quota and storage"
remote "sudo -n bash -s -- $session $(((disk + 30) * 1073741824 + bytes))" < "$here/admit.sh"
stage "uploading into a fresh kit"
began=$(date +%s%N)
tar -C "$kit" -cf - . | remote 'mkdir kit && tar -C kit -xf -'
rate "$bytes" upload
stage "checking the return transfer"
began=$(date +%s%N)
remote 'cat kit/docker-static.tgz' </dev/null | cmp - "$kit/docker-static.tgz"
rate "$(stat -c %s "$kit/docker-static.tgz")" download
stage "checking empty collection before launch"
fetch
test -f "$got/results/MANIFEST"
test ! -s "$got/results/MANIFEST"
stage "checking remaining provider time"
launch=$(date +%s)
(( end >= launch + limit + 1800 ))
stage "launching $session"
remote "cd kit || exit 1; sudo -n env -u INIT_RANKS NO_STOP=1 REQUIRE_CPU_VENDOR=AuthenticAMD nohup bash run.sh $session >nohup.log 2>&1 </dev/null &" </dev/null
stage "waiting for running STATUS and one rank per init"
remote "sudo -n timeout $((start + 595 - launch)) bash -s -- $session $((disk << 30)) $((launch + limit - 60)) $end '$flavours' $part" < "$here/admit.sh"
stage "checking the running copy after reconnect"
fetch
grep -F " $session running;" "$got/results/STATUS"
for flavour in double single; do
    stage "checking the loaded $flavour library"
    sha=$(awk -v file="libmvec_$flavour.so" '$2 == file {print $1}' "$kit/LIBRARIES")
    [[ $sha =~ ^[a-f0-9]{64}$ ]]
    grep -F "libmvec_$flavour.so is loaded, SHA-256 $sha" "$got/results/session.log"
done
for flavour in $flavours; do
    stage "checking the $flavour init rank"
    grep -F "init_$flavour: 1 ranks, each with libmvec_$flavour.so" "$got/results/$part/session.log"
done
stage "starting the four-minute mirror"
EVERY=240 nohup setsid bash "$here/fetch.sh" mirror "$host" "$got" "$session" "$kit/SOURCE" > "$got/mirror.log" 2>&1 </dev/null &
mirror=$!
echo "$mirror" > "$got/mirror.pid"
until grep -Eq "RECEIVED: [1-9][0-9]* files, .* $session running;" "$got/mirror.log"; do
    kill -0 "$mirror"
    sleep 1
done
CHECK
code=$?
if [ "$code" = 0 ]; then grep '^need .* GiB at the collector' "$log"; fi
if [ "$code" != 0 ] && grep -q '^launching ' "$log"; then
    echo "THE SESSION MAY BE RUNNING. If no mirror is alive (check $4/mirror.pid), start one:"
    printf 'bash %q mirror %q %q %q %q\n' "$here/fetch.sh" "$2" "$4" "$1" "$3/SOURCE"
fi
case $code in
    0) echo "GO $1 initialization was observed and the mirror received a running copy. See $log" ;;
    124|137) stop "ten-minute limit. Check $log and the remote lock before retrying" ;;
    *) stop "$(tail -2 "$log" | tr '\n' ' '). Check $log and the remote lock before retrying" ;;
esac
