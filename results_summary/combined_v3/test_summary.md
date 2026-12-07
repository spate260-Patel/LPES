# combined_train_v3 test summary (3 seeds)

| Role | Task / dataset | Checkpoint | Metric | Mean ± SD | Per seed | 3-seed ensemble |
|---|---|---|---|---|---|---|
| primary | mort/mimic4 | best_mort | auroc | 0.7694 ± 0.0280 | 0.7443, 0.7997, 0.7643 | 0.7834 |
| primary | mort/inspire | best_mort | auroc | 0.7047 ± 0.0107 | 0.6991, 0.7171, 0.6979 | 0.7234 |
| primary | readm15_disch/mimic4 | best_readm15_disch | auroc | 0.7231 ± 0.0005 | 0.7230, 0.7227, 0.7237 | 0.7268 |
| primary | los_admit/mimic4 | best_los_admit | macro_f1 | 0.1833 ± 0.0009 | 0.1837, 0.1822, 0.1839 | 0.1853 |
| primary | los_admit/inspire | best_los_admit | macro_f1 | 0.2376 ± 0.0036 | 0.2378, 0.2410, 0.2339 | 0.2306 |
| primary | icu_los_24h/hirid | best_icu_los_24h | macro_f1 | 0.0824 ± 0.0029 | 0.0798, 0.0856, 0.0819 | 0.0692 |
| primary | drug/mimic4 | best_drug | micro_f1@thr | 0.5307 ± 0.0013 | 0.5293, 0.5311, 0.5319 | 0.5413 |
| primary | drug/inspire | best_drug | micro_f1@thr | 0.5454 ± 0.0029 | 0.5480, 0.5458, 0.5423 | 0.5602 |
| single model | mort/mimic4 | best_overall | auroc | 0.8008 ± 0.0005 | 0.8006, 0.8014, 0.8003 | 0.8079 |
| single model | mort/inspire | best_overall | auroc | 0.6979 ± 0.0268 | 0.7213, 0.6687, 0.7038 | 0.7159 |
| single model | readm15_disch/mimic4 | best_overall | auroc | 0.7191 ± 0.0012 | 0.7181, 0.7204, 0.7187 | 0.7225 |
| single model | los_admit/mimic4 | best_overall | macro_f1 | 0.1751 ± 0.0016 | 0.1743, 0.1770, 0.1741 | 0.1777 |
| single model | los_admit/inspire | best_overall | macro_f1 | 0.2186 ± 0.0020 | 0.2206, 0.2187, 0.2166 | 0.2275 |
| single model | icu_los_24h/hirid | best_overall | macro_f1 | 0.0788 ± 0.0039 | 0.0787, 0.0827, 0.0749 | 0.0758 |
| single model | drug/mimic4 | best_overall | micro_f1@thr | 0.4944 ± 0.0031 | 0.4934, 0.4979, 0.4919 | 0.5001 |
| single model | drug/inspire | best_overall | micro_f1@thr | 0.4849 ± 0.0038 | 0.4891, 0.4840, 0.4816 | 0.4949 |
| declared sensitivity | mort/mimic4 | best_overall | auroc | 0.8008 ± 0.0005 | 0.8006, 0.8014, 0.8003 | 0.8079 |
| declared sensitivity | mort/inspire | best_overall | auroc | 0.6979 ± 0.0268 | 0.7213, 0.6687, 0.7038 | 0.7159 |
