"""Metrics. Undefined metrics are None with a reason in out['undefined'] (never replaced by 0).
Thresholds are SELECTED ON VALIDATION predictions only and then applied unchanged (fixed) to any later split."""
import numpy as np
from sklearn.metrics import (roc_auc_score, average_precision_score, f1_score, accuracy_score, cohen_kappa_score,
                             precision_score, recall_score, confusion_matrix)

GRID = np.round(np.arange(0.01, 1.0, 0.01), 2)


def _undef(out, k, why): out[k] = None; out.setdefault("undefined", {})[k] = why


def select_binary_threshold(y, p):
    """F1-maximising threshold on validation (ties -> smallest threshold); deterministic grid 0.01..0.99"""
    if len(np.unique(y)) < 2: return None
    f = [f1_score(y, p >= t, zero_division=0) for t in GRID]
    return float(GRID[int(np.argmax(f))])


def binary(y, p, thr=None):
    out = {"n": int(len(y)), "prevalence": float(np.mean(y)) if len(y) else None}
    if len(y) == 0 or len(np.unique(y)) < 2:
        for k in ("auroc", "auprc"): _undef(out, k, "single class or empty")
        return out
    out["auroc"] = float(roc_auc_score(y, p)); out["auprc"] = float(average_precision_score(y, p))
    if thr is None: _undef(out, "f1@thr", "no validation-selected threshold supplied"); return out
    yh = p >= thr; tn, fp, fn, tp = confusion_matrix(y, yh, labels=[0, 1]).ravel()
    out.update({"threshold": thr, "f1@thr": float(f1_score(y, yh, zero_division=0)),
                "sensitivity@thr": float(tp / (tp + fn)) if tp + fn else None, "specificity@thr": float(tn / (tn + fp)) if tn + fp else None,
                "ppv@thr": float(tp / (tp + fp)) if tp + fp else None})
    if tp + fp == 0: out.setdefault("undefined", {})["ppv@thr"] = "no predicted positives"
    return out


def ordinal(y, P, classes):
    """y: int bins; P: probabilities over ALL 10 bins (impossible bins already zero). Bins are ordered."""
    out = {"n": int(len(y))}
    if len(y) == 0: _undef(out, "macro_f1", "empty"); return out
    yh = np.asarray(classes)[P[:, classes].argmax(1)]
    present = sorted(np.unique(y).tolist())
    out.update({"accuracy": float(accuracy_score(y, yh)), "macro_f1": float(f1_score(y, yh, labels=present, average="macro", zero_division=0)),
                "weighted_f1": float(f1_score(y, yh, labels=present, average="weighted", zero_division=0)),
                "mae_bins": float(np.mean(np.abs(y - yh))), "within1_acc": float(np.mean(np.abs(y - yh) <= 1)),
                "qwk": float(cohen_kappa_score(y, yh, weights="quadratic")) if len(present) > 1 else None,
                "classes_present": present, "class_counts": {int(c): int((y == c).sum()) for c in present}})
    if len(present) > 1:
        Q = P[:, present]; Q = Q / Q.sum(1, keepdims=True)
        out["auroc_ovo_macro"] = float(roc_auc_score(y, Q, multi_class="ovo", average="macro", labels=present)) if len(present) > 2 \
            else float(roc_auc_score(y == present[1], Q[:, 1]))
    else:
        _undef(out, "qwk", "single class"); _undef(out, "auroc_ovo_macro", "single class")
    return out


def select_drug_threshold(Y, P):
    """global micro-F1-maximising threshold on validation (grid 0.01..0.99, ties -> smallest)"""
    Y = Y.astype(bool); npos = Y.sum(); best, bt = -1, None
    for t in GRID:
        Yh = P >= t; tp = (Yh & Y).sum(); fp = Yh.sum() - tp; fn = npos - tp
        f = 2 * tp / (2 * tp + fp + fn) if (2 * tp + fp + fn) else 0.0
        if f > best: best, bt = f, float(t)
    return bt


def multilabel(Y, P, thr=None, ks=(5, 10, 20), fixed=0.5):
    Y = Y.astype(bool); out = {"n": int(len(Y)), "labels_per_visit": float(Y.sum(1).mean()) if len(Y) else None}
    if len(Y) == 0: _undef(out, "micro_f1@thr", "empty"); return out
    def at(t, tag):
        Yh = P >= t
        out[f"micro_f1@{tag}"] = float(f1_score(Y, Yh, average="micro", zero_division=0))
        cols = Y.sum(0) > 0
        out[f"macro_f1@{tag}"] = float(f1_score(Y[:, cols], Yh[:, cols], average="macro", zero_division=0))
        inter = (Y & Yh).sum(1); uni = (Y | Yh).sum(1)
        out[f"jaccard@{tag}"] = float(np.mean(np.where(uni > 0, inter / np.maximum(uni, 1), 1.0)))
    at(fixed, "fixed0.5")
    if thr is None: _undef(out, "micro_f1@thr", "no validation-selected threshold supplied")
    else: out["threshold"] = thr; at(thr, "thr")
    out["macro_f1_classes_evaluated"] = int((Y.sum(0) > 0).sum()); out["classes_without_positives"] = int((Y.sum(0) == 0).sum())
    order = np.argsort(-P, 1); npos = Y.sum(1)
    for k in ks:
        hit = np.take_along_axis(Y, order[:, :k], 1).sum(1)
        out[f"precision@{k}"] = float(np.mean(hit / k)); out[f"recall@{k}"] = float(np.mean(hit[npos > 0] / npos[npos > 0]))
    # ranking: per-visit AUROC and AP (visits with >= 1 positive and >= 1 negative)
    ranks = np.argsort(np.argsort(P, 1), 1) + 1; nn = Y.shape[1] - npos; ok = (npos > 0) & (nn > 0)
    au = ((ranks * Y).sum(1) - npos * (npos + 1) / 2)[ok] / (npos[ok] * nn[ok])
    out["sample_auroc"] = float(au.mean()) if ok.any() else None
    ys = np.take_along_axis(Y, order, 1); prec = np.cumsum(ys, 1) / np.arange(1, Y.shape[1] + 1)
    out["sample_ap"] = float(((prec * ys).sum(1) / np.maximum(npos, 1))[npos > 0].mean())
    return out


PRIMARY = {"binary": "auroc", "ordinal": "macro_f1", "multilabel": "micro_f1@thr"}


def selection_score(results, tasks, main):
    """Equal weight over main tasks; within a task equal weight over its supported datasets. Undefined -> None + reason."""
    comp, reasons = {}, {}
    for t in main:
        vals = []
        for d in tasks[t]["datasets"]:
            r = results.get(t, {}).get(d); v = None if r is None else r.get(PRIMARY[tasks[t]["kind"]])
            comp[f"{t}/{d}"] = v
            if v is None: reasons[f"{t}/{d}"] = "metric undefined or not evaluated"
            vals.append(v)
        comp[t] = None if any(x is None for x in vals) else float(np.mean(vals))
    score = None if any(comp[t] is None for t in main) else float(np.mean([comp[t] for t in main]))
    return score, comp, reasons
