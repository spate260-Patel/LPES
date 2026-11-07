#!/bin/bash -l
#SBATCH -J v2prep
#SBATCH -p public
#SBATCH -q class
#SBATCH -A class_cse57669240fall2026
#SBATCH -c 8
#SBATCH --mem=64G
#SBATCH -t 0-04:00:00
#SBATCH -o /home/spate260/lpes/mightehr/logs/%x_%j.out
ENV=$HOME/.conda/envs/mightehr; PY=$ENV/bin/python
export LD_LIBRARY_PATH=$ENV/lib DGLBACKEND=pytorch PYTHONNOUSERSITE=1 PYTHONUNBUFFERED=1
export HF_HOME=/scratch/$USER/lpes/mightehr_work/hf_cache
cd ${MIGHTEHR_BASE:-$HOME/lpes/mightehr}/src/newmodel
$PY prep_v2.py $EXTRA 2>&1 | grep --line-buffered -v Warning && $PY feats_v2.py 2>&1 | grep --line-buffered -v Warning
