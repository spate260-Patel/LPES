#!/bin/bash -l
#SBATCH -J v2train
#SBATCH -p public
#SBATCH -q class
#SBATCH -A class_cse57669240fall2026
#SBATCH -G a100:1
#SBATCH -c 8
#SBATCH --mem=64G
#SBATCH -t 0-11:00:00
#SBATCH -o /home/spate260/lpes/mightehr/logs/%x_%j.out
TLIM=${TLIM:-0-11:00:00}; BUDGET=${BUDGET:-630}; EXTRA=${EXTRA:-}
ENV=$HOME/.conda/envs/mightehr; PY=$ENV/bin/python
export LD_LIBRARY_PATH=$ENV/lib DGLBACKEND=pytorch PYTHONNOUSERSITE=1 PYTHONUNBUFFERED=1
DIR=${MIGHTEHR_BASE:-$HOME/lpes/mightehr}/src/newmodel
nvidia-smi --query-gpu=name,memory.total --format=csv
$PY -c "import torch, dgl; print('env OK', torch.__version__, dgl.__version__, torch.cuda.is_available())" || exit 1
cd $DIR
$PY train_v2.py --resume --time_budget_min $BUDGET $EXTRA 2>&1 | grep --line-buffered -v Warning
RC=${PIPESTATUS[0]}; echo "train_v2.py exit code: $RC"
if [ "$RC" -eq 3 ]; then
    sbatch -J $SLURM_JOB_NAME -t $TLIM --export=TLIM=$TLIM,BUDGET=$BUDGET $DIR/run_train_v2.sh
elif [ "$RC" -eq 0 ] && [ -z "$EXTRA" ]; then
    $PY evaluate_v2.py 2>&1 | grep -v Warning
fi
