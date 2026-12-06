#!/bin/bash -l
# Sequential GPU worker for the V3 experiments (the class QOS allows 2 running jobs per user and the Jupyter session
# holds one). Reads QUEUE (lines "exp_name|data|train_v3 args"; '#' = comment), skips finished experiments, resumes
# unfinished ones from their last checkpoint, and resubmits itself when its time budget is used up. Bounded:
# at most MAX_PIECES pieces. Lines starting with "!" are shell commands run once (marker file = exp name).
#SBATCH -J v3q
#SBATCH -p public
#SBATCH -q class
#SBATCH -A class_cse57669240fall2026
#SBATCH -G a100:1
#SBATCH -c 8
#SBATCH --mem=96G
#SBATCH -t 0-12:00:00
#SBATCH -o /scratch/dpate265/lpes/mightehr/logs/%x_%j.out
set -uo pipefail; umask 077
X=$HOME/lpes_experiments/readmission_v3; QUEUE=${QUEUE:-$X/config/queue.txt}
TLIM=${TLIM:-0-12:00:00}; TOTAL=${TOTAL:-700}; PIECE=${PIECE:-1}; MAX_PIECES=${MAX_PIECES:-6}
E=$HOME/.conda/envs/mightehr; PY=$E/bin/python
export LD_LIBRARY_PATH=$E/lib DGLBACKEND=pytorch PYTHONNOUSERSITE=1 PYTHONUNBUFFERED=1 HF_HOME=/scratch/$USER/lpes/hf_cache
export OMP_NUM_THREADS=${SLURM_CPUS_PER_TASK:-8}
declare -A BASES=([mimic4]=/scratch/$USER/lpes/mightehr [mimic3]=/scratch/$USER/lpes/mightehr_m3 [joint]=/scratch/$USER/lpes/mightehr_joint)
R=/scratch/$USER/lpes/mightehr/experiments/readmission_v3     # one results/checkpoint root for all datasets
START=$(date +%s); left() { echo $(( TOTAL - ($(date +%s) - START) / 60 )); }
nvidia-smi --query-gpu=name,memory.total --format=csv,noheader
$PY -c "import torch, dgl; assert torch.cuda.is_available(); print('env OK')" || exit 1
resubmit() {
  if [ "$PIECE" -ge "$MAX_PIECES" ]; then echo "=== reached MAX_PIECES=$MAX_PIECES; not resubmitting"; exit 0; fi
  echo "=== resubmitting piece $((PIECE + 1))"; sbatch -t $TLIM --export=ALL,QUEUE=$QUEUE,TLIM=$TLIM,TOTAL=$TOTAL,PIECE=$((PIECE + 1)),MAX_PIECES=$MAX_PIECES $X/src/run_queue.sh; exit 0; }
while IFS= read -r line || [ -n "$line" ]; do
  [[ -z "$line" || "$line" == \#* ]] && continue
  if [[ "$line" == \!* ]]; then                          # one-off command:  !marker|data|command
    IFS='|' read -r mark data cmd <<< "${line:1}"; [ -f $R/markers/$mark ] && continue
    mkdir -p $R/markers; echo "=== $(date +%H:%M) command $mark: $cmd"
    ( export MIGHTEHR_BASE=${BASES[$data]}; cd $X/src && eval "$cmd" ) 2>&1 | grep --line-buffered -v Warning
    rc=${PIPESTATUS[0]}
    if [ $rc -eq 0 ]; then touch $R/markers/$mark
    elif [[ "$mark" == fatal_* ]]; then echo "!!! FATAL command $mark failed (rc=$rc); stopping the worker"; exit 1
    else echo "!!! command $mark failed (rc=$rc)"; fi
    continue
  fi
  IFS='|' read -r exp data targs <<< "$line"
  [ -f $R/results/$exp/DONE ] && { echo "skip $exp (done)"; continue; }
  [ -f $R/results/$exp/FAILED ] && { echo "skip $exp (failed earlier)"; continue; }
  L=$(left); [ $L -lt 40 ] && resubmit
  echo "=== $(date +%H:%M) run $exp [$data] $targs (budget $((L - 25)) min)"
  MIGHTEHR_BASE=${BASES[$data]} V3_ROOT=$R $PY $X/src/train_v3.py --exp $exp --data $data --resume --time_budget_min $((L - 25)) $targs \
      2>&1 | grep --line-buffered -v Warning
  rc=${PIPESTATUS[0]}; echo "=== $exp exit code $rc"
  [ $rc -eq 3 ] && resubmit
  [ $rc -ne 0 ] && { mkdir -p $R/results/$exp; echo "rc=$rc" > $R/results/$exp/FAILED; }
done < $QUEUE
echo "=== queue finished $(date)"
