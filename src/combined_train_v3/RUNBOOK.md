# Runbook: combined_train_v3 on ASU Sol

## Verified Slurm settings

Account `class_cse57669240fall2026`, partition `public`, QOS `class` (`sacctmgr`: max wall 1 day, ≤ 4 GPUs, 32 CPUs and 320 GB
per user, 2 running jobs per user), `-G a100:1` as in `src/newmodel/run_train_v2.sh`.

| Job | Script | Resources | Time limit |
|---|---|---|---|
| GPU pilot (gates) | `run_pilot.sh` (`ct3_pilot`) | 1 A100, 8 CPUs, 160 GB | 3 h |
| Full training | `run_full.sh` (`ct3_full`) | 1 A100, 8 CPUs, 128 GB | 11 h per piece; self-resubmits on exit code 3 (time budget 630 min) |

Runtime and GPU memory are **not known yet**. The pilot measures them (`measurements` in `pilot_result.json`), and no estimate is
given here until it has run. The memory requests are deliberately generous because the pilot builds three trainers (main,
resume-test, overfit), each holding a graph copy in host RAM.

## Submit (pilot + gated full run)

```bash
cd ~/lpes/mightehr/src/combined_train_v3
bash submit.sh          # prints "pilot <id> -> full <id>"; appended to logs/combined_train_v3/submissions.txt
```
The pilot is gated twice:
1. **Slurm:** the full job has `--dependency=afterok:<pilot>` and `--kill-on-invalid-dep=yes`. A failed gate means pilot exit 1, so the full job is cancelled and never starts.
2. **Code:** `train.py` exits before training unless the pilot result meets all of these:
   - `pilot_result.json` exists, has `passed=true`, has `device=cuda` and no `override`;
   - its training-code hashes equal the current ones;
   - its structural config keys equal the run's;
   - its graph checksums equal the current ones.

## Monitor

```bash
squeue -u $USER -n ct3_pilot,ct3_full -o "%.10i %.10j %.8T %.20R %.20S"
sacct -u $USER -X -n -S today --name ct3_pilot,ct3_full -o JobID,JobName,State,ExitCode,Elapsed,MaxRSS
ls -t ~/lpes/mightehr/logs/combined_train_v3/
tail -n 40 ~/lpes/mightehr/logs/combined_train_v3/ct3_pilot_<jobid>.out
python3 -c "import json;r=json.load(open('$HOME/lpes/mightehr/results/combined_train_v3/pilot_main_s612/pilot_result.json'));print(r['passed'],r['failed']);print(r['measurements'])"
tail -n 3 ~/lpes/mightehr/results/combined_train_v3/main_s612/history.jsonl
```

## Outputs

| Path | Contents |
|---|---|
| `results/combined_train_v3/pilot_main_s612/pilot_result.json` | gates (pass/fail + detail), measurements, capped validation metrics, cohort, provenance, environment |
| `ckpt/combined_train_v3/pilot_main_s612/resume_test.pt` | checkpoint used by the resume gate |
| `results/combined_train_v3/main_s612/` | `run_manifest.json` (config, provenance, environment, cohort, groups, allocation, dropped drug codes), `drug_label_vocab.json`, `history.jsonl`, `val_epochNNN.json`, `DONE.json` |
| `ckpt/combined_train_v3/main_s612/` | `last.pt`, `best_overall.pt`, `best_<task>.pt` |
| `logs/combined_train_v3/` | Slurm logs, `submissions.txt`, CPU smoke logs |

`results/` and `ckpt/` are git-ignored symlinks into `/scratch`. Nothing patient-level is written to the repository.

## Resume / restart

- **Automatic:** on the time budget, `train.py` saves `last.pt` and exits 3, and `run_full.sh` resubmits itself with `--resume`.
- **Manual** (e.g. after a node failure):
  ```bash
  sbatch --export=ALL,CONFIG=configs/main.json run_full.sh
  ```
  It always passes `--resume` and continues from `last.pt`, refusing if the config or graph checksums differ.
- **Rerun only the pilot:** `sbatch --export=ALL,CONFIG=configs/main.json run_pilot.sh`. Then submit the full run separately,
  with or without `--dependency=afterok:<pilot>`. The code gate still applies.

## Planned commands

See EXPERIMENTS.md: seeds, legacy reproduction, fine-tuning, task-specific runs, the target-only no-HiRID ablation. None is submitted.

## Test evaluation (prepared, do not run before selection is frozen)

```bash
# write results/combined_train_v3/main_s612/SELECTION_FROZEN.json: {"checkpoint": "best_overall", "reason": "..."}
python evaluate_test.py --run main_s612 --checkpoint best_overall --confirm_selection_frozen
```
