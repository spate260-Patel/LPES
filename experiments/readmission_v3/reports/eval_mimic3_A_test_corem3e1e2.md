# Evaluation: mimic3, readmission label A, test_core

Test visits: mort 978, readm 978, los 4,103, drug 1,465 | readmission prevalence 6.65%

Values in %, mean ± sd over seeds.

| model       |   seeds |   mort_auroc |   mort_auprc |   readm_auroc |   readm_auprc |   readm_prev |   readm_f1 |   readm_ece_cal |   los_acc |   los_auroc |   los_f1 |   drug_auroc |   drug_auprc |   drug_jaccard |   mean_auroc |
|:------------|--------:|-------------:|-------------:|--------------:|--------------:|-------------:|-----------:|----------------:|----------:|------------:|---------:|-------------:|-------------:|---------------:|-------------:|
| V2          |       1 |        64.07 |        17.9  |         70.58 |         17.53 |         6.65 |      23.53 |            2.15 |     41.34 |       76.88 |    35.23 |        94.44 |        63.66 |          42.38 |        76.49 |
| E1-hist     |       1 |        63.75 |        17.93 |         69.68 |         17.32 |         6.65 |      21.46 |            2.53 |     40.29 |       77.16 |    35.09 |        94.38 |        62.81 |          41.81 |        76.24 |
| E2-hist+adp |       1 |        63.09 |        18.36 |         73.99 |         17.46 |         6.65 |      23.04 |            2.47 |     38.09 |       75.35 |    30.9  |        94.27 |        62.53 |          41.34 |        76.67 |

## Paired differences (patient-clustered bootstrap)

| model       | vs   | task   |   diff | 95% CI (patient bootstrap)   | verdict                   |
|:------------|:-----|:-------|-------:|:-----------------------------|:--------------------------|
| E1-hist     | V2   | mort   |  -0.33 | [-3.94, +3.38]               | no significant difference |
| E1-hist     | V2   | readm  |  -0.9  | [-4.93, +3.41]               | no significant difference |
| E1-hist     | V2   | los    |   0.28 | [-0.07, +0.56]               | no significant difference |
| E1-hist     | V2   | drug   |  -0.06 | [-0.10, -0.01]               | worse                     |
| E2-hist+adp | V2   | mort   |  -0.98 | [-4.25, +2.34]               | no significant difference |
| E2-hist+adp | V2   | readm  |   3.41 | [-1.54, +8.08]               | no significant difference |
| E2-hist+adp | V2   | los    |  -1.53 | [-1.89, -1.15]               | worse                     |
| E2-hist+adp | V2   | drug   |  -0.17 | [-0.22, -0.12]               | worse                     |

## Readmission and mortality detail per run (validation-selected F1 threshold; confusion = tn, fp, fn, tp)

| run                 |   readm_auroc |   readm_auprc |   readm_precision |   readm_recall |   readm_f1 | readm_confusion    |   readm_brier_raw |   readm_brier_cal |   readm_ece_raw |   readm_ece_cal |   mort_auroc |   mort_auprc |   mort_f1 |   mort_acc |   mort_brier_cal |
|:--------------------|--------------:|--------------:|------------------:|---------------:|-----------:|:-------------------|------------------:|------------------:|----------------:|----------------:|-------------:|-------------:|----------:|-----------:|-----------------:|
| v2base_m3_s612      |         70.58 |         17.53 |             20.45 |          27.69 |      23.53 | [843, 70, 47, 18]  |             18.86 |              5.97 |           31.85 |            2.15 |        64.07 |        17.9  |     26.96 |      65.64 |            10.15 |
| e1_hist_m3_s612     |         69.68 |         17.32 |             14.29 |          43.08 |      21.46 | [745, 168, 37, 28] |             21.02 |              6.01 |           34.65 |            2.53 |        63.75 |        17.93 |     27.25 |      71.06 |            10.16 |
| e2_hist_adp_m3_s612 |         73.99 |         17.46 |             16.45 |          38.46 |      23.04 | [786, 127, 40, 25] |             15.55 |              5.96 |           23.62 |            2.47 |        63.09 |        18.36 |     26.98 |      71.78 |            10.18 |
