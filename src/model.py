import math, torch, torch.nn as nn, torch.nn.functional as F
import dgl.function as fn
from dgl.nn.functional import edge_softmax

NTYPES = ["patient", "visit", "diagnosis", "procedure", "prescription"]

def sinusoidal_pe(pos, d):
    """Eq 6. pos: (N,) float position (paper: 1e4 * t_global)."""
    i = torch.arange(0, d, 2, device=pos.device, dtype=torch.float32)
    ang = pos[:, None] / torch.pow(10000.0, i / d)[None, :]
    pe = torch.zeros(pos.shape[0], d, device=pos.device)
    pe[:, 0::2], pe[:, 1::2] = torch.sin(ang), torch.cos(ang)
    return pe

class RelAwareLayer(nn.Module):
    """Eqs 7-11: intra-relation attention -> inter-relation attention -> gated residual."""
    def __init__(self, d, H, ntypes, rels, dropout):
        super().__init__()
        self.d, self.H, self.dk = d, H, d // H
        L = lambda: nn.ModuleDict({t: nn.Linear(d, d) for t in ntypes})
        self.Q, self.K, self.V, self.A, self.WR = L(), L(), L(), L(), L()
        eye = torch.eye(self.dk).unsqueeze(0).repeat(H, 1, 1)
        self.M  = nn.ParameterDict({r: nn.Parameter(eye.clone()) for r in rels})   # key transform
        self.Rm = nn.ParameterDict({r: nn.Parameter(eye.clone()) for r in rels})   # message transform
        self.mu = nn.ParameterDict({r: nn.Parameter(torch.ones(H)) for r in rels}) # relation prior
        self.WS = nn.ModuleDict({r: nn.Linear(d, d) for r in rels})                # Eq 10 scoring
        self.u  = nn.ParameterDict({t: nn.Parameter(torch.randn(d) * 0.1) for t in ntypes})
        self.omega = nn.ParameterDict({t: nn.Parameter(torch.zeros(1)) for t in ntypes})
        self.LN = nn.ModuleDict({t: nn.LayerNorm(d) for t in ntypes})
        self.drop = nn.Dropout(dropout)

    def forward(self, block, h):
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
            sub.apply_edges(fn.v_dot_u("q", "k", "e"))                       # <q_i, M k_j>
            e = sub.edata.pop("e").squeeze(-1) * self.mu[r] / math.sqrt(dk)  # (E, H)
            sub.edata["a"] = edge_softmax(sub, e).unsqueeze(-1)              # softmax within relation
            sub.update_all(fn.u_mul_e("v", "a", "m"), fn.sum("m", "o"))
            o = sub.dstdata.pop("o").reshape(-1, self.d)
            for key in ("k", "v"): sub.srcdata.pop(key)
            sub.dstdata.pop("q"); sub.edata.pop("a")
            summ[dt].append(self.A[dt](o))                                   # Eq 9
            degs[dt].append(sub.in_degrees() > 0)
            rels[dt].append(r)
        out = {}
        for t in hd:
            if not summ[t]:
                out[t] = hd[t]; continue
            S = torch.stack(summ[t])                                         # (R, N, d)
            sc = torch.stack([(torch.tanh(self.WS[r](S[i])) * self.u[t]).sum(-1)
                              for i, r in enumerate(rels[t])])               # (R, N)
            m = torch.stack(degs[t])
            beta = torch.softmax(sc.masked_fill(~m, float("-inf")), 0).nan_to_num(0.0)
            zhat = (beta.unsqueeze(-1) * S).sum(0)                           # Eq 10
            eta = torch.sigmoid(self.omega[t])
            new = self.drop(self.LN[t](eta * zhat + (1 - eta) * self.WR[t](hd[t])))  # Eq 11
            out[t] = torch.where(m.any(0).unsqueeze(-1), new, hd[t])         # no relations -> keep
        return out

class TemporalAttn(nn.Module):
    """Eq 12: causal attention of each visit over all its earlier visits."""
    def __init__(self, d):
        super().__init__()
        self.WQ, self.WK, self.WV, self.WO = (nn.Linear(d, d) for _ in range(4))
        self.LN, self.d = nn.LayerNorm(d), d
    def forward(self, zt, zp, mask):            # zt (B,d)  zp (B,K,d)  mask (B,K)
        if zp.shape[1] == 0:
            return zt
        s = (self.WQ(zt).unsqueeze(1) * self.WK(zp)).sum(-1) / math.sqrt(self.d)
        g = torch.softmax(s.masked_fill(~mask, float("-inf")), -1).nan_to_num(0.0)
        ctx = (g.unsqueeze(-1) * self.WV(zp)).sum(1)
        out = self.LN(zt + self.WO(F.relu(ctx)))
        return torch.where(mask.any(1, keepdim=True), out, zt)   # first admission -> unchanged

class MiGHTEHR(nn.Module):
    def __init__(self, canonical_etypes, n_drug, d_in=128, d=128, H=8, L=2, dropout=0.3,
                 time_scale=1e4):
        super().__init__()
        rels = sorted({e for _, e, _ in canonical_etypes})
        self.d, self.time_scale = d, time_scale
        self.inp = nn.ModuleDict({t: nn.Linear(d_in, d) for t in NTYPES})
        self.layers = nn.ModuleList([RelAwareLayer(d, H, NTYPES, rels, dropout) for _ in range(L)])
        self.tattn = TemporalAttn(d)
        self.heads = nn.ModuleDict({"mort": nn.Linear(d, 2), "readm": nn.Linear(d, 2),
                                    "los": nn.Linear(d, 10), "drug": nn.Linear(d, n_drug)})

    def encode(self, blocks, x, t_vis):
        h = {t: F.gelu(self.inp[t](x[t])) for t in x}                        # Eq 5
        if "visit" in h:
            h["visit"] = h["visit"] + sinusoidal_pe(t_vis * self.time_scale, self.d)  # Eq 6
        for layer, blk in zip(self.layers, blocks):
            h = layer(blk, h)
        return h["visit"]                       # encoder output for the seed visits

    def forward(self, blocks, x, t_vis, tgt_pos, pred_pos, pred_mask):
        z = self.encode(blocks, x, t_vis)
        zt = self.tattn(z[tgt_pos], z[pred_pos], pred_mask)
        return {k: head(zt) for k, head in self.heads.items()}, zt

    def shared_params(self):                    # encoder theta (for DB-MTL)
        return [p for n, p in self.named_parameters() if not n.startswith("heads.")]
