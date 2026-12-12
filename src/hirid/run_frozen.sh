#!/bin/bash -l
#SBATCH -J hirid_frozen
#SBATCH -p public
#SBATCH -q class
#SBATCH -A class_cse57669240fall2026
#SBATCH -c 4
#SBATCH --mem=64G
#SBATCH -t 0-12:00:00
set -euo pipefail
umask 077
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [[ -n "${HIRID_CODE_ROOT:-}" ]]; then
    DIR="$HIRID_CODE_ROOT/src/hirid"
elif [[ -f "$SCRIPT_DIR/convert_frozen.py" ]]; then
    DIR="$SCRIPT_DIR"
else
    DIR="${SLURM_SUBMIT_DIR:-.}/src/hirid"
fi
if [[ ! -f "$DIR/convert_frozen.py" || ! -f "$DIR/infer_frozen.py" ]]; then
    echo "HiRID code not found at $DIR. Set HIRID_CODE_ROOT to the checkout root." >&2
    exit 2
fi
export HIRID_ROOT="${HIRID_ROOT:-/scratch/$USER/lpes/datasets/hirid}"
export MIGHTEHR_BASE="${MIGHTEHR_BASE:-$HOME/lpes/mightehr}"
ENV_DIR="$HOME/.conda/envs/mightehr"
PY="${HIRID_PYTHON:-$ENV_DIR/bin/python}"
export LD_LIBRARY_PATH="$ENV_DIR/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export PYTHONUNBUFFERED=1 PYTHONNOUSERSITE=1
export OMP_NUM_THREADS="${SLURM_CPUS_PER_TASK:-4}"
mkdir -p "$HIRID_ROOT"/{processed,reports,logs,tmp}
STAGE="${1:-convert}"
if [[ "$STAGE" == convert ]]; then
    "$PY" -c 'import duckdb, numpy, pandas, torch; print("Conversion interpreter ready")'
    "$PY" -m unittest discover -s "$DIR/../../tests/hirid" -v
    "$PY" "$DIR/convert_frozen.py" --root "$HIRID_ROOT" --base "$MIGHTEHR_BASE" \
        --out "${HIRID_FROZEN_DATA:-$HIRID_ROOT/processed/v2_external}"
elif [[ "$STAGE" == infer ]]; then
    "$PY" "$DIR/infer_frozen.py" --root "$HIRID_ROOT" --base "$MIGHTEHR_BASE" \
        --data "${HIRID_FROZEN_DATA:-$HIRID_ROOT/processed/v2_external}" \
        --out "${HIRID_FROZEN_RESULTS:-$HIRID_ROOT/processed/v2_external_predictions}" \
        --device "${HIRID_DEVICE:-cpu}"
else
    echo "Usage: run_frozen.sh convert|infer" >&2
    exit 2
fi
