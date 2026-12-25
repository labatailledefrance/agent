#!/usr/bin/env bash
# Lance une commande lourde sans gêner la machine : 3 threads, priorité la plus basse (CPU et disque).
#
#   .claude/scripts/doucement.sh <commande…>
export RAYON_NUM_THREADS=3 CARGO_BUILD_JOBS=3
exec nice -n 19 ionice -c 3 taskset -c 0-2 "$@"
