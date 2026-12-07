"""Loader for combined_graph_v3. This is the interface training code must use (it enforces the task views).

    from graph_loader import GraphV3, TaskBatcher, PatientDisjointBatches
    G   = GraphV3("~/lpes/mightehr/processed/combined_graph_v3", device="cuda")
    tr  = G.targets("mort", "train")
    bat = TaskBatcher(G, tasks=["mort", "readm", "los", "drug"])          # v2 joint training -> union of the 4 views
    for tg in PatientDisjointBatches(G, tr, batch_size=4096, seed=epoch):    # <= 1 target per patient per batch
        blocks, x, ew, t_vis, tgt_pos, pred_pos, mask, gap = bat.make(tg)   # same tuple as v2 data_v2.Batcher.make
    te  = G.targets("mort", "test", primary_only=True)                      # primary independent evaluation set

Leakage rules enforced in make() (GRAPH_DESIGN.md, 'Temporal views'):
  0. a batch holds at most one target per patient (ValueError otherwise). The exclusions below are batch-global; with
     two same-patient targets, the later target's legitimate past (the earlier target's drugs, the out-edges of the
     visits in between) would be hidden, so its inputs would depend on batch composition;
  1. hidden relations of the view are removed for the targets (both directions, e.g. the target's own drugs);
  2. history = earlier visits of the same patient whose discharge <= the target's cutoff; a next_visit edge from a
     predecessor not discharged by the cutoff is removed;
  3. every visit -> concept edge leaving a LATER visit of a target's patient is excluded (no future events through
     shared concept nodes in multi-hop message passing);
  4. masked feature groups are zeroed for the targets; admission-cutoff views also zero 'log_prev_los' when the previous
     admission overlaps the target admission; icu_los_24h drops APACHE edges first recorded after 24 h.
Held-out visits never send into concepts because those edges are not in the graph (built from TRAIN visits only)."""
import os, json
import numpy as np, pandas as pd, torch, dgl


class GraphV3:
    def __init__(self, path, device="cuda", concept_feats="concept_feats.pt"):
        path = os.path.expanduser(path); self.path, self.dev = path, device
        self.g = dgl.load_graphs(f"{path}/graph.bin")[0][0]
        self.visits = pd.read_parquet(f"{path}/visits.parquet"); self.labels = pd.read_parquet(f"{path}/labels.parquet")
        assert (self.visits.vid.values == np.arange(len(self.visits))).all() and (self.labels.vid.values == self.visits.vid.values).all()
        F = torch.load(f"{path}/features.pt", weights_only=False)
        self.feature_names, self.groups = F["names"], F["groups"]
        self.X = torch.cat([F["transe"].float(), F["x"].float()], 1)          # [V, 128 + n_features]
        self.n_transe = F["transe"].shape[1]
        cf = f"{path}/{concept_feats}"
        self.cfeats = torch.load(cf, weights_only=False) if os.path.exists(cf) else None
        tv = json.load(open(f"{path}/task_views.json")); self.views, self.aliases = tv["views"], tv.get("aliases", {})
        self.drug_vocab = json.load(open(f"{path}/drug_vocab.json"))
        self.ds = torch.tensor(self.visits.ds_id.values)
        self.split = self.visits.split.values
        self.patient = torch.tensor(pd.factorize(self.visits.subject)[0])

    def view(self, task):
        return self.views[self.aliases.get(task, task)]

    def targets(self, task, split, datasets=None, primary_only=False):
        """vids eligible for `task` in `split`. primary_only=True drops records not allowed in primary independent
        evaluation (all of MIMIC-III). Never returns excluded_overlap visits unless split == 'excluded_overlap'."""
        v = self.view(task); m = self.labels[v["mask"]].values.astype(bool) & (self.split == split)
        if datasets is not None: m &= self.visits.ds.isin(datasets).values
        if primary_only: m &= self.visits.eval_primary.values.astype(bool)
        return torch.from_numpy(np.nonzero(m)[0])

    def label(self, task):
        v = self.view(task)
        return torch.tensor(pd.to_numeric(self.labels[v["label"]], errors="coerce").fillna(-1).astype(int).values)

    def drug_matrix(self):
        dl = pd.read_parquet(f"{self.path}/drug_labels.parquet"); a2i = {a: i for i, a in enumerate(self.drug_vocab)}
        M = torch.zeros(len(self.visits), len(self.drug_vocab), dtype=torch.bool)
        M[torch.tensor(dl.vid.values), torch.tensor(dl.atc4.map(a2i).values)] = True
        return M

    def feature_columns(self, groups=(), names=()):
        """column indices in self.X of feature groups ('transe' = first 128 columns) and/or single feature names"""
        idx = []
        for gname in groups:
            if gname == "transe": idx += list(range(self.n_transe))
            else: idx += [self.n_transe + self.feature_names.index(n) for n in self.groups[gname]]
        idx += [self.n_transe + self.feature_names.index(n) for n in names]
        return sorted(set(idx))


def PatientDisjointBatches(G, targets, batch_size, shuffle=True, seed=0):
    """Split `targets` into batches of <= batch_size with at most one target per patient. Every target appears exactly
    once; patients with several eligible visits get them in different batches. Deterministic given `seed`."""
    t = targets.cpu().numpy(); n = len(t)
    if n == 0: return []
    rng = np.random.default_rng(seed)
    order = rng.permutation(n) if shuffle else np.arange(n)
    pat = G.patient.numpy()[t[order]]
    by_pat = pd.Series(np.arange(n)).groupby(pat).agg(list)                  # positions (in `order`) per patient
    max_k = int(by_pat.map(len).max())
    B = max(int(np.ceil(n / batch_size)), max_k)
    fill = np.zeros(B, dtype=np.int64); assign = np.empty(n, dtype=np.int64)
    pats = by_pat.index.values[rng.permutation(len(by_pat))] if shuffle else by_pat.index.values
    ptr = 0
    for p in pats:                       # spread each patient's targets over distinct batches, round robin
        used = set()
        for pos in by_pat[p]:
            tries = 0
            while fill[ptr] >= batch_size or ptr in used:
                ptr = (ptr + 1) % B; tries += 1
                if tries > 2 * B:        # all batches full or used: open a new batch
                    fill = np.append(fill, 0); B += 1; ptr = B - 1; break
            assign[pos] = ptr; fill[ptr] += 1; used.add(ptr); ptr = (ptr + 1) % B
    out = [torch.from_numpy(np.sort(t[order][assign == b])) for b in range(B)]
    return [b for b in out if len(b)]


class TaskBatcher:
    def __init__(self, G, tasks, fanout=10, layers=2, max_hist=50):
        assert G.cfeats is not None, "concept_feats.pt missing: run concept_embed_v3.py"
        self.G, dev = G, G.dev; self.dev = dev
        V = [G.view(t) for t in tasks]; self.tasks = tasks
        self.hide = sorted({r for v in V for r in v["hide_target_relations"]})
        cuts = [v["cutoff"] for v in V]                                      # earliest cutoff wins
        def key(c): return (0 if c["base"] == "t_admit" else 1, c["offset_days"])
        self.cutoff = min(cuts, key=key)
        self.mask_cols = torch.tensor(G.feature_columns(sorted({gname for v in V for gname in v["mask_target_feature_groups"]})), dtype=torch.long, device=dev)
        po = sorted({n for v in V for n in v.get("mask_if_prev_overlaps", [])})
        self.prev_cols = torch.tensor(G.feature_columns(names=po), dtype=torch.long, device=dev)
        am = [v["apache_max_hours"] for v in V if "apache_max_hours" in v]; self.apache_max = min(am) if am else None
        self.g = G.g.to(dev)
        self.x = {"visit": G.X.to(dev), **{t: G.cfeats[t].float().to(dev) for t in self.g.ntypes if t != "visit"}}
        nd = self.g.nodes["visit"].data
        self.vidx, self.last = nd["visit_idx"], nd["last_vid"]
        self.tadm, self.tdis = nd["t_admit"].double(), nd["t_disch"].double()       # exact (float64) cutoff arithmetic
        self.patient = G.patient.to(dev)
        prev = (torch.arange(len(self.vidx), device=dev) - 1).clamp(min=0)
        self.prev_overlaps = (self.vidx > 0) & (self.tdis[prev] > self.tadm)
        ah = torch.tensor(G.visits.apache_hours.fillna(np.inf).values, dtype=torch.float32, device=dev) if "apache_hours" in G.visits else None
        self.apache_hours = ah
        self.max_hist = max_hist
        fan = {e: (-1 if d == "visit" else fanout) for (_, e, d) in self.g.canonical_etypes}
        self.sampler = dgl.dataloading.NeighborSampler([fan] * layers)
        self.wtypes = [c for c in self.g.canonical_etypes if "w" in self.g.edges[c].data]
        self.hide_et = [c for c in self.g.canonical_etypes if c[1] in self.hide]
        self.out_et = [c for c in self.g.canonical_etypes if c[0] == "visit" and c[2] != "visit"]     # visit -> concept

    def cut(self, v):
        base = self.tadm if self.cutoff["base"] == "t_admit" else self.tdis
        return base[v] + float(self.cutoff["offset_days"])

    def _future(self, targets):
        """all later visits of the targets' patients"""
        nxt, last = targets + 1, self.last[targets]; n = (last - targets).clamp(min=0)
        if int(n.sum()) == 0: return targets[:0]
        rep = torch.repeat_interleave(nxt, n); off = torch.arange(int(n.sum()), device=self.dev) - torch.repeat_interleave(torch.cumsum(n, 0) - n, n)
        return (rep + off).unique()

    def make(self, targets, debug=False):
        targets = targets.to(self.dev)
        if self.patient[targets].unique().numel() != targets.numel():
            raise ValueError("batch contains several targets of the same patient; build batches with PatientDisjointBatches")
        cut = self.cut(targets)
        k = self.vidx[targets]; K = min(int(k.max()) if len(k) else 0, self.max_hist)
        ar = torch.arange(1, K + 1, device=self.dev); pred = targets[:, None] - ar[None, :]; pc = pred.clamp(min=0)
        mask = (ar[None, :] <= k[:, None]) & (self.tdis[pc] <= cut[:, None])
        seeds = torch.cat([targets, pred[mask]]).unique()
        tgt_pos = torch.searchsorted(seeds, targets); pred_pos = torch.searchsorted(seeds, pc); pred_pos[~mask] = 0
        gap = (self.tadm[targets][:, None] - self.tadm[pc]).clamp(min=0).float(); gap[~mask] = 0
        fut = self._future(targets)
        excl = {}
        for c in self.hide_et:
            excl[c] = self.g.out_edges(targets, form="eid", etype=c) if c[0] == "visit" else self.g.in_edges(targets, form="eid", etype=c)
        for c in self.out_et:
            e = self.g.out_edges(fut, form="eid", etype=c) if len(fut) else torch.empty(0, dtype=torch.int64, device=self.dev)
            excl[c] = torch.cat([excl[c], e]).unique() if c in excl else e
        nv = ("visit", "next_visit", "visit")                    # predecessor not discharged by the cutoff -> no edge
        src, dst, eid = self.g.in_edges(targets, form="all", etype=nv)
        late = self.tdis[src] > self.cut(dst)
        if late.any(): excl[nv] = eid[late]
        if self.apache_max is not None and self.apache_hours is not None:   # APACHE recorded after the cutoff -> hidden
            ae = ("apache_group", "apache_in", "visit")
            s2, d2, e2 = self.g.in_edges(targets, form="all", etype=ae)
            lateA = self.apache_hours[d2] > self.apache_max
            if lateA.any(): excl[ae] = torch.cat([excl.get(ae, e2[:0]), e2[lateA]]).unique()
        inp, _, blocks = self.sampler.sample(self.g, {"visit": seeds}, exclude_eids=excl)
        x = {t: self.x[t][inp[t]] for t in inp}
        rows = torch.isin(inp["visit"], targets).nonzero().squeeze(1)
        if len(self.mask_cols) or len(self.prev_cols):
            xv = x["visit"].clone()
            if len(self.mask_cols): xv[rows[:, None], self.mask_cols[None, :]] = 0.0
            if len(self.prev_cols):
                r2 = rows[self.prev_overlaps[inp["visit"][rows]]]
                if len(r2): xv[r2[:, None], self.prev_cols[None, :]] = 0.0
            x["visit"] = xv
        ew = [{c: self.g.edges[c].data["w"][b.edges[c].data[dgl.EID]] for c in self.wtypes
               if b.num_edges(c) > 0 and dgl.EID in b.edges[c].data} for b in blocks]
        out = (blocks, x, ew, self.tadm[inp["visit"]].float(), tgt_pos, pred_pos, mask, gap)
        if debug: return out, {"inp": inp, "seeds": seeds, "future": fut, "excluded": excl, "history": pred[mask]}
        return out
