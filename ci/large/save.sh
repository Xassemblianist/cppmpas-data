#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# On the rehearsal machine, after run.sh. Leave the originals on any error.
set -euo pipefail
name=$1 expected=$2 code=$3
out=../results
cp -a results "$out/$name" || { echo "$name: its results could not be copied"; exit 1; }
if [ "$code" != "$expected" ]; then
    echo "$name ended with $code, expected $expected"
    rsync -a --exclude='*.nc' --exclude='*.DBL' work/ "$out/$name-work/"
    exit 1
fi
{
    echo "$name exit $code"
    test ! -e "$LOCK"
    echo "$LOCK absent"
    containers=$(docker ps -aq --filter ancestor=cppmpas-large)
    echo "remaining containers: $containers"
    test -z "$containers"
    models=$(ps -eo pid,comm | awk '$2 ~ /^(init_atmosphere|atmosphere_mode|cppmpas)/')
    echo "remaining model processes: $models"
    test -z "$models"
} > "$out/evidence/$name.cleanup"
rm -rf results kit work LIMIT_END
