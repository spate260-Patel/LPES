"""Step 4a - frozen concept features (Sec 4.2).
Bio_ClinicalBERT mean-pooled text embedding (768-d) -> one PCA to 128-d over all concepts.
Output: processed/concept_feats.pt  {diagnosis, procedure, prescription, texts}"""
import os, re, numpy as np, pandas as pd, torch
from sklearn.decomposition import PCA
from transformers import AutoTokenizer, AutoModel

BASE = os.path.expanduser(os.environ.get("MIGHTEHR_BASE", "~/lpes/mightehr")); P = f"{BASE}/processed"
SEED = 612; dev = "cuda" if torch.cuda.is_available() else "cpu"
torch.manual_seed(SEED); np.random.seed(SEED)

voc = {k: pd.read_csv(f"{P}/vocab_{k}.csv", dtype=str) for k in ["dx", "px", "rx"]}
def clean(t, fb):
    t = "" if pd.isna(t) else re.sub(r"\s+", " ", re.sub(r"\*NF\*", "", str(t))).strip()
    return t if t else fb
txt_dx = [clean(t, f"diagnosis category {c}") for c, t in zip(voc["dx"].dx_ccs, voc["dx"].text)]
txt_px = [clean(t, f"procedure category {c}") for c, t in zip(voc["px"].px_ccs, voc["px"].text)]
txt_rx = [clean(t, f"drug {c}") for c, t in zip(voc["rx"].ndc, voc["rx"].text)]
all_txt = txt_dx + txt_px + txt_rx
n_dx, n_px = len(txt_dx), len(txt_px)

tok = AutoTokenizer.from_pretrained("emilyalsentzer/Bio_ClinicalBERT")
bert = AutoModel.from_pretrained("emilyalsentzer/Bio_ClinicalBERT").to(dev).eval()
embs = []
with torch.no_grad():
    for i in range(0, len(all_txt), 256):
        b = tok(all_txt[i:i+256], padding=True, truncation=True, max_length=64, return_tensors="pt").to(dev)
        h = bert(**b).last_hidden_state; m = b["attention_mask"].unsqueeze(-1).float()
        embs.append(((h * m).sum(1) / m.sum(1)).cpu())
E768 = torch.cat(embs).numpy()

pca = PCA(n_components=128, random_state=SEED).fit(E768)
E128 = pca.transform(E768).astype(np.float32)
E128 /= np.linalg.norm(E128, axis=1).mean()                     # mean length 1 (TransE scale)
print(f"BERT {E768.shape} -> PCA explained variance {pca.explained_variance_ratio_.sum()*100:.1f}%")
torch.save({"diagnosis": torch.tensor(E128[:n_dx]), "procedure": torch.tensor(E128[n_dx:n_dx+n_px]),
            "prescription": torch.tensor(E128[n_dx+n_px:]),
            "texts": {"diagnosis": txt_dx, "procedure": txt_px, "prescription": txt_rx}},
           f"{P}/concept_feats.pt")
print("saved", f"{P}/concept_feats.pt")
