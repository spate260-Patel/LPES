"""Step 4b - TransE features for patient/visit nodes (Sec 4.2). Concept features stay frozen.
  --mode faithful : paper. Relations makes, diagnosed, treated, prescribed, next_visit on ALL edges.
  --mode leakfree : visits learn only from their own diagnosed + treated edges (no drugs = no label,
                    no next_visit/makes = no future). Patients = zeros. Untrained visits = zeros.
Output: processed/feats_<mode>.pt"""
import os, time, argparse, torch, dgl, numpy as np
ap = argparse.ArgumentParser(); ap.add_argument("--mode", default="faithful", choices=["faithful", "leakfree"])
ap.add_argument("--epochs", type=int, default=20); args = ap.parse_args()
BASE = os.path.expanduser(os.environ.get("MIGHTEHR_BASE", "~/lpes/mightehr")); P = f"{BASE}/processed"
dev = "cuda"; torch.manual_seed(612); np.random.seed(612)
D, GAMMA, LR, NEG, BS = 128, 0.1, 5e-3, 5, 65536
def log(*a): print(time.strftime("%H:%M:%S"), *a, flush=True)

cf = torch.load(f"{P}/concept_feats.pt", weights_only=False)
g = dgl.load_graphs(f"{P}/graph_{args.mode}.bin")[0][0]
N = {t: g.num_nodes(t) for t in g.ntypes}
if args.mode == "faithful":
    RELS = [("patient", "makes", "visit"), ("visit", "diagnosed", "diagnosis"), ("visit", "treated", "procedure"),
            ("visit", "prescribed", "prescription"), ("visit", "next_visit", "visit")]
    LEARN = ["patient", "visit"]
else:
    RELS = [("visit", "diagnosed", "diagnosis"), ("visit", "treated", "procedure")]
    LEARN = ["visit"]
ORDER = ["patient", "visit", "diagnosis", "procedure", "prescription"]
used = {t for r in RELS for t in (r[0], r[2])}
FIXED = [t for t in ORDER if t in used and t not in LEARN]
TYPES = LEARN + FIXED
off, o = {}, 0
for t in TYPES: off[t] = o; o += N[t]
N_LEARN = sum(N[t] for t in LEARN)
tid = {t: i for i, t in enumerate(TYPES)}

H, R, T, HT, TT = [], [], [], [], []
for ri, (s, e, d) in enumerate(RELS):
    u, w = g.edges(etype=e)
    H.append(u + off[s]); T.append(w + off[d]); R.append(torch.full_like(u, ri))
    HT.append(torch.full_like(u, tid[s])); TT.append(torch.full_like(u, tid[d]))
    log(f"{e:12s} {len(u):>11,} triples")
H, R, T, HT, TT = [torch.cat(x).to(dev) for x in (H, R, T, HT, TT)]
type_off = torch.tensor([off[t] for t in TYPES], device=dev)
type_n = torch.tensor([N[t] for t in TYPES], device=dev)

learn = torch.nn.Parameter(torch.empty(N_LEARN, D, device=dev).uniform_(-6/D**0.5, 6/D**0.5))
with torch.no_grad(): learn.data = torch.nn.functional.normalize(learn.data, dim=1)
fixed = torch.cat([cf[t] for t in FIXED]).to(dev)
rel = torch.nn.Embedding(len(RELS), D).to(dev); torch.nn.init.uniform_(rel.weight, -6/D**0.5, 6/D**0.5)
opt = torch.optim.Adam([learn] + list(rel.parameters()), lr=LR)

def ent(idx):
    out = torch.empty(idx.shape + (D,), device=dev); m = idx < N_LEARN
    out[m] = learn[idx[m]]; out[~m] = fixed[idx[~m] - N_LEARN]; return out
def corrupt(h, t, ht, tt):                       # replace head or tail with a random node of the same type
    h, t, ht, tt = (x.repeat_interleave(NEG) for x in (h, t, ht, tt))
    side = torch.rand(len(h), device=dev) < 0.5; typ = torch.where(side, ht, tt)
    rnd = type_off[typ] + (torch.rand(len(h), device=dev) * type_n[typ]).long()
    return torch.where(side, rnd, h), torch.where(side, t, rnd)
def scores(b):
    hn, tn = corrupt(H[b], T[b], HT[b], TT[b]); rv = rel(R[b])
    pos = (ent(H[b]) + rv - ent(T[b])).norm(dim=1).repeat_interleave(NEG)
    neg = (ent(hn) + rv.repeat_interleave(NEG, 0) - ent(tn)).norm(dim=1)
    return pos, neg

E = len(H)
for ep in range(1, args.epochs + 1):
    perm = torch.randperm(E, device=dev); tot = 0.0
    for i in range(0, E, BS):
        b = perm[i:i+BS]; pos, neg = scores(b)
        loss = torch.relu(pos - neg + GAMMA).mean()
        opt.zero_grad(); loss.backward(); opt.step()
        with torch.no_grad(): learn.data = torch.nn.functional.normalize(learn.data, dim=1)
        tot += loss.item() * len(b)
    log(f"epoch {ep:2d} loss {tot/E:.4f}")

with torch.no_grad():
    for ri, (s, e, d) in enumerate(RELS):
        m = (R == ri).nonzero().squeeze(1); b = m[torch.randperm(len(m), device=dev)[:20000]]
        pos, neg = scores(b)
        log(f"{e:12s} true edge closer than corrupted: {(pos < neg).float().mean()*100:5.1f}%")

L = learn.detach().clone()
touched = torch.zeros(N_LEARN, dtype=torch.bool, device=dev); touched[H[H < N_LEARN]] = True
if args.mode == "leakfree": L[~touched] = 0      # visits with no dx/px: zeros, not random noise
L = L.cpu(); feats = {}
for t in ORDER:
    if t in LEARN: feats[t] = L[off[t]:off[t] + N[t]]
    elif t in cf: feats[t] = cf[t]
    else: feats[t] = torch.zeros(N[t], D)
torch.save(feats, f"{P}/feats_{args.mode}.pt")
log("saved", f"{P}/feats_{args.mode}.pt", {k: tuple(v.shape) for k, v in feats.items()})
