#!/bin/bash -l
#SBATCH -J mightehr
#SBATCH -p public
#SBATCH -q class
#SBATCH -A class_cse57669240fall2026
#SBATCH -G a100:1
#SBATCH -c 8
#SBATCH --mem=64G
#SBATCH -t 0-11:00:00
#SBATCH -o /home/spate260/lpes/mightehr/logs/%x_%j.out

MODE=${MODE:-faithful}
TLIM=${TLIM:-0-11:00:00}      # job time limit passed on to the next piece
BUDGET=${BUDGET:-630}         # training minutes per piece (TLIM minus ~30 min)
EXTRA=${EXTRA:-}
ENV=$HOME/.conda/envs/mightehr
PY=$ENV/bin/python
export LD_LIBRARY_PATH=$ENV/lib DGLBACKEND=pytorch PYTHONNOUSERSITE=1 PYTHONUNBUFFERED=1
nvidia-smi --query-gpu=name,memory.total --format=csv
$PY -c "import numpy, pandas, torch, dgl; print('env OK | torch', torch.__version__, '| dgl', dgl.__version__, '| cuda', torch.cuda.is_available())" || { echo "ENV BROKEN - not resubmitting"; exit 1; }

cd ${MIGHTEHR_BASE:-$HOME/lpes/mightehr}/src
$PY train.py --mode $MODE --epochs 1000 --eval_every 5 --resume --time_budget_min $BUDGET $EXTRA 2>&1 | grep --line-buffered -v Warning
RC=${PIPESTATUS[0]}
echo "train.py exit code: $RC"

if [ "$RC" -eq 3 ] && [ ! -f ${MIGHTEHR_BASE:-$HOME/lpes/mightehr}/results/$MODE/DONE ]; then
    sbatch -J $SLURM_JOB_NAME -t $TLIM --export=MODE=$MODE,TLIM=$TLIM,BUDGET=$BUDGET ${MIGHTEHR_BASE:-$HOME/lpes/mightehr}/src/run_train.sh
fi
