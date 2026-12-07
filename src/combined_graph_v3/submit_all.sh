#!/bin/bash
# Submit the whole combined_graph_v3 build as a Slurm dependency chain (extract -> build -> embed -> validate).
#   bash submit_all.sh                 # all four stages
#   FROM=2 bash submit_all.sh          # restart from stage 2 (stage 1 outputs already in $V3_OUT/stage1_sources)
#   MIMIC3_CAREVUE_SUBSET_DIR=/path/to/mimic3-carevue-1.4 EXTRA="--mimic3_policy official_subset" \
#     V3_OUT=$HOME/lpes/mightehr/processed/combined_graph_v3_officialsubset bash submit_all.sh   # needs PATIENTS + ADMISSIONS (+ ICUSTAYS)
#   EXTRA="--mimic3_policy carevue_unverified" V3_OUT=$HOME/lpes/mightehr/processed/combined_graph_v3_carevue_unverified bash submit_all.sh
# No training is launched by this script.
set -e
D=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd); FROM=${FROM:-1}
export V3_OUT=${V3_OUT:-$HOME/lpes/mightehr/processed/combined_graph_v3}
case "$(basename "$V3_OUT")" in combined_graph_v3*) ;; *) echo "refusing V3_OUT=$V3_OUT"; exit 2;; esac
mkdir -p $HOME/lpes/mightehr/logs/combined_graph_v3
EXP="ALL,V3_OUT=$V3_OUT,MIMIC3_CAREVUE_SUBSET_DIR=${MIMIC3_CAREVUE_SUBSET_DIR:-},EXTRA=${EXTRA:-}"
dep=""; ids=()
for s in 1_extract 2_build 3_embed 4_validate; do
  n=${s%%_*}; [ "$n" -lt "$FROM" ] && continue
  j=$(sbatch --parsable --export="$EXP" $dep "$D/run_stage$s.sh"); ids+=("$s=$j"); dep="--dependency=afterok:$j"
  echo "stage $s -> job $j"
done
echo "${ids[*]} | V3_OUT=$V3_OUT | $(date)" >> $HOME/lpes/mightehr/logs/combined_graph_v3/submissions.txt
echo "queue:   squeue -u $USER -n v3_extract,v3_build,v3_embed,v3_validate"
echo "logs:    ls -t $HOME/lpes/mightehr/logs/combined_graph_v3/"
echo "success: test -f $V3_OUT/VALIDATED && cat $V3_OUT/reports/validation.md"
