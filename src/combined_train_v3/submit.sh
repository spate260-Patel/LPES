#!/bin/bash
# Submit the GPU pilot and the dependent full run (afterok). No other experiments are submitted.
#   bash submit.sh                         # configs/main.json
#   CONFIG=configs/legacy_reproduction.json bash submit.sh     # legacy reproduction (its own pilot)
set -e; D=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd); CONFIG=${CONFIG:-configs/main.json}
P=$(sbatch --parsable --export=ALL,CONFIG=$CONFIG $D/run_pilot.sh)
F=$(sbatch --parsable --dependency=afterok:$P --kill-on-invalid-dep=yes --export=ALL,CONFIG=$CONFIG $D/run_full.sh)
echo "pilot $P -> full $F | $CONFIG | $(date)" | tee -a $HOME/lpes/mightehr/logs/combined_train_v3/submissions.txt
