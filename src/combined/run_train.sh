#!/bin/bash -l
#SBATCH -J comb_train
#SBATCH -p public
#SBATCH -q class
#SBATCH -A class_cse57669240fall2026
#SBATCH -G a100:1
#SBATCH -c 8
#SBATCH --mem=96G
#SBATCH -t 0-11:00:00
#SBATCH -o /home/spate260/lpes/mightehr/logs/%x_%j.out
# GPU training of the combined model. Resubmits itself when the time budget is used up (resumes from ckpt/comb<TAG>_last.pt).
#   TAG   run name suffix (results/comb<TAG>, ckpt/comb<TAG>_*.pt)     EXTRA  extra flags for train_combined.py
TLIM=${TLIM:-0-11:00:00}; BUDGET=${BUDGET:-630}; EXTRA=${EXTRA:-}; TAG=${TAG:-}
ENV=$HOME/.conda/envs/mightehr; PY=$ENV/bin/python
export LD_LIBRARY_PATH=$ENV/lib DGLBACKEND=pytorch PYTHONNOUSERSITE=1 PYTHONUNBUFFERED=1
DIR=${MIGHTEHR_BASE:-$HOME/lpes/mightehr}/src/combined
nvidia-smi --query-gpu=name,memory.total --format=csv
$PY -c "import torch, dgl; print('env OK', torch.__version__, dgl.__version__, torch.cuda.is_available())" || exit 1
cd $DIR
$PY train_combined.py --resume --time_budget_min $BUDGET --tag "$TAG" $EXTRA 2>&1 | grep --line-buffered -v Warning
RC=${PIPESTATUS[0]}; echo "train_combined.py exit code: $RC"
if [ "$RC" -eq 3 ]; then
    sbatch -J $SLURM_JOB_NAME -t $TLIM --export=ALL,TLIM=$TLIM,BUDGET=$BUDGET,TAG="$TAG",EXTRA="$EXTRA" $DIR/run_train.sh
elif [ "$RC" -eq 0 ]; then
    $PY report_combined.py --tag "$TAG" 2>&1 | grep -v Warning
fi
