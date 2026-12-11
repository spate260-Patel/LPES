"""Steps 1-3 of the 2026-12-04 plan, as declared in each run's SELECTION_FROZEN.json. CPU.
    python test_summary.py                 # test: needs test_pred_<ckpt>.npz from evaluate_test.py for all 3 seeds
    python test_summary.py --split val     # dry run of the same code on validation predictions (never reads test)
1. Per-seed results (from test_<ckpt>.json) -> mean, SD, per-seed values, per task x dataset, primary + declared sensitivity.
2. Pre-declared 3-seed ensemble: mean probability per task from the same checkpoint name; ensemble thresholds selected on the
   VALIDATION ensemble predictions (never on test).
3. v2 vs v3, MIMIC-IV mortality (same y_mort label) on admissions shared by both test sets, matched by hadm_id; paired
   patient-level bootstrap (1000). Plus drug on shared visits and shared ATC-4 classes (exploratory).
Writes results/combined_train_v3/test_summary/<split>_summary.{json,md} (p2) or <prefix>_<split>_summary.{json,md}.
--prefix p3 / p3_task_drug (2026-12-10): same steps for that run family, restricted to the tasks and checkpoints in its
SELECTION_FROZEN.json, plus 4. the declared comparison with the earlier family on identical targets (p3 vs p2 mortality;
drug-only vs p3 joint drug), paired patient-level bootstrap."""
import os, sys, json, argparse, numpy as np, pandas as pd
from sklearn.metrics import roc_auc_score, average_precision_score
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import metrics as M
BASE = os.path.expanduser(os.environ.get("MIGHTEHR_BASE", "~/lpes/mightehr"))
R = f"{BASE}/results/combined_train_v3"; GD = f"{BASE}/processed/combined_graph_v3"; P2 = f"{BASE}/processed/v2"
ap = argparse.ArgumentParser(); ap.add_argument("--split", default="test", choices=["test", "val"]); ap.add_argument("--B", type=int, default=1000)
ap.add_argument("--prefix", default="p2", choices=["p2", "p3", "p3_task_drug"])
a = ap.parse_args()
FAM = lambda p: [f"{p}_s612", f"{p}_s613", f"{p}_s614"]
SEEDS = FAM(a.prefix)
COMPARE = {"p3": ("p2", "mort", ["best_mort", "best_overall"]), "p3_task_drug": ("p3", "drug", ["best_drug"])}.get(a.prefix)
TASKS = {"mort": ("binary", "y_mort", ["mimic4", "inspire"]), "readm15_disch": ("binary", "y_readm15_disch", ["mimic4"]),
         "los_admit": ("ordinal", "y_los", ["mimic4", "inspire"]), "icu_los_24h": ("ordinal", "y_icu_los_24h", ["hirid"]),
         "drug": ("multilabel", None, ["mimic4", "inspire"])}
CLS = {"los_admit": list(range(10)), "icu_los_24h": list(range(1, 10))}
PRIMARY = {"mort": "auroc", "readm15_disch": "auroc", "los_admit": "macro_f1", "icu_los_24h": "macro_f1", "drug": "micro_f1@thr"}
for s in SEEDS: assert os.path.exists(f"{R}/{s}/SELECTION_FROZEN.json"), f"{s}: selection not frozen"
FZ = {s: json.load(open(f"{R}/{s}/SELECTION_FROZEN.json")) for s in SEEDS}
TASKS = {t: v for t, v in TASKS.items() if t in FZ[SEEDS[0]]["primary_reporting"]}
PLAN = {t: FZ[SEEDS[0]]["primary_reporting"][t] for t in TASKS}
for s in SEEDS: assert {t: FZ[s]["primary_reporting"][t] for t in TASKS} == PLAN, f"{s}: frozen plan differs between seeds"
HAS_OVERALL = "best_overall" in FZ[SEEDS[0]]["checkpoints"]
CKS = [(t, PLAN[t], "primary") for t in TASKS] + ([(t, "best_overall", "single model") for t in TASKS] if HAS_OVERALL else [])
if HAS_OVERALL and "mort" in TASKS: CKS.append(("mort", "best_overall", "declared sensitivity"))
V = pd.read_parquet(f"{GD}/visits.parquet", columns=["vid", "subject", "hadm_id", "split"]); L = pd.read_parquet(f"{GD}/labels.parquet")
vocab = json.load(open(f"{R}/{SEEDS[0]}/drug_label_vocab.json")); a2i = {c: i for i, c in enumerate(vocab)}
for s in SEEDS: assert json.load(open(f"{R}/{s}/drug_label_vocab.json")) == vocab
DL = pd.read_parquet(f"{GD}/drug_labels.parquet"); DL = DL[DL.atc4.isin(a2i)]
log = lambda *x: print(*x, flush=True)

def pred(s, ck, key, split):
    f = f"{R}/{s}/{split}_pred_{ck}.npz"; z = np.load(f); v = z[f"{key}/vid"]; o = np.argsort(v)
    return v[o], z[f"{key}/p"][o].astype(np.float32)
def labels(t, vids):
    kind, col, _ = TASKS[t]
    if kind == "multilabel":
        sub = DL[DL.vid.isin(set(vids))]; Y = np.zeros((len(vids), len(vocab)), bool)
        pos = pd.Series(np.arange(len(vids)), index=vids); Y[pos[sub.vid].values, sub.atc4.map(a2i).values] = True; return Y
    return pd.to_numeric(L[col].values[vids]).astype(int)
def score(t, y, p, thr):
    kind = TASKS[t][0]
    if kind == "binary": return M.binary(y, p, thr)
    if kind == "ordinal": return M.ordinal(y, p, CLS[t])
    r = M.multilabel(y, p, thr)
    au = [roc_auc_score(u, w) for u, w in zip(y, p) if 0 < u.sum() < len(u)]; apv = [average_precision_score(u, w) for u, w in zip(y, p) if u.sum() > 0]
    r["visit_auroc"], r["visit_ap"] = float(np.mean(au)), float(np.mean(apv)); return r
def ens(t, ck, d, split, seeds=None):
    vs, ps = None, []
    for s in (seeds or SEEDS):
        v, p = pred(s, ck, f"{t}/{d}", split); assert vs is None or np.array_equal(v, vs), "seed target sets differ"; vs = v; ps.append(p)
    return vs, np.mean(ps, 0)
def boot_groups(subj):
    pats, inv = np.unique(subj, return_inverse=True); order = np.argsort(inv, kind="stable")
    starts = np.r_[0, np.cumsum(np.bincount(inv))]; return len(pats), order, starts
def boot_idx(rng, n, order, starts):
    pick = rng.integers(0, n, n); return np.concatenate([order[starts[i]:starts[i + 1]] for i in pick])
def keep(r, t):  # compact numeric metrics only
    return {k: (float(v) if isinstance(v, (int, float, np.floating)) and v is not None else v) for k, v in r.items()
            if k in ("n", "prevalence", "auroc", "auprc", "f1@thr", "sensitivity@thr", "specificity@thr", "ppv@thr", "threshold", "accuracy",
                     "macro_f1", "qwk", "auroc_ovo_macro", "within1_acc", "mae_bins", "micro_f1@thr", "micro_f1@fixed0.5", "jaccard@thr",
                     "precision@10", "recall@10", "sample_auroc", "sample_ap", "visit_auroc", "visit_ap")}

out = {"split": a.split, "declared": {s: {k: FZ[s][k] for k in ("frozen_at", "checkpoint_epochs", "primary_reporting")} for s in SEEDS},
       "per_seed": {}, "ensemble": {}, "v2_comparison": {}}
# ---- 1. per-seed
for t, ck, role in CKS:
    for d in TASKS[t][2]:
        vals = {}
        for s in SEEDS:
            if a.split == "test":
                r = json.load(open(f"{R}/{s}/test_{ck}.json"))["test"][t].get(d)
            else:
                e = FZ[s]["checkpoint_epochs"][ck]; r = json.load(open(f"{R}/{s}/val_epoch{e:03d}.json"))["val"][t].get(d)
            if r: vals[s] = keep(r, t)
        m = PRIMARY[t]; x = [vals[s][m] for s in SEEDS if s in vals and vals[s].get(m) is not None]
        out["per_seed"][f"{role}|{t}/{d}|{ck}"] = {"metric": m, "per_seed": {s: vals[s].get(m) for s in vals},
            "mean": float(np.mean(x)) if x else None, "sd": float(np.std(x, ddof=1)) if len(x) > 1 else None, "all": vals}
        log(f"[per-seed] {role:20s} {t}/{d:8s} {ck:20s} {m} {np.mean(x):.4f} ± {np.std(x, ddof=1):.4f}" if x else f"{t}/{d} undefined")
# ---- 2. ensemble (thresholds from the validation ensemble)
rng = np.random.default_rng(612)
for t, ck, role in CKS:
    for d in TASKS[t][2]:
        vv, pv = ens(t, ck, d, "val"); yv = labels(t, vv); thr = None
        if TASKS[t][0] == "binary": thr = M.select_binary_threshold(yv, pv)
        elif TASKS[t][0] == "multilabel": thr = M.select_drug_threshold(yv, pv)
        vt, pt = ens(t, ck, d, a.split); yt = labels(t, vt); r = keep(score(t, yt, pt, thr), t); r["threshold_from_val_ensemble"] = thr
        if TASKS[t][0] == "binary":
            n, order, starts = boot_groups(V.subject.values[vt]); bs = []
            for _ in range(a.B):
                i = boot_idx(rng, n, order, starts)
                if 0 < yt[i].sum() < len(i): bs.append(roc_auc_score(yt[i], pt[i]))
            r["auroc_ci95"] = [float(np.percentile(bs, 2.5)), float(np.percentile(bs, 97.5))]
        out["ensemble"][f"{role}|{t}/{d}|{ck}"] = r
        log(f"[ensemble] {role:20s} {t}/{d:8s} {ck:20s} {PRIMARY[t]} {r.get(PRIMARY[t])}" + (f"  AUROC CI {r['auroc_ci95']}" if "auroc_ci95" in r else ""))
# ---- 3. v2 vs v3 (test only: v2 has no saved validation predictions)
if a.split == "test":
    lab2 = pd.read_parquet(f"{P2}/labels_v2.parquet"); V2RUNS = ["v2", "v2_s613", "v2_s614"]
    P = [np.load(f"{BASE}/results/{r}/pred_test_all.npz") for r in V2RUNS]
    for p in P[1:]: assert np.array_equal(p["idx"], P[0]["idx"])
    idx2 = P[0]["idx"]; m2 = lab2.m_mr.values[idx2].astype(bool) & lab2.y_mort.notna().values[idx2]
    v2 = pd.DataFrame({"hadm_id": lab2.hadm_id.values[idx2][m2].astype("int64"), "y2": lab2.y_mort.values[idx2][m2].astype(int),
                       "core": lab2.core_mr.values[idx2][m2].astype(bool), "p2": np.mean([p["mort"][m2] for p in P], 0),
                       **{f"p2_{i}": p["mort"][m2] for i, p in enumerate(P)}})
    for ck in ([PLAN["mort"], "best_overall"] if "mort" in TASKS else []):
        v3s = {}
        vt, pt = ens("mort", ck, "mimic4", "test")
        df3 = pd.DataFrame({"hadm_id": pd.to_numeric(V.hadm_id.values[vt]).astype("int64"), "subject": V.subject.values[vt],
                            "y3": labels("mort", vt), "p3": pt})
        for i, s in enumerate(SEEDS): df3[f"p3_{i}"] = pred(s, ck, "mort/mimic4", "test")[1]
        J = df3.merge(v2, on="hadm_id"); agree = float((J.y2 == J.y3).mean())
        res = {"n_v2": len(v2), "n_v3": len(df3), "n_shared": len(J), "label_agreement": agree}
        for sub, Jx in [("all_shared", J), ("v2_core_subset", J[J.core])]:
            y = Jx.y3.values; n, order, starts = boot_groups(Jx.subject.values); rr = {"n": len(Jx), "deaths": int(y.sum())}
            pairs = [("v3_ensemble_vs_v2_mean", "p3", "p2")] + [(f"seed{i}_v3_vs_v2", f"p3_{i}", f"p2_{i}") for i in range(3)]
            for name, c3, c2 in pairs:
                d0 = roc_auc_score(y, Jx[c3]) - roc_auc_score(y, Jx[c2]); bs = []
                for _ in range(a.B):
                    i = boot_idx(rng, n, order, starts)
                    if 0 < y[i].sum() < len(i): bs.append(roc_auc_score(y[i], Jx[c3].values[i]) - roc_auc_score(y[i], Jx[c2].values[i]))
                rr[name] = {"v3_auroc": roc_auc_score(y, Jx[c3]), "v2_auroc": roc_auc_score(y, Jx[c2]), "diff": d0,
                            "ci95": [float(np.percentile(bs, 2.5)), float(np.percentile(bs, 97.5))],
                            "v3_auprc": average_precision_score(y, Jx[c3]), "v2_auprc": average_precision_score(y, Jx[c2])}
                log(f"[v2 vs v3] mort {ck:14s} {sub:15s} {name:24s} v3 {rr[name]['v3_auroc']:.4f} v2 {rr[name]['v2_auroc']:.4f} diff {d0:+.4f} CI {rr[name]['ci95']}")
            res[sub] = rr
        log(f"[v2 vs v3] {ck}: shared {len(J)} of v2 {len(v2)} / v3 {len(df3)}; label agreement {agree:.4f}")
        out["v2_comparison"][f"mort|{ck}"] = res
    # drug, exploratory: shared visits, shared ATC-4 classes, v3 labels as the common ground truth
    if "drug" in TASKS:
        voc2 = json.load(open(f"{P2}/drug_vocab_v2.json")); shared = sorted(set(voc2) & set(vocab))
        i2 = [voc2.index(c) for c in shared]; i3 = [vocab.index(c) for c in shared]
        vt, pt = ens("drug", PLAN["drug"], "mimic4", "test")
        h3 = pd.Series(np.arange(len(vt)), index=pd.to_numeric(V.hadm_id.values[vt]).astype("int64"))
        h2 = pd.Series(np.arange(len(idx2)), index=lab2.hadm_id.values[idx2].astype("int64"))
        hs = np.intersect1d(h3.index.values, h2.index.values)
        Y = labels("drug", vt)[h3[hs].values][:, i3]; ok = Y.any(1) & ~Y.all(1); Y = Y[ok]
        p3 = pt[h3[hs].values][:, i3][ok]; p2 = np.mean([p["drug"] for p in P], 0)[h2[hs].values][:, i2][ok]
        f = lambda Pm: (float(np.mean([roc_auc_score(u, w) for u, w in zip(Y, Pm)])), float(np.mean([average_precision_score(u, w) for u, w in zip(Y, Pm)])))
        (a3, ap3), (a2_, ap2) = f(p3), f(p2)
        out["v2_comparison"]["drug_exploratory"] = {"shared_classes": len(shared), "v2_classes": len(voc2), "v3_classes": len(vocab),
            "shared_visits": int(ok.sum()), "v3_visit_auroc": a3, "v2_visit_auroc": a2_, "v3_visit_ap": ap3, "v2_visit_ap": ap2}
        log(f"[v2 vs v3] drug exploratory: {len(shared)} shared classes, {int(ok.sum())} visits | AUROC v3 {a3:.4f} v2 {a2_:.4f} | AP v3 {ap3:.4f} v2 {ap2:.4f}")

# ---- 4. declared comparison with the earlier run family on identical targets (p3 vs p2 mortality; drug-only vs p3 joint drug)
if COMPARE:
    ref, t, cks = COMPARE; RS = FAM(ref); out["family_comparison"] = {}
    for s in RS: assert os.path.exists(f"{R}/{s}/{a.split}_pred_{cks[0]}.npz"), f"{s}: no {a.split} predictions for {cks[0]}"
    for ck in cks:
        for d in TASKS[t][2]:
            vn, pn = ens(t, ck, d, a.split); vo, po = ens(t, ck, d, a.split, seeds=RS)
            assert np.array_equal(vn, vo), f"{t}/{d}: target sets differ between {a.prefix} and {ref}"
            y = labels(t, vn); n, order, starts = boot_groups(V.subject.values[vn])
            if TASKS[t][0] == "binary":
                stat = lambda i, P: roc_auc_score(y[i], P[i]); name = "auroc"; ok = lambda i: 0 < y[i].sum() < len(i)
            else:   # per-visit AP, visits with >= 1 positive class
                keep_ = y.any(1); apn = np.full(len(y), np.nan); apo = apn.copy()
                apn[keep_] = [average_precision_score(u, w) for u, w in zip(y[keep_], pn[keep_])]
                apo[keep_] = [average_precision_score(u, w) for u, w in zip(y[keep_], po[keep_])]
                pn, po = apn, apo; stat = lambda i, P: float(np.nanmean(P[i])); name = "visit_ap"; ok = lambda i: True
            full = np.arange(len(y)); dn, do = stat(full, pn), stat(full, po); bs = []
            for _ in range(a.B):
                i = boot_idx(rng, n, order, starts)
                if ok(i): bs.append(stat(i, pn) - stat(i, po))
            r = {"metric": name, a.prefix: dn, ref: do, "diff": dn - do, "ci95": [float(np.percentile(bs, 2.5)), float(np.percentile(bs, 97.5))], "n": len(y)}
            out["family_comparison"][f"{t}/{d}|{ck}"] = r
            log(f"[{a.prefix} vs {ref}] {t}/{d:8s} {ck:14s} {name} {dn:.4f} vs {do:.4f} diff {dn - do:+.4f} CI {r['ci95']}")

os.makedirs(f"{R}/test_summary", exist_ok=True)
STEM = f"{R}/test_summary/{a.split}_summary" if a.prefix == "p2" else f"{R}/test_summary/{a.prefix}_{a.split}_summary"
json.dump(out, open(f"{STEM}.json", "w"), indent=1, default=float)
L_ = [f"# combined_train_v3 {a.prefix} {a.split} summary (3 seeds)", "", "| Role | Task / dataset | Checkpoint | Metric | Mean ± SD | Per seed | 3-seed ensemble |", "|---|---|---|---|---|---|---|"]
for k, v in out["per_seed"].items():
    role, td, ck = k.split("|"); e = out["ensemble"].get(k, {}).get(v["metric"])
    ps = ", ".join(f"{x:.4f}" for x in v["per_seed"].values() if x is not None)
    L_.append(f"| {role} | {td} | {ck} | {v['metric']} | {v['mean']:.4f} ± {v['sd']:.4f} | {ps} | {e:.4f} |" if v["mean"] is not None and e is not None else f"| {role} | {td} | {ck} | {v['metric']} | undefined | | |")
open(f"{STEM}.md", "w").write("\n".join(L_) + "\n")
log("wrote", f"{STEM}.json and .md")
