# External validation code (MIMIC-III, INSPIRE)

Tests the MIMIC-IV-trained models on unseen hospitals without retraining. Results: [`results_summary/external/`](../../results_summary/external/README.md).

**Data rules.** Everything these scripts write under `$MIGHTEHR_BASE/external/<data>/`, `results/` and `logs/`
stays on Sol (git-ignored). `logs/analysis_*.txt` print a few raw rows: never commit them.
Only aggregate tables go into `results_summary/`.

## Data location (Sol)

```
~/lpes/mightehr/dataset/mimic-iv-3.1/      (training)
~/lpes/mightehr/dataset/mimic-iii-1.4/     (*.csv.gz, 26 tables)
~/lpes/mightehr/dataset/inspire-1.4.2/     (operations, diagnosis, medications, labs, vitals, ward_vitals, ...)
```

## Run order (all CPU; v2 checkpoints ckpt/v2{,_s613,_s614}_best.pt must exist)

| # | Command (from the folder shown) | Time | Output |
|---|---|---|---|
| 1 | `src/analysis: python analyze_mimic3.py; python analyze_inspire.py` | 8 + 4 min | dataset statistics (print raw sample rows) |
| 2 | `src/analysis: python mapping_check.py` | 2 min | `external/maps/` (ICD-10 3-char -> CCS, PCS 5-char -> CCS, INSPIRE drug -> v2 node, category maps) |
| 3 | `src/external: python export_iv_stats.py` | 4 min | `processed/v2/feat_stats_v2.json`, `transe_foldin_leakfree.pt` |
| 4 | `src/external: python build_external.py --data mimic3` (and `--data inspire`) | 1 min each | `external/<data>/` inputs in v2 format + labels |
| 5 | `src/external: python eval_external.py --data mimic4\|mimic3\|inspire --device cpu` | ~1 min each | `results/external/<data>/` (v2, 3 seeds) |
| 6 | `src/external: python flat_external.py` | ~25 min | `results/external/flat/` (HGB + MLP retrained on MIMIC-IV, then zero-shot) |

Set `export DGLBACKEND=pytorch` first. `eval_external.py --data mimic4` is the sanity check (learned vs
folded-in TransE vectors). `--neutral admit,labs,...` replaces input groups of the new visits with the
MIMIC-IV training average (diagnostic).

## How new visits enter the model

- Diagnoses/procedures -> CCS (MIMIC-III ICD-9 directly; INSPIRE prefix maps, plus E14 -> 49, I64 -> 109).
- Drugs -> v2 drug nodes by normalized name (INSPIRE also by same WHO ATC-5); drug labels -> ATC-4 cleaned as in `prep_v2.py`.
- 63 visit features built as in `prep_v2.py`, scaled with MIMIC-IV train statistics.
- TransE leak-free visit vector by fold-in.
- New visits are appended to the MIMIC-IV graph like MIMIC-IV test visits: they receive edges from their
  concepts and earlier visits but send none to concepts, and the target visit's own drugs stay hidden.
- Labels follow the paper (next-admission death, readmission < 15 days, 10 LoS classes, ATC-4).
  MIMIC-III newborns are dropped (MIMIC-IV has none). INSPIRE times are minutes; diagnoses are linked from
  30 days before admission; INSPIRE also reports unplanned readmission (next admission is an emergency operation).
