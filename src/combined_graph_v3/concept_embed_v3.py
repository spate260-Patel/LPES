"""Stage 3: concept node features = SapBERT [CLS] of each concept's TEXT -> one PCA-128 (fitted on concept texts only).
No patient data enters this stage; which data-derived concepts exist was decided on TRAIN visits in stage 2.
CPU is sufficient (~3-5k short texts, a few minutes); --device cuda is optional.
Writes $V3_OUT/concept_feats.pt  {ntype: FloatTensor[n, 128], 'texts': {...}, 'model': ..., 'pca': {...}}."""
import os, sys, re, argparse, numpy as np, pandas as pd, torch
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config as C
from sklearn.decomposition import PCA
from transformers import AutoTokenizer, AutoModel
ap = argparse.ArgumentParser(); ap.add_argument("--model", default="cambridgeltl/SapBERT-from-PubMedBERT-fulltext")
ap.add_argument("--device", default="cpu"); args = ap.parse_args()
CON = pd.read_parquet(f"{C.OUT}/concepts.parquet")
types = list(dict.fromkeys(CON.ntype))
tx = {t: [re.sub(r"\s+", " ", str(x)).strip() or f"{t} {i}" for i, x in zip(CON[CON.ntype == t]["index"], CON[CON.ntype == t].text)] for t in types}
tok = AutoTokenizer.from_pretrained(args.model); mdl = AutoModel.from_pretrained(args.model).to(args.device).eval()
torch.manual_seed(C.SEED); allt = sum((tx[t] for t in types), []); E = []
with torch.no_grad():
    for i in range(0, len(allt), 256):
        b = tok(allt[i:i + 256], padding=True, truncation=True, max_length=32, return_tensors="pt").to(args.device)
        E.append(mdl(**b).last_hidden_state[:, 0].float().cpu())
E = torch.cat(E).numpy()
pca = PCA(n_components=128, random_state=C.SEED).fit(E); Z = pca.transform(E).astype(np.float32); Z /= np.linalg.norm(Z, axis=1).mean()
out, o = {"texts": tx, "model": args.model, "pca": {"n_texts": len(allt), "explained_variance": float(pca.explained_variance_ratio_.sum()),
                                                     "fitted_on": "concept texts only"}}, 0
for t in types:
    out[t] = torch.tensor(Z[o:o + len(tx[t])]); o += len(tx[t]); C.log(f"{t:16s} {len(tx[t]):>5}")
torch.save(out, f"{C.OUT}/concept_feats.pt")
C.dump({"stage": "concept_embed_v3", "args": vars(args), "code": C.code_version(), **out["pca"]}, f"{C.OUT}/manifest_embed.json")
C.log(f"PCA-128 explained variance {100 * pca.explained_variance_ratio_.sum():.1f}% -> {C.OUT}/concept_feats.pt")
