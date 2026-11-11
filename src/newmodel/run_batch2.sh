#!/bin/bash -l
#SBATCH -J b2
#SBATCH -p public
#SBATCH -q class
#SBATCH -A class_cse57669240fall2026
#SBATCH -G a100:1
#SBATCH -c 8
#SBATCH --mem=64G
#SBATCH -t 0-07:00:00
#SBATCH -o /home/spate260/lpes/mightehr/logs/%x_%j.out
# Batch 2 worker (W=1 or W=2). Same mechanics as run_ablate.sh: skip finished, resume unfinished, resubmit until done.
W=${W:-1}; TLIM=${TLIM:-0-07:00:00}; TOTAL=${TOTAL:-400}
ENV=$HOME/.conda/envs/mightehr; PY=$ENV/bin/python
export LD_LIBRARY_PATH=$ENV/lib DGLBACKEND=pytorch PYTHONNOUSERSITE=1 PYTHONUNBUFFERED=1
export HF_HOME=/scratch/$USER/lpes/mightehr_work/hf_cache OMP_NUM_THREADS=${SLURM_CPUS_PER_TASK:-8}
BASE=${MIGHTEHR_BASE:-$HOME/lpes/mightehr}; DIR=$BASE/src/newmodel; R=$BASE/results
cd $DIR || exit 1
START=$(date +%s); left() { echo $(( TOTAL - ($(date +%s) - START) / 60 )); }
$PY -c "import torch, dgl; assert torch.cuda.is_available(); print('env OK')" || exit 1
LITE="--no_npmi_w --no_gap --cfeats concept_feats_v2_cbert.pt"

if [ "$W" = "1" ]; then
  TASKS=("_fnocodes|--drop_feats codes" "_fnohist|--drop_feats history" "_fnoadmit|--drop_feats admit" "_fnodemo|--drop_feats demo")
else
  TASKS=("flat|" "_lite612|$LITE --seed 612" "_lite613|$LITE --seed 613" "_lite614|$LITE --seed 614")
fi
dir_of() { if [ "$1" = "flat" ]; then echo $R/flat; else echo $R/v2$1; fi; }

# 1) one-time quick test (a few minutes); stops this worker if the code is broken
if [ ! -f $R/batch2_preflight_W$W.ok ]; then
  if [ "$W" = "1" ]; then
    echo "=== preflight W1: --drop_feats demo,admit,codes,history"
    $PY train_v2.py --epochs 1 --max_steps 3 --eval_every 1 --tag _pre$W --drop_feats demo,admit,codes,history 2>&1 | grep --line-buffered -v Warning
    RC=${PIPESTATUS[0]}; rm -rf $R/v2_pre$W $BASE/ckpt/v2_pre${W}_*.pt
  else
    echo "=== preflight W2: baseline_flat.py --quick"
    $PY baseline_flat.py --quick 2>&1 | grep --line-buffered -v Warning
    RC=${PIPESTATUS[0]}; rm -rf $R/flat_quick
    if [ $RC -ne 0 ]; then   # baseline broken: skip it, but still run the v2-lite runs
      echo "!!! FLAT BASELINE PREFLIGHT FAILED (rc=$RC); skipping baselines, continuing with v2-lite. Send this log."
      mkdir -p $R/flat; echo "preflight rc=$RC" > $R/flat/FAILED; RC=0
    fi
  fi
  if [ $RC -ne 0 ]; then echo "!!! PREFLIGHT FAILED (rc=$RC). Worker stopped. Send this log."; exit 1; fi
  touch $R/batch2_preflight_W$W.ok
fi

# 2) run the tasks
for T in "${TASKS[@]}"; do
  TAG=${T%%|*}; ARGS=${T#*|}; D=$(dir_of $TAG)
  if [ -f $D/DONE ] || [ -f $D/FAILED ]; then echo "skip $TAG (already finished)"; continue; fi
  L=$(left)
  if [ "$TAG" = "flat" ]; then
    if [ $L -lt 150 ]; then echo "only $L min left; resubmitting"; break; fi
    echo "=== $(date +%H:%M) run non-graph baselines"
    $PY baseline_flat.py 2>&1 | grep --line-buffered -v Warning
    RC=${PIPESTATUS[0]}; echo "=== flat exit code $RC"
    if [ $RC -ne 0 ]; then mkdir -p $D; echo "rc=$RC" > $D/FAILED; fi
    continue
  fi
  if [ $L -lt 30 ]; then echo "only $L min left; resubmitting"; break; fi
  echo "=== $(date +%H:%M) run $TAG [$ARGS] budget $((L - 20)) min"
  $PY train_v2.py --resume --tag $TAG --time_budget_min $((L - 20)) $ARGS 2>&1 | grep --line-buffered -v Warning
  RC=${PIPESTATUS[0]}; echo "=== $TAG exit code $RC"
  if [ $RC -eq 3 ]; then break; fi
  if [ $RC -ne 0 ]; then mkdir -p $D; echo "rc=$RC" > $D/FAILED; fi
done

# 3) resubmit if anything is left, otherwise write the report
REST=0
for T in "${TASKS[@]}"; do D=$(dir_of ${T%%|*}); [ -f $D/DONE ] || [ -f $D/FAILED ] || REST=1; done
if [ $REST -eq 1 ]; then
  sbatch -J b2w$W -t $TLIM --export=ALL,W=$W,TLIM=$TLIM,TOTAL=$TOTAL $DIR/run_batch2.sh
else
  echo "=== worker $W finished all tasks"
  $PY batch2_report.py 2>&1 | grep -v Warning
fi
