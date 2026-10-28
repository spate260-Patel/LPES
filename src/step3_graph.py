"""
Step 3 - Heterogeneous temporal EHR graph (Sec 4.1, Tables 6-7)
5 node types, 18 relations. Saves:
  graph_faithful.bin   NPMI on all visits (paper)
  graph_leakfree.bin   NPMI on leak-free TRAIN visits only
  graph_maps.pkl       node-id <-> original id maps
"""
import os, time, pickle
import numpy as np, pandas as pd, scipy.sparse as sp
import torch, dgl                       # import first so we fail fast if DGL is broken

P = os.path.expanduser(os.environ.get("MIGHTEHR_BASE", "~/lpes/mightehr") + "/processed")
TAU, KAPPA = 0.10, 5
def log(*a): print(time.strftime("%H:%M:%S"), *a, flush=True)

# ---------------- load ----------------
v   = pd.read_parquet(f"{P}/visits.parquet")          # sorted by subject, admittime
lab = pd.read_parquet(f"{P}/labels.parquet")
assert (v.hadm_id.values == lab.hadm_id.values).all(), "visits/labels order mismatch"
dx  = pd.read_parquet(f"{P}/dx_ccs.parquet")
px  = pd.read_parquet(f"{P}/px_ccs.parquet")
rx  = pd.read_parquet(f"{P}/rx_ndc.parquet")
voc_dx = pd.read_csv(f"{P}/vocab_dx.csv", dtype=str)
voc_px = pd.read_csv(f"{P}/vocab_px.csv", dtype=str)
voc_rx = pd.read_csv(f"{P}/vocab_rx.csv", dtype=str)

# ---------------- node indices ----------------
V = len(v)
vid = pd.Series(np.arange(V), index=v.hadm_id.values)
pats = v.subject_id.unique()
pid = pd.Series(np.arange(len(pats)), index=pats)
did = pd.Series(np.arange(len(voc_dx)), index=voc_dx.dx_ccs.values)
prid = pd.Series(np.arange(len(voc_px)), index=voc_px.px_ccs.values)
rid = pd.Series(np.arange(len(voc_rx)), index=voc_rx.ndc.values)
n_nodes = {"patient": len(pats), "visit": V, "diagnosis": len(did),
           "procedure": len(prid), "prescription": len(rid)}
log("nodes:", n_nodes)

# membership edge index arrays (visit idx, concept idx)
dx_v, dx_c = vid[dx.hadm_id].values, did[dx.dx_ccs].values
px_v, px_c = vid[px.hadm_id].values, prid[px.px_ccs].values
rx_v, rx_c = vid[rx.hadm_id].values, rid[rx.ndc].values
pv_p, pv_v = pid[v.subject_id].values, np.arange(V)

# temporal edges: visit -> its next visit
has_next = v.next_hadm_id.notna().values
nv_src = np.arange(V)[has_next]
nv_dst = vid[v.next_hadm_id[has_next].astype("int64")].values
log(f"next_visit edges: {len(nv_src):,} (paper 322,576)")

# ---------------- NPMI co-occurrence ----------------
def incid(rows, cols, ncol):
    return sp.csr_matrix((np.ones(len(rows), dtype=np.float32), (rows, cols)), shape=(V, ncol))
Xd, Xp, Xr = incid(dx_v, dx_c, len(did)), incid(px_v, px_c, len(prid)), incid(rx_v, rx_c, len(rid))

def npmi_edges(A, B, N, same):
    """A, B: visit x concept 0/1 matrices restricted to the counting visits."""
    C = (A.T @ B).tocoo()
    ca = np.asarray(A.sum(0)).ravel(); cb = np.asarray(B.sum(0)).ravel()
    r, c, n = C.row, C.col, C.data
    if same:
        k = r < c; r, c, n = r[k], c[k], n[k]
    pab, pa, pb = n / N, ca[r] / N, cb[c] / N
    with np.errstate(divide="ignore", invalid="ignore"):
        s = np.log(pab / (pa * pb)) / (-np.log(pab))
    s = np.where(pab >= 1.0, 1.0, s)
    keep = (s >= TAU) & (n >= KAPPA)
    return r[keep], c[keep], s[keep].astype(np.float32), len(n), int(keep.sum())

PAPER = {"dd": (34725, 3547), "pp": (13272, 3179), "rr": (3645169, 907636),
         "dp": (48181, 5312), "dr": (1044545, 108813), "pr": (528633, 81149)}

def build(row_mask, tag):
    N = int(row_mask.sum())
    log(f"[{tag}] counting co-occurrence over N={N:,} visits")
    M = {k: X[row_mask] for k, X in [("d", Xd), ("p", Xp), ("r", Xr)]}
    co = {}
    for key, a, b, same in [("dd", "d", "d", True), ("pp", "p", "p", True), ("rr", "r", "r", True),
                            ("dp", "d", "p", False), ("dr", "d", "r", False), ("pr", "p", "r", False)]:
        r, c, s, obs, kept = npmi_edges(M[a], M[b], N, same)
        co[key] = (r, c, s)
        po, pk = PAPER[key]
        log(f"   {key}: observed={obs:>9,} (paper {po:>9,}) | kept={kept:>7,} (paper {pk:>7,})"
            f" | {kept/obs*100:5.1f}% kept")
    T = lambda x: torch.as_tensor(np.asarray(x), dtype=torch.int64)
    sym = lambda r, c: (T(np.concatenate([r, c])), T(np.concatenate([c, r])))
    data = {
        ("patient", "makes", "visit"):              (T(pv_p), T(pv_v)),
        ("visit", "made_by", "patient"):            (T(pv_v), T(pv_p)),
        ("visit", "diagnosed", "diagnosis"):        (T(dx_v), T(dx_c)),
        ("diagnosis", "diagnosed_in", "visit"):     (T(dx_c), T(dx_v)),
        ("visit", "treated", "procedure"):          (T(px_v), T(px_c)),
        ("procedure", "treated_in", "visit"):       (T(px_c), T(px_v)),
        ("visit", "prescribed", "prescription"):    (T(rx_v), T(rx_c)),
        ("prescription", "prescribed_in", "visit"): (T(rx_c), T(rx_v)),
        ("visit", "next_visit", "visit"):           (T(nv_src), T(nv_dst)),
        ("diagnosis", "co_diag", "diagnosis"):          sym(co["dd"][0], co["dd"][1]),
        ("procedure", "co_proc", "procedure"):          sym(co["pp"][0], co["pp"][1]),
        ("prescription", "co_drug", "prescription"):    sym(co["rr"][0], co["rr"][1]),
        ("diagnosis", "co_diag_proc", "procedure"):     (T(co["dp"][0]), T(co["dp"][1])),
        ("procedure", "co_proc_diag", "diagnosis"):     (T(co["dp"][1]), T(co["dp"][0])),
        ("diagnosis", "co_diag_drug", "prescription"):  (T(co["dr"][0]), T(co["dr"][1])),
        ("prescription", "co_drug_diag", "diagnosis"):  (T(co["dr"][1]), T(co["dr"][0])),
        ("procedure", "co_proc_drug", "prescription"):  (T(co["pr"][0]), T(co["pr"][1])),
        ("prescription", "co_drug_proc", "procedure"):  (T(co["pr"][1]), T(co["pr"][0])),
    }
    g = dgl.heterograph(data, num_nodes_dict=n_nodes)
    # NPMI as edge weight (not used by the paper's model, kept for later research)
    for et, key, s2 in [("co_diag", "dd", True), ("co_proc", "pp", True), ("co_drug", "rr", True),
                        ("co_diag_proc", "dp", False), ("co_proc_diag", "dp", False),
                        ("co_diag_drug", "dr", False), ("co_drug_diag", "dr", False),
                        ("co_proc_drug", "pr", False), ("co_drug_proc", "pr", False)]:
        s = co[key][2]
        g.edges[et].data["npmi"] = torch.as_tensor(np.concatenate([s, s]) if s2 else s)
    # visit node data used later by sampler / temporal encoding / leak control
    g.nodes["visit"].data["t_global"]   = torch.tensor(v.t_global.values, dtype=torch.float32)
    g.nodes["visit"].data["t_rel_days"] = torch.tensor(v.t_rel_days.values, dtype=torch.float32)
    g.nodes["visit"].data["patient"]    = T(pv_p)
    g.nodes["visit"].data["visit_idx"]  = T(v.visit_idx.values)
    return g

g_f = build(np.ones(V, dtype=bool), "faithful")
g_l = build((lab.split_leakfree == "train").values, "leakfree")

print("\n=== relation edge counts (faithful) vs paper Table 6 ===")
paper6 = {"makes": 546028, "diagnosed": 5410351, "treated": 681516, "prescribed": 11853298,
          "next_visit": 322576, "co_diag": 7094, "co_proc": 6358, "co_drug": 1815272,
          "co_diag_proc": 5312, "co_diag_drug": 108813, "co_proc_drug": 81149}
for (s, e, d) in g_f.canonical_etypes:
    print(f"  {s:>12s} -{e:>14s}-> {d:<12s} {g_f.num_edges(e):>11,}"
          + (f"   (paper {paper6[e]:,})" if e in paper6 else ""))
print("total relation types:", len(g_f.etypes), "(paper 18)")

dgl.save_graphs(f"{P}/graph_faithful.bin", [g_f])
dgl.save_graphs(f"{P}/graph_leakfree.bin", [g_l])
with open(f"{P}/graph_maps.pkl", "wb") as f:
    pickle.dump({"hadm_id": v.hadm_id.values, "subject_id": pats,
                 "dx_ccs": voc_dx.dx_ccs.values, "px_ccs": voc_px.px_ccs.values,
                 "ndc": voc_rx.ndc.values}, f)
log("saved graph_faithful.bin, graph_leakfree.bin, graph_maps.pkl")
