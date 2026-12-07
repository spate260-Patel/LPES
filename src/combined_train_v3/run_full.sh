#!/bin/bash -l
#SBATCH -J ct3_full
#SBATCH -p public
#SBATCH -q class
#SBATCH -A class_cse57669240fall2026
#SBATCH -G a100:1
#SBATCH -c 8
#SBATCH --mem=128G
#SBATCH -t 0-11:00:00
#SBATCH -o /home/spate260/lpes/mightehr/logs/combined_train_v3/%x_%j.out
# Full training (one seed). train.py itself refuses to train unless the pilot result passed. Resubmits on time budget.
# Shorter pieces: submit with -t <limit> and TLIMIT=<same limit>, BUDGET=<limit minus ~30 min>; every resubmission keeps -t TLIMIT.
CONFIG=${CONFIG:-configs/main.json}; BUDGET=${BUDGET:-630}; TRAIN_ARGS=${TRAIN_ARGS:-}; TLIMIT=${TLIMIT:-}
source $HOME/lpes/mightehr/src/combined_train_v3/env.sh
$PY train.py --config $CONFIG --resume --time_budget_min $BUDGET $TRAIN_ARGS 2>&1 | grep --line-buffered -v -i warning
RC=${PIPESTATUS[0]}; echo "train exit code $RC"
if [ "$RC" -eq 3 ]; then
  NEXT=$(sbatch --parsable -J $SLURM_JOB_NAME ${TLIMIT:+-t $TLIMIT} --export=ALL,CONFIG=$CONFIG,BUDGET=$BUDGET,TLIMIT=$TLIMIT,TRAIN_ARGS="$TRAIN_ARGS" $MIGHTEHR_BASE/src/combined_train_v3/run_full.sh)
  echo "resubmitted as $NEXT"
  echo "resubmit $SLURM_JOB_ID -> $NEXT | $CONFIG | t=${TLIMIT:-default} budget=$BUDGET | $(date)" >> $HOME/lpes/mightehr/logs/combined_train_v3/submissions.txt
  exit 0
fi
exit $RC
