"""MiGHT-EHR v2 model: relation-aware graph transformer (HGT + HAN style) with NPMI-weighted attention,
visit features (TransE + clinical features), and history attention that knows the day gaps."""
import math, torch, torch.nn as nn, torch.nn.functional as F
import dgl.function as fn
from dgl.nn.functional import edge_softmax

def sinusoidal_pe(pos, d):
    i = torch.arange(0, d, 2, device=pos.device, dtype=torch.float32)
    ang = pos.float()[:, None] / torch.pow(10000.0, i / d)[None, :]
    pe = torch.zeros(pos.shape[0], d, device=pos.device)
    pe[:, 0::2], pe[:, 1::2] = torch.sin(ang), torch.cos(ang)
    return pe

class RelAwareLayer(nn.Module):
    def __init__(self, d, H, ntypes, rels, dropout):
        super().__init__()
        self.d, self.H, self.dk = d, H, d // H
        Lin = lambda: nn.ModuleDict({t: nn.Linear(d, d) for t in ntypes})
        self.Q, self.K, self.V, self.A, self.WR = Lin(), Lin(), Lin(), Lin(), Lin()
        eye = torch.eye(self.dk).unsqueeze(0).repeat(H, 1, 1)
        self.M = nn.ParameterDict({r: nn.Parameter(eye.clone()) for r in rels})
        self.Rm = nn.ParameterDict({r: nn.Parameter(eye.clone()) for r in rels})
        self.mu = nn.ParameterDict({r: nn.Parameter(torch.ones(H)) for r in rels})
        self.lam = nn.ParameterDict({r: nn.Parameter(torch.ones(H)) for r in rels})   # NPMI weight strength
        self.WS = nn.ModuleDict({r: nn.Linear(d, d) for r in rels})
        self.u = nn.ParameterDict({t: nn.Parameter(torch.randn(d) * 0.1) for t in ntypes})
        self.omega = nn.ParameterDict({t: nn.Parameter(torch.zeros(1)) for t in ntypes})
        self.LN = nn.ModuleDict({t: nn.LayerNorm(d) for t in ntypes})
        self.drop = nn.Dropout(dropout)

    def forward(self, block, h, w):
        H, dk = self.H, self.dk
        hd = {t: h[t][: block.num_dst_nodes(t)] for t in block.dsttypes if block.num_dst_nodes(t) > 0}
        q = {t: self.Q[t](hd[t]).view(-1, H, dk) for t in hd}
        k = {t: self.K[t](x).view(-1, H, dk) for t, x in h.items() if x.shape[0] > 0}
        v = {t: self.V[t](x).view(-1, H, dk) for t, x in h.items() if x.shape[0] > 0}
        summ, degs, rels = {t: [] for t in hd}, {t: [] for t in hd}, {t: [] for t in hd}
        for (s, r, dt) in block.canonical_etypes:
            sub = block[s, r, dt]
            if sub.num_edges() == 0 or dt not in hd or s not in k:
                continue
            sub.srcdata["k"] = torch.einsum("nhd,hde->nhe", k[s], self.M[r])
            sub.srcdata["v"] = torch.einsum("nhd,hde->nhe", v[s], self.Rm[r])
            sub.dstdata["q"] = q[dt]
            sub.apply_edges(fn.v_dot_u("q", "k", "e"))
            e = sub.edata.pop("e").squeeze(-1) * self.mu[r] / math.sqrt(dk)
            if (s, r, dt) in w:
                e = e + self.lam[r] * w[(s, r, dt)][:, None]
            sub.edata["a"] = edge_softmax(sub, e).unsqueeze(-1)
            sub.update_all(fn.u_mul_e("v", "a", "m"), fn.sum("m", "o"))
            o = sub.dstdata.pop("o").reshape(-1, self.d)
            for key in ("k", "v"): sub.srcdata.pop(key)
            sub.dstdata.pop("q"); sub.edata.pop("a")
            summ[dt].append(self.A[dt](o)); degs[dt].append(sub.in_degrees() > 0); rels[dt].append(r)
        out = {}
        for t in hd:
            if not summ[t]:
                out[t] = hd[t]; continue
            S = torch.stack(summ[t])
            sc = torch.stack([(torch.tanh(self.WS[r](S[i])) * self.u[t]).sum(-1) for i, r in enumerate(rels[t])])
            m = torch.stack(degs[t])
            beta = torch.softmax(sc.masked_fill(~m, float("-inf")), 0).nan_to_num(0.0)
            zhat = (beta.unsqueeze(-1) * S).sum(0)
            eta = torch.sigmoid(self.omega[t])
            new = self.drop(self.LN[t](eta * zhat + (1 - eta) * self.WR[t](hd[t])))
            out[t] = torch.where(m.any(0).unsqueeze(-1), new, hd[t])
        return out

class TemporalAttn(nn.Module):
    """Each target visit attends over all its earlier visits; keys/values know the gap in days."""
    def __init__(self, d, use_gap=True):
        super().__init__()
        self.use_gap = use_gap
        self.WQ, self.WK, self.WV, self.WO, self.WG = (nn.Linear(d, d) for _ in range(5))
        self.LN, self.d = nn.LayerNorm(d), d
    def forward(self, zt, zp, mask, gap):
        if zp.shape[1] == 0:
            return zt
        B, K, d = zp.shape
        zk = zp + self.WG(sinusoidal_pe(gap.reshape(-1), d).view(B, K, d)) if self.use_gap else zp
        s = (self.WQ(zt).unsqueeze(1) * self.WK(zk)).sum(-1) / math.sqrt(d)
        g = torch.softmax(s.masked_fill(~mask, float("-inf")), -1).nan_to_num(0.0)
        ctx = (g.unsqueeze(-1) * self.WV(zk)).sum(1)
        out = self.LN(zt + self.WO(F.relu(ctx)))
        return torch.where(mask.any(1, keepdim=True), out, zt)

class MiGHTv2(nn.Module):
    def __init__(self, canonical_etypes, ntypes, d_visit_in, n_drug, d_in=128, d=128, H=8, L=2, dropout=0.3, use_gap=True):
        super().__init__()
        rels = sorted({e for _, e, _ in canonical_etypes})
        self.d = d
        self.inp = nn.ModuleDict({t: (nn.Sequential(nn.LayerNorm(d_visit_in), nn.Linear(d_visit_in, d))
                                      if t == "visit" else nn.Linear(d_in, d)) for t in ntypes})
        self.layers = nn.ModuleList([RelAwareLayer(d, H, list(ntypes), rels, dropout) for _ in range(L)])
        self.tattn = TemporalAttn(d, use_gap)
        self.heads = nn.ModuleDict({"mort": nn.Linear(d, 2), "readm": nn.Linear(d, 2),
                                    "los": nn.Linear(d, 10), "drug": nn.Linear(d, n_drug)})
    def forward(self, blocks, x, ew, t_vis, tgt_pos, pred_pos, mask, gap):
        h = {t: F.gelu(self.inp[t](x[t])) for t in x}
        h["visit"] = h["visit"] + sinusoidal_pe(t_vis, self.d)
        for layer, blk, w in zip(self.layers, blocks, ew):
            h = layer(blk, h, w)
        z = h["visit"]
        zt = self.tattn(z[tgt_pos], z[pred_pos], mask, gap)
        return {k: head(zt) for k, head in self.heads.items()}, zt
    def shared_params(self):
        return [p for n, p in self.named_parameters() if not n.startswith("heads.")]

# ABLATION PATCH v1
