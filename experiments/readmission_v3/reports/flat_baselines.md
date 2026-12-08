# Non-graph baselines (HistGradientBoosting, seed 612)

AUROC x100. Discharge features feed readmission and mortality only. Track A and B30 readmission are different labels; compare only within a row group.


## mimic4

| run | task | val | test_core | test_all | test_core AUPR | test_core prev |
|---|---|---|---|---|---|---|
| v2 A | readm | 66.18 | 67.54 | 67.41 | 29.62 | 14.4% |
| v2 A | mort | 80.41 | 80.83 | 80.17 | 11.44 | 2.4% |
| v2 A | los | 80.28 | 82.64 | 80.29 |  |  |
| v2 B30 | readm | 74.62 | 77.13 | 76.11 | 56.07 | 23.9% |
| hist_disch A | readm | 70.19 | 72.71 | 71.62 | 34.84 | 14.4% |
| hist_disch A | mort | 80.59 | 81.52 | 80.92 | 15.06 | 2.4% |
| hist_disch A | los | 80.29 | 82.59 | 80.22 |  |  |
| hist_disch B30 | readm | 75.21 | 77.55 | 76.61 | 57.02 | 23.9% |

## mimic3

| run | task | val | test_core | test_all | test_core AUPR | test_core prev |
|---|---|---|---|---|---|---|
| v2 A | readm | 64.64 | 66.47 | 67.74 | 16.46 | 6.6% |
| v2 A | mort | 67.43 | 64.91 | 65.86 | 19.15 | 11.8% |
| v2 A | los | 77.08 | 78.07 | 77.73 |  |  |
| v2 B30 | readm | 70.84 | 72.10 | 71.57 | 19.53 | 7.5% |
| hist_disch A | readm | 68.66 | 75.89 | 75.50 | 23.47 | 6.6% |
| hist_disch A | mort | 68.90 | 64.10 | 66.67 | 20.32 | 11.8% |
| hist_disch A | los | 76.92 | 77.98 | 77.55 |  |  |
| hist_disch B30 | readm | 70.45 | 73.18 | 72.45 | 19.69 | 7.5% |
