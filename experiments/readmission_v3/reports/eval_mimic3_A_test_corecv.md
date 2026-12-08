# Evaluation: mimic3, readmission label A, test_core, subset carevue

Test visits: mort 285, readm 285, los 1,883, drug 457 | readmission prevalence 7.72%

Values in %, mean ± sd over seeds.

| model     |   seeds |   mort_auroc |   mort_auprc |   readm_auroc |   readm_auprc |   readm_prev |   readm_f1 |   readm_ece_cal |   los_acc |   los_auroc |   los_f1 |   drug_auroc |   drug_auprc |   drug_jaccard |   mean_auroc |
|:----------|--------:|-------------:|-------------:|--------------:|--------------:|-------------:|-----------:|----------------:|----------:|------------:|---------:|-------------:|-------------:|---------------:|-------------:|
| V2-allIII |       1 |        62.23 |        19.42 |         73.09 |         17.66 |         7.72 |      16.33 |            2.83 |     44.08 |       77.93 |    38.07 |        94.35 |        64.06 |          42.42 |        76.9  |
| V2-CVonly |       1 |        60.46 |        19.11 |         75.73 |         18.95 |         7.72 |      24.2  |            2.45 |     39.88 |       74.94 |    32.77 |        94.02 |        62.66 |          41.29 |        76.29 |
| E5-CVonly |       1 |        59.17 |        19.25 |         79.83 |         23.91 |         7.72 |      25    |            2.56 |     37.87 |       76.86 |    34.22 |        94.13 |        62.59 |          41.59 |        77.5  |
| E5-allIII |       1 |        64.74 |        20.85 |         77.01 |         17.7  |         7.72 |      30.19 |            2.37 |     38.98 |       77.85 |    32.79 |        94.18 |        62.69 |          41.4  |        78.45 |

## Paired differences (patient-clustered bootstrap)

| model     | vs        | task   |   diff | 95% CI (patient bootstrap)   | verdict                   |
|:----------|:----------|:-------|-------:|:-----------------------------|:--------------------------|
| V2-allIII | V2-CVonly | mort   |   1.77 | [-6.04, +9.34]               | no significant difference |
| V2-allIII | V2-CVonly | readm  |  -2.64 | [-12.82, +7.80]              | no significant difference |
| V2-allIII | V2-CVonly | los    |   2.99 | [+2.45, +3.52]               | better                    |
| V2-allIII | V2-CVonly | drug   |   0.33 | [+0.22, +0.44]               | better                    |
| E5-CVonly | V2-CVonly | mort   |  -1.3  | [-6.85, +4.33]               | no significant difference |
| E5-CVonly | V2-CVonly | readm  |   4.1  | [-3.29, +11.35]              | no significant difference |
| E5-CVonly | V2-CVonly | los    |   1.92 | [+0.99, +2.82]               | better                    |
| E5-CVonly | V2-CVonly | drug   |   0.11 | [+0.02, +0.21]               | better                    |
| E5-allIII | V2-CVonly | mort   |   4.28 | [-2.12, +11.45]              | no significant difference |
| E5-allIII | V2-CVonly | readm  |   1.28 | [-9.82, +12.32]              | no significant difference |
| E5-allIII | V2-CVonly | los    |   2.91 | [+2.24, +3.63]               | better                    |
| E5-allIII | V2-CVonly | drug   |   0.16 | [+0.02, +0.29]               | better                    |

## Readmission and mortality detail per run (validation-selected F1 threshold; confusion = tn, fp, fn, tp)

| run              |   readm_auroc |   readm_auprc |   readm_precision |   readm_recall |   readm_f1 | readm_confusion   |   readm_brier_raw |   readm_brier_cal |   readm_ece_raw |   readm_ece_cal |   mort_auroc |   mort_auprc |   mort_f1 |   mort_acc |   mort_brier_cal |
|:-----------------|--------------:|--------------:|------------------:|---------------:|-----------:|:------------------|------------------:|------------------:|----------------:|----------------:|-------------:|-------------:|----------:|-----------:|-----------------:|
| v2base_m3_s612   |         73.09 |         17.66 |             14.81 |          18.18 |      16.33 | [240, 23, 18, <10]  |             16.38 |              6.83 |           27.02 |            2.83 |        62.23 |        19.42 |     29.3  |      61.05 |            13.17 |
| v2base_m3cv_s612 |         75.73 |         18.95 |             14.07 |          86.36 |      24.2  | [147, 116, <10, 19] |             24.42 |              6.77 |           34.97 |            2.45 |        60.46 |        19.11 |     29.94 |      58.95 |            13.23 |
| e2_adp_m3cv_s612 |         79.83 |         23.91 |             14.75 |          81.82 |      25    | [159, 104, <10, 18] |              7.77 |              6.55 |            5.85 |            2.56 |        59.17 |        19.25 |     21.05 |      73.68 |            13.52 |
| e2_adp_m3_s612   |         77.01 |         17.7  |             25.81 |          36.36 |      30.19 | [240, 23, 14, <10]  |             19.3  |              6.74 |           25.29 |            2.37 |        64.74 |        20.85 |     29.2  |      65.96 |            13.03 |
