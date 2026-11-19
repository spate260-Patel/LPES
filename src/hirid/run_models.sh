#!/bin/bash -l
#SBATCH -J hirid_models
#SBATCH -p public
#SBATCH -q class
#SBATCH -A class_cse57669240fall2026
#SBATCH -c 4
#SBATCH --mem=32G
#SBATCH -G a100:1
#SBATCH -t 0-08:00:00
set -euo pipefail
umask 077
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export HIRID_ROOT="${HIRID_ROOT:-/scratch/$USER/lpes/datasets/hirid}"
ENV_DIR="$HOME/.conda/envs/mightehr"
PY="${HIRID_PYTHON:-$ENV_DIR/bin/python}"
export LD_LIBRARY_PATH="$ENV_DIR/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export PYTHONUNBUFFERED=1 PYTHONNOUSERSITE=1 DGLBACKEND=pytorch
export OMP_NUM_THREADS="${SLURM_CPUS_PER_TASK:-4}"
"$PY" "$DIR/benchmark.py" --root "$HIRID_ROOT" --models hgb mlp graph --seeds 612 613 614 --device cuda
