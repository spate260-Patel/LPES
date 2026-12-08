# Evaluation: mimic4, readmission label A, test_core

Test visits: mort 16,202, readm 16,202, los 27,732, drug 18,644 | readmission prevalence 14.37%

Values in %, mean ± sd over seeds.

| model       |   seeds |   mort_auroc |   mort_auprc |   readm_auroc |   readm_auprc |   readm_prev |   readm_f1 |   readm_ece_cal |   los_acc |   los_auroc |   los_f1 |   drug_auroc |   drug_auprc |   drug_jaccard |   mean_auroc |
|:------------|--------:|-------------:|-------------:|--------------:|--------------:|-------------:|-----------:|----------------:|----------:|------------:|---------:|-------------:|-------------:|---------------:|-------------:|
| V2          |       1 |        80.26 |        12.63 |         67.04 |         28.28 |        14.37 |      31.99 |            0.57 |     39.73 |       82.2  |    35.8  |        96.41 |        66.75 |          45.32 |        81.48 |
| E1-hist     |       1 |        80.33 |        12.58 |         66.99 |         28.49 |        14.37 |      31.5  |            0.42 |     39.63 |       82.12 |    35.37 |        96.16 |        65.28 |          43.95 |        81.4  |
| E2-hist+adp |       1 |        80.27 |        13.69 |         70.74 |         32.38 |        14.37 |      34.39 |            1.47 |     39.54 |       82.19 |    35.92 |        96.1  |        65.02 |          43.77 |        82.33 |

## Paired differences (patient-clustered bootstrap)

| model       | vs   | task   |   diff | 95% CI (patient bootstrap)   | verdict                   |
|:------------|:-----|:-------|-------:|:-----------------------------|:--------------------------|
| E1-hist     | V2   | mort   |   0.08 | [-1.09, +1.21]               | no significant difference |
| E1-hist     | V2   | readm  |  -0.05 | [-0.92, +0.76]               | no significant difference |
| E1-hist     | V2   | los    |  -0.09 | [-0.21, +0.03]               | no significant difference |
| E1-hist     | V2   | drug   |  -0.25 | [-0.26, -0.23]               | worse                     |
| E2-hist+adp | V2   | mort   |   0.02 | [-1.37, +1.32]               | no significant difference |
| E2-hist+adp | V2   | readm  |   3.7  | [+2.60, +4.83]               | better                    |
| E2-hist+adp | V2   | los    |  -0.01 | [-0.15, +0.10]               | no significant difference |
| E2-hist+adp | V2   | drug   |  -0.31 | [-0.33, -0.29]               | worse                     |

## Readmission and mortality detail per run (validation-selected F1 threshold; confusion = tn, fp, fn, tp)

| run              |   readm_auroc |   readm_auprc |   readm_precision |   readm_recall |   readm_f1 | readm_confusion           |   readm_brier_raw |   readm_brier_cal |   readm_ece_raw |   readm_ece_cal |   mort_auroc |   mort_auprc |   mort_f1 |   mort_acc |   mort_brier_cal |
|:-----------------|--------------:|--------------:|------------------:|---------------:|-----------:|:--------------------------|------------------:|------------------:|----------------:|----------------:|-------------:|-------------:|----------:|-----------:|-----------------:|
| v2base_s612      |         67.04 |         28.28 |             24.23 |          47.06 |      31.99 | [10446, 3427, 1233, 1096] |             21.52 |             11.6  |           29.3  |            0.57 |        80.26 |        12.63 |     18.1  |      94.69 |             2.2  |
| e1_hist_s612     |         66.99 |         28.49 |             24.18 |          45.17 |      31.5  | [10574, 3299, 1277, 1052] |             18.69 |             11.58 |           24.44 |            0.42 |        80.33 |        12.58 |     18.97 |      95.52 |             2.2  |
| e2_hist_adp_s612 |         70.74 |         32.38 |             25.46 |          52.94 |      34.39 | [10264, 3609, 1096, 1233] |             20.38 |             11.27 |           27.56 |            1.47 |        80.27 |        13.69 |     20.29 |      95.93 |             2.19 |
