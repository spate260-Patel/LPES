#!/bin/bash -l
#SBATCH -J v3_build
#SBATCH -p public
#SBATCH -q class
#SBATCH -A class_cse57669240fall2026
#SBATCH -c 8
#SBATCH --mem=48G
#SBATCH -t 0-02:00:00
#SBATCH -o /home/spate260/lpes/mightehr/logs/combined_graph_v3/%x_%j.out
# combined_graph_v3 stage 2 (CPU only; no training). Safe to rerun: overwrites only this stage's outputs in $V3_OUT.
source $(dirname $(readlink -f ${BASH_SOURCE[0]}))/env.sh 2>/dev/null || source $HOME/lpes/mightehr/src/combined_graph_v3/env.sh
/usr/bin/time -v $PY build_graph_v3.py $EXTRA 2>&1 | grep --line-buffered -v -i "warning" | grep --line-buffered -v -E "^\s+(Page size|Socket|Signals|Swaps|File system|Average|Exit status: 0|Minor|Major|Voluntary|Involuntary|Command being)"
RC=${PIPESTATUS[0]}; echo "stage 2_build exit code $RC"; exit $RC
