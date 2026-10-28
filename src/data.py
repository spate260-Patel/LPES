import torch, dgl

def default_fanouts(g, k=10):
    return {e: (-1 if d == "visit" else k) for (_, e, d) in g.canonical_etypes}

class Batcher:
    def __init__(self, g, feats, device="cuda", fanout_k=10, L=2, time_key="t_global",
                 max_hist=None, drop_etypes=(), exclude_target_drugs=False):
        if drop_etypes:
            g = dgl.edge_type_subgraph(g, [e for e in g.canonical_etypes if e[1] not in drop_etypes])
        self.g = g.to(device)
        self.dev = device
        self.feats = {t: feats[t].to(device) for t in self.g.ntypes}
        self.vidx = self.g.nodes["visit"].data["visit_idx"]
        self.tvis = self.g.nodes["visit"].data[time_key]
        self.max_hist = max_hist
        self.excl = exclude_target_drugs
        self.sampler = dgl.dataloading.NeighborSampler([default_fanouts(self.g, fanout_k)] * L)

    def make(self, targets):
        targets = targets.to(self.dev)
        k = self.vidx[targets]
        K = int(k.max()) if len(k) else 0
        if self.max_hist:
            K = min(K, self.max_hist)
        ar = torch.arange(1, K + 1, device=self.dev)
        pred = targets[:, None] - ar[None, :]
        mask = ar[None, :] <= k[:, None]
        seeds = torch.cat([targets, pred[mask]]).unique()
        tgt_pos = torch.searchsorted(seeds, targets)
        pred_pos = torch.searchsorted(seeds, pred.clamp(min=0))
        pred_pos[~mask] = 0
        excl = None
        if self.excl:   # leak #1: hide the target visit's own prescriptions
            excl = {("visit", "prescribed", "prescription"):
                        self.g.out_edges(targets, form="eid", etype="prescribed"),
                    ("prescription", "prescribed_in", "visit"):
                        self.g.in_edges(targets, form="eid", etype="prescribed_in")}
        inp, out, blocks = self.sampler.sample(self.g, {"visit": seeds}, exclude_eids=excl)
        x = {t: self.feats[t][inp[t]] for t in inp}
        return blocks, x, self.tvis[inp["visit"]], tgt_pos, pred_pos, mask
