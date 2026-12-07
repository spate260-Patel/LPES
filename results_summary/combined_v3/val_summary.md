# combined_train_v3 val summary (3 seeds)

| Role | Task / dataset | Checkpoint | Metric | Mean ± SD | Per seed | 3-seed ensemble |
|---|---|---|---|---|---|---|
| primary | mort/mimic4 | best_mort | auroc | 0.7616 ± 0.0164 | 0.7433, 0.7748, 0.7667 | 0.7753 |
| primary | mort/inspire | best_mort | auroc | 0.8940 ± 0.0143 | 0.8958, 0.8789, 0.9074 | 0.9053 |
| primary | readm15_disch/mimic4 | best_readm15_disch | auroc | 0.7140 ± 0.0014 | 0.7124, 0.7147, 0.7149 | 0.7177 |
| primary | los_admit/mimic4 | best_los_admit | macro_f1 | 0.1823 ± 0.0018 | 0.1804, 0.1839, 0.1826 | 0.1843 |
| primary | los_admit/inspire | best_los_admit | macro_f1 | 0.2426 ± 0.0081 | 0.2464, 0.2481, 0.2334 | 0.2349 |
| primary | icu_los_24h/hirid | best_icu_los_24h | macro_f1 | 0.0866 ± 0.0024 | 0.0841, 0.0867, 0.0889 | 0.0721 |
| primary | drug/mimic4 | best_drug | micro_f1@thr | 0.5309 ± 0.0020 | 0.5286, 0.5317, 0.5324 | 0.5412 |
| primary | drug/inspire | best_drug | micro_f1@thr | 0.5427 ± 0.0009 | 0.5427, 0.5436, 0.5418 | 0.5564 |
| single model | mort/mimic4 | best_overall | auroc | 0.7878 ± 0.0063 | 0.7888, 0.7811, 0.7936 | 0.7959 |
| single model | mort/inspire | best_overall | auroc | 0.8884 ± 0.0187 | 0.8863, 0.8709, 0.9081 | 0.9063 |
| single model | readm15_disch/mimic4 | best_overall | auroc | 0.7087 ± 0.0015 | 0.7074, 0.7104, 0.7083 | 0.7120 |
| single model | los_admit/mimic4 | best_overall | macro_f1 | 0.1728 ± 0.0032 | 0.1711, 0.1764, 0.1708 | 0.1735 |
| single model | los_admit/inspire | best_overall | macro_f1 | 0.2235 ± 0.0037 | 0.2248, 0.2264, 0.2193 | 0.2306 |
| single model | icu_los_24h/hirid | best_overall | macro_f1 | 0.0774 ± 0.0049 | 0.0787, 0.0815, 0.0720 | 0.0772 |
| single model | drug/mimic4 | best_overall | micro_f1@thr | 0.4940 ± 0.0030 | 0.4933, 0.4972, 0.4914 | 0.4997 |
| single model | drug/inspire | best_overall | micro_f1@thr | 0.4846 ± 0.0022 | 0.4871, 0.4840, 0.4828 | 0.4942 |
| declared sensitivity | mort/mimic4 | best_overall | auroc | 0.7878 ± 0.0063 | 0.7888, 0.7811, 0.7936 | 0.7959 |
| declared sensitivity | mort/inspire | best_overall | auroc | 0.8884 ± 0.0187 | 0.8863, 0.8709, 0.9081 | 0.9063 |
