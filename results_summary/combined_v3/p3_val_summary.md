# combined_train_v3 p3 val summary (3 seeds)

| Role | Task / dataset | Checkpoint | Metric | Mean ± SD | Per seed | 3-seed ensemble |
|---|---|---|---|---|---|---|
| primary | mort/mimic4 | best_mort | auroc | 0.7979 ± 0.0043 | 0.7934, 0.8019, 0.7983 | 0.8049 |
| primary | mort/inspire | best_mort | auroc | 0.8922 ± 0.0230 | 0.9084, 0.8658, 0.9023 | 0.9049 |
| primary | readm15_disch/mimic4 | best_readm15_disch | auroc | 0.7127 ± 0.0014 | 0.7113, 0.7140, 0.7128 | 0.7174 |
| primary | los_admit/mimic4 | best_los_admit | macro_f1 | 0.1791 ± 0.0039 | 0.1822, 0.1747, 0.1804 | 0.1808 |
| primary | los_admit/inspire | best_los_admit | macro_f1 | 0.2431 ± 0.0031 | 0.2408, 0.2466, 0.2419 | 0.2444 |
| primary | drug/mimic4 | best_drug | micro_f1@thr | 0.5282 ± 0.0013 | 0.5294, 0.5269, 0.5284 | 0.5395 |
| primary | drug/inspire | best_drug | micro_f1@thr | 0.5415 ± 0.0026 | 0.5409, 0.5443, 0.5392 | 0.5517 |
| single model | mort/mimic4 | best_overall | auroc | 0.7934 ± 0.0017 | 0.7943, 0.7945, 0.7915 | 0.8057 |
| single model | mort/inspire | best_overall | auroc | 0.8874 ± 0.0163 | 0.8706, 0.8885, 0.9031 | 0.8997 |
| single model | readm15_disch/mimic4 | best_overall | auroc | 0.7119 ± 0.0008 | 0.7116, 0.7128, 0.7114 | 0.7169 |
| single model | los_admit/mimic4 | best_overall | macro_f1 | 0.1795 ± 0.0007 | 0.1798, 0.1787, 0.1802 | 0.1807 |
| single model | los_admit/inspire | best_overall | macro_f1 | 0.2365 ± 0.0020 | 0.2383, 0.2367, 0.2344 | 0.2394 |
| single model | drug/mimic4 | best_overall | micro_f1@thr | 0.5190 ± 0.0026 | 0.5183, 0.5169, 0.5219 | 0.5266 |
| single model | drug/inspire | best_overall | micro_f1@thr | 0.5268 ± 0.0023 | 0.5263, 0.5248, 0.5293 | 0.5342 |
| declared sensitivity | mort/mimic4 | best_overall | auroc | 0.7934 ± 0.0017 | 0.7943, 0.7945, 0.7915 | 0.8057 |
| declared sensitivity | mort/inspire | best_overall | auroc | 0.8874 ± 0.0163 | 0.8706, 0.8885, 0.9031 | 0.8997 |
