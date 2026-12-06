# Evaluation: joint, readmission label A, test_core, subset ~carevue

Test visits: mort 16,202, readm 16,202, los 27,732, drug 18,644 | readmission prevalence 14.37%

Values in %, mean ± sd over seeds.

| model    |   seeds |   mort_auroc |   mort_auprc |   readm_auroc |   readm_auprc |   readm_prev |   readm_f1 |   readm_ece_cal |   los_acc |   los_auroc |   los_f1 |   drug_auroc |   drug_auprc |   drug_jaccard |   mean_auroc |
|:---------|--------:|-------------:|-------------:|--------------:|--------------:|-------------:|-----------:|----------------:|----------:|------------:|---------:|-------------:|-------------:|---------------:|-------------:|
| V2-joint |       1 |        80.2  |        13.92 |         67.35 |         29.02 |        14.37 |      32.09 |            0.98 |     40.35 |       82.16 |     36.7 |        96.32 |        66.3  |          44.85 |        81.51 |
| E5-joint |       1 |        80.47 |        14.32 |         71.42 |         32.79 |        14.37 |      35.24 |            0.53 |     38.76 |       81.88 |     34.5 |        96.17 |        65.51 |          44.33 |        82.48 |

## Paired differences (patient-clustered bootstrap)

| model    | vs       | task   |   diff | 95% CI (patient bootstrap)   | verdict                   |
|:---------|:---------|:-------|-------:|:-----------------------------|:--------------------------|
| E5-joint | V2-joint | mort   |   0.27 | [-0.84, +1.40]               | no significant difference |
| E5-joint | V2-joint | readm  |   4.06 | [+3.23, +4.98]               | better                    |
| E5-joint | V2-joint | los    |  -0.28 | [-0.42, -0.13]               | worse                     |
| E5-joint | V2-joint | drug   |  -0.16 | [-0.17, -0.14]               | worse                     |

## Readmission and mortality detail per run (validation-selected F1 threshold; confusion = tn, fp, fn, tp)

| run               |   readm_auroc |   readm_auprc |   readm_precision |   readm_recall |   readm_f1 | readm_confusion           |   readm_brier_raw |   readm_brier_cal |   readm_ece_raw |   readm_ece_cal |   mort_auroc |   mort_auprc |   mort_f1 |   mort_acc |   mort_brier_cal |
|:------------------|--------------:|--------------:|------------------:|---------------:|-----------:|:--------------------------|------------------:|------------------:|----------------:|----------------:|-------------:|-------------:|----------:|-----------:|-----------------:|
| v2base_joint_s612 |         67.35 |         29.02 |             22.72 |          54.62 |      32.09 | [9546, 4327, 1057, 1272]  |             20.88 |             11.55 |           28.52 |            0.98 |        80.2  |        13.92 |     18.6  |      92.27 |             2.18 |
| e2_adp_joint_s612 |         71.42 |         32.79 |             26.96 |          50.84 |      35.24 | [10666, 3207, 1145, 1184] |             20.88 |             11.19 |           27.93 |            0.53 |        80.47 |        14.32 |     19.23 |      95.23 |             2.19 |
