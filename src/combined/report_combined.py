"""Summarise a combined-model run next to the earlier results (CPU, seconds).
  python report_combined.py [--tag TAG ...]      reads results/comb<TAG>/best.json
Writes results_summary/combined/comb<TAG>_test.csv (aggregate metrics only; safe to commit) and prints a table.
Reference rows: v2 trained on MIMIC-IV only (3-seed means). Its MIMIC-III / INSPIRE numbers are zero-shot on ALL
visits of those datasets, while the combined model is scored on their held-out 10% test patients."""
import os, json, argparse, numpy as np, pandas as pd
ap = argparse.ArgumentParser(); ap.add_argument("--tag", nargs="*", default=[""]); args = ap.parse_args()
BASE = os.path.expanduser(os.environ.get("MIGHTEHR_BASE", "~/lpes/mightehr"))
OUT = f"{BASE}/results_summary/combined"; os.makedirs(OUT, exist_ok=True)
REF = [("v2 (MIMIC-IV only, 3 seeds)", "mimic4/test_core", 80.22, 67.63, 81.97, 96.07),
       ("v2 (MIMIC-IV only, 3 seeds)", "mimic4/test", 79.48, 67.48, 80.03, 95.98),
       ("v2 zero-shot (all visits)", "mimic3/test", 68.35, 69.73, 76.70, 94.89),
       ("v2 zero-shot (all visits)", "mimic3/test_carevue", 66.90, 68.78, 77.17, 94.28),
       ("v2 zero-shot (all visits)", "inspire/test", 70.06, 46.16, 67.46, 77.44),
       ("v2 zero-shot (all visits)", "inspire/test_non-ophthalmology", 71.23, 50.86, 65.58, 82.07)]
rows = [dict(model=m, test_set=s, mortality=a, readmission=b, length_of_stay=c, drug_rec=d, mean_auroc=np.mean([a, b, c, d]))
        for m, s, a, b, c, d in REF]
for tag in args.tag:
    f = f"{BASE}/results/comb{tag}/best.json"
    if not os.path.exists(f): print("missing", f); continue
    B = json.load(open(f))
    for s, r in B.items():
        if not isinstance(r, dict) or "/test" not in s: continue
        g = lambda k: 100 * r[k] if k in r else np.nan
        rows.append(dict(model=f"combined{tag} (epoch {B['epoch']})", test_set=s, mortality=g("mort_auroc"), readmission=g("readm_auroc"),
                         length_of_stay=g("los_auroc"), drug_rec=g("drug_auroc"), mean_auroc=100 * r["mean_auroc"],
                         mort_aupr=g("mort_aupr"), drug_aupr=g("drug_aupr"), los_acc=g("los_acc"),
                         n=max(r.get(k, 0) for k in ["mort_n", "los_n", "drug_n"])))
    pd.DataFrame([x for x in rows if x["model"].startswith("combined" + tag)]).round(2).to_csv(f"{OUT}/comb{tag}_test.csv", index=False)
T = pd.DataFrame(rows).sort_values(["test_set", "model"])
with pd.option_context("display.width", 200, "display.max_columns", 20):
    print(T.round(2).to_string(index=False))
print("saved", OUT)
