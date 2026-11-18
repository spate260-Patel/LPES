#!/bin/bash -l
#SBATCH -J m3
#SBATCH -p public
#SBATCH -q class
#SBATCH -A class_cse57669240fall2026
#SBATCH -G a100:1
#SBATCH -c 8
#SBATCH --mem=64G
#SBATCH -t 0-11:00:00
#SBATCH -o /home/spate260/lpes/mightehr/logs/%x_%j.out
# Full pipeline on MIMIC-III in its own folder (~/lpes/mightehr_m3); MIMIC-IV files are never touched.
# convert -> steps 1-5 -> v1 faithful + leak-free (paper: lr 3e-4) -> v2 (3 seeds) -> evaluations.
# Every step is skipped if its output exists; resubmits itself (keeping MIGHTEHR_BASE) if time runs out.
TLIM=${TLIM:-0-11:00:00}; TOTAL=${TOTAL:-630}
ENV=$HOME/.conda/envs/mightehr; PY=$ENV/bin/python
export LD_LIBRARY_PATH=$ENV/lib DGLBACKEND=pytorch PYTHONNOUSERSITE=1 PYTHONUNBUFFERED=1
export HF_HOME=/scratch/$USER/lpes/mightehr_work/hf_cache OMP_NUM_THREADS=${SLURM_CPUS_PER_TASK:-8}
export MIGHTEHR_BASE=${MIGHTEHR_BASE:-$HOME/lpes/mightehr_m3}
B=$MIGHTEHR_BASE; P=$B/processed; R=$B/results; SRC=$HOME/lpes/mightehr/src
[ "$B" = "$HOME/lpes/mightehr" ] && { echo "refusing: MIGHTEHR_BASE points at the MIMIC-IV folder"; exit 1; }
mkdir -p $B/ckpt $R
START=$(date +%s); left() { echo $(( TOTAL - ($(date +%s) - START) / 60 )); }
$PY -c "import torch, dgl; assert torch.cuda.is_available(); print('env OK | base', '$B')" || exit 1
resubmit() { echo "=== time budget used up; resubmitting"; sbatch -J m3 -t $TLIM --export=ALL,MIGHTEHR_BASE=$B,TLIM=$TLIM,TOTAL=$TOTAL $SRC/mimic3/run_m3.sh; exit 0; }
run() {  # run <output that marks it done> <command...>
  local mark=$1; shift
  if [ -e "$mark" ]; then echo "skip (done): $(basename $mark)"; return 0; fi
  echo "=== $(date +%H:%M) $*"; "$@" 2>&1 | grep --line-buffered -v Warning; local rc=${PIPESTATUS[0]}
  [ $rc -eq 0 ] || { echo "!!! FAILED (rc=$rc): $*  -- stopping, send this log"; exit 1; }
}
train() {  # train <results dir> <command...>   (command gets --resume --time_budget_min added)
  local dir=$1; shift
  if [ -f "$dir/DONE" ]; then echo "skip (done): $(basename $dir)"; return 0; fi
  local L=$(left); [ $L -lt 40 ] && resubmit
  echo "=== $(date +%H:%M) $* (budget $((L - 25)) min)"
  "$@" --resume --time_budget_min $((L - 25)) 2>&1 | grep --line-buffered -v Warning; local rc=${PIPESTATUS[0]}
  [ $rc -eq 3 ] && resubmit
  [ $rc -eq 0 ] || { echo "!!! FAILED (rc=$rc): $*  -- stopping, send this log"; exit 1; }
}

cd $SRC
run $B/dataset/mimic-iv-3.1/hosp/.done $PY mimic3/convert_mimic3.py --src $HOME/lpes/mightehr/dataset/mimic-iii-1.4 --out $B/dataset/mimic-iv-3.1/hosp
run $P/visits.parquet      $PY step1_preprocess.py
run $P/labels.parquet      $PY step2_labels.py
run $P/graph_leakfree.bin  $PY step3_graph.py
run $P/concept_feats.pt    $PY step4_concept_feats.py
run $P/feats_faithful.pt   $PY step5_transe.py --mode faithful
run $P/feats_leakfree.pt   $PY step5_transe.py --mode leakfree
train $R/faithful $PY train.py --mode faithful --epochs 1000 --eval_every 5 --lr 3e-4
run $R/faithful/report_test.json $PY evaluate.py --mode faithful
train $R/leakfree $PY train.py --mode leakfree --epochs 1000 --eval_every 5 --lr 3e-4
run $R/leakfree/report_test.json $PY evaluate.py --mode leakfree

cd $SRC/newmodel
run $P/v2/graph_v2.bin           $PY prep_v2.py
run $P/v2/concept_feats_v2.pt    $PY feats_v2.py
train $R/v2       $PY train_v2.py --lr 3e-4
train $R/v2_s613  $PY train_v2.py --lr 3e-4 --seed 613 --tag _s613
train $R/v2_s614  $PY train_v2.py --lr 3e-4 --seed 614 --tag _s614
run $R/v2/compare_v1_v2.csv      $PY evaluate_v2.py
echo
echo "=== ALL DONE (MIMIC-III). Paper MiGHT-EHR on MIMIC-III (visit split, test selection):"
echo "    mortality 75.54 / 14.68 | readmission 80.19 / 86.88 | LoS acc 42.22, AUROC 79.99, F1 35.57 | drugs AUROC 94.90, Jacc 41.90, AUPR 68.14"
echo "    (evaluate.py prints MIMIC-IV paper numbers in its comparison block; ignore those for MIMIC-III)"
