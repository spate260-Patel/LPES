#!/bin/bash
# MIMIC-III 1.4 through the SAME repo pipeline (code copied unchanged to $B/src), in its own base folder.
# STAGE=cpu (run interactively on the Jupyter node): convert -> adults only -> step1-3 -> prep_v2
# STAGE=gpu (inside the GPU queue): step4, step5 leakfree, feats_v2.   STAGE=v3: prep_v3 (CPU).
set -uo pipefail; umask 077
export MIGHTEHR_BASE=/scratch/$USER/lpes/mightehr_m3; B=$MIGHTEHR_BASE; P=$B/processed
X=$HOME/lpes_experiments/readmission_v3; SRC3=/scratch/$USER/lpes/eda/raw/iii
E=$HOME/.conda/envs/mightehr; PY=$E/bin/python
export LD_LIBRARY_PATH=$E/lib DGLBACKEND=pytorch PYTHONNOUSERSITE=1 PYTHONUNBUFFERED=1 HF_HOME=/scratch/$USER/lpes/hf_cache
mkdir -p $B/dataset/mimic-iv-3.1/hosp $P/v2 $B/logs
[ -d $B/src ] || rsync -a --exclude __pycache__ $HOME/LPES/src/ $B/src/
run() { local mark=$1; shift; if [ -e "$mark" ]; then echo "skip (done): $mark"; return 0; fi
        echo "=== $(date +%H:%M:%S) $*"; "$@" 2>&1 | grep --line-buffered -v Warning; local rc=${PIPESTATUS[0]}
        [ $rc -eq 0 ] || { echo "!!! FAILED rc=$rc: $*"; exit $rc; }; }
H=$B/dataset/mimic-iv-3.1/hosp
case ${STAGE:-cpu} in
cpu)
  run $H/.done           $PY $B/src/mimic3/convert_mimic3.py --src $SRC3 --out $H
  run $H/.adults_only    $PY $X/preprocessing/adults_only_mimic3.py $H $SRC3/PATIENTS.csv.gz
  cd $B/src
  run $P/visits.parquet      $PY step1_preprocess.py
  run $P/labels.parquet      $PY step2_labels.py
  run $P/graph_leakfree.bin  $PY step3_graph.py
  cd $B/src/newmodel
  run $P/v2/graph_v2.bin     $PY prep_v2.py ;;
gpu)
  cd $B/src
  run $P/concept_feats.pt    $PY step4_concept_feats.py
  run $P/feats_leakfree.pt   $PY step5_transe.py --mode leakfree
  cd $B/src/newmodel
  run $P/v2/concept_feats_v2.pt $PY feats_v2.py ;;
v3)
  run /scratch/$USER/lpes/mightehr/experiments/readmission_v3/processed/mimic3/labels_v3.parquet \
      $PY $X/preprocessing/prep_v3.py --data mimic3 --icustays $SRC3/ICUSTAYS.csv.gz --transfers $SRC3/TRANSFERS.csv.gz \
      --out /scratch/$USER/lpes/mightehr/experiments/readmission_v3/processed/mimic3 ;;
esac
echo "=== m3 STAGE ${STAGE:-cpu} DONE $(date)"
