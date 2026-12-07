"""Train one MiGHT-EHR v2 model on the combined MIMIC-IV + MIMIC-III + INSPIRE + HiRID graph (A100, resumable).

Model = the v2 relation-aware graph transformer (src/newmodel/model_v2.py) over the combined node/relation types,
plus a per-dataset bias on every output head (the datasets have very different base rates: next-admission death
2.5% MIMIC-IV vs 11.8% MIMIC-III vs 1.3% INSPIRE). Everything else is shared.
Training: DB-MTL as v2; each epoch draws training targets dataset-balanced (p_d ~ n_d^alpha, alpha=0.5) so MIMIC-IV
does not drown the smaller datasets. Model selection on VALIDATION only: the mean over datasets of each dataset's
mean AUROC over the tasks it has (HiRID: LoS only). Test sets are reported per dataset and for key subgroups:
  mimic4/test_core (exactly the v1/v2 comparison visits), mimic3/test_carevue (2001-08, cannot overlap MIMIC-IV),
  inspire/test_non-ophthalmology.
Leak rules as v2: target visit's own drug edges hidden, visit->concept edges from train visits only (built in)."""
import os, sys, time, json, argparse, math
import numpy as np, pandas as pd, torch, torch.nn as nn, torch.nn.functional as F, dgl
from sklearn.metrics import roc_auc_score, average_precision_score, f1_score, accuracy_score
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HERE, "..", "newmodel"))
from model_v2 import MiGHTv2, sinusoidal_pe

ap = argparse.ArgumentParser()
for k, t, dv in [("epochs", int, 300), ("lr", float, 5e-4), ("wd", float, 1e-5), ("bs", int, 4096),
                 ("dropout", float, 0.3), ("rho", float, 0.9), ("eval_every", int, 5), ("patience", int, 30),
                 ("max_hist", int, 50), ("fanout", int, 10), ("temp_floor", float, 0.1), ("temp_epochs", int, 100),
                 ("seed", int, 612), ("max_steps", int, 0), ("time_budget_min", float, 0.0), ("alpha", float, 0.5),
                 ("epoch_size", int, 0), ("d", int, 128), ("heads", int, 8), ("layers", int, 2)]:
    ap.add_argument(f"--{k}", type=t, default=dv)
ap.add_argument("--dir", default="combined"); ap.add_argument("--tag", default=""); ap.add_argument("--resume", action="store_true")
ap.add_argument("--train_ds", default="", help="comma list: only these datasets give training targets (default all)")
ap.add_argument("--sel_ds", default="", help="comma list: datasets in the validation selection score (default all)")
ap.add_argument("--no_ds_bias", action="store_true"); ap.add_argument("--no_npmi_w", action="store_true")
ap.add_argument("--drop_rels", default=""); ap.add_argument("--device", default="cuda")
args = ap.parse_args()
def log(*a): print(time.strftime("%H:%M:%S"), *a, flush=True)
torch.manual_seed(args.seed); np.random.seed(args.seed)
dev, EPS, TASKS = args.device, 1e-8, ["mort", "readm", "los", "drug"]
BASE = os.path.expanduser(os.environ.get("MIGHTEHR_BASE", "~/lpes/mightehr")); D = f"{BASE}/processed/{args.dir}"
NAME = "comb" + args.tag; OUT = f"{BASE}/results/{NAME}"; os.makedirs(OUT, exist_ok=True); os.makedirs(f"{BASE}/ckpt", exist_ok=True)
LAST, BEST = f"{BASE}/ckpt/{NAME}_last.pt", f"{BASE}/ckpt/{NAME}_best.pt"
log("args:", vars(args))

# ---------------------------------------------------------------- data
VIS = pd.read_parquet(f"{D}/visits.parquet"); V = len(VIS)
g = dgl.load_graphs(f"{D}/graph.bin")[0][0]
if args.drop_rels:
    drop = set(args.drop_rels.split(",")); g = dgl.edge_type_subgraph(g, [c for c in g.canonical_etypes if c[1] not in drop])
    log("dropped relations", sorted(drop))
vx = torch.load(f"{D}/visit_x.pt", weights_only=False); X = torch.cat([vx["transe"].float(), vx["x"].float()], 1)
cf = torch.load(f"{D}/concept_feats.pt", weights_only=False)
DSN = sorted(VIS.ds.unique(), key=lambda d: VIS.ds_id[VIS.ds == d].iloc[0]); NDS = int(VIS.ds_id.max()) + 1
ds_t = torch.tensor(VIS.ds_id.values, device=dev)

class Batcher:
    """Targets + their history (day gaps) + 2-hop neighbourhood; the targets' own drug edges are hidden."""
    def __init__(self):
        self.g = g.to(dev); self.x = {"visit": X.to(dev), **{t: cf[t].float().to(dev) for t in g.ntypes if t != "visit"}}
        self.vidx = self.g.nodes["visit"].data["visit_idx"]; self.tday = self.g.nodes["visit"].data["t_rel_days"]
        fan = {e: (-1 if d_ == "visit" else args.fanout) for (_, e, d_) in self.g.canonical_etypes}
        self.sampler = dgl.dataloading.NeighborSampler([fan] * args.layers)
        self.wtypes = [] if args.no_npmi_w else [c for c in self.g.canonical_etypes if "w" in self.g.edges[c].data]
        self.hide = [c for c in self.g.canonical_etypes if c[1] in ("prescribed", "prescribed_in")]
    def make(self, targets):
        k = self.vidx[targets]; K = min(int(k.max()) if len(k) else 0, args.max_hist)
        ar = torch.arange(1, K + 1, device=dev); pred = targets[:, None] - ar[None, :]; mask = ar[None, :] <= k[:, None]
        pc = pred.clamp(min=0); seeds = torch.cat([targets, pred[mask]]).unique()
        tgt_pos = torch.searchsorted(seeds, targets); pred_pos = torch.searchsorted(seeds, pc); pred_pos[~mask] = 0
        gap = (self.tday[targets][:, None] - self.tday[pc]).clamp(min=0); gap[~mask] = 0
        excl = {c: (self.g.out_edges(targets, form="eid", etype=c) if c[0] == "visit" else self.g.in_edges(targets, form="eid", etype=c))
                for c in self.hide}
        inp, _, blocks = self.sampler.sample(self.g, {"visit": seeds}, exclude_eids=excl)
        x = {t: self.x[t][inp[t]] for t in inp}
        ew = [{c: self.g.edges[c].data["w"][b.edges[c].data[dgl.EID]] for c in self.wtypes
               if b.num_edges(c) > 0 and dgl.EID in b.edges[c].data} for b in blocks]
        return blocks, x, ew, self.tday[inp["visit"]], tgt_pos, pred_pos, mask, gap

class MiGHTComb(MiGHTv2):
    def __init__(self, *a, n_ds=4, ds_bias=True, **kw):
        super().__init__(*a, **kw)
        self.use_bias = ds_bias
        self.ds_bias = nn.ModuleDict({k: nn.Embedding(n_ds, h.out_features) for k, h in self.heads.items()})
        for e in self.ds_bias.values(): nn.init.zeros_(e.weight)
    def forward(self, ds, *batch):
        out, zt = super().forward(*batch)
        if self.use_bias: out = {k: o + self.ds_bias[k](ds) for k, o in out.items()}
        return out, zt
    def shared_params(self):
        return [p for n, p in self.named_parameters() if not (n.startswith("heads.") or n.startswith("ds_bias."))]

def col(c): return torch.tensor(pd.to_numeric(VIS[c], errors="coerce").fillna(-1).astype(int).values, device=dev)
Y = {"mort": col("y_mort"), "readm": col("y_readm"), "los": col("y_los")}
vocab = json.load(open(f"{D}/drug_vocab.json")); a2i = {a: i for i, a in enumerate(vocab)}
dl = pd.read_parquet(f"{D}/drug_labels.parquet")
DR = torch.zeros(V, len(vocab), dtype=torch.bool, device=dev)
DR[torch.tensor(dl.vid.values, device=dev), torch.tensor(dl.atc4.map(a2i).values, device=dev)] = True
Bm = lambda c: torch.tensor(VIS[c].values.astype(bool), device=dev)
TRM = {"mort": Bm("m_mr"), "readm": Bm("m_mr"), "los": Bm("m_los") & (Y["los"] >= 0), "drug": Bm("m_drug") & DR.any(1)}
COR = {"mort": Bm("core_mr"), "readm": Bm("core_mr"), "los": Bm("core_los") & (Y["los"] >= 0), "drug": Bm("core_drug") & DR.any(1)}
SP = {s: torch.tensor((VIS.split == s).values, device=dev) for s in ["train", "val", "test"]}
DSM = {d: ds_t == k for k, d in enumerate(DSN)}
anyof = lambda Mk: Mk["mort"] | Mk["los"] | Mk["drug"]
nz = lambda m: torch.nonzero(m).squeeze(1)
train_ds = [d for d in (args.train_ds.split(",") if args.train_ds else DSN)]
TR = {d: nz(anyof(TRM) & SP["train"] & DSM[d]) for d in train_ds}
EV = {}
for d in DSN:
    EV[f"{d}/val"] = (nz(anyof(TRM) & SP["val"] & DSM[d]), TRM)
    EV[f"{d}/test"] = (nz(anyof(TRM) & SP["test"] & DSM[d]), TRM)
sub = VIS.subgroup.values
def add_sub(name, d, cond, Mk=TRM):
    m = anyof(Mk) & SP["test"] & DSM[d] & torch.tensor(cond, device=dev)
    if m.any(): EV[f"{d}/test_{name}"] = (nz(m), Mk)
if "mimic4" in DSN: add_sub("core", "mimic4", np.ones(V, bool), COR)
if "mimic3" in DSN: add_sub("carevue", "mimic3", sub == "carevue")
if "inspire" in DSN: add_sub("non-ophthalmology", "inspire", sub == "non-ophthalmology")
EV = {k: v for k, v in EV.items() if len(v[0])}
sel_ds = [d for d in (args.sel_ds.split(",") if args.sel_ds else DSN) if f"{d}/val" in EV]
n_tr = {d: len(x) for d, x in TR.items()}
w = {d: n ** args.alpha for d, n in n_tr.items()}; pz = {d: w[d] / sum(w.values()) for d in w}
EPN = args.epoch_size or sum(n_tr.values())
log("nodes:", {t: g.num_nodes(t) for t in g.ntypes}, "| relations:", len(g.canonical_etypes), "| visit dims:", X.shape[1])
log("train targets:", n_tr, "| per-epoch share:", {d: round(p, 3) for d, p in pz.items()}, "| epoch size:", EPN)
log("eval sets:", {k: len(v[0]) for k, v in EV.items()}, "| selection on:", sel_ds)
bat = Batcher()

# ---------------------------------------------------------------- model
net = MiGHTComb(g.canonical_etypes, g.ntypes, d_visit_in=X.shape[1], n_drug=len(vocab), d_in=128, d=args.d, H=args.heads,
                L=args.layers, dropout=args.dropout, n_ds=NDS, ds_bias=not args.no_ds_bias).to(dev)
log(f"parameters: {sum(p.numel() for p in net.parameters()):,}")
opt = torch.optim.Adam(net.parameters(), lr=args.lr, weight_decay=args.wd)
shared = net.shared_params(); head_p = {k: list(net.heads[k].parameters()) + list(net.ds_bias[k].parameters()) for k in TASKS}
ema = {k: None for k in TASKS}; start_ep, best, best_ep, step = 1, -1.0, 0, 0
if args.resume and os.path.exists(LAST):
    ck = torch.load(LAST, weights_only=False); net.load_state_dict(ck["net"]); opt.load_state_dict(ck["opt"])
    ema, start_ep, best, best_ep, step = ck["ema"], ck["epoch"] + 1, ck["best"], ck["best_ep"], ck["step"]
    log(f"resumed after epoch {ck['epoch']} (best {best:.4f} at epoch {best_ep})")
def temperature(ep): return max(args.temp_floor, args.temp_floor ** (ep / args.temp_epochs))
def save_ck(path, ep):
    torch.save({"net": net.state_dict(), "opt": opt.state_dict(), "ema": ema, "epoch": ep, "best": best, "best_ep": best_ep,
                "step": step, "vocab": vocab, "args": vars(args), "datasets": DSN}, path)

def task_losses(out, tg, T):
    L = {}
    for k in ["mort", "readm"]:
        y, m = Y[k][tg], TRM[k][tg]
        pos = torch.nonzero(m & (y == 1)).squeeze(1); neg = torch.nonzero(m & (y == 0)).squeeze(1); n = min(len(pos), len(neg))
        if n == 0: continue
        sel = torch.cat([pos[torch.randperm(len(pos), device=dev)[:n]], neg[torch.randperm(len(neg), device=dev)[:n]]])
        L[k] = F.cross_entropy(out[k][sel], y[sel])
    m = TRM["los"][tg]
    if m.any(): L["los"] = F.cross_entropy(out["los"][m], Y["los"][tg][m])
    m = TRM["drug"][tg]
    if m.any(): L["drug"] = F.binary_cross_entropy_with_logits(out["drug"][m] / T, DR[tg][m].float())
    return L

def dbmtl_step(L):
    opt.zero_grad(set_to_none=True); ks = list(L.keys())
    for i, k in enumerate(ks):
        grads = torch.autograd.grad(torch.log(L[k] + EPS), shared + head_p[k], retain_graph=i < len(ks) - 1, allow_unused=True)
        gs, gh = grads[:len(shared)], grads[len(shared):]
        flat = torch.cat([(x if x is not None else torch.zeros_like(p)).reshape(-1) for x, p in zip(gs, shared)])
        ema[k] = flat if ema[k] is None else args.rho * ema[k] + (1 - args.rho) * flat
        for p, x in zip(head_p[k], gh): p.grad = x
    avail = [k for k in TASKS if ema[k] is not None]
    norms = torch.stack([ema[k].norm() for k in avail])
    gsh = norms.max() * sum(ema[k] / (ema[k].norm() + EPS) for k in avail); o = 0
    for p in shared:
        n = p.numel(); p.grad = gsh[o:o + n].view_as(p).clone(); o += n
    opt.step()

def sample_auroc(p, y):
    r = p.argsort(1).argsort(1).float() + 1; npos = y.sum(1).float(); nneg = y.shape[1] - npos; ok = (npos > 0) & (nneg > 0)
    return ((r * y).sum(1) - npos * (npos + 1) / 2)[ok].div(npos[ok] * nneg[ok]).mean().item()
def sample_ap(p, y):
    o = p.argsort(1, descending=True); ys = y.gather(1, o).float()
    prec = ys.cumsum(1) / torch.arange(1, y.shape[1] + 1, device=p.device)
    return ((prec * ys).sum(1) / ys.sum(1).clamp(min=1))[y.sum(1) > 0].mean().item()

@torch.no_grad()
def predict(idx, T):
    net.eval(); o = {k: [] for k in TASKS}
    for i in range(0, len(idx), args.bs):
        tg = idx[i:i + args.bs]; out, _ = net(ds_t[tg], *bat.make(tg))
        o["mort"].append(out["mort"].softmax(-1)[:, 1]); o["readm"].append(out["readm"].softmax(-1)[:, 1])
        o["los"].append(out["los"].float().softmax(-1)); o["drug"].append(torch.sigmoid(out["drug"] / T))
    net.train(); return {k: torch.cat(x) for k, x in o.items()}

def metrics(idx, pr, Mk):
    r = {}
    for k in ["mort", "readm"]:
        m = Mk[k][idx]; y = Y[k][idx][m].cpu().numpy(); p = pr[k][m].cpu().numpy()
        if len(np.unique(y)) == 2:
            r[f"{k}_auroc"] = roc_auc_score(y, p); r[f"{k}_aupr"] = average_precision_score(y, p); r[f"{k}_n"] = int(len(y))
    m = Mk["los"][idx]
    if m.sum() > 1:
        y = Y["los"][idx][m].cpu().numpy(); p = pr["los"][m].double().cpu().numpy(); cls = np.unique(y)
        if len(cls) >= 2:
            r["los_acc"] = accuracy_score(y, p.argmax(1)); r["los_f1"] = f1_score(y, p.argmax(1), average="weighted")
            q = p[:, cls]; q = q / q.sum(1, keepdims=True)
            r["los_auroc"] = roc_auc_score(y, q[:, 1] if len(cls) == 2 else q, multi_class="ovo", average="macro", labels=cls)
            r["los_n"] = int(len(y))
    m = Mk["drug"][idx]
    if m.any():
        yt, pt = DR[idx][m], pr["drug"][m]; r["drug_auroc"], r["drug_aupr"] = sample_auroc(pt, yt), sample_ap(pt, yt); r["drug_n"] = int(m.sum())
    au = [r[f"{k}_auroc"] for k in TASKS if f"{k}_auroc" in r]
    r["mean_auroc"] = float(np.mean(au)) if au else float("nan"); r["n_tasks"] = len(au)
    return r
fmt = lambda r: " ".join(f"{k}={v:.4f}" for k, v in r.items() if isinstance(v, float) and not k.endswith("_n"))

# ---------------------------------------------------------------- train
hist = open(f"{OUT}/history.jsonl", "a"); T0 = time.time(); gen = torch.Generator(device="cpu").manual_seed(args.seed)
for ep in range(start_ep, args.epochs + 1):
    T = temperature(ep); gen.manual_seed(args.seed * 1000 + ep)
    draw = []
    for d, idx in TR.items():
        n = int(round(EPN * pz[d]))
        sel = torch.randperm(len(idx), generator=gen)[:n] if n <= len(idx) else torch.randint(len(idx), (n,), generator=gen)
        draw.append(idx[sel.to(dev)])
    perm = torch.cat(draw); perm = perm[torch.randperm(len(perm), generator=gen).to(dev)]
    t0, agg, cnt, nb = time.time(), {k: 0.0 for k in TASKS}, {k: 0 for k in TASKS}, 0
    for i in range(0, len(perm), args.bs):
        tg = perm[i:i + args.bs]; out, _ = net(ds_t[tg], *bat.make(tg))
        L = task_losses(out, tg, T); dbmtl_step(L)
        for k, x in L.items(): agg[k] += x.item(); cnt[k] += 1
        step += 1; nb += 1
        if args.max_steps and step >= args.max_steps: break
    dt = time.time() - t0
    log(f"ep {ep:4d} | T {T:.3f} | " + " ".join(f"{k} {agg[k] / max(cnt[k], 1):.4f}" for k in TASKS) + f" | {dt:.0f}s ({dt / nb:.2f}s/step)")
    stop = bool(args.max_steps and step >= args.max_steps)
    if ep % args.eval_every == 0 or ep == args.epochs or stop:
        rec = {"epoch": ep, "step": step}; vals = {}
        for d in DSN:
            if f"{d}/val" not in EV: continue
            idx, Mk = EV[f"{d}/val"]; vals[d] = metrics(idx, predict(idx, T), Mk)
            log(f"   [{d}/val] " + fmt(vals[d])); rec.update({f"{d}/val/{k}": float(x) for k, x in vals[d].items()})
        score = float(np.mean([vals[d]["mean_auroc"] for d in sel_ds])); rec["val_score"] = score
        log(f"   val score (mean over {sel_ds}) = {score:.4f}")
        if score > best:
            best, best_ep = score, ep; save_ck(BEST, ep); res = {"val": vals, "val_score": score}
            for s, (idx, Mk) in EV.items():
                if s.endswith("/val"): continue
                ps = predict(idx, T); res[s] = metrics(idx, ps, Mk)
                np.savez(f"{OUT}/pred_{s.replace('/', '__')}.npz", idx=idx.cpu().numpy(), **{k: x.float().cpu().numpy() for k, x in ps.items()})
                log(f"   [{s}] " + fmt(res[s])); rec.update({f"{s}/{k}": float(x) for k, x in res[s].items()})
            json.dump({"epoch": ep, **res}, open(f"{OUT}/best.json", "w"), indent=1)
            log(f"   *** new best val score {best:.4f} (epoch {ep})")
        hist.write(json.dumps(rec) + "\n"); hist.flush(); save_ck(LAST, ep)
        if args.patience and ep - best_ep >= args.patience:
            log(f"early stop: no val improvement for {ep - best_ep} epochs (best epoch {best_ep})"); break
    if stop: break
    if args.time_budget_min and (time.time() - T0) / 60 > args.time_budget_min:
        save_ck(LAST, ep); log(f"time budget reached after epoch {ep}; exiting for resubmission"); sys.exit(3)
open(f"{OUT}/DONE", "w").write(str(best))
log(f"done. best val score {best:.4f} at epoch {best_ep}")
