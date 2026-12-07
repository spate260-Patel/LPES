#!/bin/bash -l
#SBATCH -J ct3_dumpval
#SBATCH -p public
#SBATCH -q class
#SBATCH -A class_cse57669240fall2026
#SBATCH -G a100:1
#SBATCH -c 8
#SBATCH --mem=96G
#SBATCH -t 0-01:30:00
#SBATCH -o /home/spate260/lpes/mightehr/logs/combined_train_v3/%x_%j.out
# validation-only re-scoring of saved checkpoints (analysis; no training, no test)
RUN=${RUN:-main_s612}
source $HOME/lpes/mightehr/src/combined_train_v3/env.sh
cd analysis && $PY dump_val_predictions.py --run $RUN 2>&1 | grep --line-buffered -v -i warning
exit ${PIPESTATUS[0]}
