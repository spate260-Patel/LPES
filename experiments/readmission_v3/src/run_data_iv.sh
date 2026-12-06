#!/bin/bash -l
# MIMIC-IV baseline data rebuild in dpate265's own base (the original V2 artifacts live in another account).
# STAGE=cpu : step1, step2, step3, prep_v2 (labs)       STAGE=gpu : step4, step5 --mode leakfree, feats_v2
# Each step is skipped when its output exists. Original repo code is used unchanged (copied to $B/src).
#SBATCH -p public
#SBATCH -q class
#SBATCH -A class_cse57669240fall2026
#SBATCH -t 0-08:00:00
#SBATCH -o /scratch/dpate265/lpes/mightehr/logs/%x_%j.out
set -uo pipefail
umask 077
export MIGHTEHR_BASE=${MIGHTEHR_BASE:-/scratch/$USER/lpes/mightehr}; B=$MIGHTEHR_BASE; P=$B/processed
E=$HOME/.conda/envs/mightehr; PY=$E/bin/python
export LD_LIBRARY_PATH=$E/lib DGLBACKEND=pytorch PYTHONNOUSERSITE=1 PYTHONUNBUFFERED=1
export HF_HOME=/scratch/$USER/lpes/hf_cache OMP_NUM_THREADS=${SLURM_CPUS_PER_TASK:-8}
mkdir -p $P/v2 $B/logs $HF_HOME
run() { local mark=$1; shift; if [ -e "$mark" ]; then echo "skip (done): $mark"; return 0; fi
        echo "=== $(date +%H:%M:%S) $*"; "$@" 2>&1 | grep --line-buffered -v Warning; local rc=${PIPESTATUS[0]}
        [ $rc -eq 0 ] || { echo "!!! FAILED rc=$rc: $*"; exit $rc; }; }
cd $B/src
if [ "${STAGE:-cpu}" = "cpu" ]; then
  run $P/visits.parquet          $PY step1_preprocess.py
  run $P/labels.parquet          $PY step2_labels.py
  run $P/graph_leakfree.bin      $PY step3_graph.py
  cd $B/src/newmodel
  run $P/v2/graph_v2.bin         $PY prep_v2.py
else
  nvidia-smi --query-gpu=name,memory.total --format=csv
  run $P/concept_feats.pt        $PY step4_concept_feats.py
  run $P/feats_leakfree.pt       $PY step5_transe.py --mode leakfree
  cd $B/src/newmodel
  run $P/v2/concept_feats_v2.pt  $PY feats_v2.py
fi
echo "=== STAGE ${STAGE:-cpu} DONE $(date)"
