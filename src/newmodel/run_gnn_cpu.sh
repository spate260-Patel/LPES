#!/bin/bash -l
#SBATCH -J gnn_cpu
#SBATCH -p public
#SBATCH -q class
#SBATCH -A class_cse57669240fall2026
#SBATCH -c 32
#SBATCH --mem=240G
#SBATCH -t 1-00:00:00
#SBATCH -o /home/spate260/lpes/mightehr/logs/%x_%j.out
# CPU-only GNN baselines (GCN, R-GCN, GraphSAGE, GAT) in the v2 setup, all four in parallel (8 threads each; class QOS max 32 CPUs per job).
# Same schedule as v2: eval every 5 epochs, patience 30, select on validation mean AUROC; capped at EPOCHS (default 60).
SEED=${SEED:-612}; EPOCHS=${EPOCHS:-60}; ENCODERS=${ENCODERS:-"gcn rgcn sage gat"}; THREADS=${THREADS:-8}
ENV=$HOME/.conda/envs/mightehr; PY=$ENV/bin/python
export LD_LIBRARY_PATH=$ENV/lib DGLBACKEND=pytorch PYTHONNOUSERSITE=1 PYTHONUNBUFFERED=1 OMP_NUM_THREADS=$THREADS MKL_NUM_THREADS=$THREADS
cd ${MIGHTEHR_BASE:-$HOME/lpes/mightehr}/src/newmodel
echo "host $(hostname) | job $SLURM_JOB_ID | seed $SEED | epochs $EPOCHS | $(date)"
TAG=$([ "$SEED" = 612 ] && echo "" || echo "_s$SEED")
for E in $ENCODERS; do
  $PY train_gnn.py --encoder $E --device cpu --threads $THREADS --seed $SEED --epochs $EPOCHS --tag "$TAG" --resume \
      --time_budget_min 1380 2>&1 | grep --line-buffered -v -i warning > $HOME/lpes/mightehr/logs/gnn_${E}${TAG}_${SLURM_JOB_ID}.log &
done
wait; echo "all encoders finished $(date)"; ls -d $HOME/lpes/mightehr/results/gnn_*/DONE
