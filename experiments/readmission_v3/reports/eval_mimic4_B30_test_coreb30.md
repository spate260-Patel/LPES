# Evaluation: mimic4, readmission label B30, test_core

Test visits: mort 16,202, readm 23,415, los 27,732, drug 18,644 | readmission prevalence 23.92%

Values in %, mean ± sd over seeds.

| model       |   seeds |   mort_auroc |   mort_auprc |   readm_auroc |   readm_auprc |   readm_prev |   readm_f1 |   readm_ece_cal |   los_acc |   los_auroc |   los_f1 |   drug_auroc |   drug_auprc |   drug_jaccard |   mean_auroc |
|:------------|--------:|-------------:|-------------:|--------------:|--------------:|-------------:|-----------:|----------------:|----------:|------------:|---------:|-------------:|-------------:|---------------:|-------------:|
| V2          |       1 |        78.36 |        10.86 |         76.98 |         55.41 |        23.92 |      52.88 |            1.36 |     40.49 |       82.74 |    36.72 |        96.4  |        67.06 |          45.56 |        83.62 |
| E2-hist+adp |       1 |        79.68 |        12.59 |         77.26 |         56.35 |        23.92 |      53.44 |            1.46 |     39.72 |       82.28 |    36.06 |        96.22 |        65.99 |          44.59 |        83.86 |

## Paired differences (patient-clustered bootstrap)

| model       | vs   | task   |   diff | 95% CI (patient bootstrap)   | verdict                   |
|:------------|:-----|:-------|-------:|:-----------------------------|:--------------------------|
| E2-hist+adp | V2   | mort   |   1.32 | [-0.05, +2.65]               | no significant difference |
| E2-hist+adp | V2   | readm  |   0.28 | [-0.08, +0.65]               | no significant difference |
| E2-hist+adp | V2   | los    |  -0.47 | [-0.58, -0.34]               | worse                     |
| E2-hist+adp | V2   | drug   |  -0.18 | [-0.20, -0.16]               | worse                     |

## Readmission and mortality detail per run (validation-selected F1 threshold; confusion = tn, fp, fn, tp)

| run                  |   readm_auroc |   readm_auprc |   readm_precision |   readm_recall |   readm_f1 | readm_confusion           |   readm_brier_raw |   readm_brier_cal |   readm_ece_raw |   readm_ece_cal |   mort_auroc |   mort_auprc |   mort_f1 |   mort_acc |   mort_brier_cal |
|:---------------------|--------------:|--------------:|------------------:|---------------:|-----------:|:--------------------------|------------------:|------------------:|----------------:|----------------:|-------------:|-------------:|----------:|-----------:|-----------------:|
| v2base_B30_s612      |         76.98 |         55.41 |             45.6  |          62.94 |      52.88 | [13609, 4205, 2076, 3525] |             21.22 |             14.68 |           23.9  |            1.36 |        78.36 |        10.86 |     16.58 |      93.91 |             2.22 |
| e2_hist_adp_B30_s612 |         77.26 |         56.35 |             45.18 |          65.38 |      53.44 | [13371, 4443, 1939, 3662] |             20.17 |             14.57 |           22.86 |            1.46 |        79.68 |        12.59 |     18    |      95.45 |             2.2  |
