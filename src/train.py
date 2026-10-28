"""MiGHT-EHR training with DB-MTL.  python train.py --mode faithful|leakfree [...]"""
import os, sys, time, json, argparse
import numpy as np, pandas as pd, torch, torch.nn.functional as F, dgl
from sklearn.metrics import roc_auc_score, average_precision_score, f1_score, accuracy_score

BASE = os.path.expanduser(os.environ.get("MIGHTEHR_BASE", "~/lpes/mightehr") + ""); P = f"{BASE}/processed"
sys.path.insert(0, f"{BASE}/src")
from model import MiGHTEHR
from data import Batcher

ap = argparse.ArgumentParser()
ap.add_argument("--mode", default="faithful", choices=["faithful", "leakfree"])
ap.add_argument("--epochs", type=int, default=1000)
ap.add_argument("--lr", type=float, default=5e-4)
ap.add_argument("--wd", type=float, default=1e-5)
ap.add_argument("--bs", type=int, default=4096)
ap.add_argument("--dropout", type=float, default=0.3)
ap.add_argument("--rho", type=float, default=0.9)
ap.add_argument("--eval_every", type=int, default=5)
ap.add_argument("--max_steps", type=int, default=0, help="quick test: stop after N steps")
ap.add_argument("--max_hist", type=int, default=0)
ap.add_argument("--temp_floor", type=float, default=0.1)
ap.add_argument("--temp_epochs", type=int, default=100)
ap.add_argument("--seed", type=int, default=612)
ap.add_argument("--tag", default="")
ap.add_argument("--resume", action="store_true")
ap.add_argument("--time_budget_min", type=float, default=0)
args = ap.parse_args()

def log(*a): print(time.strftime("%H:%M:%S"), *a, flush=True)
torch.manual_seed(args.seed); np.random.seed(args.seed)
dev, EPS, TASKS = "cuda", 1e-8, ["mort", "readm", "los", "drug"]
FA = args.mode == "faithful"
NAME = args.mode + args.tag
OUT = f"{BASE}/results/{NAME}"; os.makedirs(OUT, exist_ok=True)
LAST, BEST = f"{BASE}/ckpt/{NAME}_last.pt", f"{BASE}/ckpt/{NAME}_best.pt"
log("args:", vars(args))

# ---------------- data ----------------
lab = pd.read_parquet(f"{P}/labels.parquet"); V = len(lab)
split = lab["split_faithful" if FA else "split_leakfree"].values
g = dgl.load_graphs(f"{P}/graph_{args.mode}.bin")[0][0]
feats = torch.load(f"{P}/feats_{args.mode}.pt", weights_only=False)

drop_et = ()
if not FA:
    drop_et = ("makes", "made_by")                                   # leak #2
    is_tr = torch.tensor(split == "train")
    for et in ["diagnosed", "treated", "prescribed"]:                # concepts aggregate train visits only
        u, w, eid = g.edges(etype=et, form="all")
        g = dgl.remove_edges(g, eid[~is_tr[u]], etype=et)
bat = Batcher(g, feats, device=dev, time_key="t_global" if FA else "t_rel_days",
              max_hist=args.max_hist or None, drop_etypes=drop_et, exclude_target_drugs=not FA)

def col(c): return torch.tensor(lab[c].astype("float").fillna(-1).astype(int).values, device=dev)
Y = {"mort": col("y_mort"), "readm": col("y_readm"), "los": col("y_los")}

rxa = pd.read_parquet(f"{P}/rx_atc.parquet")
rxa["atc4"] = rxa.atc.str[:5]
vocab = sorted(rxa.atc4.unique()); a2i = {a: i for i, a in enumerate(vocab)}
vpos = pd.Series(np.arange(V), index=lab.hadm_id.values)
pr = rxa[["hadm_id", "atc4"]].drop_duplicates()
DR = torch.zeros(V, len(vocab), dtype=torch.bool, device=dev)
DR[torch.tensor(vpos[pr.hadm_id].values, device=dev), torch.tensor(pr.atc4.map(a2i).values, device=dev)] = True
M_drug = torch.tensor(lab.m_drugrec.values, device=dev) & DR.any(1)
log(f"drug labels (ATC-4): {len(vocab)} | drug-rec visits with labels: {int(M_drug.sum()):,}")

has = {k: Y[k] >= 0 for k in ["mort", "readm", "los"]}; has["drug"] = M_drug
any_lab = (has["mort"] | has["readm"] | has["los"] | has["drug"]).cpu().numpy()
def idx_of(s): return torch.tensor(np.where((split == s) & any_lab)[0], device=dev)
tr_idx = idx_of("train")
ev_sets = {"test": idx_of("test")} if FA else {"val": idx_of("val"), "test": idx_of("test")}
SEL = "test" if FA else "val"
log("train targets:", len(tr_idx), "|", {k: len(v) for k, v in ev_sets.items()})

# ---------------- model / optim ----------------
net = MiGHTEHR(g.canonical_etypes, n_drug=len(vocab), dropout=args.dropout,
               time_scale=1e4 if FA else 1.0).to(dev)
opt = torch.optim.Adam(net.parameters(), lr=args.lr, weight_decay=args.wd)
shared = net.shared_params()
head_p = {k: list(net.heads[k].parameters()) for k in TASKS}
ema = {k: None for k in TASKS}
start_ep, best, step = 1, -1.0, 0
if args.resume and os.path.exists(LAST):
    ck = torch.load(LAST, weights_only=False)
    net.load_state_dict(ck["net"]); opt.load_state_dict(ck["opt"])
    ema, start_ep, best, step = ck["ema"], ck["epoch"] + 1, ck["best"], ck["step"]
    log(f"resumed from epoch {ck['epoch']} (best {best:.4f})")

def temperature(ep):
    return max(args.temp_floor, args.temp_floor ** (ep / args.temp_epochs))

# ---------------- losses ----------------
def task_losses(out, tg, T):
    L = {}
    for k in ["mort", "readm"]:                                      # balanced downsampling
        y = Y[k][tg]
        pos = ((y == 1)).nonzero().squeeze(1); neg = ((y == 0)).nonzero().squeeze(1)
        n = min(len(pos), len(neg))
        if n == 0: continue
        sel = torch.cat([pos[torch.randperm(len(pos), device=dev)[:n]],
                         neg[torch.randperm(len(neg), device=dev)[:n]]])
        L[k] = F.cross_entropy(out[k][sel], y[sel])
    y = Y["los"][tg]; m = y >= 0
    if m.any(): L["los"] = F.cross_entropy(out["los"][m], y[m])
    m = M_drug[tg]
    if m.any(): L["drug"] = F.binary_cross_entropy_with_logits(out["drug"][m] / T, DR[tg][m].float())
    return L

def dbmtl_step(L):
    """Eqs 13-14: log-loss gradients, EMA, equal-norm combination on shared params."""
    opt.zero_grad(set_to_none=True)
    ks = list(L.keys())
    for i, k in enumerate(ks):
        grads = torch.autograd.grad(torch.log(L[k] + EPS), shared + head_p[k],
                                    retain_graph=i < len(ks) - 1, allow_unused=True)
        gs, gh = grads[:len(shared)], grads[len(shared):]
        flat = torch.cat([(gg if gg is not None else torch.zeros_like(p)).reshape(-1)
                          for gg, p in zip(gs, shared)])
        ema[k] = flat if ema[k] is None else args.rho * ema[k] + (1 - args.rho) * flat
        for p, gg in zip(head_p[k], gh):
            p.grad = gg
    avail = [k for k in TASKS if ema[k] is not None]
    norms = torch.stack([ema[k].norm() for k in avail])
    gsh = norms.max() * sum(ema[k] / (ema[k].norm() + EPS) for k in avail)
    o = 0
    for p in shared:
        n = p.numel(); p.grad = gsh[o:o + n].view_as(p).clone(); o += n
    opt.step()

# ---------------- evaluation ----------------
def sample_auroc(p, y):
    r = p.argsort(1).argsort(1).float() + 1
    npos = y.sum(1).float(); nneg = y.shape[1] - npos; ok = (npos > 0) & (nneg > 0)
    s = (r * y).sum(1) - npos * (npos + 1) / 2
    return (s[ok] / (npos[ok] * nneg[ok])).mean().item()

def sample_ap(p, y):
    o = p.argsort(1, descending=True); ys = y.gather(1, o).float()
    prec = ys.cumsum(1) / torch.arange(1, y.shape[1] + 1, device=p.device)
    ap_ = (prec * ys).sum(1) / ys.sum(1).clamp(min=1)
    return ap_[y.sum(1) > 0].mean().item()

def jacc(pred, y):
    i = (pred & y).sum(1).float(); u = (pred | y).sum(1).float()
    return (i / u.clamp(min=1))[y.sum(1) > 0].mean().item()

@torch.no_grad()
def predict(idx, T):
    net.eval(); out_all = {k: [] for k in TASKS}
    for i in range(0, len(idx), args.bs):
        tg = idx[i:i + args.bs]
        out, _ = net(*bat.make(tg))
        out_all["mort"].append(out["mort"].softmax(-1)[:, 1]); out_all["readm"].append(out["readm"].softmax(-1)[:, 1])
        out_all["los"].append(out["los"].double().softmax(-1)); out_all["drug"].append(torch.sigmoid(out["drug"] / T))
    net.train()
    return {k: torch.cat(v) for k, v in out_all.items()}

def metrics(idx, pr):
    r = {}
    for k in ["mort", "readm"]:
        y = Y[k][idx]; m = y >= 0
        yy, pp = y[m].cpu().numpy(), pr[k][m].cpu().numpy()
        r[f"{k}_auroc"] = roc_auc_score(yy, pp); r[f"{k}_aupr"] = average_precision_score(yy, pp)
    y = Y["los"][idx]; m = y >= 0
    yy, pp = y[m].cpu().numpy(), pr["los"][m].cpu().numpy()
    pp = pp / pp.sum(1, keepdims=True)
    r["los_acc"] = accuracy_score(yy, pp.argmax(1))
    r["los_auroc"] = roc_auc_score(yy, pp, multi_class="ovo", average="macro")
    r["los_f1"] = f1_score(yy, pp.argmax(1), average="weighted")
    m = M_drug[idx]; yt, pt = DR[idx][m], pr["drug"][m]
    k = yt.sum(1); o = pt.argsort(1, descending=True)
    topk = torch.zeros_like(yt).scatter_(1, o, torch.arange(yt.shape[1], device=dev)[None, :] < k[:, None])
    r["drug_auroc"] = sample_auroc(pt, yt); r["drug_aupr"] = sample_ap(pt, yt)
    r["drug_jacc_topk"] = jacc(topk, yt); r["drug_jacc_05"] = jacc(pt > 0.5, yt)
    r["mean_auroc"] = np.mean([r["mort_auroc"], r["readm_auroc"], r["los_auroc"], r["drug_auroc"]])
    return r

def save_ck(path, ep):
    torch.save({"net": net.state_dict(), "opt": opt.state_dict(), "ema": ema, "epoch": ep,
                "best": best, "step": step, "vocab": vocab, "args": vars(args)}, path)

# ---------------- train ----------------
hist = open(f"{OUT}/history.jsonl", "a")
T_START = time.time()
for ep in range(start_ep, args.epochs + 1):
    T = temperature(ep)
    perm = tr_idx[torch.randperm(len(tr_idx), device=dev)]
    t0, agg, cnt, nb = time.time(), {k: 0.0 for k in TASKS}, {k: 0 for k in TASKS}, 0
    for i in range(0, len(perm), args.bs):
        tg = perm[i:i + args.bs]
        out, _ = net(*bat.make(tg))
        L = task_losses(out, tg, T)
        dbmtl_step(L)
        for k, v in L.items(): agg[k] += v.item(); cnt[k] += 1
        step += 1; nb += 1
        if args.max_steps and step >= args.max_steps: break
    dt = time.time() - t0
    log(f"ep {ep:4d} | T {T:.3f} | " + " ".join(f"{k} {agg[k]/max(cnt[k],1):.4f}" for k in TASKS)
        + f" | {dt:.0f}s ({dt/nb:.2f}s/step)")
    stop = bool(args.max_steps and step >= args.max_steps)
    if ep % args.eval_every == 0 or ep == args.epochs or stop:
        res, preds = {}, {}
        for s, idx in ev_sets.items():
            preds[s] = predict(idx, T); res[s] = metrics(idx, preds[s])
        rec = {"epoch": ep, "step": step, **{f"{s}/{k}": float(v) for s, r in res.items() for k, v in r.items()}}
        hist.write(json.dumps(rec) + "\n"); hist.flush()
        for s, r in res.items():
            log(f"   [{s}] " + " ".join(f"{k}={v:.4f}" for k, v in r.items()))
        if res[SEL]["mean_auroc"] > best:
            best = res[SEL]["mean_auroc"]; save_ck(BEST, ep)
            for s, idx in ev_sets.items():
                np.savez(f"{OUT}/pred_{s}.npz", idx=idx.cpu().numpy(),
                         **{k: v.float().cpu().numpy() for k, v in preds[s].items()})
            json.dump({"epoch": ep, **{s: r for s, r in res.items()}}, open(f"{OUT}/best.json", "w"), indent=1)
            log(f"   *** new best {SEL} mean AUROC {best:.4f} (epoch {ep})")
        save_ck(LAST, ep)
    if stop: break
    if args.time_budget_min and (time.time() - T_START) / 60 > args.time_budget_min:
        save_ck(LAST, ep); log(f"time budget reached after epoch {ep}; exiting for resubmission"); sys.exit(3)
open(f"{OUT}/DONE", "w").write(str(best))
log("done. best", SEL, "mean AUROC:", round(best, 4))
