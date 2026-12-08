# Evaluation: mimic3, readmission label A, test_core

Test visits: mort 978, readm 978, los 4,103, drug 1,465 | readmission prevalence 6.65%

Values in %, mean ± sd over seeds.

| model                  |   seeds |   mort_auroc |   mort_auprc |   readm_auroc |   readm_auprc |   readm_prev |   readm_f1 |   readm_ece_cal |   los_acc |   los_auroc |   los_f1 |   drug_auroc |   drug_auprc |   drug_jaccard |   mean_auroc |
|:-----------------------|--------:|-------------:|-------------:|--------------:|--------------:|-------------:|-----------:|----------------:|----------:|------------:|---------:|-------------:|-------------:|---------------:|-------------:|
| V2                     |       1 |        64.07 |        17.9  |         70.58 |         17.53 |         6.65 |      23.53 |            2.15 |     41.34 |       76.88 |    35.23 |        94.44 |        63.66 |          42.38 |        76.49 |
| E5-adapter             |       1 |        64.78 |        20.04 |         72.26 |         15.43 |         6.65 |      19.54 |            2.13 |     37.27 |       76.83 |    30.94 |        94.38 |        62.79 |          41.72 |        77.06 |
| V2+frozen-adapter-head |       1 |        64.07 |        17.9  |         73.5  |         17.93 |         6.65 |      21.68 |            1.95 |     41.34 |       76.88 |    35.23 |        94.44 |        63.66 |          42.38 |        77.22 |

## Paired differences (patient-clustered bootstrap)

| model                  | vs   | task   |   diff | 95% CI (patient bootstrap)   | verdict                   |
|:-----------------------|:-----|:-------|-------:|:-----------------------------|:--------------------------|
| E5-adapter             | V2   | mort   |   0.71 | [-1.94, +3.55]               | no significant difference |
| E5-adapter             | V2   | readm  |   1.68 | [-3.41, +6.93]               | no significant difference |
| E5-adapter             | V2   | los    |  -0.04 | [-0.46, +0.31]               | no significant difference |
| E5-adapter             | V2   | drug   |  -0.06 | [-0.11, -0.00]               | worse                     |
| V2+frozen-adapter-head | V2   | mort   |   0    | [+0.00, +0.00]               | no significant difference |
| V2+frozen-adapter-head | V2   | readm  |   2.93 | [+0.67, +5.27]               | better                    |
| V2+frozen-adapter-head | V2   | los    |   0    | [+0.00, +0.00]               | no significant difference |
| V2+frozen-adapter-head | V2   | drug   |   0    | [+0.00, +0.00]               | no significant difference |

## Readmission and mortality detail per run (validation-selected F1 threshold; confusion = tn, fp, fn, tp)

| run                               |   readm_auroc |   readm_auprc |   readm_precision |   readm_recall |   readm_f1 | readm_confusion    |   readm_brier_raw |   readm_brier_cal |   readm_ece_raw |   readm_ece_cal |   mort_auroc |   mort_auprc |   mort_f1 |   mort_acc |   mort_brier_cal |
|:----------------------------------|--------------:|--------------:|------------------:|---------------:|-----------:|:-------------------|------------------:|------------------:|----------------:|----------------:|-------------:|-------------:|----------:|-----------:|-----------------:|
| v2base_m3_s612                    |         70.58 |         17.53 |             20.45 |          27.69 |      23.53 | [843, 70, 47, 18]  |             18.86 |              5.97 |           31.85 |            2.15 |        64.07 |        17.9  |     26.96 |      65.64 |            10.15 |
| e2_adp_m3_s612                    |         72.26 |         15.43 |             12.4  |          46.15 |      19.54 | [701, 212, 35, 30] |             22.97 |              6.02 |           31.51 |            2.13 |        64.78 |        20.04 |     28.14 |      70.76 |            10.1  |
| v2base_m3_s612__head_adp_balanced |         73.5  |         17.93 |             14.03 |          47.69 |      21.68 | [723, 190, 34, 31] |             16.9  |              5.91 |           28.81 |            1.95 |        64.07 |        17.9  |     26.96 |      65.64 |            10.15 |
