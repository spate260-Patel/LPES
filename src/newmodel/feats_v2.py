"""Concept features v2: SapBERT [CLS] embeddings of concept names -> PCA-128 (frozen)."""
import os, re, argparse, numpy as np, pandas as pd, torch
from sklearn.decomposition import PCA
from transformers import AutoTokenizer, AutoModel
ap = argparse.ArgumentParser()
ap.add_argument("--model", default="cambridgeltl/SapBERT-from-PubMedBERT-fulltext")
ap.add_argument("--out", default="concept_feats_v2.pt")
ap.add_argument("--pool", default="cls", choices=["cls", "mean"])
args = ap.parse_args()
BASE = os.path.expanduser(os.environ.get("MIGHTEHR_BASE", "~/lpes/mightehr")); P = f"{BASE}/processed"; P2 = f"{P}/v2"
voc_dx = pd.read_csv(f"{P}/vocab_dx.csv", dtype=str); voc_px = pd.read_csv(f"{P}/vocab_px.csv", dtype=str)
voc_rx = pd.read_csv(f"{P2}/vocab_drug_v2.csv", dtype=str)
def clean(t, fb):
    t = "" if pd.isna(t) else re.sub(r"\s+", " ", str(t)).strip(); return t or fb
tx = {"diagnosis": [clean(t, f"diagnosis {c}") for c, t in zip(voc_dx.dx_ccs, voc_dx.text)],
      "procedure": [clean(t, f"procedure {c}") for c, t in zip(voc_px.px_ccs, voc_px.text)],
      "drug": [clean(t, n) for n, t in zip(voc_rx.name, voc_rx.text)]}
dev = "cuda" if torch.cuda.is_available() else "cpu"
tok = AutoTokenizer.from_pretrained(args.model); mdl = AutoModel.from_pretrained(args.model).to(dev).eval()
allt = sum(tx.values(), []); embs = []
with torch.no_grad():
    for i in range(0, len(allt), 256):
        b = tok(allt[i:i + 256], padding=True, truncation=True, max_length=32, return_tensors="pt").to(dev)
        hs = mdl(**b).last_hidden_state
        if args.pool == "mean":
            am = b["attention_mask"].unsqueeze(-1).float(); embs.append(((hs * am).sum(1) / am.sum(1)).cpu())
        else:
            embs.append(hs[:, 0].cpu())
E = torch.cat(embs).numpy()
pca = PCA(n_components=128, random_state=612).fit(E)
Z = pca.transform(E).astype(np.float32); Z /= np.linalg.norm(Z, axis=1).mean()
print(f"{args.model}: {E.shape} -> PCA explained variance {pca.explained_variance_ratio_.sum() * 100:.1f}%")
out, o = {"texts": tx, "model": args.model}, 0
for t in ["diagnosis", "procedure", "drug"]:
    out[t] = torch.tensor(Z[o:o + len(tx[t])]); o += len(tx[t])
torch.save(out, f"{P2}/{args.out}")
Zn = Z / np.linalg.norm(Z, axis=1, keepdims=True)
for q in ["Other liver diseases", "Diabetes mellitus without complication", "furosemide"]:
    i = next((j for j, t in enumerate(allt) if q.lower() in t.lower()), None)
    if i is None: continue
    top = np.argsort(-(Zn @ Zn[i]))[1:7]
    print(f"'{allt[i]}' -> " + " | ".join(allt[j][:30] for j in top))
print("saved", f"{P2}/{args.out}")

# ABLATION PATCH v1
