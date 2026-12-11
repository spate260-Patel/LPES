# combined_train_v3 p3 test summary (3 seeds)

| Role | Task / dataset | Checkpoint | Metric | Mean ± SD | Per seed | 3-seed ensemble |
|---|---|---|---|---|---|---|
| primary | mort/mimic4 | best_mort | auroc | 0.8065 ± 0.0018 | 0.8046, 0.8067, 0.8082 | 0.8132 |
| primary | mort/inspire | best_mort | auroc | 0.7206 ± 0.0145 | 0.7196, 0.7355, 0.7066 | 0.7467 |
| primary | readm15_disch/mimic4 | best_readm15_disch | auroc | 0.7228 ± 0.0002 | 0.7230, 0.7229, 0.7226 | 0.7275 |
| primary | los_admit/mimic4 | best_los_admit | macro_f1 | 0.1788 ± 0.0039 | 0.1823, 0.1747, 0.1795 | 0.1811 |
| primary | los_admit/inspire | best_los_admit | macro_f1 | 0.2371 ± 0.0016 | 0.2356, 0.2369, 0.2389 | 0.2406 |
| primary | drug/mimic4 | best_drug | micro_f1@thr | 0.5280 ± 0.0013 | 0.5293, 0.5267, 0.5281 | 0.5392 |
| primary | drug/inspire | best_drug | micro_f1@thr | 0.5428 ± 0.0041 | 0.5412, 0.5475, 0.5397 | 0.5531 |
| single model | mort/mimic4 | best_overall | auroc | 0.8024 ± 0.0023 | 0.8031, 0.7998, 0.8042 | 0.8127 |
| single model | mort/inspire | best_overall | auroc | 0.6814 ± 0.0187 | 0.6636, 0.7008, 0.6798 | 0.6915 |
| single model | readm15_disch/mimic4 | best_overall | auroc | 0.7213 ± 0.0004 | 0.7215, 0.7208, 0.7216 | 0.7264 |
| single model | los_admit/mimic4 | best_overall | macro_f1 | 0.1799 ± 0.0007 | 0.1807, 0.1792, 0.1798 | 0.1797 |
| single model | los_admit/inspire | best_overall | macro_f1 | 0.2327 ± 0.0027 | 0.2348, 0.2336, 0.2297 | 0.2341 |
| single model | drug/mimic4 | best_overall | micro_f1@thr | 0.5194 ± 0.0025 | 0.5194, 0.5168, 0.5219 | 0.5264 |
| single model | drug/inspire | best_overall | micro_f1@thr | 0.5260 ± 0.0015 | 0.5257, 0.5246, 0.5276 | 0.5358 |
| declared sensitivity | mort/mimic4 | best_overall | auroc | 0.8024 ± 0.0023 | 0.8031, 0.7998, 0.8042 | 0.8127 |
| declared sensitivity | mort/inspire | best_overall | auroc | 0.6814 ± 0.0187 | 0.6636, 0.7008, 0.6798 | 0.6915 |
