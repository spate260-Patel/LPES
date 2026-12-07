"""Stage 4 (CPU): validation + aggregate report for combined_graph_v3. No optimiser, no training.

  python validate_v3.py [--batches 3] [--bs 256]
Writes $V3_OUT/reports/validation.json, validation.md, graph_report.csv, graph_report.md. Exit code 1 if any check fails.
The leakage checks sample real batches through graph_loader.TaskBatcher (the interface training must use) and also run
a forward pass of the v2 model (random weights, eval mode) to show that perturbing everything a target must not see
leaves its outputs unchanged."""
import os, sys, json, argparse, math
os.environ["OMP_NUM_THREADS"] = "1"          # DGL CPU neighbour sampling is reproducible under dgl.seed only single-threaded
import numpy as np, pandas as pd, torch, dgl, scipy.sparse as sp
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config as C
from graph_loader import GraphV3, TaskBatcher, PatientDisjointBatches
sys.path.insert(0, os.path.join(C.HERE, "..", "newmodel"))
from model_v2 import MiGHTv2
ap = argparse.ArgumentParser(); ap.add_argument("--batches", type=int, default=3); ap.add_argument("--bs", type=int, default=256)
args = ap.parse_args()
log, OUT = C.log, C.OUT
RES = []
def check(name, ok, detail=None):
    RES.append({"check": name, "pass": bool(ok), "detail": detail}); log(("PASS " if ok else "FAIL ") + name, "" if detail is None else json.dumps(detail, default=str)[:300])

for _m in ("VALIDATED", "VALIDATION_FAILED"):
    if os.path.exists(f"{OUT}/{_m}"): os.remove(f"{OUT}/{_m}")
G = GraphV3(OUT, device="cpu"); g, Vt, L = G.g, G.visits, G.labels; N = len(Vt)
REL = json.load(open(f"{OUT}/relations.json")); VW = json.load(open(f"{OUT}/task_views.json")); PRE = json.load(open(f"{OUT}/preprocessing.json"))
TR = (Vt.split == "train").values; subj = Vt.subject.values

# ---------------------------------------------------------------- 1 IDs and edges
check("visit ids contiguous and aligned (visits/labels/features)", (Vt.vid.values == np.arange(N)).all() and len(L) == N == G.X.shape[0])
check("(dataset, source admission id) unique", not Vt.duplicated(["ds", "hadm_id"]).any())
check("patient ids namespaced by dataset", all(s.startswith(d + ":") for s, d in zip(Vt.subject.values[::97], Vt.ds.values[::97])))
check("no patient id shared across datasets", Vt.groupby("subject").ds.nunique().max() == 1)
bad = {}
for (s, e, d) in g.canonical_etypes:
    u, v = g.edges(etype=(s, e, d))
    if len(u) and (u.max() >= g.num_nodes(s) or v.max() >= g.num_nodes(d) or u.min() < 0 or v.min() < 0): bad[e] = "index out of range"
    if s == "visit" and d != "visit" and len(u) and not TR[u.numpy()].all(): bad[e] = "visit->concept edge from a non-train visit"
check("edge indices valid; visit->concept edges only from TRAIN visits", not bad, bad or None)
u, v = [x.numpy() for x in g.edges(etype="next_visit")]
check("next_visit links consecutive visits of the same patient, forward in time",
      (v == u + 1).all() and (subj[u] == subj[v]).all() and (Vt.t_admit.values[v] >= Vt.t_admit.values[u] - 1e-6).all(), {"edges": int(len(u))})
iso = np.ones(N, bool)
for (s, e, d) in g.canonical_etypes:
    if d == "visit" and s != "visit": iso[g.edges(etype=(s, e, d))[1].numpy()] = False
check("isolated visits (no concept edge at all) reported", True, Vt[iso].groupby("ds").size().to_dict())

# ---------------------------------------------------------------- 2 splits and overlap
check("each patient in exactly one split", Vt.groupby("subject").split.nunique().max() == 1)
v2 = pd.read_parquet(f"{C.P2}/labels_v2.parquet"); m4 = Vt[Vt.ds == "mimic4"]
check("MIMIC-IV split identical to v2", (m4.hadm_id.values == v2.hadm_id.values).all() and (m4.split.values == v2.split.values).all())
ex = Vt.split == "excluded_overlap"
check("excluded_overlap visits only MIMIC-III, never train", set(Vt.ds[ex]) <= {"mimic3"}, {"excluded_visits": int(ex.sum())})
B = json.load(open(f"{OUT}/reports/build_report.json")); check("MIMIC-III overlap policy recorded", "policy" in B["mimic3_overlap"], B["mimic3_overlap"])

# ---------------------------------------------------------------- 3 temporal order
ta, td = Vt.t_admit.values.astype(float), Vt.t_disch.values.astype(float)
check("effective t_disch >= t_admit (source discharge-before-admission flagged)", (td[~np.isnan(td)] >= ta[~np.isnan(td)] - 1e-6).all(),
      {"missing_t_disch": int(np.isnan(td).sum()), "flagged_disch_before_admit": Vt[Vt.disch_before_admit].groupby("ds").size().to_dict()})
check("visit_idx = order within patient", (Vt.visit_idx.values == pd.Series(subj).groupby(subj).cumcount().values).all())

# ---------------------------------------------------------------- 4 labels and masks
ok, det = True, {}
for t in ["mort", "readm", "readm_unplanned", "readm15_disch", "los", "icu_los", "icu_los_24h"]:
    m = L[f"m_{t}"].values; y = L[f"y_{t}"]
    a, b = y[~m].isna().all(), y[m].notna().all(); ok &= bool(a and b); det[t] = {"eligible": int(m.sum()), "na_where_masked": bool(a), "set_where_eligible": bool(b)}
check("labels exist exactly where masks are true (unknown never negative)", ok, det)
hasnext = np.r_[subj[1:] == subj[:-1], False]
check("no mortality/readmission label without a next admission", not (L.m_mort.values & ~hasnext).any())
h = (Vt.ds == "hirid").values
check("HiRID: existing tasks masked, ICU LoS separate", not (L.m_mort.values[h] | L.m_readm.values[h] | L.m_los.values[h] | L.m_drug.values[h]).any()
      and not L.m_icu_los.values[~h].any() and L.y_los[h].isna().all(),
      {"icu_los_eligible": int(L.m_icu_los.sum()), "capped_at_28d": int(L.icu_los_capped_28d.sum())})
L4 = L[Vt.ds == "mimic4"]; same = {}
for c, m in [("y_mort", "m_mr"), ("y_readm", "m_mr"), ("y_los", "elig2")]:
    mm = v2[m].values.astype(bool) & L4[{"y_mort": "m_mort", "y_readm": "m_readm", "y_los": "m_los"}[c]].values
    same[c] = bool((pd.to_numeric(L4[c].values[mm]) == pd.to_numeric(v2[c].values[mm])).all())
check("MIMIC-IV labels identical to v2", all(same.values()) and (L4.m_mort.values == v2.m_mr.values).all(), same)
dl = pd.read_parquet(f"{OUT}/drug_labels.parquet")
check("drug labels only on drug-task / core visits", (L.m_drug.values | L.core_drug.values)[dl.vid.values].all())

# ---------------------------------------------------------------- 5 units, thresholds, mappings
S1 = {d: json.load(open(f"{C.STAGE}/{d}/report.json")) for d in C.DATASETS}
ref = S1["mimic4"]["lab_ref_ranges_train"]; m3u = pd.DataFrame(S1["mimic3"]["lab_units"])
m3top = m3u.sort_values("n", ascending=False).drop_duplicates("itemid").set_index("itemid").unit
um = {n: (r["unit"], m3top.get(r["itemid"])) for n, r in ref.items() if r}
check("MIMIC-III lab units equal MIMIC-IV units (16 item ids)", all((a or "") == (b or "") for a, b in um.values()), um)
iu = S1["inspire"]["lab_units_parameters_csv"]
okI = {"creatinine": "mg/dL", "sodium": "mmol/L", "potassium": "mmol/L", "chloride": "mmol/L", "bun": "mg/dL", "glucose": "mg/dL", "hb": "g/dL",
       "wbc": "/nL", "platelet": "/nL", "total_bilirubin": "mg/dL", "albumin": "g/dL", "lacate": "mmol/L", "ptinr": "INR", "calcium": "mg/dL"}
check("INSPIRE lab units compatible (mmol/L = mEq/L monovalent; /nL = K/uL)", all(iu.get(k) == v for k, v in okI.items()), iu)
known = {"creatinine": 1 / 88.4, "bun": 2.80134, "glucose": 18.0156, "hemoglobin": 0.1, "bilirubin": 1 / 17.1037, "albumin": 0.1,
         "magnesium": 1 / 0.4114, "calcium": 1 / 0.2495}
hm = S1["hirid"]["lab_mapping"]; dev_ = {m["lab"]: m["factor"] for m in hm if m["lab"] in known and abs(m["factor"] / known[m["lab"]] - 1) > 0.01}
check("HiRID unit conversion factors match published constants (1%)", not dev_, dev_ or {"mappings": len(hm), "bicarbonate_mapped": any(m["lab"] == "bicarbonate" for m in hm)})
thr = PRE["lab_state_thresholds"]; FST = json.load(open(f"{C.P2}/feat_stats_v2.json"))
inside = all(FST["labs"][k.rsplit("_", 1)[0]]["lo"] < v["threshold"] < FST["labs"][k.rsplit("_", 1)[0]]["hi"] for k, v in thr.items() if v["used"])
check("lab thresholds lie inside the v2 clipping bounds (resolvable)", inside, {k: v for k, v in thr.items() if not v["used"]})
i = G.feature_names.index("lab_bicarbonate_missing")
check("INSPIRE arterial HCO3 not merged into serum bicarbonate", (G.X[(Vt.ds == "inspire").values, G.n_transe + i] == 1).all().item())
dm = pd.read_parquet(f"{OUT}/mappings/drug_map.parquet"); merg = dm.merge_class.isin(["source_name_v2", "source_generic_name", "verified", "combination"])
check("drug merges are exact generic-name equality only; uncertain/product/unmapped kept in HiRID namespace",
      (dm[~merg].node_key.str.startswith("hirid:")).all() and not dm[merg].node_key.str.startswith("hirid:").any(),
      {f"{a}/{b}": int(v) for (a, b), v in dm.groupby(["ds", "confidence"]).visit_pairs.sum().items()})

# ---------------------------------------------------------------- 6 training-only statistics
dxe = g.edges(etype="diagnosed"); trn = pd.Series(dxe[0].numpy()).groupby(dxe[1].numpy()).nunique()
CON = pd.read_parquet(f"{OUT}/concepts.parquet"); nsd = CON[(CON.ntype == "diagnosis") & CON.key.str.contains(":")]["index"].values
check(f"data-derived diagnosis nodes have >= {C.MIN_TRAIN_VISITS_CONCEPT} TRAIN visits", (trn.reindex(nsd).fillna(0) >= C.MIN_TRAIN_VISITS_CONCEPT).all())
rxe = g.edges(etype="prescribed"); trr = pd.Series(rxe[0].numpy()).groupby(rxe[1].numpy()).nunique()
check(f"drug nodes have >= {C.MIN_TRAIN_VISITS_CONCEPT} TRAIN visits", (trr.reindex(range(g.num_nodes("drug"))).fillna(0) >= C.MIN_TRAIN_VISITS_CONCEPT).all())
DRM = G.drug_matrix(); trd = DRM[torch.tensor(L.m_drug.values & TR)].sum(0)
check(f"drug-label classes have >= {C.MIN_TRAIN_VISITS_LABEL} TRAIN positives", bool((trd >= C.MIN_TRAIN_VISITS_LABEL).all()))
A = sp.csr_matrix((np.ones(len(dxe[0])), (dxe[0].numpy(), dxe[1].numpy())), shape=(N, g.num_nodes("diagnosis")))[TR]; A.data[:] = 1
Cm = (A.T @ A).tocoo(); ca = np.asarray(A.sum(0)).ravel(); k_ = Cm.row < Cm.col; r_, c_, n_ = Cm.row[k_], Cm.col[k_], Cm.data[k_]; Nt = TR.sum()
pab = n_ / Nt
with np.errstate(divide="ignore", invalid="ignore"): s_ = np.log(pab / (ca[r_] / Nt * ca[c_] / Nt)) / (-np.log(pab))
kept = int(((s_ >= C.NPMI_TAU) & (n_ >= C.NPMI_KAPPA)).sum())
check("co_diag NPMI edges reproduce from TRAIN visit edges alone", kept * 2 == g.num_edges("co_diag"), {"recomputed": kept * 2, "graph": g.num_edges("co_diag")})
j = G.feature_names.index("lab_creatinine"); jm = G.feature_names.index("lab_creatinine_missing")
mtr = torch.tensor(((Vt.ds == "mimic4") & (Vt.split == "train")).values) & (G.X[:, G.n_transe + jm] == 0)
mu = float(G.X[mtr, G.n_transe + j].mean())
check("feature scaling fitted on MIMIC-IV train (train z-mean ~ 0)", abs(mu) < 0.1, {"creatinine_train_z_mean": round(mu, 4)})

# ---------------------------------------------------------------- 7 batching rule (production configuration)
JOINT = ["mort", "readm", "los", "drug"]
VIEWS7 = ["mort", "readm", "readm15_disch", "los", "drug", "los_admit", "icu_los", "icu_los_24h"]
def joint_targets(split):
    m = np.zeros(N, bool)
    for t in JOINT: m |= L[G.view(t)["mask"]].values.astype(bool)
    return torch.from_numpy(np.nonzero(m & (Vt.split.values == split))[0])
tj = joint_targets("train")
PB = PatientDisjointBatches(G, tj, 4096, shuffle=True, seed=0)
allb = torch.cat(PB); pat = G.patient
per_batch_dup = max(int(len(b) - pat[b].unique().numel()) for b in PB)
multi = pd.Series(pat[tj].numpy()).value_counts(); multi_pats = set(multi[multi > 1].index)
spread = sum(1 for b in PB for p_ in pat[b].tolist() if p_ in multi_pats)
check("PatientDisjointBatches (production config: joint tasks, train, 4096): every target exactly once, <= 1 target per patient per batch, batch size <= 4096",
      len(allb) == len(tj) and allb.unique().numel() == len(tj) and per_batch_dup == 0 and max(len(b) for b in PB) <= 4096,
      {"targets": len(tj), "batches": len(PB), "patients_with_several_targets": len(multi_pats), "their_targets_spread_over_batches": spread})
bj = TaskBatcher(G, JOINT)
twop = multi.index[0]; two = tj[(pat[tj] == twop)][:2]
try: bj.make(two); rejected = False
except ValueError: rejected = True
check("TaskBatcher.make rejects a batch with two targets of one patient", rejected)
# cross-batch consistency: when an earlier target A is NOT in the batch, the later target B sees A's drugs (legit past)
A_, B_ = two[0], two[1]
_, Dd = bj.make(B_.view(1), debug=True)
pin = ("drug", "prescribed_in", "visit"); ein = g.in_edges(A_.view(1), form="eid", etype=pin)
hidden_for_A = torch.isin(ein, Dd["excluded"].get(pin, ein[:0])).any().item() if len(ein) else False
check("cross-batch: a later target's batch keeps its earlier visit's drug edges visible (no batch-composition loss)",
      (not hidden_for_A) and bool(torch.isin(A_, Dd["seeds"]).item() or Vt.visit_idx[int(B_)] > 50), {"earlier_visit_drug_edges": int(len(ein))})

# ---------------------------------------------------------------- 8 leakage: sampler audit on planner batches
def tdis_(): return G.g.nodes["visit"].data["t_disch"].double()
def audit(tasks, split, seed):
    bat = TaskBatcher(G, tasks)
    if tasks == JOINT: tv = joint_targets(split)
    else: tv = G.targets(tasks[0], split)
    if len(tv) == 0: return None
    tg = PatientDisjointBatches(G, tv, args.bs, shuffle=True, seed=seed)[0]
    (blocks, x, ew, tvis, tp, pp, mk, gap), D = bat.make(tg, debug=True)
    errs = []; fut = D["future"]; td_ = tdis_(); cutT = bat.cut(torch.arange(N))
    for b in blocks:
        for c in b.canonical_etypes:
            if b.num_edges(c) == 0: continue
            su, dv = g.find_edges(b.edges[c].data[dgl.EID], etype=c)
            if c[1] in bat.hide:
                if c[0] == "visit" and torch.isin(su, tg).any(): errs.append(f"hidden {c[1]} from target")
                if c[2] == "visit" and torch.isin(dv, tg).any(): errs.append(f"hidden {c[1]} into target")
            if c[0] == "visit" and c[2] != "visit" and len(fut) and torch.isin(su, fut).any(): errs.append(f"future visit -> {c[2]}")
            if c[1] == "next_visit" and ((td_[su] > cutT[dv]) & torch.isin(dv, tg)).any(): errs.append("late predecessor")
            if c[1] == "apache_in" and bat.apache_max is not None:
                if ((bat.apache_hours[dv] > bat.apache_max) & torch.isin(dv, tg)).any(): errs.append("APACHE recorded after cutoff")
    inpv = D["inp"]["visit"].numpy(); other = inpv[~np.isin(inpv, D["seeds"].numpy())]
    tmap = {subj[t]: t for t in tg.numpy()}; cutv = cutT.numpy()
    for v_ in other[~TR[other]]:
        t = tmap.get(subj[v_])
        if t is None or not (v_ < t and td[v_] <= cutv[t]): errs.append("held-out / future visit reached the batch"); break
    for row, t in enumerate(tg.numpy()):
        hs = (t - np.arange(1, mk.shape[1] + 1))[mk[row].numpy()]
        if len(hs) and not ((subj[hs] == subj[t]).all() and (hs < t).all() and (td[hs] <= cutv[t]).all()): errs.append("bad history"); break
    rows = torch.isin(D["inp"]["visit"], tg)
    if len(bat.mask_cols) and (x["visit"][rows][:, bat.mask_cols] != 0).any(): errs.append("masked features visible")
    if len(bat.prev_cols):
        rr = rows & bat.prev_overlaps[D["inp"]["visit"]]
        if (x["visit"][rr][:, bat.prev_cols] != 0).any(): errs.append("overlapping previous LoS visible")
    return {"view": "+".join(tasks), "split": split, "targets": len(tg), "patients": int(pat[tg].unique().numel()),
            "input_visits": int(len(inpv)), "errors": sorted(set(errs)), "batcher": bat, "tg": tg, "seeds": D["seeds"]}
aud = []
for tasks in [[t] for t in VIEWS7] + [JOINT]:
    for split in ["train", "test"]:
        for b in range(args.batches):
            r = audit(tasks, split, 1000 + b)
            if r: aud.append(r)
t64 = G.g.nodes["visit"].data["t_disch"].dtype == torch.float64 and G.g.nodes["visit"].data["t_admit"].dtype == torch.float64
check("event times stored in float64 and equal to visits.parquet (exact cutoff comparisons)", t64 and
      np.allclose(G.g.nodes["visit"].data["t_admit"].numpy(), Vt.t_admit.values, rtol=0, atol=1e-9))
check("sampler audit on PatientDisjointBatches (8 views + joint, train/test): no hidden/future/held-out/late/late-APACHE edges, history within cutoff, masked + overlapping-prev-LoS features zero",
      all(not r["errors"] for r in aud), [{k: r[k] for k in ("view", "split", "targets", "patients", "errors")} for r in aud[:: args.batches]])

def run_model(bat, tg, Xover=None, tdis=None, seed=0):
    dgl.seed(seed); torch.manual_seed(seed)
    old = (bat.x["visit"], bat.tdis)
    if Xover is not None: bat.x["visit"] = Xover
    if tdis is not None: bat.tdis = tdis
    out = bat.make(tg); bat.x["visit"], bat.tdis = old
    with torch.no_grad(): o, z = NET(*out)
    return z
NET = MiGHTv2(g.canonical_etypes, g.ntypes, d_visit_in=G.X.shape[1], n_drug=len(G.drug_vocab)).eval()
torch.manual_seed(0)
r0 = next(a for a in aud if a["view"] == "mort"); za, zb = run_model(r0["batcher"], r0["tg"], seed=7), run_model(r0["batcher"], r0["tg"], seed=7)
check("sampling + forward reproducible with dgl.seed (single-threaded CPU)", float((za - zb).abs().max()) == 0.0)
inv = {}
for view in ["+".join(JOINT), "drug", "readm15_disch", "los_admit", "icu_los_24h"]:
    r = next(a for a in aud if a["view"] == view and a["split"] == "train")
    bat, tg = r["batcher"], r["tg"]                      # the planner batch as-is (no de-duplication needed)
    z0 = run_model(bat, tg)
    Xp = bat.x["visit"].clone(); fut = bat._future(tg)
    held = torch.from_numpy(np.nonzero(~TR)[0]); held = held[~torch.isin(held, r["seeds"])]
    Xp[fut] = torch.randn(len(fut), Xp.shape[1]) * 5; Xp[held] = torch.randn(len(held), Xp.shape[1]) * 5
    if len(bat.mask_cols): Xp[tg[:, None], bat.mask_cols[None, :]] = torch.randn(len(tg), len(bat.mask_cols)) * 5
    tdp = None
    if bat.cutoff["base"] == "t_admit":                  # discharge information of the target must not matter
        tdp = bat.tdis.clone(); tdp[tg] = tdp[tg] + torch.rand(len(tg), dtype=tdp.dtype) * 30
    z1 = run_model(bat, tg, Xp, tdp)
    inv[view] = {"targets": len(tg), "patients": int(pat[tg].unique().numel()), "max_change": float((z0 - z1).abs().max())}
check("functional invariance on planner batches: perturbing future visits, held-out visits, masked target features and (admission views) the target's discharge time changes no target output",
      all(v["max_change"] < 1e-5 for v in inv.values()), inv)
# los_admit / icu_los_24h explicit input checks
ba = TaskBatcher(G, ["los_admit"]); po = int(ba.prev_overlaps.sum())
check("los_admit: cutoff = admission; hides all 15 current-visit concept relations; masks codes/labs/TransE and overlapping previous LoS",
      ba.cutoff == {"base": "t_admit", "offset_days": 0} and len(ba.hide) == 15 and len(ba.mask_cols) == 128 + len(G.groups["current_codes"]) + len(G.groups["current_labs"]),
      {"visits_whose_previous_admission_overlaps": po})
b24 = TaskBatcher(G, ["icu_los_24h"]); m24 = L.m_icu_los_24h.values
check("icu_los_24h: cutoff = ICU admission + 24 h; eligible stays last > 24 h; APACHE after 24 h hidden",
      b24.cutoff == {"base": "t_admit", "offset_days": 1.0} and (L.icu_los_days.values[m24] > 1.0).all() and b24.apache_max == 24.0,
      {"eligible": int(m24.sum()), "apache_recorded_after_24h": int((Vt.apache_hours.values[m24] > 24).sum())})
# readmission rules
m15 = L.m_readm15_disch.values; y15 = L.y_readm15_disch
nxt_gap = np.r_[Vt.t_admit.values[1:], np.nan] - Vt.t_disch_raw.values; nxt_gap[~hasnext] = np.nan
pos15 = m15 & (y15.fillna(-1).values == 1); neg15 = m15 & (y15.fillna(-1).values == 0)
check("readm15_disch: MIMIC-IV only; outcome-independent cohort (administrative boundary applies to positives and negatives); positives = recorded admission 0-15 d after discharge; negatives none",
      set(Vt.ds[m15]) <= {"mimic4"} and ((nxt_gap[pos15] >= -1e-6) & (nxt_gap[pos15] <= 15 + 1e-6)).all()
      and not ((nxt_gap[neg15] >= 0) & (nxt_gap[neg15] <= 15)).any() and L.current_visit_death.values[m15].astype(float).max() == 0
      and (L.r_readm15_disch.values[m15] == "eligible").all()       # cohort (incl. administrative boundary) applied to positives too
      and not (L.r_readm15_disch.str.contains("administrative").values & m15).any(),
      {"labelled": int(m15.sum()), "positive_pct": round(100 * float(y15[m15].astype(float).mean()), 2), "reasons": L.r_readm15_disch[Vt.ds == "mimic4"].value_counts().to_dict()})
check("readm (returner-only, v2) unchanged: label only where a next admission exists", not (L.m_readm.values & ~hasnext).any())
check("MIMIC-III never in primary independent evaluation", not Vt.eval_primary[Vt.ds == "mimic3"].any()
      and not (Vt.ds.values[G.targets("mort", "test", primary_only=True).numpy()] == "mimic3").any(),
      {"mimic3_status": Vt.mimic3_status[Vt.ds == "mimic3"].value_counts().to_dict()})
check("current-visit death is never a model input", "current_visit_death" not in G.feature_names and not any("expire" in n for n in G.feature_names))
r = next(a for a in aud if a["view"] == "+".join(JOINT)); o, _ = NET(*r["batcher"].make(r["tg"]))
check("v2 model (MiGHTv2) consumes the loader output", o["drug"].shape == (len(r["tg"]), len(G.drug_vocab)) and o["los"].shape[1] == 10,
      {k: list(v.shape) for k, v in o.items()})
cf = G.cfeats
check("concept features cover every node type with 128 dims", all(cf[t].shape == (g.num_nodes(t), 128) for t in g.ntypes if t != "visit"))

# ---------------------------------------------------------------- aggregate report (per dataset x split)
rows = []
for (d, s), q in Vt.groupby(["ds", "split"]):
    l = L.loc[q.vid.values]; row = {"dataset": d, "split": s, "visits": len(q), "patients": q.subject.nunique(),
                                    "longitudinal_patients": int((q.groupby("subject").size() >= 2).sum()),
                                    "visits_with_history": int((q.visit_idx > 0).sum()), "isolated_visits": int(iso[q.vid.values].sum())}
    for t in ["mort", "readm", "readm_unplanned", "readm15_disch", "los", "drug", "icu_los", "icu_los_24h"]:
        m = l[f"m_{t}"].values; row[f"{t}_eligible"] = int(m.sum()); row[f"{t}_masked"] = int((~m).sum())
        if t in ("mort", "readm", "readm_unplanned", "readm15_disch") and m.any(): row[f"{t}_pos%"] = round(100 * float(l[f"y_{t}"][m].astype(float).mean()), 2)
    for t in ["los", "icu_los"]:
        m = l[f"m_{t}"].values
        if m.any(): row[f"{t}_class_dist%"] = " ".join(f"{int(k)}:{v:.0f}" for k, v in (100 * l[f"y_{t}"][m].value_counts(normalize=True).sort_index()).items())
    rows.append(row)
def md(df, index=True):
    try: return df.to_markdown(index=index)
    except ImportError: return "```\n" + df.to_string(index=index) + "\n```"
REP = pd.DataFrame(rows); REP.to_csv(f"{OUT}/reports/graph_report.csv", index=False)
reasons = {t: L.groupby(Vt.ds)[f"r_{t}"].value_counts().rename("visits").reset_index().to_dict("records") for t in ["mort", "readm15_disch", "los", "drug", "icu_los", "icu_los_24h"]}
cov = {d: {k: S1[d].get(k) for k in ("dx", "px", "drug_records_by_class") if k in S1[d]} for d in C.DATASETS}
nodes = {t: g.num_nodes(t) for t in g.ntypes}; edges = {e: g.num_edges(c) for c in g.canonical_etypes for e in [c[1]]}
with open(f"{OUT}/reports/graph_report.md", "w") as f:
    f.write("# combined_graph_v3 aggregate report\n\nAggregate counts only.\n\n## Per dataset and split\n\n" + md(REP, False) +
            "\n\n## Nodes\n\n" + md(pd.Series(nodes).to_frame("nodes")) + "\n\n## Edges per relation\n\n" + md(pd.Series(edges).sort_index().to_frame("edges")) +
            "\n\n## Mask reasons (visits)\n\n" + "\n\n".join(f"### {t}\n\n" + md(pd.DataFrame(v), False) for t, v in reasons.items()) +
            "\n\n## Readmission cohorts (effect of the returner-only rule)\n\n" + md(pd.DataFrame(B["readmission_cohorts"]), False) +
            "\n\n## Mapping coverage (stage 1)\n\n```json\n" + json.dumps(cov, indent=1) + "\n```\n\n## HiRID ICU LoS proxy\n\n```json\n" +
            json.dumps(S1["hirid"]["icu_los_proxy"], indent=1) + "\n```\n")
npass = sum(r["pass"] for r in RES)
C.dump({"checks": RES, "passed": npass, "total": len(RES), "code": C.code_version()}, f"{OUT}/reports/validation.json")
with open(f"{OUT}/reports/validation.md", "w") as f:
    f.write(f"# Validation ({npass}/{len(RES)} passed)\n\n| check | result | detail |\n|---|---|---|\n" +
            "\n".join(f"| {r['check']} | {'PASS' if r['pass'] else 'FAIL'} | {json.dumps(r['detail'], default=str)[:400].replace('|', '/') if r['detail'] is not None else ''} |" for r in RES) + "\n")
open(f"{OUT}/{'VALIDATED' if npass == len(RES) else 'VALIDATION_FAILED'}", "w").write(f"{npass}/{len(RES)}\n")
log(f"{npass}/{len(RES)} checks passed -> {OUT}/reports/validation.md"); sys.exit(0 if npass == len(RES) else 1)
