"""MiGHT-EHR V3 training. Same graph, sampler and encoder as V2 (imported unchanged from <base>/src/newmodel);
every change is a flag, and with no flags this reproduces V2 training exactly.
  --hist                admission-time history features appended to the visit input (shared encoder)
  --adapter readm|readm_mort   discharge-time features enter ONLY the readmission (and mortality) head through
                        a small MLP adapter on [z_target, discharge features]; LoS and drug heads never see them
  --readm_label A|B30|B15      A = existing benchmark (admit-to-admit < 15 d, next admission required);
                        B = discharge-based clinical readmission with follow-up rules (prep_v3.py)
  --readm_loss balanced|natural|weighted|focal   (V2 = balanced per-batch downsampling)
  --readm_mult w        multiplier of the readmission gradient in DB-MTL (V2 = 1)
Outputs: <exp_root>/results/<exp>/ (history.jsonl, best.json, pred_{val,test_core,test_all}.npz, DONE) and
<exp_root>/checkpoints/<exp>_{best,last}.pt. Model selection on VALIDATION mean AUROC only."""
import os, sys, time, json, argparse
import numpy as np, pandas as pd, torch, torch.nn as nn, torch.nn.functional as F, dgl
from sklearn.metrics import roc_auc_score, average_precision_score, f1_score, accuracy_score

ap = argparse.ArgumentParser()
for k, t, dv in [("epochs", int, 300), ("lr", float, 5e-4), ("wd", float, 1e-5), ("bs", int, 4096),
                 ("dropout", float, 0.3), ("rho", float, 0.9), ("eval_every", int, 5), ("patience", int, 30),
                 ("max_hist", int, 50), ("fanout", int, 10), ("temp_floor", float, 0.1), ("temp_epochs", int, 100),
                 ("seed", int, 612), ("max_steps", int, 0), ("time_budget_min", float, 0.0), ("readm_mult", float, 1.0),
                 ("focal_gamma", float, 2.0)]:
    ap.add_argument(f"--{k}", type=t, default=dv)
ap.add_argument("--exp", required=True); ap.add_argument("--resume", action="store_true")
ap.add_argument("--data", default="mimic4"); ap.add_argument("--hist", action="store_true")
ap.add_argument("--adapter", default="none", choices=["none", "readm", "readm_mort"])
ap.add_argument("--readm_label", default="A", choices=["A", "B30", "B15"])
ap.add_argument("--readm_loss", default="balanced", choices=["balanced", "natural", "weighted", "focal"])
ap.add_argument("--cfeats", default="concept_feats_v2.pt")
ap.add_argument("--keep_col", default="", help="restrict all task masks (train/val/test) to rows where this labels_v3 column is true")
ap.add_argument("--init_ckpt", default="", help="initialise encoder/heads/adapters from this checkpoint (fine-tuning)")
args = ap.parse_args()
def log(*a): print(time.strftime("%H:%M:%S"), *a, flush=True)
torch.manual_seed(args.seed); np.random.seed(args.seed)
dev, EPS, TASKS = "cuda", 1e-8, ["mort", "readm", "los", "drug"]
BASE = os.path.expanduser(os.environ.get("MIGHTEHR_BASE", "~/lpes/mightehr"))
P, P2 = f"{BASE}/processed", f"{BASE}/processed/v2"
XR = os.environ.get("V3_ROOT", f"{BASE}/experiments/readmission_v3"); P3 = f"{XR}/processed/{args.data}"
sys.path.insert(0, f"{BASE}/src/newmodel")
from model_v2 import MiGHTv2          # unchanged V2 encoder
from data_v2 import Batcher           # unchanged V2 sampler (hides the target visit's drug edges)
OUT = f"{XR}/results/{args.exp}"; CK = f"{XR}/checkpoints"; os.makedirs(OUT, exist_ok=True); os.makedirs(CK, exist_ok=True)
LAST, BEST = f"{CK}/{args.exp}_last.pt", f"{CK}/{args.exp}_best.pt"
log("args:", vars(args)); json.dump(vars(args), open(f"{OUT}/config.json", "w"), indent=1)

# ---------------- data ----------------
lab = pd.read_parquet(f"{P3}/labels_v3.parquet"); V = len(lab)
g = dgl.load_graphs(f"{P2}/graph_v2.bin")[0][0]
vf = torch.load(f"{P2}/visit_feats_v2.pt", weights_only=False)
tre = torch.load(f"{P}/feats_leakfree.pt", weights_only=False)["visit"]
parts = [tre.float(), vf["x"].float()]
if args.hist:
    hf = torch.load(f"{P3}/hist_feats.pt", weights_only=False); parts.append(hf["x"].float()); log(f"history features: {hf['x'].shape[1]}")
vx = torch.cat(parts, 1); assert vx.shape[0] == V == g.num_nodes("visit")
cf = torch.load(f"{P2}/{args.cfeats}", weights_only=False)
bat = Batcher(g, vx, cf, device=dev, fanout_k=args.fanout, max_hist=args.max_hist)
DX = None
if args.adapter != "none":
    df_ = torch.load(f"{P3}/disch_feats.pt", weights_only=False); DX = df_["x"].float().to(dev)
    log(f"discharge features for the {args.adapter} adapter: {DX.shape[1]} (never inputs of the encoder / LoS / drug heads)")

def col(c): return torch.tensor(lab[c].astype("float").fillna(-1).astype(int).values, device=dev)
RY = {"A": "y_readm", "B30": "y_rb30", "B15": "y_rb15"}[args.readm_label]
Y = {"mort": col("y_mort"), "readm": col(RY), "los": col("y_los")}
vocab = json.load(open(f"{P2}/drug_vocab_v2.json")); a2i = {a: i for i, a in enumerate(vocab)}
dl = pd.read_parquet(f"{P2}/drug_labels_v2.parquet"); dl = dl[dl.atc4.isin(a2i)]
vpos = pd.Series(np.arange(V), index=lab.hadm_id.values)
DR = torch.zeros(V, len(vocab), dtype=torch.bool, device=dev)
DR[torch.tensor(vpos[dl.hadm_id].values, device=dev), torch.tensor(dl.atc4.map(a2i).values, device=dev)] = True
Bm = lambda c: torch.tensor(lab[c].values.astype(bool), device=dev)
RM, RMC = {"A": ("m_mr", "core_mr"), "B30": ("m_rb30", "m_rb30_core"), "B15": ("m_rb15", "m_rb15_core")}[args.readm_label]
TRM = {"mort": Bm("m_mr"), "readm": Bm(RM) & (Y["readm"] >= 0), "los": Bm("elig2") & (Y["los"] >= 0), "drug": Bm("m_drug") & DR.any(1)}
COR = {"mort": Bm("core_mr"), "readm": Bm(RMC) & (Y["readm"] >= 0), "los": Bm("core_los"), "drug": Bm("core_drug") & DR.any(1)}
if args.keep_col:
    km = Bm(args.keep_col)
    for Mk in (TRM, COR):
        for k in Mk: Mk[k] = Mk[k] & km
    log(f"restricted to {args.keep_col}: {int(km.sum()):,} visits")
SP = {s: torch.tensor(lab.split.values == s, device=dev) for s in ["train", "val", "test"]}
anyof = lambda Mk: Mk["mort"] | Mk["readm"] | Mk["los"] | Mk["drug"]
nz = lambda m: torch.nonzero(m).squeeze(1)
tr_idx = nz(anyof(TRM) & SP["train"])
EV = {"val": (nz(anyof(TRM) & SP["val"]), TRM), "test_core": (nz(anyof(COR) & SP["test"]), COR), "test_all": (nz(anyof(TRM) & SP["test"]), TRM)}
pr_tr = float(Y["readm"][TRM["readm"] & SP["train"]].float().mean())
log(f"readmission label {args.readm_label} ({RY}) | train prevalence {pr_tr:.4f} | train targets {len(tr_idx):,} | " +
    " | ".join(f"{k} {len(x[0]):,}" for k, x in EV.items()))

# ---------------- model ----------------
net = MiGHTv2(g.canonical_etypes, g.ntypes, d_visit_in=vx.shape[1], n_drug=len(vocab), dropout=args.dropout).to(dev)
class Adapter(nn.Module):
    """task head on [encoder output of the target visit, its discharge-time features]"""
    def __init__(s, d, k, dropout):
        super().__init__(); s.ln = nn.LayerNorm(k)
        s.net = nn.Sequential(nn.Linear(d + k, 128), nn.GELU(), nn.Dropout(dropout), nn.Linear(128, 2))
    def forward(s, z, x): return s.net(torch.cat([z, s.ln(x)], 1))
ADP = nn.ModuleDict()
if args.adapter != "none":
    for t in (["readm"] if args.adapter == "readm" else ["readm", "mort"]): ADP[t] = Adapter(128, DX.shape[1], args.dropout).to(dev)
log(f"parameters: encoder+heads {sum(p.numel() for p in net.parameters()):,} | adapters {sum(p.numel() for p in ADP.parameters()):,}")
opt = torch.optim.Adam(list(net.parameters()) + list(ADP.parameters()), lr=args.lr, weight_decay=args.wd)
shared = net.shared_params()
head_p = {k: (list(ADP[k].parameters()) if k in ADP else list(net.heads[k].parameters())) for k in TASKS}
def forward(tg):
    out, zt = net(*bat.make(tg))
    for k in ADP: out[k] = ADP[k](zt, DX[tg])
    return out
ema = {k: None for k in TASKS}; start_ep, best, best_ep, step = 1, -1.0, 0, 0
if args.init_ckpt and not (args.resume and os.path.exists(LAST)):
    ck0 = torch.load(args.init_ckpt, weights_only=False, map_location=dev); net.load_state_dict(ck0["net"])
    if "adp" in ck0 and len(ADP): ADP.load_state_dict(ck0["adp"], strict=False)
    log(f"initialised from {args.init_ckpt} (epoch {ck0['epoch']})")
if args.resume and os.path.exists(LAST):
    ck = torch.load(LAST, weights_only=False)
    net.load_state_dict(ck["net"]); ADP.load_state_dict(ck["adp"]); opt.load_state_dict(ck["opt"])
    ema, start_ep, best, best_ep, step = ck["ema"], ck["epoch"] + 1, ck["best"], ck["best_ep"], ck["step"]
    log(f"resumed after epoch {ck['epoch']} (best {best:.4f} at epoch {best_ep})")
def temperature(ep): return max(args.temp_floor, args.temp_floor ** (ep / args.temp_epochs))
def save_ck(path, ep):
    torch.save({"net": net.state_dict(), "adp": ADP.state_dict(), "opt": opt.state_dict(), "ema": ema, "epoch": ep, "best": best,
                "best_ep": best_ep, "step": step, "vocab": vocab, "args": vars(args)}, path)

def bin_loss(k, logit, y, m):
    if k == "readm" and args.readm_loss != "balanced":
        lg, yy = logit[m], y[m]
        if not len(yy): return None
        if args.readm_loss == "natural": return F.cross_entropy(lg, yy)
        if args.readm_loss == "weighted":
            return F.cross_entropy(lg, yy, weight=torch.tensor([1.0, (1 - pr_tr) / pr_tr], device=dev))
        lp = F.log_softmax(lg, 1).gather(1, yy[:, None]).squeeze(1)            # focal
        return (-(1 - lp.exp()) ** args.focal_gamma * lp).mean()
    pos = torch.nonzero(m & (y == 1)).squeeze(1); neg = torch.nonzero(m & (y == 0)).squeeze(1)   # V2: balanced
    n = min(len(pos), len(neg))
    if n == 0: return None
    sel = torch.cat([pos[torch.randperm(len(pos), device=dev)[:n]], neg[torch.randperm(len(neg), device=dev)[:n]]])
    return F.cross_entropy(logit[sel], y[sel])
def task_losses(out, tg, T):
    L = {}
    for k in ["mort", "readm"]:
        l_ = bin_loss(k, out[k], Y[k][tg], TRM[k][tg])
        if l_ is not None: L[k] = l_
    m = TRM["los"][tg]
    if m.any(): L["los"] = F.cross_entropy(out["los"][m], Y["los"][tg][m])
    m = TRM["drug"][tg]
    if m.any(): L["drug"] = F.binary_cross_entropy_with_logits(out["drug"][m] / T, DR[tg][m].float())
    return L
def dbmtl_step(L):
    opt.zero_grad(set_to_none=True)
    ks = list(L.keys())
    for i, k in enumerate(ks):
        grads = torch.autograd.grad(torch.log(L[k] + EPS), shared + head_p[k], retain_graph=i < len(ks) - 1, allow_unused=True)
        gs, gh = grads[:len(shared)], grads[len(shared):]
        flat = torch.cat([(x if x is not None else torch.zeros_like(p)).reshape(-1) for x, p in zip(gs, shared)])
        ema[k] = flat if ema[k] is None else args.rho * ema[k] + (1 - args.rho) * flat
        for p, x in zip(head_p[k], gh): p.grad = x
    avail = [k for k in TASKS if ema[k] is not None]
    norms = torch.stack([ema[k].norm() for k in avail])
    wts = {k: (args.readm_mult if k == "readm" else 1.0) for k in avail}
    gsh = norms.max() * sum(wts[k] * ema[k] / (ema[k].norm() + EPS) for k in avail)
    o = 0
    for p in shared:
        n = p.numel(); p.grad = gsh[o:o + n].view_as(p).clone(); o += n
    opt.step()

def sample_auroc(p, y):
    r = p.argsort(1).argsort(1).float() + 1
    npos = y.sum(1).float(); nneg = y.shape[1] - npos; ok = (npos > 0) & (nneg > 0)
    return ((r * y).sum(1) - npos * (npos + 1) / 2)[ok].div(npos[ok] * nneg[ok]).mean().item()
def sample_ap(p, y):
    o = p.argsort(1, descending=True); ys = y.gather(1, o).float()
    prec = ys.cumsum(1) / torch.arange(1, y.shape[1] + 1, device=p.device)
    return ((prec * ys).sum(1) / ys.sum(1).clamp(min=1))[y.sum(1) > 0].mean().item()
@torch.no_grad()
def predict(idx, T):
    net.eval(); ADP.eval(); o = {k: [] for k in TASKS}
    for i in range(0, len(idx), args.bs):
        out = forward(idx[i:i + args.bs])
        o["mort"].append(out["mort"].softmax(-1)[:, 1]); o["readm"].append(out["readm"].softmax(-1)[:, 1])
        o["los"].append(out["los"].float().softmax(-1)); o["drug"].append(torch.sigmoid(out["drug"] / T))
    net.train(); ADP.train(); return {k: torch.cat(x) for k, x in o.items()}
def metrics(idx, pr, Mk):
    r = {}
    for k in ["mort", "readm"]:
        m = Mk[k][idx]; y = Y[k][idx][m].cpu().numpy(); p = pr[k][m].cpu().numpy()
        r[f"{k}_auroc"] = roc_auc_score(y, p); r[f"{k}_aupr"] = average_precision_score(y, p)
    m = Mk["los"][idx]; y = Y["los"][idx][m].cpu().numpy(); p = pr["los"][m].double().cpu().numpy(); p = p / p.sum(1, keepdims=True)
    r["los_acc"] = accuracy_score(y, p.argmax(1)); r["los_auroc"] = roc_auc_score(y, p, multi_class="ovo", average="macro")
    r["los_f1"] = f1_score(y, p.argmax(1), average="weighted")
    m = Mk["drug"][idx]; yt, pt = DR[idx][m], pr["drug"][m]
    r["drug_auroc"], r["drug_aupr"] = sample_auroc(pt, yt), sample_ap(pt, yt)
    r["mean_auroc"] = float(np.mean([r["mort_auroc"], r["readm_auroc"], r["los_auroc"], r["drug_auroc"]]))
    return r
fmt = lambda r: " ".join(f"{k}={v:.4f}" for k, v in r.items())

# ---------------- train ----------------
hist = open(f"{OUT}/history.jsonl", "a"); T0 = time.time()
for ep in range(start_ep, args.epochs + 1):
    T = temperature(ep); perm = tr_idx[torch.randperm(len(tr_idx), device=dev)]
    t0, agg, cnt, nb = time.time(), {k: 0.0 for k in TASKS}, {k: 0 for k in TASKS}, 0
    for i in range(0, len(perm), args.bs):
        tg = perm[i:i + args.bs]
        out = forward(tg); L = task_losses(out, tg, T)
        if not all(torch.isfinite(x) for x in L.values()): raise RuntimeError(f"non-finite loss at step {step}: {L}")
        dbmtl_step(L)
        for k, x in L.items(): agg[k] += x.item(); cnt[k] += 1
        step += 1; nb += 1
        if args.max_steps and step >= args.max_steps: break
    dt = time.time() - t0
    log(f"ep {ep:4d} | T {T:.3f} | " + " ".join(f"{k} {agg[k] / max(cnt[k], 1):.4f}" for k in TASKS) + f" | {dt:.0f}s ({dt / nb:.2f}s/step)")
    stop = bool(args.max_steps and step >= args.max_steps)
    if ep % args.eval_every == 0 or ep == args.epochs or stop:
        pv = predict(EV["val"][0], T); rv = metrics(EV["val"][0], pv, EV["val"][1])
        log("   [val] " + fmt(rv)); rec = {"epoch": ep, "step": step, **{f"val/{k}": float(x) for k, x in rv.items()}}
        if rv["mean_auroc"] > best:
            best, best_ep = rv["mean_auroc"], ep; save_ck(BEST, ep); res = {"val": rv}
            np.savez(f"{OUT}/pred_val.npz", idx=EV["val"][0].cpu().numpy(), **{k: x.float().cpu().numpy() for k, x in pv.items()})
            for s in ["test_core", "test_all"]:
                idx, Mk = EV[s]; ps = predict(idx, T); res[s] = metrics(idx, ps, Mk)
                np.savez(f"{OUT}/pred_{s}.npz", idx=idx.cpu().numpy(), **{k: x.float().cpu().numpy() for k, x in ps.items()})
            json.dump({"epoch": ep, "temperature": T, **res}, open(f"{OUT}/best.json", "w"), indent=1)
            log(f"   *** new best val mean AUROC {best:.4f} (epoch {ep}); test predictions saved, not inspected for selection")
        hist.write(json.dumps(rec) + "\n"); hist.flush(); save_ck(LAST, ep)
        if args.patience and ep - best_ep >= args.patience:
            log(f"early stop: no val improvement for {ep - best_ep} epochs (best epoch {best_ep})"); break
    if stop: break
    if args.time_budget_min and (time.time() - T0) / 60 > args.time_budget_min:
        save_ck(LAST, ep); log(f"time budget reached after epoch {ep}; exiting for resubmission"); sys.exit(3)
open(f"{OUT}/DONE", "w").write(json.dumps({"best_val_mean_auroc": best, "best_epoch": best_ep, "minutes": (time.time() - T0) / 60}))
log(f"done. best val mean AUROC {best:.4f} at epoch {best_ep}")
