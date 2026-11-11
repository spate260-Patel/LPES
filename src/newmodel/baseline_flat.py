"""Non-graph baselines on the SAME information v2 sees, same split, same labels, same test visits.
Features per visit (1,285 columns, no graph):
  63 clinical features | diagnosis codes of this visit (280) | procedure codes of this visit (231)
  | diagnoses in any earlier visit (280) | procedures in any earlier visit (231) | top-200 drugs of the previous visit
The visit's OWN drugs are not used (they are the drug answer; v2 hides them too).
Models: HistGradientBoosting (mortality, readmission, length of stay) and an MLP (all 4 tasks, 3 seeds).
Writes results/flat/pred_test_core_{hgb,mlp_s612,mlp_s613,mlp_s614}.npz and results/flat/DONE."""
import os, time, json, argparse
import numpy as np, pandas as pd, torch, torch.nn as nn, torch.nn.functional as F, dgl
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import roc_auc_score

ap = argparse.ArgumentParser(); ap.add_argument("--skip_hgb", action="store_true"); ap.add_argument("--quick", action="store_true")
args = ap.parse_args()
def log(*a): print(time.strftime("%H:%M:%S"), *a, flush=True)
BASE = os.path.expanduser(os.environ.get("MIGHTEHR_BASE", "~/lpes/mightehr")); P2 = f"{BASE}/processed/v2"
OUT = f"{BASE}/results/flat" + ("_quick" if args.quick else ""); os.makedirs(OUT, exist_ok=True)
dev = "cuda" if torch.cuda.is_available() else "cpu"

# ---------------- features ----------------
lab = pd.read_parquet(f"{P2}/labels_v2.parquet"); V = len(lab); split = lab.split.values
g = dgl.load_graphs(f"{P2}/graph_v2.bin")[0][0]
vidx = g.nodes["visit"].data["visit_idx"].numpy().astype(np.int64)
vf = torch.load(f"{P2}/visit_feats_v2.pt", weights_only=False)["x"].numpy().astype(np.float32)
is_tr = split == "train"

def multihot(et, n, cols=None):
    s, d = g.edges(etype=et); s, d = s.numpy(), d.numpy()
    if cols is not None:
        m = np.isin(s, cols); s, d = np.searchsorted(cols, s[m]), d[m]; n = len(cols)
    M = np.zeros((V, n), np.uint8); M[d, s] = 1; return M
def history(M):
    cs = np.cumsum(M, axis=0, dtype=np.int32)
    prev = np.zeros_like(cs); prev[1:] = cs[:-1]                    # sum over all rows before i
    first = np.arange(V) - vidx                                     # row of the patient's first visit
    base = np.zeros_like(cs); m = first > 0; base[m] = cs[first[m] - 1]
    return ((prev - base) > 0).astype(np.uint8)                     # anything in an EARLIER visit of this patient

Dx = multihot(("diagnosis", "diagnosed_in", "visit"), g.num_nodes("diagnosis"))
Px = multihot(("procedure", "treated_in", "visit"), g.num_nodes("procedure"))
rs, rd = [x.numpy() for x in g.edges(etype=("drug", "prescribed_in", "visit"))]
top = np.sort(np.argsort(-np.bincount(rs[is_tr[rd]], minlength=g.num_nodes("drug")))[:200])
R = multihot(("drug", "prescribed_in", "visit"), None, cols=top)
Rprev = np.zeros_like(R); has_prev = vidx > 0; Rprev[has_prev] = R[np.where(has_prev)[0] - 1]
X = np.hstack([vf, Dx, Px, history(Dx), history(Px), Rprev]).astype(np.float32)
del Dx, Px, R, Rprev
log(f"features: {X.shape[1]} columns x {V:,} visits")

# ---------------- labels / masks (same as train_v2) ----------------
num = lambda c: lab[c].astype("float").fillna(-1).astype(int).values
y_mort, y_readm, y_los = num("y_mort"), num("y_readm"), num("y_los")
vocab = json.load(open(f"{P2}/drug_vocab_v2.json")); a2i = {a: i for i, a in enumerate(vocab)}
dl = pd.read_parquet(f"{P2}/drug_labels_v2.parquet"); dl = dl[dl.atc4.isin(a2i)]
vpos = pd.Series(np.arange(V), index=lab.hadm_id.values)
DR = np.zeros((V, len(vocab)), bool); DR[vpos[dl.hadm_id].values, dl.atc4.map(a2i).values] = True
B = lambda c: lab[c].values.astype(bool)
TRM = {"mort": B("m_mr"), "readm": B("m_mr"), "los": B("elig2") & (y_los >= 0), "drug": B("m_drug") & DR.any(1)}
COR = {"mort": B("core_mr"), "readm": B("core_mr"), "los": B("core_los"), "drug": B("core_drug") & DR.any(1)}
anyof = lambda Mk: Mk["mort"] | Mk["los"] | Mk["drug"]
tr_idx = np.where(anyof(TRM) & is_tr)[0]; va_idx = np.where(anyof(TRM) & (split == "val"))[0]
te_idx = np.where(anyof(COR) & (split == "test"))[0]                      # = v2's test_core visits
if args.quick:
    rng = np.random.default_rng(0); tr_idx = np.sort(rng.choice(tr_idx, 20000, replace=False))
log(f"train {len(tr_idx):,} | val {len(va_idx):,} | test_core {len(te_idx):,}")
Y = {"mort": y_mort, "readm": y_readm, "los": y_los}

# ---------------- HistGradientBoosting ----------------
if not args.skip_hgb:
    out = {"idx": te_idx}
    for k in ["mort", "readm", "los"]:
        t0 = time.time(); tr = tr_idx[TRM[k][tr_idx]]
        clf = HistGradientBoostingClassifier(max_iter=60 if args.quick else 400, learning_rate=0.1, max_leaf_nodes=63,
                                             early_stopping=True, validation_fraction=0.1, n_iter_no_change=20, random_state=612)
        clf.fit(X[tr], Y[k][tr])
        p = clf.predict_proba(X[te_idx]); out[k] = p[:, 1] if k != "los" else p
        va = va_idx[TRM[k][va_idx]]; pv = clf.predict_proba(X[va])
        auc = roc_auc_score(Y[k][va], pv[:, 1]) if k != "los" else roc_auc_score(Y[k][va], pv, multi_class="ovo")
        log(f"HGB {k}: {clf.n_iter_} trees/class, val AUROC {auc:.4f}, {time.time() - t0:.0f}s")
    np.savez(f"{OUT}/pred_test_core_hgb.npz", **out)

# ---------------- MLP (all 4 tasks, no graph) ----------------
mu = X[tr_idx].mean(0); sd = X[tr_idx].std(0) + 1e-6
Xt = torch.tensor((X - mu) / sd, device=dev); del X
Yt = {k: torch.tensor(v, device=dev) for k, v in Y.items()}; DRt = torch.tensor(DR, device=dev)
Mt = {k: torch.tensor(v, device=dev) for k, v in TRM.items()}

def per_visit_auroc(p, y):
    r = p.argsort(1).argsort(1).float() + 1; npos = y.sum(1).float(); nneg = y.shape[1] - npos; ok = (npos > 0) & (nneg > 0)
    return ((r * y).sum(1) - npos * (npos + 1) / 2)[ok].div(npos[ok] * nneg[ok]).mean().item()

class MLP(nn.Module):
    def __init__(s, f):
        super().__init__()
        s.body = nn.Sequential(nn.Linear(f, 512), nn.GELU(), nn.Dropout(0.3), nn.Linear(512, 256), nn.GELU(), nn.Dropout(0.3))
        s.heads = nn.ModuleDict({"mort": nn.Linear(256, 2), "readm": nn.Linear(256, 2), "los": nn.Linear(256, 10), "drug": nn.Linear(256, len(vocab))})
    def forward(s, x):
        z = s.body(x); return {k: h(z) for k, h in s.heads.items()}

@torch.no_grad()
def predict(net, idx):
    net.eval(); o = {k: [] for k in ["mort", "readm", "los", "drug"]}
    for i in range(0, len(idx), 8192):
        out = net(Xt[idx[i:i + 8192]])
        o["mort"].append(out["mort"].softmax(-1)[:, 1]); o["readm"].append(out["readm"].softmax(-1)[:, 1])
        o["los"].append(out["los"].softmax(-1)); o["drug"].append(torch.sigmoid(out["drug"]))
    net.train(); return {k: torch.cat(v) for k, v in o.items()}
def val_score(pr, idx):
    s = []
    for k in ["mort", "readm"]:
        m = Mt[k][idx]; s.append(roc_auc_score(Yt[k][idx][m].cpu().numpy(), pr[k][m].cpu().numpy()))
    m = Mt["los"][idx]; pl = pr["los"][m].double().cpu().numpy(); pl /= pl.sum(1, keepdims=True)
    s.append(roc_auc_score(Yt["los"][idx][m].cpu().numpy(), pl, multi_class="ovo"))
    m = Mt["drug"][idx]; s.append(per_visit_auroc(pr["drug"][m], DRt[idx][m])); return float(np.mean(s)), s

tr_t, va_t, te_t = (torch.tensor(a, device=dev) for a in (tr_idx, va_idx, te_idx))
for seed in [612, 613, 614]:
    torch.manual_seed(seed); net = MLP(Xt.shape[1]).to(dev); opt = torch.optim.Adam(net.parameters(), lr=1e-3, weight_decay=1e-5)
    best, bad, t0 = -1, 0, time.time()
    for ep in range(1, (3 if args.quick else 60) + 1):
        perm = tr_t[torch.randperm(len(tr_t), device=dev)]
        for i in range(0, len(perm), 4096):
            b = perm[i:i + 4096]; out = net(Xt[b]); L = 0
            for k in ["mort", "readm", "los"]:
                m = Mt[k][b]
                if m.any(): L = L + F.cross_entropy(out[k][m], Yt[k][b][m])
            m = Mt["drug"][b]
            if m.any(): L = L + F.binary_cross_entropy_with_logits(out["drug"][m], DRt[b][m].float())
            opt.zero_grad(); L.backward(); opt.step()
        sc, parts = val_score(predict(net, va_t), va_t)
        if sc > best:
            best, bad, best_ep = sc, 0, ep; pt = predict(net, te_t)
            np.savez(f"{OUT}/pred_test_core_mlp_s{seed}.npz", idx=te_idx, **{k: v.float().cpu().numpy() for k, v in pt.items()})
        else:
            bad += 1
        if bad >= 6: break
    log(f"MLP seed {seed}: best val mean AUROC {best:.4f} at epoch {best_ep} ({time.time() - t0:.0f}s)")
open(f"{OUT}/DONE", "w").write("ok")
log("done ->", OUT)
