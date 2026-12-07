#!/bin/bash -l
#SBATCH -J ct3_pilot
#SBATCH -p public
#SBATCH -q class
#SBATCH -A class_cse57669240fall2026
#SBATCH -G a100:1
#SBATCH -c 8
#SBATCH --mem=160G
#SBATCH -t 0-03:00:00
#SBATCH -o /home/spate260/lpes/mightehr/logs/combined_train_v3/%x_%j.out
# GPU pilot with acceptance gates. Exit 1 on any failed gate -> dependent full run (afterok) never starts.
CONFIG=${CONFIG:-configs/main.json}
source $HOME/lpes/mightehr/src/combined_train_v3/env.sh
$PY pilot.py --config $CONFIG ${PILOT_ARGS:-} 2>&1 | grep --line-buffered -v -i warning
RC=${PIPESTATUS[0]}; echo "pilot exit code $RC"; exit $RC
