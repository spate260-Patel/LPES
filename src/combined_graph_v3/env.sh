# Sourced by every stage script. Verified on Sol: account/partition/QOS from src/newmodel/run_*.sh and
# `sacctmgr show assoc user=$USER` (class_cse57669240fall2026 / public / class, QOS max wall 1 day).
ENV=$HOME/.conda/envs/mightehr; PY=$ENV/bin/python
export LD_LIBRARY_PATH=$ENV/lib DGLBACKEND=pytorch PYTHONNOUSERSITE=1 PYTHONUNBUFFERED=1
export MIGHTEHR_BASE=${MIGHTEHR_BASE:-$HOME/lpes/mightehr}
export HIRID_ROOT=${HIRID_ROOT:-/scratch/$USER/lpes/datasets/hirid}
export V3_OUT=${V3_OUT:-$MIGHTEHR_BASE/processed/combined_graph_v3}
export V3_LOGS=${V3_LOGS:-$MIGHTEHR_BASE/logs/combined_graph_v3}
export HF_HOME=${HF_HOME:-/scratch/$USER/lpes/mightehr_work/hf_cache} HF_HUB_OFFLINE=1
# never write outside a combined_graph_v3* directory (protects v2 / combined / external outputs)
case "$(basename "$V3_OUT")" in combined_graph_v3*) ;; *) echo "refusing V3_OUT=$V3_OUT (must be a combined_graph_v3* folder)"; exit 2;; esac
mkdir -p "$V3_OUT" "$V3_LOGS"
cd $MIGHTEHR_BASE/src/combined_graph_v3
echo "host $(hostname) | job ${SLURM_JOB_ID:-interactive} | V3_OUT $V3_OUT | $(date)"
$PY -c "import torch, dgl, duckdb, pyhealth; print('env OK', torch.__version__, dgl.__version__, duckdb.__version__)" || exit 1
