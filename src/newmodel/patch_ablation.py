"""Adds ablation switches to the v2 code (run once, from src/newmodel). Safe to re-run.
New train_v2.py flags (each turns OFF one v2 change):
  --no_labs        drop the 16 labs + missing flags + abnormal fraction + no-labs flag
  --no_clinical    drop all 63 clinical visit features (TransE only, like v1)
  --core_train     train/validate only on the v1 cohort (no bigger cohort)
  --cfeats FILE    concept features file (e.g. ClinicalBERT instead of SapBERT)
  --no_npmi_w      ignore NPMI strength in attention
  --no_gap         history attention ignores the day gaps
  --drop_rels R,.. remove relations from the graph (e.g. primary_in)
feats_v2.py gets --out FILE and --pool cls|mean."""
import os, shutil, sys

def patch(path, edits, marker):
    s = open(path).read()
    if marker in s:
        print(f"{path}: already patched"); return
    for old, new in edits:
        if s.count(old) != 1:
            sys.exit(f"ERROR {path}: expected exactly one match for:\n{old}\n(found {s.count(old)}). Nothing was changed.")
    shutil.copy(path, path + ".bak")
    for old, new in edits:
        s = s.replace(old, new)
    open(path, "w").write(s + f"\n# {marker}\n")
    print(f"{path}: patched (backup {path}.bak)")

M = "ABLATION PATCH v1"
tr, mo, fe = "train_v2.py", "model_v2.py", "feats_v2.py"
for p in (tr, mo, fe):
    assert os.path.exists(p), f"run this from src/newmodel ({p} not found)"

patch(mo, [
    ('    def __init__(self, d):\n        super().__init__()\n        self.WQ, self.WK, self.WV, self.WO, self.WG = (nn.Linear(d, d) for _ in range(5))',
     '    def __init__(self, d, use_gap=True):\n        super().__init__()\n        self.use_gap = use_gap\n        self.WQ, self.WK, self.WV, self.WO, self.WG = (nn.Linear(d, d) for _ in range(5))'),
    ('        zk = zp + self.WG(sinusoidal_pe(gap.reshape(-1), d).view(B, K, d))',
     '        zk = zp + self.WG(sinusoidal_pe(gap.reshape(-1), d).view(B, K, d)) if self.use_gap else zp'),
    ('d_in=128, d=128, H=8, L=2, dropout=0.3):',
     'd_in=128, d=128, H=8, L=2, dropout=0.3, use_gap=True):'),
    ('        self.tattn = TemporalAttn(d)\n',
     '        self.tattn = TemporalAttn(d, use_gap)\n'),
], M)

patch(fe, [
    ('ap.add_argument("--model", default="cambridgeltl/SapBERT-from-PubMedBERT-fulltext")\n',
     'ap.add_argument("--model", default="cambridgeltl/SapBERT-from-PubMedBERT-fulltext")\n'
     'ap.add_argument("--out", default="concept_feats_v2.pt")\n'
     'ap.add_argument("--pool", default="cls", choices=["cls", "mean"])\n'),
    ('        embs.append(mdl(**b).last_hidden_state[:, 0].cpu())\n',
     '        hs = mdl(**b).last_hidden_state\n'
     '        if args.pool == "mean":\n'
     '            am = b["attention_mask"].unsqueeze(-1).float(); embs.append(((hs * am).sum(1) / am.sum(1)).cpu())\n'
     '        else:\n'
     '            embs.append(hs[:, 0].cpu())\n'),
    ('torch.save(out, f"{P2}/concept_feats_v2.pt")', 'torch.save(out, f"{P2}/{args.out}")'),
    ('print("saved", f"{P2}/concept_feats_v2.pt")', 'print("saved", f"{P2}/{args.out}")'),
], M)

patch(tr, [
    ('ap.add_argument("--tag", default=""); ap.add_argument("--resume", action="store_true")\n',
     'ap.add_argument("--tag", default=""); ap.add_argument("--resume", action="store_true")\n'
     'for f in ["no_labs", "no_clinical", "core_train", "no_npmi_w", "no_gap"]:\n'
     '    ap.add_argument(f"--{f}", action="store_true")\n'
     'ap.add_argument("--cfeats", default="concept_feats_v2.pt"); ap.add_argument("--drop_rels", default="")\n'),
    ('g = dgl.load_graphs(f"{P2}/graph_v2.bin")[0][0]\n',
     'g = dgl.load_graphs(f"{P2}/graph_v2.bin")[0][0]\n'
     'if args.drop_rels:\n'
     '    _drop = set(args.drop_rels.split(","))\n'
     '    g = dgl.edge_type_subgraph(g, [c for c in g.canonical_etypes if c[1] not in _drop])\n'
     '    log("ablation: dropped relations", sorted(_drop), "->", len(g.canonical_etypes), "relations left")\n'),
    ('vx = torch.cat([tre.float(), vf["x"].float()], 1)\n',
     '_names = list(vf["names"])\n'
     'if args.no_clinical: _keep = []\n'
     'elif args.no_labs: _keep = [i for i, n in enumerate(_names) if not (n.startswith("lab_") or n == "no_labs")]\n'
     'else: _keep = list(range(len(_names)))\n'
     'vx = torch.cat([tre.float(), vf["x"].float()[:, _keep]], 1)\n'
     'log(f"ablation: visit features kept {len(_keep)} of {len(_names)} clinical columns")\n'),
    ('cf = torch.load(f"{P2}/concept_feats_v2.pt", weights_only=False)\n',
     'cf = torch.load(f"{P2}/{args.cfeats}", weights_only=False)\n'
     'log("ablation: concept features from", args.cfeats, "|", cf.get("model", "?"))\n'),
    ('bat = Batcher(g, vx, cf, device=dev, fanout_k=args.fanout, max_hist=args.max_hist)\n',
     'bat = Batcher(g, vx, cf, device=dev, fanout_k=args.fanout, max_hist=args.max_hist)\n'
     'if args.no_npmi_w:\n'
     '    bat.wtypes = []; log("ablation: NPMI weights OFF")\n'),
    ('SP = {s: torch.tensor(lab.split.values == s, device=dev) for s in ["train", "val", "test"]}\n',
     'if args.core_train:\n'
     '    TRM = dict(COR); log("ablation: training and validation on the v1 (core) cohort only")\n'
     'SP = {s: torch.tensor(lab.split.values == s, device=dev) for s in ["train", "val", "test"]}\n'),
    ('n_drug=len(vocab), dropout=args.dropout).to(dev)',
     'n_drug=len(vocab), dropout=args.dropout, use_gap=not args.no_gap).to(dev)\n'
     'if args.no_gap: log("ablation: day gaps OFF in history attention")'),
], M)
print("done")
