"""Task registry for combined_train_v3, verified against processed/combined_graph_v3 (labels.parquet, task_views.json,
drug_vocab.json, drug_labels.parquet). Nothing here is guessed: build_tasks() checks every claim against the artifacts
and raises on disagreement.

Main predictive tasks (one shared encoder, one head each):
  mort           existing v2/paper label y_mort: in-hospital death during the NEXT recorded admission (returners only)
  readm15_disch  y_readm15_disch: recorded same-hospital readmission <= 15 d after discharge (MIMIC-IV only)
  los_admit      y_los at the ADMISSION cutoff: 10 ordered hospital-LoS bins 0..9 (categorical, ordinal)
  icu_los_24h    y_icu_los_24h at ICU admission + 24 h: ordered bins 1..9 (bin 0 impossible: stays > 24 h)
  drug           ATC-4 multilabel (drug_labels.parquet), restricted to valid WHO ATC-4 codes
Legacy reproduction tasks (separate configs; never mixed into the main selection score):
  readm, readm_unplanned (returner-only, admit-to-admit), los (= los_discharge_retrospective)"""
import json, re
import numpy as np, pandas as pd

LOS_BINS = 10            # 0 (<1 d), 1..7 (days), 8 (8-14 d), 9 (>14 d): ordered categories
ATC4 = re.compile(r"[A-Z]\d\d[A-Z][A-Z]")

SPECS = {
    "mort":            {"kind": "binary",     "view": "mort",          "datasets": ["mimic4", "inspire"]},
    "readm15_disch":   {"kind": "binary",     "view": "readm15_disch", "datasets": ["mimic4"]},
    "los_admit":       {"kind": "ordinal",    "view": "los_admit",     "datasets": ["mimic4", "inspire"], "classes": list(range(10))},
    "icu_los_24h":     {"kind": "ordinal",    "view": "icu_los_24h",   "datasets": ["hirid"], "classes": list(range(1, 10))},
    "drug":            {"kind": "multilabel", "view": "drug",          "datasets": ["mimic4", "inspire"]},
    # legacy reproduction (configs/legacy_reproduction.json)
    "readm":           {"kind": "binary",     "view": "readm",         "datasets": ["mimic4", "inspire"], "legacy": True},
    "readm_unplanned": {"kind": "binary",     "view": "readm_unplanned", "datasets": ["mimic4", "inspire"], "legacy": True},
    "los":             {"kind": "ordinal",    "view": "los",           "datasets": ["mimic4", "inspire"], "classes": list(range(10)), "legacy": True},
}
EXCLUDED_DATASETS = ["mimic3"]          # never an optimisation target, fitted statistic or selection metric


def build_tasks(G, names, drug_filter="valid_who_atc4"):
    """Return {task: spec+derived info}; verifies label values, availability and vocabulary against the graph."""
    out = {}
    V, L = G.visits, G.labels
    for t in names:
        s = dict(SPECS[t]); v = G.view(s["view"]); s["label_col"], s["mask_col"] = v["label"], v["mask"]
        s["cutoff"] = v["cutoff"]; s["view_spec"] = {k: v.get(k) for k in ("hide_target_relations", "mask_target_feature_groups",
                                                                        "mask_if_prev_overlaps", "apache_max_hours", "cutoff")}
        m = L[s["mask_col"]].values.astype(bool)
        have = sorted(V.ds[m & V.split.isin(["train", "val"]).values].unique())
        assert set(have) == set(s["datasets"]) | (set(have) & set(EXCLUDED_DATASETS)) and set(s["datasets"]) <= set(have), \
            f"{t}: datasets with labels {have} != declared {s['datasets']}"
        if s["kind"] in ("binary", "ordinal"):
            y = pd.to_numeric(L[s["label_col"]], errors="coerce")
            vals = sorted(y[m].dropna().astype(int).unique().tolist())
            if s["kind"] == "binary": assert vals == [0, 1], f"{t}: binary label values {vals}"
            else: assert vals == s["classes"], f"{t}: ordinal classes {vals} != declared {s['classes']}"
            s["n_out"] = 1 if s["kind"] == "binary" else LOS_BINS
        else:
            vocab = G.drug_vocab
            assert vocab == sorted(vocab), "graph drug_vocab not sorted"
            keep = [a for a in vocab if ATC4.fullmatch(a)] if drug_filter == "valid_who_atc4" else list(vocab)
            s["vocab"] = keep; s["vocab_dropped"] = [a for a in vocab if a not in keep]
            s["graph_vocab_index"] = [vocab.index(a) for a in keep]          # column order = sorted valid ATC-4 codes
            s["n_out"] = len(keep)
        out[t] = s
    return out


def class_weights(y, classes, cap=5.0):
    """sqrt inverse-frequency weights over the declared classes, from TRAINING labels only, capped, mean-normalised."""
    cnt = np.array([(y == c).sum() for c in classes], dtype=float)
    w = np.where(cnt > 0, 1.0 / np.sqrt(np.maximum(cnt, 1)), 0.0)
    w = w / w[cnt > 0].mean(); w = np.minimum(w, cap); w = w / w[cnt > 0].mean()
    return w, cnt
