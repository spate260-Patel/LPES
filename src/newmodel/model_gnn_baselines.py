"""Standard GNN baselines for the v2 setup: only the graph layer changes.
Everything else is identical to MiGHTv2 (type-specific input projections, visit time encoding, gap-aware history
attention, task heads, DB-MTL training, same features, cohorts and test visits), so differences isolate the message passing.

encoder   message passing per layer (on the sampled heterogeneous blocks)
gcn       one GraphConv shared by ALL relations (relation-agnostic, mean-normalised), summed over relations
rgcn      one GraphConv PER relation (R-GCN: relation-specific weights), summed over relations
sage      one SAGEConv('mean') shared by all relations, averaged over relations (GraphSAGE)
gat       one GATConv (8 heads) shared by all relations, averaged over relations (GAT)
Each layer: h_dst <- LayerNorm(h_dst + Dropout(GELU(aggregate))) for nodes with incoming edges, unchanged otherwise.
NPMI edge weights are not used (v2 ablation: no measurable effect)."""
import torch, torch.nn as nn, torch.nn.functional as F
import dgl.nn as dglnn
from model_v2 import TemporalAttn, sinusoidal_pe


class BaselineLayer(nn.Module):
    def __init__(self, kind, d, H, ntypes, rels, dropout):
        super().__init__()
        if kind == "rgcn":
            mods = {r: dglnn.GraphConv(d, d, norm="right", allow_zero_in_degree=True) for r in rels}; agg = "sum"
        else:
            if kind == "gcn": shared = dglnn.GraphConv(d, d, norm="right", allow_zero_in_degree=True); agg = "sum"
            elif kind == "sage": shared = dglnn.SAGEConv(d, d, "mean"); agg = "mean"
            elif kind == "gat": shared = dglnn.GATConv(d, d // H, H, feat_drop=0.0, attn_drop=dropout, allow_zero_in_degree=True); agg = "mean"
            else: raise ValueError(kind)
            self.shared = shared; mods = {r: shared for r in rels}
        self.conv = dglnn.HeteroGraphConv(mods, aggregate=agg)
        self.kind = kind
        self.LN = nn.ModuleDict({t: nn.LayerNorm(d) for t in ntypes}); self.drop = nn.Dropout(dropout)

    def forward(self, block, h, w=None):
        hd = {t: h[t][: block.num_dst_nodes(t)] for t in block.dsttypes if block.num_dst_nodes(t) > 0}
        src = {t: x for t, x in h.items() if x.shape[0] > 0}
        agg = self.conv(block, (src, hd))
        out = {}
        for t in hd:
            if t not in agg: out[t] = hd[t]; continue
            a = agg[t].flatten(1) if self.kind == "gat" else agg[t]
            has = torch.zeros(hd[t].shape[0], dtype=torch.bool, device=hd[t].device)
            for (s, r, dt) in block.canonical_etypes:
                if dt == t and block.num_edges((s, r, dt)) > 0: has |= block.in_degrees(etype=(s, r, dt)) > 0
            new = self.LN[t](hd[t] + self.drop(F.gelu(a)))
            out[t] = torch.where(has.unsqueeze(-1), new, hd[t])
        return out


class GNNBaseline(nn.Module):
    def __init__(self, kind, canonical_etypes, ntypes, d_visit_in, n_drug, d_in=128, d=128, H=8, L=2, dropout=0.3, use_gap=True):
        super().__init__()
        rels = sorted({e for _, e, _ in canonical_etypes}); self.d = d
        self.inp = nn.ModuleDict({t: (nn.Sequential(nn.LayerNorm(d_visit_in), nn.Linear(d_visit_in, d))
                                      if t == "visit" else nn.Linear(d_in, d)) for t in ntypes})
        self.layers = nn.ModuleList([BaselineLayer(kind, d, H, list(ntypes), rels, dropout) for _ in range(L)])
        self.tattn = TemporalAttn(d, use_gap)
        self.heads = nn.ModuleDict({"mort": nn.Linear(d, 2), "readm": nn.Linear(d, 2),
                                    "los": nn.Linear(d, 10), "drug": nn.Linear(d, n_drug)})

    def forward(self, blocks, x, ew, t_vis, tgt_pos, pred_pos, mask, gap):
        h = {t: F.gelu(self.inp[t](x[t])) for t in x}
        h["visit"] = h["visit"] + sinusoidal_pe(t_vis, self.d)
        for layer, blk in zip(self.layers, blocks):
            h = layer(blk, h)
        z = h["visit"]
        zt = self.tattn(z[tgt_pos], z[pred_pos], mask, gap)
        return {k: head(zt) for k, head in self.heads.items()}, zt

    def shared_params(self):
        return [p for n, p in self.named_parameters() if not n.startswith("heads.")]
