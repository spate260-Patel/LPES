#!/bin/bash -l
#SBATCH -J v3_extract
#SBATCH -p public
#SBATCH -q class
#SBATCH -A class_cse57669240fall2026
#SBATCH -c 8
#SBATCH --mem=64G
#SBATCH -t 0-03:00:00
#SBATCH -o /home/spate260/lpes/mightehr/logs/combined_graph_v3/%x_%j.out
# combined_graph_v3 stage 1 (CPU only; no training). Safe to rerun: overwrites only this stage's outputs in $V3_OUT.
source $(dirname $(readlink -f ${BASH_SOURCE[0]}))/env.sh 2>/dev/null || source $HOME/lpes/mightehr/src/combined_graph_v3/env.sh
/usr/bin/time -v $PY extract_sources.py 2>&1 | grep --line-buffered -v -i "warning" | grep --line-buffered -v -E "^\s+(Page size|Socket|Signals|Swaps|File system|Average|Exit status: 0|Minor|Major|Voluntary|Involuntary|Command being)"
RC=${PIPESTATUS[0]}; echo "stage 1_extract exit code $RC"; exit $RC
