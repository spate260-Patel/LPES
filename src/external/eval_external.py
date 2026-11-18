"""Zero-shot test of the MIMIC-IV-trained v2 model on an unseen hospital (no retraining, weights frozen).
   python eval_external.py --data mimic4    # sanity check: MIMIC-IV test with trained vs folded-in TransE vectors
   python eval_external.py --data mimic3
   python eval_external.py --data inspire
   options: --tags ",_s613,_s614" (checkpoints ckpt/v2<tag>_best.pt; "" = seed 612)   --device cpu|cuda
The new visits are appended to the MIMIC-IV graph exactly like MIMIC-IV's own test visits: they receive edges
from their diagnosis/procedure/drug nodes and from their own earlier visits, but send nothing to concepts, so they
cannot change what the model sees for anyone else. The target visit's own drugs stay hidden (they are the answer).
Writes results/external/<data>/v2<tag>.json, pred_v2<tag>.npz and summary.txt."""
import os, sys, time, json, argparse, numpy as np, pandas as pd, torch, dgl
from sklearn.metrics import roc_auc_score, average_precision_score, f1_score, accuracy_score
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HERE, "..", "newmodel"))
from model_v2 import MiGHTv2
from data_v2 import Batcher
ap = argparse.ArgumentParser(); ap.add_argument("--data", required=True, choices=["mimic4", "mimic3", "inspire"])
ap.add_argument("--tags", default=",_s613,_s614"); ap.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu")
ap.add_argument("--bs", type=int, default=4096); ap.add_argument("--boot", type=int, default=200)
ap.add_argument("--neutral", default="", help="diagnostic: comma list of feature groups (demo,admit,codes,history,labs) and/or transe to replace with the MIMIC-IV training average for the NEW visits only")
args = ap.parse_args()
BASE = os.path.expanduser(os.environ.get("MIGHTEHR_BASE", "~/lpes/mightehr")); P = f"{BASE}/processed"; P2 = f"{P}/v2"
OUT = f"{BASE}/results/external/{args.data}"; os.makedirs(OUT, exist_ok=True)
def log(*a): print(time.strftime("%H:%M:%S"), *a, flush=True)
dev = args.device; TASKS = ["mort", "readm", "los", "drug"]; T0 = time.time()
log("device", dev)

# ------------------------------------------------------------------ MIMIC-IV graph and inputs
lab = pd.read_parquet(f"{P2}/labels_v2.parquet"); V = len(lab)
g = dgl.load_graphs(f"{P2}/graph_v2.bin")[0][0]
vf = torch.load(f"{P2}/visit_feats_v2.pt", weights_only=False); NAMES = list(vf["names"])
tre_iv = torch.load(f"{P}/feats_leakfree.pt", weights_only=False)["visit"].float()
vocab = json.load(open(f"{P2}/drug_vocab_v2.json")); a2i = {a: i for i, a in enumerate(vocab)}

def foldin_mimic4():
    fo = torch.load(f"{P2}/transe_foldin_leakfree.pt", weights_only=False); cf1 = torch.load(f"{P}/concept_feats.pt", weights_only=False)
    gl = dgl.load_graphs(f"{P}/graph_leakfree.bin")[0][0]; num = torch.zeros_like(tre_iv); deg = torch.zeros(V)
    for et, ct in [("diagnosed", "diagnosis"), ("treated", "procedure")]:
        u, w = gl.edges(etype=et); num.index_add_(0, u, cf1[ct].float()[w] - fo["rel"][et]); deg.index_add_(0, u, torch.ones(len(u)))
    t = torch.nn.functional.normalize(num / deg.clamp(min=1).unsqueeze(1), dim=1); t[deg == 0] = 0; return t

GROUPS = {"demo": lambda n: n in ("age", "male"), "admit": lambda n: n.startswith("adm_type=") or n.startswith("adm_loc="),
          "codes": lambda n: n in ("log_n_dx", "log_n_px", "has_px"),
          "history": lambda n: n in ("log_days_since_prev", "first_visit", "log_n_prev_visits", "log_visits_prev_365d", "log_prev_los"),
          "labs": lambda n: n.startswith("lab_") or n == "no_labs"}
def keep_cols(a):
    if a.get("no_clinical"): k = []
    elif a.get("no_labs"): k = [i for i, n in enumerate(NAMES) if not GROUPS["labs"](n)]
    else: k = list(range(len(NAMES)))
    for gn in [x for x in a.get("drop_feats", "").split(",") if x]: k = [i for i in k if not GROUPS[gn](NAMES[i])]
    return k

# ------------------------------------------------------------------ evaluation sets
def binary(y, p, boot):
    r = {"auroc": roc_auc_score(y, p), "aupr": average_precision_score(y, p), "n": int(len(y)), "pos": int(y.sum()),
         "base_rate": float(y.mean())}
    if boot:
        rng = np.random.default_rng(0); bs = []
        for _ in range(boot):
            i = rng.integers(0, len(y), len(y))
            if 0 < y[i].sum() < len(i): bs.append(roc_auc_score(y[i], p[i]))
        r["auroc_ci"] = [float(np.percentile(bs, 2.5)), float(np.percentile(bs, 97.5))]
    return r
def sample_auroc(p, y):
    r = p.argsort(1).argsort(1).float() + 1; npos = y.sum(1).float(); nneg = y.shape[1] - npos; ok = (npos > 0) & (nneg > 0)
    return ((r * y).sum(1) - npos * (npos + 1) / 2)[ok].div(npos[ok] * nneg[ok]).mean().item()
def sample_ap(p, y):
    o = p.argsort(1, descending=True); ys = y.gather(1, o).float()
    prec = ys.cumsum(1) / torch.arange(1, y.shape[1] + 1)
    return ((prec * ys).sum(1) / ys.sum(1).clamp(min=1))[y.sum(1) > 0].mean().item()
def metrics(pr, Y, DR, M, boot):
    r = {}
    for k in ["mort", "readm"]:
        m = M[k]; b = binary(Y[k][m], pr[k][m], boot); r.update({f"{k}_{x}": v for x, v in b.items()})
    m = M["los"]; y = Y["los"][m]; p = pr["los"][m].astype(np.float64); p /= p.sum(1, keepdims=True)
    r["los_acc"] = accuracy_score(y, p.argmax(1)); r["los_f1"] = f1_score(y, p.argmax(1), average="weighted")
    present = np.unique(y)
    r["los_auroc"] = roc_auc_score(y, p[:, present] / p[:, present].sum(1, keepdims=True), multi_class="ovo", average="macro", labels=present)
    r["los_n"] = int(m.sum())
    m = M["drug"]; yt, pt = torch.from_numpy(DR[m]), torch.from_numpy(pr["drug"][m])
    r["drug_auroc"], r["drug_aupr"], r["drug_n"] = sample_auroc(pt, yt), sample_ap(pt, yt), int(m.sum())
    r["mean_auroc"] = float(np.mean([r["mort_auroc"], r["readm_auroc"], r["los_auroc"], r["drug_auroc"]]))
    return r

def label_block(L, dlab, hcol):
    n = len(L); col = lambda c: L[c].astype("float").fillna(-1).astype(int).values
    Y = {"mort": col("y_mort"), "readm": col("y_readm"), "los": col("y_los")}
    pos = pd.Series(np.arange(n), index=L[hcol].values); dlab = dlab[dlab.atc4.isin(a2i) & dlab.hadm_id.isin(pos.index)]
    DR = np.zeros((n, len(vocab)), bool); DR[pos[dlab.hadm_id].values, dlab.atc4.map(a2i).values] = True
    B = lambda c: L[c].values.astype(bool)
    ALL = {"mort": B("m_mr"), "readm": B("m_mr"), "los": B("elig2") & (Y["los"] >= 0), "drug": B("m_drug") & DR.any(1)}
    COR = {"mort": B("core_mr"), "readm": B("core_mr"), "los": B("core_los") & (Y["los"] >= 0), "drug": B("core_drug") & DR.any(1)}
    return Y, DR, ALL, COR

if args.data == "mimic4":
    te = lab.split.values == "test"; L = lab[te].reset_index(drop=True)
    Y, DR, ALL, COR = label_block(L, pd.read_parquet(f"{P2}/drug_labels_v2.parquet"), "hadm_id")
    rows = np.where(te)[0]; GN = g; XF = vf["x"].float(); variants = {"trained TransE": tre_iv, "folded-in TransE": foldin_mimic4()}
    SUB = {"all": None}
else:
    D = f"{BASE}/external/{args.data}"
    L = pd.read_parquet(f"{D}/visits.parquet"); E = len(L); ef = torch.load(f"{D}/feats.pt", weights_only=False)
    NEU = [x for x in args.neutral.split(",") if x]
    if NEU:
        tm = json.load(open(f"{P2}/feat_stats_v2.json"))["train_means"]
        for gname in [x for x in NEU if x != "transe"]:
            cols = [i for i, n in enumerate(NAMES) if GROUPS[gname](n)]
            ef["x"][:, cols] = torch.tensor([tm[NAMES[i]] for i in cols], dtype=ef["x"].dtype)
        if "transe" in NEU: ef["transe"] = torch.zeros_like(ef["transe"])
        log("diagnostic: new visits get the MIMIC-IV training average for", NEU)
    assert ef["names"] == NAMES
    Y, DR, ALL, COR = label_block(L, pd.read_parquet(f"{D}/dl.parquet"), "hadm_id")
    vid = pd.Series(np.arange(E) + V, index=L.hadm_id.values)
    voc_dx = pd.read_csv(f"{P}/vocab_dx.csv", dtype=str); voc_px = pd.read_csv(f"{P}/vocab_px.csv", dtype=str)
    voc_rx = pd.read_csv(f"{P2}/vocab_drug_v2.csv", dtype=str)
    ix = lambda voc, c: pd.Series(np.arange(len(voc)), index=voc[c].values)
    GN = dgl.add_nodes(g, E, data={"t_rel_days": torch.tensor(L.t_rel_days.values, dtype=torch.float32),
                                   "visit_idx": torch.tensor(L.visit_idx.values, dtype=torch.int64)}, ntype="visit")
    T = lambda x: torch.as_tensor(np.asarray(x), dtype=torch.int64)
    for f, et, voc, c in [("dx", "diagnosed_in", voc_dx, "dx_ccs"), ("prim", "primary_in", voc_dx, "dx_ccs"),
                          ("px", "treated_in", voc_px, "px_ccs"), ("rx", "prescribed_in", voc_rx, "name")]:
        pr_ = pd.read_parquet(f"{D}/{f}.parquet"); key = "name" if f == "rx" else "ccs"
        if len(pr_): GN = dgl.add_edges(GN, T(ix(voc, c)[pr_[key]].values), T(vid[pr_.hadm_id].values), etype=et)
        log(f"   added {len(pr_):,} {et} edges")
    nx = np.where(L.visit_idx.values[1:] > 0)[0]
    GN = dgl.add_edges(GN, T(V + nx), T(V + nx + 1), etype="next_visit"); log(f"   added {len(nx):,} next_visit edges")
    rows = np.arange(E) + V; XF = torch.cat([vf["x"].float(), ef["x"].float()])
    variants = {"folded-in TransE": torch.cat([tre_iv, ef["transe"].float()])}
    SUB = {"all": None}
    if args.data == "mimic3":
        for e_ in ["carevue", "metavision", "mixed"]: SUB[f"era={e_}"] = (L.era == e_).values
    if args.data == "inspire":   # 89% of INSPIRE 15-day readmissions are planned second-eye cataract operations
        op = pd.read_csv(f"{BASE}/dataset/inspire-1.4.2/operations.csv.gz", usecols=["hadm_id", "emop", "department"])
        op = op.groupby("hadm_id").agg(emop=("emop", "max"), dept=("department", "first"))
        dept = L.hadm_id.map(op.dept); nxt_same = L.subject_id.values[1:] == L.subject_id.values[:-1]
        nxt_emop = np.r_[np.where(nxt_same, L.hadm_id.map(op.emop).values[1:], np.nan), np.nan]
        SUB["no ophthalmology"] = (dept != "OT").values
        Y["readm_unplanned"] = np.where(Y["readm"] == 1, (nxt_emop == 1).astype(int), Y["readm"])
log(f"targets: mortality/readmission {ALL['mort'].sum():,} | LoS {ALL['los'].sum():,} | drug rec. {ALL['drug'].sum():,}")

# ------------------------------------------------------------------ run each checkpoint
summary = []
for tag in [t for t in args.tags.split(",")] or [""]:
    ck_path = f"{BASE}/ckpt/v2{tag}_best.pt"
    if not os.path.exists(ck_path): log("missing", ck_path); continue
    ck = torch.load(ck_path, weights_only=False, map_location="cpu"); a = ck["args"]
    assert ck["vocab"] == vocab
    cf = torch.load(f"{P2}/{a.get('cfeats', 'concept_feats_v2.pt')}", weights_only=False)
    kp = keep_cols(a); Gt = GN
    if a.get("drop_rels"):
        Gt = dgl.edge_type_subgraph(GN, [c for c in GN.canonical_etypes if c[1] not in set(a["drop_rels"].split(","))])
    for vname, tre in variants.items():
        vx = torch.cat([tre, XF[:, kp]], 1)
        net = MiGHTv2(Gt.canonical_etypes, Gt.ntypes, d_visit_in=vx.shape[1], n_drug=len(vocab), dropout=a["dropout"],
                      use_gap=not a.get("no_gap")).to(dev)
        net.load_state_dict(ck["net"]); net.eval()
        bat = Batcher(Gt, vx, cf, device=dev, fanout_k=a.get("fanout", 10), max_hist=a.get("max_hist", 50))
        if a.get("no_npmi_w"): bat.wtypes = []
        Tm = max(a["temp_floor"], a["temp_floor"] ** (ck["epoch"] / a["temp_epochs"]))
        idx = torch.tensor(rows); o = {k: [] for k in TASKS}; torch.manual_seed(0)
        with torch.no_grad():
            for i in range(0, len(idx), args.bs):
                out, _ = net(*bat.make(idx[i:i + args.bs]))
                o["mort"].append(out["mort"].softmax(-1)[:, 1].cpu()); o["readm"].append(out["readm"].softmax(-1)[:, 1].cpu())
                o["los"].append(out["los"].float().softmax(-1).cpu()); o["drug"].append(torch.sigmoid(out["drug"] / Tm).cpu())
        pr = {k: torch.cat(x).numpy() for k, x in o.items()}
        res = {"tag": tag, "input": vname, "epoch": ck["epoch"]}
        for sname, sm in SUB.items():
            for cname, M in [("all", ALL), ("core", COR)]:
                Mk = {k: (m if sm is None else m & sm) for k, m in M.items()}
                if Mk["mort"].sum() < 20 or Mk["los"].sum() < 20 or Mk["drug"].sum() < 5: continue
                res[f"{sname}|{cname}"] = metrics(pr, Y, DR, Mk, args.boot if (sname == "all") else 0)
                if "readm_unplanned" in Y:
                    m = Mk["readm"]; yu = Y["readm_unplanned"][m]
                    res[f"{sname}|{cname}"].update({"readm_unplanned_auroc": roc_auc_score(yu, pr["readm"][m]), "readm_unplanned_pos": int(yu.sum())})
        iv = json.load(open(f"{BASE}/results/v2{tag}/best.json")).get("test_all", {}) if os.path.exists(f"{BASE}/results/v2{tag}/best.json") else {}
        res["mimic4_test_all"] = iv
        name = f"v2{tag}" + ("" if vname.startswith("folded") else "_trainedTransE") + (f"_neutral-{args.neutral.replace(',', '+')}" if args.neutral else "")
        json.dump(res, open(f"{OUT}/{name}.json", "w"), indent=1, default=float)
        np.savez(f"{OUT}/pred_{name}.npz", rows=rows, **pr)
        r = res["all|all"]
        line = (f"{args.data:8s} v2{tag:6s} {vname:17s}" + (f" [neutral: {args.neutral}]" if args.neutral else "") + f" | mort {r['mort_auroc']:.4f} {('[%.3f-%.3f]' % tuple(r['mort_auroc_ci'])) if 'mort_auroc_ci' in r else ''} AUPR {r['mort_aupr']:.4f} (base {r['mort_base_rate']:.3f})"
                f" | readm {r['readm_auroc']:.4f} AUPR {r['readm_aupr']:.4f} (base {r['readm_base_rate']:.3f})"
                + (f" unplanned-only {r['readm_unplanned_auroc']:.4f} (pos {r['readm_unplanned_pos']})" if "readm_unplanned_auroc" in r else "")
                + f" | LoS AUROC {r['los_auroc']:.4f} acc {r['los_acc']:.4f}"
                f" | drug AUROC {r['drug_auroc']:.4f} AUPR {r['drug_aupr']:.4f} | MEAN {r['mean_auroc']:.4f}"
                + (f"  (MIMIC-IV test {iv['mean_auroc']:.4f})" if iv else ""))
        log(line); summary.append(line)
        for k in res:
            if "|" in k and k != "all|all":
                s = res[k]; log(f"      {k:22s} mort {s['mort_auroc']:.4f} (n={s['mort_n']}, pos={s['mort_pos']}) | readm {s['readm_auroc']:.4f}"
                                + (f" (unplanned only {s['readm_unplanned_auroc']:.4f}, pos={s['readm_unplanned_pos']})" if "readm_unplanned_auroc" in s else "")
                                + f" | LoS {s['los_auroc']:.4f} | drug {s['drug_auroc']:.4f} | mean {s['mean_auroc']:.4f}")
        del net, bat
open(f"{OUT}/summary.txt", "a").write("\n".join(summary) + "\n")
log(f"done in {(time.time() - T0) / 60:.1f} min -> {OUT}")
