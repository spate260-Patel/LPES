#!/bin/bash -l
#SBATCH -J comb_build
#SBATCH -p public
#SBATCH -q class
#SBATCH -A class_cse57669240fall2026
#SBATCH -c 8
#SBATCH --mem=160G
#SBATCH -t 0-04:00:00
#SBATCH -o /home/spate260/lpes/mightehr/logs/%x_%j.out
# CPU: HiRID extras (DuckDB) + combined graph. EXTRA passes flags to build_combined.py (e.g. EXTRA="--hirid_los 0").
ENV=$HOME/.conda/envs/mightehr; PY=$ENV/bin/python
export LD_LIBRARY_PATH=$ENV/lib DGLBACKEND=pytorch PYTHONNOUSERSITE=1 PYTHONUNBUFFERED=1
export HIRID_ROOT=${HIRID_ROOT:-/scratch/$USER/lpes/datasets/hirid}
cd ${MIGHTEHR_BASE:-$HOME/lpes/mightehr}/src/combined
$PY hirid_extract.py && $PY build_combined.py $EXTRA 2>&1 | grep --line-buffered -v Warning
exit ${PIPESTATUS[0]}
