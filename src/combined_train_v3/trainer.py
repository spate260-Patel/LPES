"""Core trainer for combined_train_v3 (used by train.py and pilot.py). See TRAINING_ARCHITECTURE.md."""
import os, sys, json, time, math, hashlib, random, platform, subprocess
import numpy as np, pandas as pd, torch, torch.nn.functional as F, dgl
HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.expanduser(os.environ.get("MIGHTEHR_BASE", "~/lpes/mightehr"))
GRAPH_CODE = os.path.join(BASE, "src", "combined_graph_v3")
sys.path.insert(0, GRAPH_CODE); sys.path.insert(0, HERE)
from graph_loader import GraphV3, TaskBatcher                        # validated v3 interface (unchanged)
from tasks import build_tasks, class_weights, EXCLUDED_DATASETS
from data import TrainSampler, eval_batches, group_tasks
from model import CombinedModel
import metrics as M

def log(*a): print(time.strftime("%H:%M:%S"), *a, flush=True)
def sha(path, n=1 << 24):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(n)
            if not b: break
            h.update(b)
    return h.hexdigest()

# ======================================================================================= provenance / startup checks
GRAPH_FILES = ["graph.bin", "visits.parquet", "labels.parquet", "features.pt", "concept_feats.pt", "drug_labels.parquet",
               "drug_vocab.json", "task_views.json", "relations.json", "preprocessing.json"]

def check_graph(gdir):
    """Require VALIDATED + a fully passing report produced by the CURRENT graph code; return provenance record."""
    gdir = os.path.expanduser(gdir)
    for f in ["VALIDATED", "reports/validation.json", "reports/validation.md", "manifest_build.json", "manifest_embed.json"] + GRAPH_FILES:
        if not os.path.exists(f"{gdir}/{f}"): raise RuntimeError(f"graph artifact missing: {gdir}/{f}")
    if os.path.exists(f"{gdir}/STALE") or os.path.exists(f"{gdir}/VALIDATION_FAILED"): raise RuntimeError("graph marked STALE / VALIDATION_FAILED")
    val = json.load(open(f"{gdir}/reports/validation.json"))
    marker = open(f"{gdir}/VALIDATED").read().strip()
    if val["passed"] != val["total"] or marker != f"{val['passed']}/{val['total']}":
        raise RuntimeError(f"validation report {val['passed']}/{val['total']} does not match VALIDATED marker '{marker}'")
    cur = {f: hashlib.sha256(open(os.path.join(GRAPH_CODE, f), "rb").read()).hexdigest()[:16]
           for f in sorted(os.listdir(GRAPH_CODE)) if f.endswith((".py", ".sh"))}
    built = json.load(open(f"{gdir}/manifest_build.json"))["code"]["files_sha256_16"]
    validated = val["code"]["files_sha256_16"]
    for name, rec in [("build", built), ("validation", validated)]:
        diff = sorted(k for k in set(rec) | set(cur) if rec.get(k) != cur.get(k) and k.endswith(".py"))
        if diff: raise RuntimeError(f"graph code changed since {name}: {diff} -> artifacts stale; rebuild + revalidate")
    return {"graph_dir": gdir, "validated": marker, "validation_code": validated,
            "graph_git_commit": val["code"].get("git_commit"), "files_sha256": {f: sha(f"{gdir}/{f}") for f in GRAPH_FILES}}

def environment():
    e = {"host": platform.node(), "python": platform.python_version(), "torch": torch.__version__, "dgl": dgl.__version__,
         "cuda": torch.version.cuda, "slurm_job": os.environ.get("SLURM_JOB_ID"), "gpu": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None}
    try: e["git_commit"] = subprocess.check_output(["git", "-C", BASE, "rev-parse", "HEAD"], text=True).strip()
    except Exception: e["git_commit"] = None
    e["train_code_sha256_16"] = {f: hashlib.sha256(open(os.path.join(HERE, f), "rb").read()).hexdigest()[:16]
                                 for f in sorted(os.listdir(HERE)) if f.endswith((".py", ".sh", ".json"))}
    return e

def set_seed(s):
    random.seed(s); np.random.seed(s); torch.manual_seed(s); torch.cuda.manual_seed_all(s); dgl.seed(s)

def rng_state():
    return {"python": random.getstate(), "numpy": np.random.get_state(), "torch": torch.get_rng_state(),
            "cuda": torch.cuda.get_rng_state_all() if torch.cuda.is_available() else None}

def set_rng_state(s):
    # RNG states must be CPU ByteTensors; torch.load(map_location="cuda") moves them to the GPU
    random.setstate(s["python"]); np.random.set_state(s["numpy"]); torch.set_rng_state(s["torch"].cpu())
    if s["cuda"] is not None and torch.cuda.is_available(): torch.cuda.set_rng_state_all([t.cpu() for t in s["cuda"]])


# ======================================================================================= trainer
class Trainer:
    def __init__(self, cfg, device="cuda", provenance=None):
        self.cfg, self.dev = cfg, device
        self.prov = provenance or check_graph(cfg["graph"])
        set_seed(cfg["seed"])
        G = GraphV3(cfg["graph"], device=device)
        # ---- no test labels in memory: blank every test-split label and mask before anything is derived
        te = (G.visits.split == "test").values
        for c in G.labels.columns:
            if c.startswith("m_"): G.labels.loc[te, c] = False
            elif c.startswith("y_"): G.labels.loc[te, c] = pd.NA
        self.test_blanked = int(te.sum())
        # ---- move shared tensors to the device ONCE (batchers then share them)
        G.g = G.g.to(device); G.X = G.X.to(device); G.cfeats = {k: (v.to(device) if torch.is_tensor(v) else v) for k, v in G.cfeats.items()}
        self.G = G
        self.tasks = build_tasks(G, cfg["tasks"], cfg.get("drug_filter", "valid_who_atc4"))
        self.main = [t for t in cfg["main_tasks"] if t in self.tasks]
        excl = {t: set(cfg.get("exclude_train_datasets", {}).get(t, [])) for t in self.tasks}
        # ---- targets per task x dataset (MIMIC-III and anything excluded_overlap are never targets)
        self.train_t, self.val_t = {}, {}
        for t, s in self.tasks.items():
            self.train_t[t], self.val_t[t] = {}, {}
            for d in s["datasets"]:
                if d in EXCLUDED_DATASETS: continue
                if d not in excl[t]: self.train_t[t][d] = G.targets(s["view"], "train", datasets=[d])
                self.val_t[t][d] = G.targets(s["view"], "val", datasets=[d], primary_only=True)
        # ---- view groups: tasks with identical view specs share a pass; verify against single-task batchers
        self.groups = group_tasks(self.tasks); self.batchers = {}
        for grp in self.groups:
            b = TaskBatcher(G, [self.tasks[t]["view"] for t in grp], fanout=cfg["fanout"], layers=cfg["layers"], max_hist=cfg["max_hist"])
            for t in grp:
                b1 = TaskBatcher(G, [self.tasks[t]["view"]], fanout=cfg["fanout"], layers=cfg["layers"], max_hist=cfg["max_hist"])
                same = (b.hide == b1.hide and b.cutoff == b1.cutoff and torch.equal(b.mask_cols, b1.mask_cols)
                        and torch.equal(b.prev_cols, b1.prev_cols) and b.apache_max == b1.apache_max)
                if not same: raise RuntimeError(f"group {grp}: shared batcher differs from task {t}'s own view")
                del b1
            self.batchers[tuple(grp)] = b
        self.group_of = {t: tuple(g) for g in self.groups for t in g}
        # ---- labels on device
        self.Y = {}
        for t, s in self.tasks.items():
            if s["kind"] != "multilabel":
                self.Y[t] = torch.tensor(pd.to_numeric(G.labels[s["label_col"]], errors="coerce").fillna(-1).astype(int).values, device=device)
        if "drug" in self.tasks:
            dl = pd.read_parquet(f"{G.path}/drug_labels.parquet")
            dl = dl[~te[dl.vid.values]]                                   # never load test drug labels
            a2i = {a: i for i, a in enumerate(self.tasks["drug"]["vocab"])}; dl = dl[dl.atc4.isin(a2i)]
            D = torch.zeros(len(G.visits), len(a2i), dtype=torch.bool)
            D[torch.tensor(dl.vid.values), torch.tensor(dl.atc4.map(a2i).values)] = True
            self.DR = D.to(device)
        # ---- class weights / pos weights from TRAINING labels only
        self.pos_w, self.cls_w, self.cohort = {}, {}, {}
        for t, s in self.tasks.items():
            self.cohort[t] = {d: {"train": int(len(self.train_t[t].get(d, []))), "val": int(len(self.val_t[t][d]))} for d in self.val_t[t]}
            if s["kind"] == "binary":
                for d, v in self.train_t[t].items():
                    y = self.Y[t][v.to(device)]; pos = int((y == 1).sum()); neg = int((y == 0).sum())
                    self.pos_w[(t, d)] = float(min(neg / max(pos, 1), cfg["pos_weight_cap"]))
                    self.cohort[t][d]["train_prevalence"] = pos / max(pos + neg, 1)
            elif s["kind"] == "ordinal":
                ally = torch.cat([self.Y[t][v.to(device)] for v in self.train_t[t].values()]).cpu().numpy() if self.train_t[t] else np.array([])
                w, cnt = class_weights(ally, s["classes"], cfg["class_weight_cap"])
                full = np.zeros(s["n_out"]); full[s["classes"]] = w
                self.cls_w[t] = torch.tensor(full, dtype=torch.float32, device=device)
                self.cohort[t]["train_class_counts"] = {int(c): int(n) for c, n in zip(s["classes"], cnt)}
        # ---- model / optimiser / schedule
        self.model = CombinedModel(G.g, G.X.shape[1], self.tasks, d=cfg["d"], H=cfg["heads"], L=cfg["layers"], dropout=cfg["dropout"]).to(device)
        if cfg.get("init_checkpoint"):
            ck = torch.load(os.path.expanduser(cfg["init_checkpoint"]), map_location=device, weights_only=False)
            missing = self.model.load_state_dict(ck["model"], strict=False); log("init from", cfg["init_checkpoint"], missing)
        enc = [p for n, p in self.model.named_parameters() if n.startswith("encoder.")]
        hd = [p for n, p in self.model.named_parameters() if n.startswith("heads.")]
        if cfg.get("freeze_encoder"):
            for p in enc: p.requires_grad_(False)
        groups = [{"params": hd, "lr": cfg["lr"]}]
        if not cfg.get("freeze_encoder"): groups.append({"params": enc, "lr": cfg["lr"] * cfg.get("encoder_lr_mult", 1.0)})
        self.opt = torch.optim.AdamW(groups, lr=cfg["lr"], weight_decay=cfg["weight_decay"])
        total = cfg["max_epochs"] * cfg["steps_per_epoch"]; wu = cfg["warmup_steps"]; mn = cfg["min_lr_frac"]
        lam = lambda s: (s + 1) / wu if s < wu else mn + (1 - mn) * 0.5 * (1 + math.cos(math.pi * min(1.0, (s - wu) / max(total - wu, 1))))
        self.sched = torch.optim.lr_scheduler.LambdaLR(self.opt, lam)
        self.sampler = TrainSampler(G, {t: self.tasks[t] for t in self.tasks if self.train_t[t]}, self.train_t, cfg["batch_sizes"], cfg["seed"],
                                    alloc_power=cfg.get("alloc_power"))
        self.step, self.epoch, self.best, self.best_task, self.bad_epochs = 0, 0, None, {}, 0
        self.thresholds = {}
        self.extra = {}                    # e.g. selection-policy state (saved in checkpoints)
        self.last_preds = None

    # ----------------------------------------------------------------------------- losses
    def task_loss(self, t, logits, vids):
        s = self.tasks[t]
        if s["kind"] == "binary":
            y = self.Y[t][vids]; assert (y >= 0).all(), f"{t}: unlabelled target in batch"
            pw = torch.tensor([self.pos_w[(t, d)] for d in self.G.visits.ds.values[vids.cpu().numpy()]], device=self.dev)
            l = F.binary_cross_entropy_with_logits(logits, y.float(), reduction="none")
            return (l * torch.where(y == 1, pw, torch.ones_like(pw))).sum() / len(y)          # mean over valid targets
        if s["kind"] == "ordinal":
            y = self.Y[t][vids]; assert (y >= 0).all()
            return F.cross_entropy(logits, y, weight=self.cls_w[t], reduction="sum") / self.cls_w[t][y].sum()
        Y = self.DR[vids].float(); assert Y.any(1).all(), "drug target without labels"
        return F.binary_cross_entropy_with_logits(logits, Y, reduction="sum") / (Y.shape[0] * Y.shape[1])   # mean over examples x classes

    def forward_group(self, grp, union, per, train=True):
        bat = self.batchers[grp]
        batch = bat.make(union.to(self.dev))
        z = self.model.encode(batch)
        out = {}
        for t in grp:
            v = per[t]
            if len(v) == 0: continue                                  # no eligible targets: no loss, no gradient
            pos = torch.searchsorted(union.to(self.dev), v.to(self.dev))
            out[t] = (self.model.head(t, z[pos]), v.to(self.dev))
        return out

    def train_step(self, record=None):
        self.model.train(); self.opt.zero_grad(set_to_none=True); losses = {}; acc = self.cfg.get("accum_steps", 1)
        for a in range(acc):
            for grp, union, per in self.sampler.step():
                if record is not None: record.append((grp, union.clone(), {t: v.clone() for t, v in per.items()}))
                if len(union) == 0: continue
                outs = self.forward_group(grp, union, per)
                tot = 0.0
                for t, (lg, v) in outs.items():
                    l = self.task_loss(t, lg, v); losses.setdefault(t, []).append(float(l.detach()))
                    tot = tot + self.cfg["task_weights"][t] * l / acc
                if torch.is_tensor(tot): tot.backward()
        gn = torch.nn.utils.clip_grad_norm_([p for p in self.model.parameters() if p.requires_grad], self.cfg["grad_clip"])
        self.opt.step(); self.sched.step(); self.step += 1
        return {t: float(np.mean(v)) for t, v in losses.items()}, float(gn)

    # ----------------------------------------------------------------------------- evaluation (validation only)
    @torch.no_grad()
    def predict(self, t, vids, bs):
        self.model.eval(); grp = self.group_of[t]; P, order = [], []
        for b in eval_batches(self.G, vids, bs):
            outs = self.forward_group(grp, b, {u: (b if u == t else b[:0]) for u in grp}, train=False)
            lg, v = outs[t]; order.append(v.cpu())
            s = self.tasks[t]
            P.append((torch.sigmoid(lg) if s["kind"] in ("binary", "multilabel") else torch.softmax(lg.float(), -1)).float().cpu())
        order = torch.cat(order); P = torch.cat(P)
        assert len(order) == len(vids) and torch.equal(order.sort().values, vids.sort().values), f"{t}: eval targets missing/duplicated"
        return order, P

    def evaluate(self, split="val", bs=None, cap=None, select_thresholds=True, keep_preds=False):
        assert split == "val", "the trainer never evaluates test labels"
        bs = bs or self.cfg["eval_batch_size"]; res = {}; preds = {}
        for t, s in self.tasks.items():
            res[t] = {}
            for d, vids in self.val_t[t].items():
                if cap: vids = vids[torch.randperm(len(vids), generator=torch.Generator().manual_seed(0))[:cap]].sort().values
                order, P = self.predict(t, vids, bs); o = order.numpy()
                if keep_preds: preds[f"{t}/{d}"] = (o, P.numpy())
                if s["kind"] == "binary":
                    y = self.Y[t][order.to(self.dev)].cpu().numpy(); p = P.numpy()
                    if select_thresholds: self.thresholds[(t, d)] = M.select_binary_threshold(y, p)
                    res[t][d] = M.binary(y, p, self.thresholds.get((t, d)))
                elif s["kind"] == "ordinal":
                    y = self.Y[t][order.to(self.dev)].cpu().numpy(); res[t][d] = M.ordinal(y, P.numpy(), s["classes"])
                else:
                    Y = self.DR[order.to(self.dev)].cpu().numpy(); p = P.numpy()
                    if select_thresholds: self.thresholds[(t, d)] = M.select_drug_threshold(Y, p)
                    res[t][d] = M.multilabel(Y, p, self.thresholds.get((t, d)))
        score, comp, why = M.selection_score(res, self.tasks, self.main)
        self.last_preds = preds if keep_preds else None
        return res, score, comp, why

    # ----------------------------------------------------------------------------- checkpoints
    def state(self):
        return {"model": self.model.state_dict(), "opt": self.opt.state_dict(), "sched": self.sched.state_dict(),
                "sampler": self.sampler.state(), "rng": rng_state(), "step": self.step, "epoch": self.epoch, "best": self.best,
                "best_task": self.best_task, "bad_epochs": self.bad_epochs, "thresholds": {f"{k[0]}/{k[1]}": v for k, v in self.thresholds.items()},
                "cfg": self.cfg, "provenance": self.prov, "extra": self.extra, "vocab": {t: s.get("vocab") for t, s in self.tasks.items() if s["kind"] == "multilabel"}}

    def save(self, path):
        tmp = path + ".tmp"; torch.save(self.state(), tmp); os.replace(tmp, path)

    def load(self, path, strict_cfg=True):
        # load on CPU: load_state_dict then places model/optimiser tensors on the parameters' device, while optimiser
        # 'step' counters and RNG states stay on the CPU as PyTorch expects
        ck = torch.load(path, map_location="cpu", weights_only=False)
        if strict_cfg:
            diff = {k for k in set(ck["cfg"]) | set(self.cfg) if ck["cfg"].get(k) != self.cfg.get(k) and k not in ("time_budget_min",)}
            if diff: raise RuntimeError(f"config differs from checkpoint: {sorted(diff)}")
        if ck["provenance"]["files_sha256"] != self.prov["files_sha256"]: raise RuntimeError("graph artifacts changed since checkpoint")
        self.model.load_state_dict(ck["model"]); self.opt.load_state_dict(ck["opt"]); self.sched.load_state_dict(ck["sched"])
        self.sampler.load(ck["sampler"]); set_rng_state(ck["rng"])
        self.step, self.epoch, self.best, self.best_task, self.bad_epochs = ck["step"], ck["epoch"], ck["best"], ck["best_task"], ck["bad_epochs"]
        self.thresholds = {tuple(k.split("/")): v for k, v in ck["thresholds"].items()}
        self.extra = ck.get("extra", {})
        return ck
