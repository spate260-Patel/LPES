"""Joint MIMIC-IV + MIMIC-III (CareVue-only patients) graph for V3, in the exact V2 file layout so train_v3.py runs on it.
Overlap rule (conservative): MIMIC-III MetaVision years (2008-2012) come from the same hospital and years as MIMIC-IV and
identifiers cannot be linked, so a MetaVision admission may also be a MIMIC-IV admission. Only MIMIC-III patients whose
ICU stays are ALL CareVue (2001-2008, before MIMIC-IV starts) are added; MetaVision / mixed / no-ICU patients are left out
of the joint graph entirely (training AND evaluation).
MIMIC-III visits are mapped into MIMIC-IV space by the repo's src/external/build_external.py (MIMIC-IV vocabularies,
MIMIC-IV train lab scaling, TransE fold-in). They are appended like V2's own visits: concept -> visit edges for all,
visit -> concept edges for MIMIC-III TRAIN visits only, next_visit within each patient; NPMI co-occurrence edges and
weights stay those of MIMIC-IV train (not recomputed). Labels, masks and the patient-level split of the MIMIC-III visits
are taken from the MIMIC-III-only preparation (same test patients as the MIMIC-III-only experiment).
  MIGHTEHR_BASE=<mimic4 base> python build_joint.py   -> <joint base> and <V3_ROOT>/processed/joint/"""
import os, json, numpy as np, pandas as pd, torch, dgl
U = os.environ["USER"]; B4 = f"/scratch/{U}/lpes/mightehr"; B3 = f"/scratch/{U}/lpes/mightehr_m3"; BJ = f"/scratch/{U}/lpes/mightehr_joint"
XR = f"{B4}/experiments/readmission_v3"; P4, P42 = f"{B4}/processed", f"{B4}/processed/v2"; EXT = f"{B4}/external/mimic3"
OUT2 = f"{BJ}/processed/v2"; OUT3 = f"{XR}/processed/joint"
for d in (OUT2, OUT3): os.makedirs(d, exist_ok=True)
if not os.path.exists(f"{BJ}/src"): os.symlink(f"{B4}/src", f"{BJ}/src")
S = {}
# ---------------- MIMIC-IV parts ----------------
g = dgl.load_graphs(f"{P42}/graph_v2.bin")[0][0]; V4 = g.num_nodes("visit")
L4 = pd.read_parquet(f"{XR}/processed/mimic4/labels_v3.parquet"); assert len(L4) == V4
vf4 = torch.load(f"{P42}/visit_feats_v2.pt", weights_only=False); tre4 = torch.load(f"{P4}/feats_leakfree.pt", weights_only=False)["visit"].float()
h4 = torch.load(f"{XR}/processed/mimic4/hist_feats.pt", weights_only=False); d4 = torch.load(f"{XR}/processed/mimic4/disch_feats.pt", weights_only=False)
# ---------------- MIMIC-III parts (CareVue-only patients) ----------------
ev = pd.read_parquet(f"{EXT}/visits.parquet"); ef = torch.load(f"{EXT}/feats.pt", weights_only=False)
assert ef["names"] == vf4["names"], "external feature order differs from V2"
L3 = pd.read_parquet(f"{XR}/processed/mimic3/labels_v3.parquet")
h3 = torch.load(f"{XR}/processed/mimic3/hist_feats.pt", weights_only=False); d3 = torch.load(f"{XR}/processed/mimic3/disch_feats.pt", weights_only=False)
assert h3["names"] == h4["names"] and d3["names"] == d4["names"]
assert set(ev.hadm_id) == set(L3.hadm_id), "external and MIMIC-III-only visit sets differ"
pos3 = pd.Series(np.arange(len(L3)), index=L3.hadm_id.values)
keep = (ev.era == "carevue").values
S["mimic3_patients_by_era"] = ev.groupby("era").subject_id.nunique().to_dict()
ev = ev[keep].reset_index(drop=True); X3 = ef["x"][torch.from_numpy(keep)]; T3 = ef["transe"][torch.from_numpy(keep)].float()
r3 = pos3[ev.hadm_id].values; L3k = L3.iloc[r3].reset_index(drop=True)
assert (L3k.subject_id.values == ev.subject_id.values).all()
# history order must be the same: external visits sorted by patient and time; recompute visit_idx inside the kept set
ev["visit_idx"] = ev.groupby("subject_id").cumcount(); same_order = (ev.groupby("subject_id").t_admit.apply(lambda s: s.is_monotonic_increasing)).all()
assert same_order and (np.diff(pd.factorize(ev.subject_id)[0]) >= 0).all()
E = len(ev); S["mimic3_carevue_visits"] = E; S["mimic3_carevue_patients"] = int(ev.subject_id.nunique())
vid = pd.Series(np.arange(E) + V4, index=ev.hadm_id.values)
split3 = L3k.split.values; tr3 = split3 == "train"
# ---------------- graph ----------------
voc_dx = pd.read_csv(f"{P4}/vocab_dx.csv", dtype=str); voc_px = pd.read_csv(f"{P4}/vocab_px.csv", dtype=str); voc_rx = pd.read_csv(f"{P42}/vocab_drug_v2.csv", dtype=str)
ix = lambda voc, c: pd.Series(np.arange(len(voc)), index=voc[c].values)
T = lambda x: torch.as_tensor(np.asarray(x), dtype=torch.int64)
G = dgl.add_nodes(g, E, data={"t_rel_days": torch.tensor(ev.t_rel_days.values - ev.groupby("subject_id").t_rel_days.transform("min").values, dtype=torch.float32),
                              "visit_idx": torch.tensor(ev.visit_idx.values, dtype=torch.int64)}, ntype="visit")
for f, back, fwd, voc, c, key in [("dx", "diagnosed_in", "diagnosed", voc_dx, "dx_ccs", "ccs"), ("prim", "primary_in", None, voc_dx, "dx_ccs", "ccs"),
                                  ("px", "treated_in", "treated", voc_px, "px_ccs", "ccs"), ("rx", "prescribed_in", "prescribed", voc_rx, "name", "name")]:
    pr = pd.read_parquet(f"{EXT}/{f}.parquet"); pr = pr[pr.hadm_id.isin(vid.index)]
    cn, vn = ix(voc, c)[pr[key]].values, vid[pr.hadm_id].values
    if len(pr): G = dgl.add_edges(G, T(cn), T(vn), etype=back)
    n_fwd = 0
    if fwd:
        m = tr3[vn - V4]; n_fwd = int(m.sum())
        if n_fwd: G = dgl.add_edges(G, T(vn[m]), T(cn[m]), etype=fwd)
    S[f"edges_{f}"] = dict(concept_to_visit=int(len(pr)), visit_to_concept_train_only=n_fwd)
nx = np.where(ev.visit_idx.values[1:] > 0)[0]
G = dgl.add_edges(G, T(V4 + nx), T(V4 + nx + 1), etype="next_visit"); S["edges_next_visit"] = int(len(nx))
for c in G.canonical_etypes:          # NPMI weights: MIMIC-IV train only; new edges of these types do not exist
    if "w" in g.edges[c].data: assert G.num_edges(c) == g.num_edges(c)
dgl.save_graphs(f"{OUT2}/graph_v2.bin", [G])
# ---------------- inputs ----------------
torch.save({"x": torch.cat([vf4["x"].float(), X3.float()]), "names": vf4["names"]}, f"{OUT2}/visit_feats_v2.pt")
os.makedirs(f"{BJ}/processed", exist_ok=True)
torch.save({"visit": torch.cat([tre4, T3])}, f"{BJ}/processed/feats_leakfree.pt")
for f in ["concept_feats_v2.pt", "drug_vocab_v2.json", "vocab_drug_v2.csv"]:
    if not os.path.exists(f"{OUT2}/{f}"): os.symlink(f"{P42}/{f}", f"{OUT2}/{f}")
for f in ["vocab_dx.csv", "vocab_px.csv"]:
    if not os.path.exists(f"{BJ}/processed/{f}"): os.symlink(f"{P4}/{f}", f"{BJ}/processed/{f}")
vocab = set(json.load(open(f"{P42}/drug_vocab_v2.json")))
dl3 = pd.read_parquet(f"{EXT}/dl.parquet"); dl3 = dl3[dl3.hadm_id.isin(vid.index) & dl3.atc4.isin(vocab)]
pd.concat([pd.read_parquet(f"{P42}/drug_labels_v2.parquet"), dl3]).to_parquet(f"{OUT2}/drug_labels_v2.parquet", index=False)
torch.save({"x": torch.cat([h4["x"], h3["x"][torch.from_numpy(r3)]]), "names": h4["names"]}, f"{OUT3}/hist_feats.pt")
torch.save({"x": torch.cat([d4["x"], d3["x"][torch.from_numpy(r3)]]), "names": d4["names"]}, f"{OUT3}/disch_feats.pt")
L = pd.concat([L4.assign(dataset="mimic4"), L3k.assign(dataset="mimic3")], ignore_index=True)
L["carevue"] = L.dataset.eq("mimic3")
L.to_parquet(f"{OUT3}/labels_v3.parquet", index=False)
S["splits_mimic3_carevue"] = pd.Series(split3).value_counts().to_dict()
S["readmission_A_test_mimic3"] = dict(n=int((L3k.m_mr & (split3 == "test")).sum()), pos=int(L3k.y_readm[(L3k.m_mr & (split3 == "test")).values].astype(float).sum()))
S["nodes"] = {t: G.num_nodes(t) for t in G.ntypes}
json.dump(S, open(f"{OUT3}/joint_summary.json", "w"), indent=1, default=int); print(json.dumps(S, indent=1, default=int))
