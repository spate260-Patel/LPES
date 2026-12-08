# Evaluation: joint, readmission label A, test_core, subset carevue

Test visits: mort 285, readm 285, los 1,883, drug 457 | readmission prevalence 7.72%

Values in %, mean ± sd over seeds.

| model                 |   seeds |   mort_auroc |   mort_auprc |   readm_auroc |   readm_auprc |   readm_prev |   readm_f1 |   readm_ece_cal |   los_acc |   los_auroc |   los_f1 |   drug_auroc |   drug_auprc |   drug_jaccard |   mean_auroc |
|:----------------------|--------:|-------------:|-------------:|--------------:|--------------:|-------------:|-----------:|----------------:|----------:|------------:|---------:|-------------:|-------------:|---------------:|-------------:|
| E5-joint              |       1 |        68.86 |        26.17 |         80.16 |         32.93 |         7.72 |      29.89 |            2.58 |     41.53 |       76.67 |    34.73 |        94.51 |        59.92 |          39.92 |        80.05 |
| V2-joint              |       1 |        70.56 |        28.65 |         72.93 |         17.9  |         7.72 |      22.73 |            1.88 |     41.58 |       79.48 |    37.04 |        94.79 |        62.47 |          41.49 |        79.44 |
| E5-CV-in-joint        |       1 |        57.98 |        18.93 |         78.6  |         19.75 |         7.72 |      27.34 |            3.19 |     35.85 |       76.56 |    28.2  |        94.76 |        62.55 |          41.09 |        76.98 |
| E5-IV-to-III-transfer |       1 |        63.81 |        21.89 |         78.79 |         24.99 |         7.72 |      30.25 |            2.35 |     44.4  |       78.84 |    38.94 |        95.3  |        65.68 |          43.9  |        79.18 |

## Paired differences (patient-clustered bootstrap)

| model                 | vs             | task   |   diff | 95% CI (patient bootstrap)   | verdict                   |
|:----------------------|:---------------|:-------|-------:|:-----------------------------|:--------------------------|
| E5-joint              | E5-CV-in-joint | mort   |  10.88 | [+1.71, +20.37]              | better                    |
| E5-joint              | E5-CV-in-joint | readm  |   1.56 | [-6.41, +11.06]              | no significant difference |
| E5-joint              | E5-CV-in-joint | los    |   0.11 | [-0.91, +1.02]               | no significant difference |
| E5-joint              | E5-CV-in-joint | drug   |  -0.25 | [-0.38, -0.10]               | worse                     |
| V2-joint              | E5-CV-in-joint | mort   |  12.57 | [+3.96, +21.82]              | better                    |
| V2-joint              | E5-CV-in-joint | readm  |  -5.67 | [-17.42, +4.41]              | no significant difference |
| V2-joint              | E5-CV-in-joint | los    |   2.91 | [+2.06, +3.71]               | better                    |
| V2-joint              | E5-CV-in-joint | drug   |   0.03 | [-0.10, +0.16]               | no significant difference |
| E5-IV-to-III-transfer | E5-CV-in-joint | mort   |   5.82 | [-0.96, +12.62]              | no significant difference |
| E5-IV-to-III-transfer | E5-CV-in-joint | readm  |   0.19 | [-8.44, +9.62]               | no significant difference |
| E5-IV-to-III-transfer | E5-CV-in-joint | los    |   2.27 | [+1.42, +3.09]               | better                    |
| E5-IV-to-III-transfer | E5-CV-in-joint | drug   |   0.53 | [+0.42, +0.64]               | better                    |

## Readmission and mortality detail per run (validation-selected F1 threshold; confusion = tn, fp, fn, tp)

| run                 |   readm_auroc |   readm_auprc |   readm_precision |   readm_recall |   readm_f1 | readm_confusion   |   readm_brier_raw |   readm_brier_cal |   readm_ece_raw |   readm_ece_cal |   mort_auroc |   mort_auprc |   mort_f1 |   mort_acc |   mort_brier_cal |
|:--------------------|--------------:|--------------:|------------------:|---------------:|-----------:|:------------------|------------------:|------------------:|----------------:|----------------:|-------------:|-------------:|----------:|-----------:|-----------------:|
| e2_adp_joint_s612   |         80.16 |         32.93 |             20    |          59.09 |      29.89 | [211, 52, <10, 13]  |             14.22 |              6.5  |           21.53 |            2.58 |        68.86 |        26.17 |     38.1  |      68.07 |            12.75 |
| v2base_joint_s612   |         72.93 |         17.9  |             13.64 |          68.18 |      22.73 | [168, 95, <10, 15]  |             14.81 |              6.86 |           25.41 |            1.88 |        70.56 |        28.65 |     38.26 |      75.09 |            12.57 |
| e2_adp_jointcv_s612 |         78.6  |         19.75 |             16.24 |          86.36 |      27.34 | [165, 98, <10, 19]  |             17.02 |              6.66 |           20.89 |            3.19 |        57.98 |        18.93 |     21.78 |      72.28 |            13.65 |
| e2_adp_xfer_s612    |         78.79 |         24.99 |             18.56 |          81.82 |      30.25 | [184, 79, <10, 18]  |             16.75 |              6.59 |           21.97 |            2.35 |        63.81 |        21.89 |     34.83 |      59.3  |            13.28 |
