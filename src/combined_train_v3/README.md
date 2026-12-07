# combined_train_v3: training on the validated combined_graph_v3

One shared encoder (the v2 graph transformer) with five task heads, trained jointly on MIMIC-IV, INSPIRE and HiRID targets
from `processed/combined_graph_v3` (VALIDATED 44/44). The graph is used read-only. v2, earlier combined runs and the graph are never written.

| Document | Contents |
|---|---|
| [TRAINING_ARCHITECTURE.md](TRAINING_ARCHITECTURE.md) | model, per-task views and passes, label-leakage review, sampling, losses, optimisation, checkpoints (diagram) |
| [METRICS_AND_SELECTION.md](METRICS_AND_SELECTION.md) | metrics, threshold procedure, the pre-declared selection score, test policy |
| [EXPERIMENTS.md](EXPERIMENTS.md) | experiment status (prepared / queued / done) and commands |
| [RUNBOOK.md](RUNBOOK.md) | Slurm submission, monitoring, outputs, resume |
| [PILOT_RESULTS.md](PILOT_RESULTS.md) | pilot acceptance criteria and results (CPU smoke + GPU pilot) |

## Files

```
tasks.py      task registry verified against the graph (label kinds, classes, datasets, drug vocabulary)
data.py       per-task/dataset streams (sqrt-n mixing, PatientDisjointBatches), view grouping, eval batches
model.py      CombinedModel = v2 MiGHTv2 encoder (unchanged) + one linear head per task
metrics.py    binary / ordinal / multilabel metrics, validation thresholds, selection score
trainer.py    startup provenance checks, test-label blanking, losses, train step, validation, checkpoints
pilot.py      GPU pilot with acceptance gates -> pilot_result.json
train.py      full run (pilot-gated), early stopping, best/last checkpoints, resumable
evaluate_test.py   prepared test evaluation (requires a frozen selection)
configs/      main.json + prepared seeds / legacy / fine-tuning / task-specific / ablation configs
env.sh, run_pilot.sh, run_full.sh, submit.sh      Slurm
```

## Quick start

```bash
cd ~/lpes/mightehr/src/combined_train_v3
bash submit.sh                    # GPU pilot, then the full run only if every pilot gate passes
```

## Startup checks (every run)

- `VALIDATED` must equal the validation report's passed/total, and there must be no `STALE` or `VALIDATION_FAILED` marker.
- The graph source hashes in `src/combined_graph_v3` must equal both the build manifest and the validation report. Otherwise the run stops as stale.
- The SHA-256 of every graph artifact used is recorded, together with the config, environment (host, GPU, torch/DGL/CUDA, git commit,
  training-code hashes) and seed. The cohort (train/val counts per task × dataset, prevalences, class counts) and the label
  vocabulary are saved in `run_manifest.json`.
- Test labels are blanked in memory.
