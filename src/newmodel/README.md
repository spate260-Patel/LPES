# MiGHT-EHR v2 (our improved model)

Same leak-free protocol as the v1 baseline (patient split, validation selection, no patient path,
target's own drugs hidden, NPMI on train visits), plus:

| Change | Why |
|---|---|
| Drug nodes merged by name; NDC 0 and flushes removed | NDC duplicates and the saline hub |
| 'Residual codes; unclassified' diagnosis node removed | Junk hub node |
| Primary diagnosis as its own relation (seq_num = 1) | Main reason for the visit counts more |
| Procedure code no longer required | v1 discarded half of all visits |
| Cleaned NDC->ATC drug labels | ~28% of v1 drug labels were mapping artefacts |
| Visit features: age, sex, admission type/location, code counts, history gaps, 16 labs | Signals v1 never saw |
| SapBERT concept vectors | Averaged ClinicalBERT matched wording, not meaning |
| NPMI strength used in attention | Strong links count more than weak ones |
| History attention knows day gaps | 13 days vs 2 years matters |
| Early stopping, history capped at 50 visits | Hours instead of days |

Run: `sbatch run_prep_v2.sh` (CPU, ~40 min), then `sbatch run_train_v2.sh` (A100).
`evaluate_v2.py` compares v1 and v2 on the same test visits (the v1 cohort), with paired bootstrap 95% CIs.
