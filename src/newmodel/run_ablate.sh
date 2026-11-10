#!/bin/bash -l
#SBATCH -J abl
#SBATCH -p public
#SBATCH -q class
#SBATCH -A class_cse57669240fall2026
#SBATCH -G a100:1
#SBATCH -c 8
#SBATCH --mem=64G
#SBATCH -t 0-07:00:00
#SBATCH -o /home/spate260/lpes/mightehr/logs/%x_%j.out
# Ablation worker. W=1 or W=2 picks a task list. Runs tasks one after another, skips finished ones,
# resumes unfinished ones, and resubmits itself until its list is done. Two workers x 7 h = 840 GPU-min (< 960 limit).
W=${W:-1}; TLIM=${TLIM:-0-07:00:00}; TOTAL=${TOTAL:-400}
ENV=$HOME/.conda/envs/mightehr; PY=$ENV/bin/python
export LD_LIBRARY_PATH=$ENV/lib DGLBACKEND=pytorch PYTHONNOUSERSITE=1 PYTHONUNBUFFERED=1
export HF_HOME=/scratch/$USER/lpes/mightehr_work/hf_cache
BASE=${MIGHTEHR_BASE:-$HOME/lpes/mightehr}; DIR=$BASE/src/newmodel; R=$BASE/results
cd $DIR || exit 1
START=$(date +%s); left() { echo $(( TOTAL - ($(date +%s) - START) / 60 )); }
$PY -c "import torch, dgl; assert torch.cuda.is_available(); print('env OK')" || exit 1

if [ "$W" = "1" ]; then
  TASKS=("_nolabs|--no_labs" "_core|--core_train" "_cbert|--cfeats concept_feats_v2_cbert.pt" "_nogap|--no_gap" "_s614|--seed 614")
  PRE="--no_labs --core_train --no_gap --no_npmi_w --drop_rels primary_in"
else
  TASKS=("_noclin|--no_clinical" "_nonpmiw|--no_npmi_w" "_noprim|--drop_rels primary_in" "_s613|--seed 613")
  PRE="--no_clinical --no_npmi_w --drop_rels primary_in"
fi

# 1) one-time quick test of all switches (about 3 min); stops this worker if the code is broken
if [ ! -f $R/ablation_preflight_W$W.ok ]; then
  echo "=== preflight W$W: $PRE"
  $PY train_v2.py --epochs 1 --max_steps 3 --eval_every 1 --tag _pre$W $PRE 2>&1 | grep --line-buffered -v Warning
  RC=${PIPESTATUS[0]}; rm -rf $R/v2_pre$W $BASE/ckpt/v2_pre${W}_*.pt
  if [ $RC -ne 0 ]; then echo "!!! PREFLIGHT FAILED (rc=$RC). Worker stopped. Send this log."; exit 1; fi
  touch $R/ablation_preflight_W$W.ok
fi

# 2) run the tasks
for T in "${TASKS[@]}"; do
  TAG=${T%%|*}; ARGS=${T#*|}
  if [ -f $R/v2$TAG/DONE ] || [ -f $R/v2$TAG/FAILED ]; then echo "skip $TAG (already finished)"; continue; fi
  if [ "$TAG" = "_cbert" ] && [ ! -f $BASE/processed/v2/concept_feats_v2_cbert.pt ]; then
    echo "=== building ClinicalBERT concept features"
    $PY feats_v2.py --model emilyalsentzer/Bio_ClinicalBERT --pool mean --out concept_feats_v2_cbert.pt 2>&1 | grep -v Warning
  fi
  L=$(left); if [ $L -lt 30 ]; then echo "only $L min left; resubmitting"; break; fi
  echo "=== $(date +%H:%M) run $TAG [$ARGS] budget $((L - 20)) min"
  $PY train_v2.py --resume --tag $TAG --time_budget_min $((L - 20)) $ARGS 2>&1 | grep --line-buffered -v Warning
  RC=${PIPESTATUS[0]}; echo "=== $TAG exit code $RC"
  if [ $RC -eq 3 ]; then break; fi
  if [ $RC -ne 0 ]; then mkdir -p $R/v2$TAG; echo "rc=$RC" > $R/v2$TAG/FAILED; fi
done

# 3) resubmit if anything is left, otherwise write the report
REST=0
for T in "${TASKS[@]}"; do TAG=${T%%|*}; [ -f $R/v2$TAG/DONE ] || [ -f $R/v2$TAG/FAILED ] || REST=1; done
if [ $REST -eq 1 ]; then
  sbatch -J abl$W -t $TLIM --export=ALL,W=$W,TLIM=$TLIM,TOTAL=$TOTAL $DIR/run_ablate.sh
else
  echo "=== worker $W finished all tasks"
  $PY ablate_report.py 2>&1 | grep -v Warning
fi
