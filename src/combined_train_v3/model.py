"""Shared encoder = the v2 relation-aware graph transformer + gap-aware history attention (src/newmodel/model_v2.py,
class MiGHTv2, reused unchanged) with its v2 heads removed; one linear head per task on the 128-d target embedding.
No dataset adapters / mixture-of-experts in the baseline."""
import os, sys, torch, torch.nn as nn
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "newmodel"))
from model_v2 import MiGHTv2


class CombinedModel(nn.Module):
    def __init__(self, g, d_visit_in, tasks, d=128, H=8, L=2, dropout=0.3, use_gap=True):
        super().__init__()
        self.encoder = MiGHTv2(g.canonical_etypes, g.ntypes, d_visit_in=d_visit_in, n_drug=1, d_in=128, d=d, H=H, L=L,
                               dropout=dropout, use_gap=use_gap)
        self.encoder.heads = nn.ModuleDict()                 # v2 heads unused; forward then returns ({}, z)
        self.heads = nn.ModuleDict({t: nn.Linear(d, s["n_out"]) for t, s in tasks.items()})
        # impossible ordinal bins (icu_los_24h has no bin 0) are masked to -inf, so the head keeps the shared 10-bin coding
        self.impossible = {t: [c for c in range(s["n_out"]) if c not in s["classes"]] for t, s in tasks.items() if s["kind"] == "ordinal"}

    def encode(self, batch):
        _, z = self.encoder(*batch)
        return z

    def head(self, t, z):
        o = self.heads[t](z)
        if self.impossible.get(t):
            o = o.clone(); o[:, self.impossible[t]] = float("-inf")
        return o.squeeze(-1) if o.shape[-1] == 1 else o
