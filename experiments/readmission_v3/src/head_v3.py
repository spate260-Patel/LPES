"""Experiments 3/4: readmission-specific heads on a FROZEN trained encoder (V2 or V3 checkpoint).
1) one pass of the unchanged encoder (eval mode, fixed sampling seed) gives z for every readmission-task visit;
2) new readmission heads are trained on z (and optionally the discharge features) with different losses;
   the head / loss / epoch is selected on VALIDATION readmission AUROC only;
3) predictions for mortality, LoS and drugs are copied from the base run, so the four-task mean stays comparable.
  python head_v3.py --base_exp e1_hist_s612 --data mimic4 --readm_label A
Writes results/<base_exp>__head_<variant>/ for every variant and a summary table."""
import os, sys, json, time, argparse, shutil
import numpy as np, pandas as pd, torch, torch.nn as nn, torch.nn.functional as F, dgl
from sklearn.metrics import roc_auc_score, average_precision_score
ap = argparse.ArgumentParser(); ap.add_argument("--base_exp", required=True); ap.add_argument("--data", default="mimic4")
ap.add_argument("--readm_label", default=None, help="default: the base run's label")
ap.add_argument("--variants", default="lin_natural,lin_weighted,mlp_natural,mlp_weighted,mlp_focal,mlp_balanced,adp_natural,adp_weighted,adp_focal,adp_balanced")
ap.add_argument("--epochs", type=int, default=40); ap.add_argument("--seed", type=int, default=612)
args = ap.parse_args()
def log(*a): print(time.strftime("%H:%M:%S"), *a, flush=True)
dev = "cuda"; torch.manual_seed(args.seed); np.random.seed(args.seed)
BASE = os.path.expanduser(os.environ.get("MIGHTEHR_BASE", "~/lpes/mightehr")); P, P2 = f"{BASE}/processed", f"{BASE}/processed/v2"
XR = os.environ.get("V3_ROOT", f"{BASE}/experiments/readmission_v3"); P3 = f"{XR}/processed/{args.data}"
sys.path.insert(0, f"{BASE}/src/newmodel"); from model_v2 import MiGHTv2; from data_v2 import Batcher
ck = torch.load(f"{XR}/checkpoints/{args.base_exp}_best.pt", weights_only=False, map_location="cpu"); a = ck["args"]
LBL = args.readm_label or a.get("readm_label", "A")
lab = pd.read_parquet(f"{P3}/labels_v3.parquet"); V = len(lab); split = lab.split.values
g = dgl.load_graphs(f"{P2}/graph_v2.bin")[0][0]
parts = [torch.load(f"{P}/feats_leakfree.pt", weights_only=False)["visit"].float(), torch.load(f"{P2}/visit_feats_v2.pt", weights_only=False)["x"].float()]
if a.get("hist"): parts.append(torch.load(f"{P3}/hist_feats.pt", weights_only=False)["x"].float())
vx = torch.cat(parts, 1); cf = torch.load(f"{P2}/{a.get('cfeats', 'concept_feats_v2.pt')}", weights_only=False)
vocab = json.load(open(f"{P2}/drug_vocab_v2.json"))
net = MiGHTv2(g.canonical_etypes, g.ntypes, d_visit_in=vx.shape[1], n_drug=len(vocab), dropout=a["dropout"]).to(dev)
net.load_state_dict(ck["net"]); net.eval(); net.requires_grad_(False)
bat = Batcher(g, vx, cf, device=dev, fanout_k=a.get("fanout", 10), max_hist=a.get("max_hist", 50))
RY, RM = {"A": ("y_readm", "m_mr"), "B30": ("y_rb30", "m_rb30"), "B15": ("y_rb15", "m_rb15")}[LBL]
y_all = lab[RY].astype("float").fillna(-1).astype(int).values; m_all = lab[RM].values.astype(bool) & (y_all >= 0)
IDX = {s: np.where(m_all & (split == s))[0] for s in ["train", "val", "test"]}
Z = {}
with torch.no_grad():
    torch.manual_seed(0)
    for s, idx in IDX.items():
        zs = [net(*bat.make(torch.tensor(idx[i:i + 4096])))[1].cpu() for i in range(0, len(idx), 4096)]; Z[s] = torch.cat(zs)
log(f"encoder of {args.base_exp} frozen; readmission label {LBL}: " + " | ".join(f"{s} {len(i):,} ({100 * y_all[i].mean():.2f}% pos)" for s, i in IDX.items()))
DX = torch.load(f"{P3}/disch_feats.pt", weights_only=False)["x"].float()
pr = y_all[IDX["train"]].mean()
class Head(nn.Module):
    def __init__(s, kind, kd):
        super().__init__(); s.kind = kind; d = 128 + (kd if kind == "adp" else 0); s.ln = nn.LayerNorm(kd) if kind == "adp" else None
        s.net = nn.Linear(d, 2) if kind == "lin" else nn.Sequential(nn.Linear(d, 128), nn.GELU(), nn.Dropout(0.3), nn.Linear(128, 2))
    def forward(s, z, x): return s.net(torch.cat([z, s.ln(x)], 1) if s.kind == "adp" else z)
def loss_fn(kind, lg, y):
    if kind == "natural": return F.cross_entropy(lg, y)
    if kind == "weighted": return F.cross_entropy(lg, y, weight=torch.tensor([1.0, float((1 - pr) / pr)], dtype=torch.float32, device=dev))
    if kind == "focal": lp = F.log_softmax(lg, 1).gather(1, y[:, None]).squeeze(1); return (-(1 - lp.exp()) ** 2 * lp).mean()
    pos = torch.nonzero(y == 1).squeeze(1); neg = torch.nonzero(y == 0).squeeze(1); n = min(len(pos), len(neg))
    sel = torch.cat([pos, neg[torch.randperm(len(neg), device=dev)[:n]]]); return F.cross_entropy(lg[sel], y[sel])
def run(variant):
    kind, lossk = variant.split("_"); torch.manual_seed(args.seed)
    h = Head(kind, DX.shape[1]).to(dev); opt = torch.optim.Adam(h.parameters(), lr=1e-3, weight_decay=1e-5)
    zt, xt, yt = Z["train"].to(dev), DX[IDX["train"]].to(dev), torch.tensor(y_all[IDX["train"]], device=dev)
    def pred(s):
        h.eval()
        with torch.no_grad(): p = h(Z[s].to(dev), DX[IDX[s]].to(dev)).softmax(1)[:, 1].cpu().numpy()
        h.train(); return p
    best, best_state, best_ep, bad = -1, None, 0, 0
    for ep in range(1, args.epochs + 1):
        perm = torch.randperm(len(yt), device=dev)
        for i in range(0, len(perm), 4096):
            b = perm[i:i + 4096]; l_ = loss_fn(lossk, h(zt[b], xt[b]), yt[b]); opt.zero_grad(); l_.backward(); opt.step()
        av = roc_auc_score(y_all[IDX["val"]], pred("val"))
        if av > best: best, best_ep, bad, best_state = av, ep, 0, {k: v.clone() for k, v in h.state_dict().items()}
        else: bad += 1
        if bad >= 6: break
    h.load_state_dict(best_state); return best, best_ep, {s: pred(s) for s in ["val", "test"]}
rows = []
src = f"{XR}/results/{args.base_exp}"
for var in args.variants.split(","):
    t0 = time.time(); vauc, ep, P_ = run(var)
    out = f"{XR}/results/{args.base_exp}__head_{var}"; os.makedirs(out, exist_ok=True)
    for s, fs in [("val", "val"), ("test", "test_core"), ("test", "test_all")]:
        z = dict(np.load(f"{src}/pred_{fs}.npz")); sr = pd.Series(P_[s], index=IDX[s])
        keep = np.isin(z["idx"], IDX[s]); r = z["readm"].copy(); r[keep] = sr.reindex(z["idx"][keep]).values
        z["readm"] = r; np.savez(f"{out}/pred_{fs}.npz", **z)
    json.dump({"base_exp": args.base_exp, "variant": var, "label": LBL, "val_readm_auroc": vauc, "epoch": ep}, open(f"{out}/best.json", "w"), indent=1)
    open(f"{out}/DONE", "w").write("ok")
    rows.append({"variant": var, "val_readm_auroc": round(100 * vauc, 2), "val_readm_auprc": round(100 * average_precision_score(y_all[IDX["val"]], P_["val"]), 2), "epoch": ep, "sec": round(time.time() - t0)})
    log(rows[-1])
base_val = json.load(open(f"{src}/best.json"))["val"]["readm_auroc"]
df = pd.DataFrame(rows).sort_values("val_readm_auroc", ascending=False)
txt = f"Frozen encoder {args.base_exp} (joint-training readmission head: val AUROC {100 * base_val:.2f}); label {LBL}\n" + df.to_string(index=False)
print(txt); open(f"{XR}/results/{args.base_exp}__head_summary.txt", "w").write(txt + "\n")
