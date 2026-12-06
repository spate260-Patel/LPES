#!/bin/bash
#SBATCH -J v3heads
#SBATCH -p public
#SBATCH -q class
#SBATCH -A class_cse57669240fall2026
#SBATCH -G a100:1
#SBATCH -c 8
#SBATCH --mem=96G
#SBATCH -t 0-01:30:00
#SBATCH -o /scratch/dpate265/lpes/mightehr/logs/%x_%j.out
E=$HOME/.conda/envs/mightehr; export LD_LIBRARY_PATH=$E/lib DGLBACKEND=pytorch V3_ROOT=/scratch/$USER/lpes/mightehr/experiments/readmission_v3
S=$HOME/lpes_experiments/readmission_v3/src/head_v3.py
for x in "mightehr v2base_s612 mimic4" "mightehr e1_hist_s612 mimic4" "mightehr_m3 v2base_m3_s612 mimic3"; do set -- $x
  echo "=== $2"; MIGHTEHR_BASE=/scratch/$USER/lpes/$1 $E/bin/python $S --base_exp $2 --data $3 || echo "!!! $2 failed"; done
echo "=== heads finished $(date)"
