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
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [[ -n "${HIRID_CODE_ROOT:-}" ]]; then
    DIR="$HIRID_CODE_ROOT/src/hirid"
elif [[ -f "$SCRIPT_DIR/recover.py" ]]; then
    DIR="$SCRIPT_DIR"
elif [[ -n "${SLURM_SUBMIT_DIR:-}" ]]; then
    DIR="$SLURM_SUBMIT_DIR/src/hirid"
else
    echo "Cannot locate HiRID code. Submit from the repository root or export HIRID_CODE_ROOT." >&2
    exit 2
fi
if [[ ! -f "$DIR/recover.py" || ! -f "$DIR/audit.py" ]]; then
    echo "HiRID code not found at $DIR. Set HIRID_CODE_ROOT to the checkout root." >&2
    exit 2
fi
export HIRID_ROOT="${HIRID_ROOT:-/scratch/$USER/lpes/datasets/hirid}"
ENV_DIR="$HOME/.conda/envs/mightehr"
PY="${HIRID_PYTHON:-$ENV_DIR/bin/python}"
export LD_LIBRARY_PATH="$ENV_DIR/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export PYTHONUNBUFFERED=1 PYTHONNOUSERSITE=1
export OMP_NUM_THREADS="${SLURM_CPUS_PER_TASK:-4}"
mkdir -p "$HIRID_ROOT"/{source,tables,processed,reports,logs,tmp}
"$PY" "$DIR/recover.py" --root "$HIRID_ROOT"
"$PY" -m unittest discover -s "$DIR/../../tests/hirid" -v
"$PY" "$DIR/inspect_frozen.py" --root "$HIRID_ROOT" --base "${MIGHTEHR_BASE:-$HOME/lpes/mightehr}"
"$PY" "$DIR/audit.py" --root "$HIRID_ROOT"
echo "AUDIT COMPLETE. Read $HIRID_ROOT/reports/audit.md and frozen_readiness.json"
