# Sourced by the Slurm scripts. Account/partition/QOS verified (sacctmgr assoc + qos 'class': 1 day, <= 4 GPUs/user, 2 jobs/user).
ENV=$HOME/.conda/envs/mightehr; PY=$ENV/bin/python
export LD_LIBRARY_PATH=$ENV/lib DGLBACKEND=pytorch PYTHONNOUSERSITE=1 PYTHONUNBUFFERED=1
export MIGHTEHR_BASE=${MIGHTEHR_BASE:-$HOME/lpes/mightehr}
cd $MIGHTEHR_BASE/src/combined_train_v3
echo "host $(hostname) | job ${SLURM_JOB_ID:-interactive} | $(date)"; nvidia-smi --query-gpu=name,memory.total --format=csv,noheader
$PY -c "import torch, dgl; assert torch.cuda.is_available(); print('env OK', torch.__version__, dgl.__version__)" || exit 1
