"""GNN baselines (GCN / R-GCN / GraphSAGE / GAT) in the v2 setup: a copy of train_v2.py where ONLY the graph
layer changes (model_gnn_baselines.py) and the device is selectable (CPU training). Train MiGHT-EHR v2 with DB-MTL. Selects on validation, early-stops, reports test on
'test_core' (exactly the v1 cohort, for comparison) and 'test_all' (the larger v2 cohort)."""
import os, sys, time, json, argparse
import numpy as np, pandas as pd, torch, torch.nn.functional as F, dgl
from sklearn.metrics import roc_auc_score, average_precision_score, f1_score, accuracy_score
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from model_v2 import MiGHTv2
from model_gnn_baselines import GNNBaseline
from data_v2 import Batcher

ap = argparse.ArgumentParser()
for k, t, dv in [("epochs", int, 300), ("lr", float, 5e-4), ("wd", float, 1e-5), ("bs", int, 4096),
                 ("dropout", float, 0.3), ("rho", float, 0.9), ("eval_every", int, 5), ("patience", int, 30),
                 ("max_hist", int, 50), ("fanout", int, 10), ("temp_floor", float, 0.1), ("temp_epochs", int, 100),
                 ("seed", int, 612), ("max_steps", int, 0), ("time_budget_min", float, 0.0)]:
    ap.add_argument(f"--{k}", type=t, default=dv)
ap.add_argument("--encoder", default="rgcn", choices=["gcn", "rgcn", "sage", "gat"]); ap.add_argument("--device", default="cpu")
ap.add_argument("--threads", type=int, default=0)
ap.add_argument("--tag", default=""); ap.add_argument("--resume", action="store_true")
for f in ["no_labs", "no_clinical", "core_train", "no_npmi_w", "no_gap"]:
    ap.add_argument(f"--{f}", action="store_true")
ap.add_argument("--cfeats", default="concept_feats_v2.pt"); ap.add_argument("--drop_rels", default="")
ap.add_argument("--drop_feats", default="")
args = ap.parse_args()
def log(*a): print(time.strftime("%H:%M:%S"), *a, flush=True)
torch.manual_seed(args.seed); np.random.seed(args.seed)
dev, EPS, TASKS = args.device, 1e-8, ["mort", "readm", "los", "drug"]
BASE = os.path.expanduser(os.environ.get("MIGHTEHR_BASE", "~/lpes/mightehr"))
P, P2 = f"{BASE}/processed", f"{BASE}/processed/v2"
if args.threads: torch.set_num_threads(args.threads)
NAME = f"gnn_{args.encoder}" + args.tag; OUT = f"{BASE}/results/{NAME}"; os.makedirs(OUT, exist_ok=True)
os.makedirs(f"{BASE}/ckpt", exist_ok=True)
LAST, BEST = f"{BASE}/ckpt/{NAME}_last.pt", f"{BASE}/ckpt/{NAME}_best.pt"
log("args:", vars(args))

# ---------------- data ----------------
lab = pd.read_parquet(f"{P2}/labels_v2.parquet"); V = len(lab)
g = dgl.load_graphs(f"{P2}/graph_v2.bin")[0][0]
if args.drop_rels:
    _drop = set(args.drop_rels.split(","))
    g = dgl.edge_type_subgraph(g, [c for c in g.canonical_etypes if c[1] not in _drop])
    log("ablation: dropped relations", sorted(_drop), "->", len(g.canonical_etypes), "relations left")
vf = torch.load(f"{P2}/visit_feats_v2.pt", weights_only=False)
tre = torch.load(f"{P}/feats_leakfree.pt", weights_only=False)["visit"]
_names = list(vf["names"])
if args.no_clinical: _keep = []
elif args.no_labs: _keep = [i for i, n in enumerate(_names) if not (n.startswith("lab_") or n == "no_labs")]
else: _keep = list(range(len(_names)))
_GROUPS = {"demo": lambda n: n in ("age", "male"),
           "admit": lambda n: n.startswith("adm_type=") or n.startswith("adm_loc="),
           "codes": lambda n: n in ("log_n_dx", "log_n_px", "has_px"),
           "history": lambda n: n in ("log_days_since_prev", "first_visit", "log_n_prev_visits", "log_visits_prev_365d", "log_prev_los"),
           "labs": lambda n: n.startswith("lab_") or n == "no_labs"}
_unk = [n for n in _names if not any(f(n) for f in _GROUPS.values())]
assert not _unk, f"feature columns in no group: {_unk}"
log("feature groups:", {k: sum(f(n) for n in _names) for k, f in _GROUPS.items()})
for _gn in [x for x in args.drop_feats.split(",") if x]:
    _keep = [i for i in _keep if not _GROUPS[_gn](_names[i])]
    log("ablation: dropped feature group", _gn)
vx = torch.cat([tre.float(), vf["x"].float()[:, _keep]], 1)
log(f"ablation: visit features kept {len(_keep)} of {len(_names)} clinical columns")
cf = torch.load(f"{P2}/{args.cfeats}", weights_only=False)
log("ablation: concept features from", args.cfeats, "|", cf.get("model", "?"))
bat = Batcher(g, vx, cf, device=dev, fanout_k=args.fanout, max_hist=args.max_hist)
if args.no_npmi_w:
    bat.wtypes = []; log("ablation: NPMI weights OFF")
log("nodes:", {t: g.num_nodes(t) for t in g.ntypes}, "| visit input dims:", vx.shape[1])

def col(c): return torch.tensor(lab[c].astype("float").fillna(-1).astype(int).values, device=dev)
Y = {"mort": col("y_mort"), "readm": col("y_readm"), "los": col("y_los")}
vocab = json.load(open(f"{P2}/drug_vocab_v2.json")); a2i = {a: i for i, a in enumerate(vocab)}
dl = pd.read_parquet(f"{P2}/drug_labels_v2.parquet"); dl = dl[dl.atc4.isin(a2i)]
vpos = pd.Series(np.arange(V), index=lab.hadm_id.values)
DR = torch.zeros(V, len(vocab), dtype=torch.bool, device=dev)
DR[torch.tensor(vpos[dl.hadm_id].values, device=dev), torch.tensor(dl.atc4.map(a2i).values, device=dev)] = True
Bm = lambda c: torch.tensor(lab[c].values.astype(bool), device=dev)
TRM = {"mort": Bm("m_mr"), "readm": Bm("m_mr"), "los": Bm("elig2") & (Y["los"] >= 0), "drug": Bm("m_drug") & DR.any(1)}
COR = {"mort": Bm("core_mr"), "readm": Bm("core_mr"), "los": Bm("core_los"), "drug": Bm("core_drug") & DR.any(1)}
if args.core_train:
    TRM = dict(COR); log("ablation: training and validation on the v1 (core) cohort only")
SP = {s: torch.tensor(lab.split.values == s, device=dev) for s in ["train", "val", "test"]}
anyof = lambda Mk: Mk["mort"] | Mk["los"] | Mk["drug"]
nz = lambda m: torch.nonzero(m).squeeze(1)
tr_idx = nz(anyof(TRM) & SP["train"])
EV = {"val": (nz(anyof(TRM) & SP["val"]), TRM), "test_core": (nz(anyof(COR) & SP["test"]), COR),
      "test_all": (nz(anyof(TRM) & SP["test"]), TRM)}
log(f"drug labels {len(vocab)} | train targets {len(tr_idx):,} | " + " | ".join(f"{k} {len(x[0]):,}" for k, x in EV.items()))

# ---------------- model ----------------
net = GNNBaseline(args.encoder, g.canonical_etypes, g.ntypes, d_visit_in=vx.shape[1], n_drug=len(vocab), dropout=args.dropout, use_gap=not args.no_gap).to(dev)
if args.no_gap: log("ablation: day gaps OFF in history attention")
log(f"parameters: {sum(p.numel() for p in net.parameters()):,}")
opt = torch.optim.Adam(net.parameters(), lr=args.lr, weight_decay=args.wd)
shared = net.shared_params(); head_p = {k: list(net.heads[k].parameters()) for k in TASKS}
ema = {k: None for k in TASKS}; start_ep, best, best_ep, step = 1, -1.0, 0, 0
if args.resume and os.path.exists(LAST):
    ck = torch.load(LAST, weights_only=False)
    net.load_state_dict(ck["net"]); opt.load_state_dict(ck["opt"])
    ema, start_ep, best, best_ep, step = ck["ema"], ck["epoch"] + 1, ck["best"], ck["best_ep"], ck["step"]
    log(f"resumed after epoch {ck['epoch']} (best {best:.4f} at epoch {best_ep})")
def temperature(ep): return max(args.temp_floor, args.temp_floor ** (ep / args.temp_epochs))
def save_ck(path, ep):
    torch.save({"net": net.state_dict(), "opt": opt.state_dict(), "ema": ema, "epoch": ep, "best": best,
                "best_ep": best_ep, "step": step, "vocab": vocab, "args": vars(args)}, path)

def task_losses(out, tg, T):
    L = {}
    for k in ["mort", "readm"]:
        y, m = Y[k][tg], TRM[k][tg]
        pos = torch.nonzero(m & (y == 1)).squeeze(1); neg = torch.nonzero(m & (y == 0)).squeeze(1)
        n = min(len(pos), len(neg))
        if n == 0: continue
        sel = torch.cat([pos[torch.randperm(len(pos), device=dev)[:n]], neg[torch.randperm(len(neg), device=dev)[:n]]])
        L[k] = F.cross_entropy(out[k][sel], y[sel])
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
    gsh = norms.max() * sum(ema[k] / (ema[k].norm() + EPS) for k in avail)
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
    net.eval(); o = {k: [] for k in TASKS}
    for i in range(0, len(idx), args.bs):
        out, _ = net(*bat.make(idx[i:i + args.bs]))
        o["mort"].append(out["mort"].softmax(-1)[:, 1]); o["readm"].append(out["readm"].softmax(-1)[:, 1])
        o["los"].append(out["los"].float().softmax(-1)); o["drug"].append(torch.sigmoid(out["drug"] / T))
    net.train(); return {k: torch.cat(x) for k, x in o.items()}

def metrics(idx, pr, Mk):
    r = {}
    for k in ["mort", "readm"]:
        m = Mk[k][idx]; y = Y[k][idx][m].cpu().numpy(); p = pr[k][m].cpu().numpy()
        r[f"{k}_auroc"] = roc_auc_score(y, p); r[f"{k}_aupr"] = average_precision_score(y, p)
    m = Mk["los"][idx]; y = Y["los"][idx][m].cpu().numpy(); p = pr["los"][m].double().cpu().numpy()
    p = p / p.sum(1, keepdims=True)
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
        out, _ = net(*bat.make(tg))
        L = task_losses(out, tg, T); dbmtl_step(L)
        for k, x in L.items(): agg[k] += x.item(); cnt[k] += 1
        step += 1; nb += 1
        if args.max_steps and step >= args.max_steps: break
    dt = time.time() - t0
    log(f"ep {ep:4d} | T {T:.3f} | " + " ".join(f"{k} {agg[k] / max(cnt[k], 1):.4f}" for k in TASKS) + f" | {dt:.0f}s ({dt / nb:.2f}s/step)")
    stop = bool(args.max_steps and step >= args.max_steps)
    if ep % args.eval_every == 0 or ep == args.epochs or stop:
        rv = metrics(EV["val"][0], predict(EV["val"][0], T), EV["val"][1])
        log("   [val] " + fmt(rv)); rec = {"epoch": ep, "step": step, **{f"val/{k}": float(x) for k, x in rv.items()}}
        if rv["mean_auroc"] > best:
            best, best_ep = rv["mean_auroc"], ep; save_ck(BEST, ep); res = {"val": rv}
            for s in ["test_core", "test_all"]:
                idx, Mk = EV[s]; ps = predict(idx, T); res[s] = metrics(idx, ps, Mk)
                np.savez(f"{OUT}/pred_{s}.npz", idx=idx.cpu().numpy(), **{k: x.float().cpu().numpy() for k, x in ps.items()})
                log(f"   [{s}] " + fmt(res[s])); rec.update({f"{s}/{k}": float(x) for k, x in res[s].items()})
            json.dump({"epoch": ep, **res}, open(f"{OUT}/best.json", "w"), indent=1)
            log(f"   *** new best val mean AUROC {best:.4f} (epoch {ep})")
        hist.write(json.dumps(rec) + "\n"); hist.flush(); save_ck(LAST, ep)
        if args.patience and ep - best_ep >= args.patience:
            log(f"early stop: no val improvement for {ep - best_ep} epochs (best epoch {best_ep})"); break
    if stop: break
    if args.time_budget_min and (time.time() - T0) / 60 > args.time_budget_min:
        save_ck(LAST, ep); log(f"time budget reached after epoch {ep}; exiting for resubmission"); sys.exit(3)
open(f"{OUT}/DONE", "w").write(str(best))
log(f"done. best val mean AUROC {best:.4f} at epoch {best_ep}")

# ABLATION PATCH v1

# BATCH2 PATCH v1
