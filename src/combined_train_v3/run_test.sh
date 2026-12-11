#!/bin/bash -l
#SBATCH -J ct3_test
#SBATCH -p public
#SBATCH -q class
#SBATCH -A class_cse57669240fall2026
#SBATCH -G a100:1
#SBATCH -c 8
#SBATCH --mem=160G
#SBATCH -t 0-02:00:00
#SBATCH -o /home/spate260/lpes/mightehr/logs/combined_train_v3/%x_%j.out
# One-time test evaluation of the FROZEN selections (SELECTION_FROZEN.json, 2026-12-04), then the pre-declared summary:
# per-seed results, 3-seed ensemble (thresholds from validation), v2 vs v3 MIMIC-IV mortality on the same test admissions.
#   sbatch run_test.sh                                   p2 (2026-12-04)
#   PREFIX=p3 sbatch run_test.sh                         p3 (frozen 2026-12-10)
#   PREFIX=p3_task_drug CKS=best_drug sbatch run_test.sh drug-only (only once all 3 seeds are frozen)
PREFIX=${PREFIX:-p2}
RUNS=${RUNS:-"${PREFIX}_s612 ${PREFIX}_s613 ${PREFIX}_s614"}
DEF_CKS=best_overall,best_mort,best_readm15_disch,best_los_admit,best_icu_los_24h,best_drug
[ "$PREFIX" = p3 ] && DEF_CKS=best_overall,best_mort,best_readm15_disch,best_los_admit,best_drug
CKS=${CKS:-$DEF_CKS}
source $HOME/lpes/mightehr/src/combined_train_v3/env.sh
for R in $RUNS; do
  if [ -f $MIGHTEHR_BASE/results/combined_train_v3/$R/test_pred_best_drug.npz ]; then echo "$R already evaluated, skipping"; continue; fi
  echo "=== $R $(date)"
  $PY evaluate_test.py --run $R --checkpoint $CKS --confirm_selection_frozen 2>&1 | grep --line-buffered -v -i warning
  RC=${PIPESTATUS[0]}; [ "$RC" -ne 0 ] && { echo "evaluate_test failed for $R (exit $RC)"; exit $RC; }
done
echo "=== summary $(date)"
$PY analysis/test_summary.py --split test --prefix $PREFIX 2>&1 | grep --line-buffered -v -i warning
RC=${PIPESTATUS[0]}; echo "summary exit code $RC"; exit $RC
