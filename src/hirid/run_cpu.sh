#!/bin/bash -l
#SBATCH -J hirid_prep
#SBATCH -p public
#SBATCH -q class
#SBATCH -A class_cse57669240fall2026
#SBATCH -c 4
#SBATCH --mem=32G
#SBATCH -t 0-12:00:00
set -euo pipefail
umask 077
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export HIRID_ROOT="${HIRID_ROOT:-/scratch/$USER/lpes/datasets/hirid}"
ENV_DIR="$HOME/.conda/envs/mightehr"
PY="${HIRID_PYTHON:-$ENV_DIR/bin/python}"
export LD_LIBRARY_PATH="$ENV_DIR/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export PYTHONUNBUFFERED=1 PYTHONNOUSERSITE=1 DGLBACKEND=pytorch HIRID_REQUIRE_FULL_TESTS=1
export OMP_NUM_THREADS="${SLURM_CPUS_PER_TASK:-4}"
mkdir -p "$HIRID_ROOT"/{source,tables,processed,reports,logs,tmp}
"$PY" "$DIR/recover.py" --root "$HIRID_ROOT"
"$PY" -m unittest discover -s "$DIR/../../tests/hirid" -v
"$PY" "$DIR/audit.py" --root "$HIRID_ROOT"
"$PY" "$DIR/prepare.py" --root "$HIRID_ROOT"
echo "CPU WORKFLOW COMPLETE. Read $HIRID_ROOT/reports/audit.md"
