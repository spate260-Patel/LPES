#!/bin/bash -l
#SBATCH -J comb_feats
#SBATCH -p public
#SBATCH -q class
#SBATCH -A class_cse57669240fall2026
#SBATCH -G a100:1
#SBATCH -c 4
#SBATCH --mem=32G
#SBATCH -t 0-00:30:00
#SBATCH -o /home/spate260/lpes/mightehr/logs/%x_%j.out
# GPU: SapBERT concept features for all node types of the combined graph.
ENV=$HOME/.conda/envs/mightehr; PY=$ENV/bin/python
export LD_LIBRARY_PATH=$ENV/lib PYTHONNOUSERSITE=1 PYTHONUNBUFFERED=1
export HF_HOME=/scratch/$USER/lpes/mightehr_work/hf_cache
cd ${MIGHTEHR_BASE:-$HOME/lpes/mightehr}/src/combined
$PY concept_feats.py $EXTRA 2>&1 | grep --line-buffered -v Warning
exit ${PIPESTATUS[0]}
