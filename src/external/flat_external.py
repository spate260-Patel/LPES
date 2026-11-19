"""Zero-shot test of the NON-GRAPH baselines (HistGradientBoosting + MLP) on MIMIC-III and INSPIRE.
   python flat_external.py            (CPU is fine: ~30-60 min with 16 cores, ~40 GB RAM; GPU used for the MLP if present)
Same features, models, hyper-parameters, split and training visits as newmodel/baseline_flat.py (which did not save its
models, so they are retrained here on MIMIC-IV train), then applied UNCHANGED to the new hospitals with the same inputs
v2 got (external/<data>/ from build_external.py). Feature columns (1,285): 63 clinical | dx codes of the visit |
px codes | dx in earlier visits | px in earlier visits | top-200 MIMIC-IV drugs of the previous visit.
Writes results/external/flat/<model>_<data>.json and summary.txt."""
import os, time, json, numpy as np, pandas as pd, torch, torch.nn as nn, torch.nn.functional as F, dgl
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import roc_auc_score, average_precision_score, accuracy_score
def log(*a): print(time.strftime("%H:%M:%S"), *a, flush=True)
BASE = os.path.expanduser(os.environ.get("MIGHTEHR_BASE", "~/lpes/mightehr")); P = f"{BASE}/processed"; P2 = f"{P}/v2"
OUT = f"{BASE}/results/external/flat"; os.makedirs(OUT, exist_ok=True)
dev = "cuda" if torch.cuda.is_available() else "cpu"; T0 = time.time(); log("device", dev)
vocab = json.load(open(f"{P2}/drug_vocab_v2.json")); a2i = {a: i for i, a in enumerate(vocab)}

# ------------------------------------------------------------------ shared feature builder
def history(M, vidx):
    cs = np.cumsum(M, axis=0, dtype=np.int32); n = len(M)
    prev = np.zeros_like(cs); prev[1:] = cs[:-1]
    first = np.arange(n) - vidx; base = np.zeros_like(cs); m = first > 0; base[m] = cs[first[m] - 1]
    return ((prev - base) > 0).astype(np.uint8)
def build(n, vidx, vf, dx, px, rx, n_dx, n_px, top):
    """dx/px/rx: (visit row, node id) integer arrays"""
    Dx = np.zeros((n, n_dx), np.uint8); Dx[dx[0], dx[1]] = 1
    Px = np.zeros((n, n_px), np.uint8); Px[px[0], px[1]] = 1
    R = np.zeros((n, len(top)), np.uint8); m = np.isin(rx[1], top); R[rx[0][m], np.searchsorted(top, rx[1][m])] = 1
    Rprev = np.zeros_like(R); hp = vidx > 0; Rprev[hp] = R[np.where(hp)[0] - 1]
    return np.hstack([vf, Dx, Px, history(Dx, vidx), history(Px, vidx), Rprev]).astype(np.float32)
def label_block(L, dlab):
    n = len(L); col = lambda c: L[c].astype("float").fillna(-1).astype(int).values
    Y = {"mort": col("y_mort"), "readm": col("y_readm"), "los": col("y_los")}
    pos = pd.Series(np.arange(n), index=L.hadm_id.values); dlab = dlab[dlab.atc4.isin(a2i) & dlab.hadm_id.isin(pos.index)]
    DR = np.zeros((n, len(vocab)), bool); DR[pos[dlab.hadm_id].values, dlab.atc4.map(a2i).values] = True
    B = lambda c: L[c].values.astype(bool)
    ALL = {"mort": B("m_mr"), "readm": B("m_mr"), "los": B("elig2") & (Y["los"] >= 0), "drug": B("m_drug") & DR.any(1)}
    COR = {"mort": B("core_mr"), "readm": B("core_mr"), "los": B("core_los") & (Y["los"] >= 0), "drug": B("core_drug") & DR.any(1)}
    return Y, DR, ALL, COR

# ------------------------------------------------------------------ MIMIC-IV (identical to baseline_flat.py)
lab = pd.read_parquet(f"{P2}/labels_v2.parquet"); V = len(lab); split = lab.split.values; is_tr = split == "train"
g = dgl.load_graphs(f"{P2}/graph_v2.bin")[0][0]
vidx4 = g.nodes["visit"].data["visit_idx"].numpy().astype(np.int64)
ed = lambda et: [x.numpy() for x in g.edges(etype=et)][::-1]      # -> (visit, node)
rs, rd = [x.numpy() for x in g.edges(etype=("drug", "prescribed_in", "visit"))]
top = np.sort(np.argsort(-np.bincount(rs[is_tr[rd]], minlength=g.num_nodes("drug")))[:200])
N_DX, N_PX = g.num_nodes("diagnosis"), g.num_nodes("procedure")
X4 = build(V, vidx4, torch.load(f"{P2}/visit_feats_v2.pt", weights_only=False)["x"].numpy().astype(np.float32),
           ed(("diagnosis", "diagnosed_in", "visit")), ed(("procedure", "treated_in", "visit")),
           ed(("drug", "prescribed_in", "visit")), N_DX, N_PX, top)
del g; log(f"MIMIC-IV features {X4.shape}")
Y4, DR4, TRM, COR4 = label_block(lab, pd.read_parquet(f"{P2}/drug_labels_v2.parquet"))
anyof = lambda Mk: Mk["mort"] | Mk["los"] | Mk["drug"]
tr_idx = np.where(anyof(TRM) & is_tr)[0]; va_idx = np.where(anyof(TRM) & (split == "val"))[0]
te = split == "test"
SETS = {"mimic4": (X4, Y4, DR4, {k: m & te for k, m in TRM.items()}, {k: m & te for k, m in COR4.items()}, {"all": None})}

# ------------------------------------------------------------------ external hospitals (same inputs v2 got)
voc_dx = pd.read_csv(f"{P}/vocab_dx.csv", dtype=str); voc_px = pd.read_csv(f"{P}/vocab_px.csv", dtype=str)
voc_rx = pd.read_csv(f"{P2}/vocab_drug_v2.csv", dtype=str)
ix = lambda voc, c: pd.Series(np.arange(len(voc)), index=voc[c].values)
assert len(voc_dx) == N_DX and len(voc_px) == N_PX
for d in ["mimic3", "inspire"]:
    D = f"{BASE}/external/{d}"
    if not os.path.exists(f"{D}/visits.parquet"): log("skip", d, "(run build_external.py first)"); continue
    L = pd.read_parquet(f"{D}/visits.parquet"); vid = pd.Series(np.arange(len(L)), index=L.hadm_id.values)
    pr = lambda f, voc, c, key: (lambda t: (vid[t.hadm_id].values, ix(voc, c)[t[key]].values))(pd.read_parquet(f"{D}/{f}.parquet"))
    X = build(len(L), L.visit_idx.values.astype(np.int64), torch.load(f"{D}/feats.pt", weights_only=False)["x"].numpy(),
              pr("dx", voc_dx, "dx_ccs", "ccs"), pr("px", voc_px, "px_ccs", "ccs"), pr("rx", voc_rx, "name", "name"), N_DX, N_PX, top)
    Y, DR, ALL, COR = label_block(L, pd.read_parquet(f"{D}/dl.parquet")); SUB = {"all": None}
    if d == "mimic3":
        for e_ in ["carevue", "metavision", "mixed"]: SUB[f"era={e_}"] = (L.era == e_).values
    if d == "inspire":
        op = pd.read_csv(f"{BASE}/dataset/inspire-1.4.2/operations.csv.gz", usecols=["hadm_id", "emop", "department"])
        op = op.groupby("hadm_id").agg(emop=("emop", "max"), dept=("department", "first"))
        SUB["no ophthalmology"] = (L.hadm_id.map(op.dept) != "OT").values
        same = L.subject_id.values[1:] == L.subject_id.values[:-1]
        nx = np.r_[np.where(same, L.hadm_id.map(op.emop).values[1:], np.nan), np.nan]
        Y["readm_unplanned"] = np.where(Y["readm"] == 1, (nx == 1).astype(int), Y["readm"])
    SETS[d] = (X, Y, DR, ALL, COR, SUB); log(f"{d} features {X.shape}")

# ------------------------------------------------------------------ metrics
def sample_auroc(p, y):
    r = p.argsort(1).argsort(1).float() + 1; npos = y.sum(1).float(); nneg = y.shape[1] - npos; ok = (npos > 0) & (nneg > 0)
    return ((r * y).sum(1) - npos * (npos + 1) / 2)[ok].div(npos[ok] * nneg[ok]).mean().item()
def score(pred, Y, DR, M):
    r = {}
    for k in ["mort", "readm"]:
        m = M[k]; r[f"{k}_auroc"] = roc_auc_score(Y[k][m], pred[k][m]); r[f"{k}_aupr"] = average_precision_score(Y[k][m], pred[k][m])
        r[f"{k}_n"], r[f"{k}_pos"] = int(m.sum()), int(Y[k][m].sum())
    if "readm_unplanned" in Y: m = M["readm"]; r["readm_unplanned_auroc"] = roc_auc_score(Y["readm_unplanned"][m], pred["readm"][m])
    m = M["los"]; y = Y["los"][m]; p = pred["los"][m].astype(np.float64); present = np.unique(y)
    q = p[:, present] / p[:, present].sum(1, keepdims=True)
    r["los_auroc"] = roc_auc_score(y, q, multi_class="ovo", labels=present); r["los_acc"] = accuracy_score(y, p.argmax(1))
    tasks = ["mort", "readm", "los"]
    if "drug" in pred:
        m = M["drug"]; r["drug_auroc"] = sample_auroc(torch.from_numpy(pred["drug"][m]), torch.from_numpy(DR[m])); tasks.append("drug")
    r["mean_auroc"] = float(np.mean([r[f"{t}_auroc"] for t in tasks])); r["tasks"] = tasks; return r
summary = []
def report(model, preds):
    for d, (X, Y, DR, ALL, COR, SUB) in SETS.items():
        res = {}
        for sname, sm in SUB.items():
            for cname, M in [("all", ALL), ("core", COR)]:
                Mk = {k: (m if sm is None else m & sm) for k, m in M.items()}
                if Mk["mort"].sum() >= 20: res[f"{sname}|{cname}"] = score(preds[d], Y, DR, Mk)
        json.dump(res, open(f"{OUT}/{model}_{d}.json", "w"), indent=1, default=float)
        for key in res:
            r = res[key]
            line = (f"{model:9s} {d:8s} {key:24s} | mort {r['mort_auroc']:.4f} | readm {r['readm_auroc']:.4f}"
                    + (f" (unplanned {r['readm_unplanned_auroc']:.4f})" if "readm_unplanned_auroc" in r else "")
                    + f" | LoS {r['los_auroc']:.4f} acc {r['los_acc']:.3f}" + (f" | drug {r['drug_auroc']:.4f}" if "drug_auroc" in r else "")
                    + f" | MEAN({len(r['tasks'])} tasks) {r['mean_auroc']:.4f}")
            log(line); summary.append(line)
    open(f"{OUT}/summary.txt", "w").write("\n".join(summary) + "\n")

# ------------------------------------------------------------------ HistGradientBoosting (mort, readm, LoS)
preds = {d: {} for d in SETS}
for k in ["mort", "readm", "los"]:
    t0 = time.time(); tr = tr_idx[TRM[k][tr_idx]]
    clf = HistGradientBoostingClassifier(max_iter=400, learning_rate=0.1, max_leaf_nodes=63, early_stopping=True,
                                         validation_fraction=0.1, n_iter_no_change=20, random_state=612).fit(X4[tr], Y4[k][tr])
    for d, s in SETS.items():
        p = clf.predict_proba(s[0]); preds[d][k] = p[:, 1] if k != "los" else p
    log(f"HGB {k}: {clf.n_iter_} trees, {time.time() - t0:.0f}s")
report("HGB", preds)

# ------------------------------------------------------------------ MLP (4 tasks, 3 seeds; same recipe)
mu = X4[tr_idx].mean(0); sd = X4[tr_idx].std(0) + 1e-6
Xt = torch.tensor((X4 - mu) / sd, device=dev); Yt = {k: torch.tensor(v, device=dev) for k, v in Y4.items()}
DRt = torch.tensor(DR4, device=dev); Mt = {k: torch.tensor(v, device=dev) for k, v in TRM.items()}
class MLP(nn.Module):
    def __init__(s, f):
        super().__init__()
        s.body = nn.Sequential(nn.Linear(f, 512), nn.GELU(), nn.Dropout(0.3), nn.Linear(512, 256), nn.GELU(), nn.Dropout(0.3))
        s.heads = nn.ModuleDict({"mort": nn.Linear(256, 2), "readm": nn.Linear(256, 2), "los": nn.Linear(256, 10), "drug": nn.Linear(256, len(vocab))})
    def forward(s, x): z = s.body(x); return {k: h(z) for k, h in s.heads.items()}
@torch.no_grad()
def predict(net, Xs):
    net.eval(); o = {k: [] for k in ["mort", "readm", "los", "drug"]}
    for i in range(0, len(Xs), 8192):
        out = net(Xs[i:i + 8192])
        o["mort"].append(out["mort"].softmax(-1)[:, 1]); o["readm"].append(out["readm"].softmax(-1)[:, 1])
        o["los"].append(out["los"].softmax(-1)); o["drug"].append(torch.sigmoid(out["drug"]))
    net.train(); return {k: torch.cat(v).float().cpu().numpy() for k, v in o.items()}
def val_score(net):
    pv = predict(net, Xt[va_idx]); s = []
    for k in ["mort", "readm"]:
        m = TRM[k][va_idx]; s.append(roc_auc_score(Y4[k][va_idx][m], pv[k][m]))
    m = TRM["los"][va_idx]; pl = pv["los"][m].astype(np.float64); pl /= pl.sum(1, keepdims=True)
    s.append(roc_auc_score(Y4["los"][va_idx][m], pl, multi_class="ovo"))
    m = TRM["drug"][va_idx]; s.append(sample_auroc(torch.from_numpy(pv["drug"][m]), torch.from_numpy(DR4[va_idx][m]))); return float(np.mean(s))
EXT = {d: torch.tensor((s[0] - mu) / sd, device=dev) for d, s in SETS.items() if d != "mimic4"}
tr_t = torch.tensor(tr_idx, device=dev)
for seed in [612, 613, 614]:
    torch.manual_seed(seed); net = MLP(Xt.shape[1]).to(dev); opt = torch.optim.Adam(net.parameters(), lr=1e-3, weight_decay=1e-5)
    best, bad, t0 = -1, 0, time.time()
    for ep in range(1, 61):
        perm = tr_t[torch.randperm(len(tr_t), device=dev)]
        for i in range(0, len(perm), 4096):
            b = perm[i:i + 4096]; out = net(Xt[b]); Ls = 0
            for k in ["mort", "readm", "los"]:
                m = Mt[k][b]
                if m.any(): Ls = Ls + F.cross_entropy(out[k][m], Yt[k][b][m])
            m = Mt["drug"][b]
            if m.any(): Ls = Ls + F.binary_cross_entropy_with_logits(out["drug"][m], DRt[b][m].float())
            opt.zero_grad(); Ls.backward(); opt.step()
        sc = val_score(net)
        if sc > best:
            best, bad, best_ep = sc, 0, ep
            P_ = {"mimic4": predict(net, Xt)}; P_.update({d: predict(net, x) for d, x in EXT.items()})
        else:
            bad += 1
        if bad >= 6: break
    log(f"MLP seed {seed}: best val mean AUROC {best:.4f} at epoch {best_ep} ({time.time() - t0:.0f}s)")
    report(f"MLP_s{seed}", P_)
log(f"done in {(time.time() - T0) / 60:.1f} min -> {OUT}")
