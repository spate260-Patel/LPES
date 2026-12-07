"""Concept node features for the combined graph: SapBERT [CLS] of each node's text -> one shared PCA-128 (GPU, ~2 min).
Covers diagnosis, procedure, drug (incl. new INSPIRE/HiRID generics), dx_group, px_group, lab states, drug classes.
Writes processed/combined/concept_feats.pt."""
import os, re, json, argparse, numpy as np, torch
from sklearn.decomposition import PCA
from transformers import AutoTokenizer, AutoModel
ap = argparse.ArgumentParser()
ap.add_argument("--model", default="cambridgeltl/SapBERT-from-PubMedBERT-fulltext")
ap.add_argument("--dir", default="combined"); ap.add_argument("--out", default="concept_feats.pt")
args = ap.parse_args()
BASE = os.path.expanduser(os.environ.get("MIGHTEHR_BASE", "~/lpes/mightehr")); D = f"{BASE}/processed/{args.dir}"
C = json.load(open(f"{D}/concepts.json"))["texts"]
clean = lambda t, fb: (re.sub(r"\s+", " ", str(t)).strip() or fb) if t is not None else fb
types = list(C); tx = {t: [clean(x, f"{t} {i}") for i, x in enumerate(C[t])] for t in types}
dev = "cuda" if torch.cuda.is_available() else "cpu"
tok = AutoTokenizer.from_pretrained(args.model); mdl = AutoModel.from_pretrained(args.model).to(dev).eval()
allt = sum((tx[t] for t in types), []); embs = []
with torch.no_grad():
    for i in range(0, len(allt), 256):
        b = tok(allt[i:i + 256], padding=True, truncation=True, max_length=32, return_tensors="pt").to(dev)
        embs.append(mdl(**b).last_hidden_state[:, 0].float().cpu())
E = torch.cat(embs).numpy()
pca = PCA(n_components=128, random_state=612).fit(E)
Z = pca.transform(E).astype(np.float32); Z /= np.linalg.norm(Z, axis=1).mean()
print(f"{args.model}: {E.shape} -> PCA-128, explained variance {pca.explained_variance_ratio_.sum() * 100:.1f}%")
out, o = {"model": args.model, "texts": tx}, 0
for t in types:
    out[t] = torch.tensor(Z[o:o + len(tx[t])]); o += len(tx[t]); print(f"  {t:11s} {len(tx[t]):>5}")
torch.save(out, f"{D}/{args.out}")
Zn = Z / np.linalg.norm(Z, axis=1, keepdims=True)
for q in ["metamizole", "urapidil", "high serum creatinine", "diseases of the circulatory system"]:
    i = next((j for j, t in enumerate(allt) if t.lower() == q), None)
    if i is None: continue
    top = np.argsort(-(Zn @ Zn[i]))[1:7]
    print(f"'{allt[i]}' -> " + " | ".join(allt[j][:30] for j in top))
print("saved", f"{D}/{args.out}")
