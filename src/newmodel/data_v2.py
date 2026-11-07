"""Batch sampler v2: target visits + their history (with day gaps) + 2-hop neighbourhood.
The target visit's own drug links are hidden (they are the drug answers). NPMI weights are passed per block."""
import torch, dgl

class Batcher:
    def __init__(self, g, vx, cfeats, device="cuda", fanout_k=10, L=2, max_hist=50):
        self.g = g.to(device); self.dev = device
        self.x = {"visit": vx.to(device), **{t: cfeats[t].to(device) for t in ("diagnosis", "procedure", "drug")}}
        self.vidx = self.g.nodes["visit"].data["visit_idx"]
        self.tday = self.g.nodes["visit"].data["t_rel_days"]
        self.max_hist = max_hist
        fan = {e: (-1 if d == "visit" else fanout_k) for (_, e, d) in self.g.canonical_etypes}
        self.sampler = dgl.dataloading.NeighborSampler([fan] * L)
        self.wtypes = [c for c in self.g.canonical_etypes if "w" in self.g.edges[c].data]

    def make(self, targets):
        targets = targets.to(self.dev)
        k = self.vidx[targets]
        K = int(k.max()) if len(k) else 0
        if self.max_hist: K = min(K, self.max_hist)
        ar = torch.arange(1, K + 1, device=self.dev)
        pred = targets[:, None] - ar[None, :]                 # visits are stored sorted by patient and time
        mask = ar[None, :] <= k[:, None]
        pc = pred.clamp(min=0)
        seeds = torch.cat([targets, pred[mask]]).unique()
        tgt_pos = torch.searchsorted(seeds, targets)
        pred_pos = torch.searchsorted(seeds, pc); pred_pos[~mask] = 0
        gap = (self.tday[targets][:, None] - self.tday[pc]).clamp(min=0); gap[~mask] = 0
        excl = {("visit", "prescribed", "drug"): self.g.out_edges(targets, form="eid", etype=("visit", "prescribed", "drug")),
                ("drug", "prescribed_in", "visit"): self.g.in_edges(targets, form="eid", etype=("drug", "prescribed_in", "visit"))}
        inp, out, blocks = self.sampler.sample(self.g, {"visit": seeds}, exclude_eids=excl)
        x = {t: self.x[t][inp[t]] for t in inp}
        ew = []
        for b in blocks:
            w = {}
            for c in self.wtypes:
                if b.num_edges(c) > 0 and dgl.EID in b.edges[c].data:
                    w[c] = self.g.edges[c].data["w"][b.edges[c].data[dgl.EID]]
            ew.append(w)
        return blocks, x, ew, self.tday[inp["visit"]], tgt_pos, pred_pos, mask, gap
