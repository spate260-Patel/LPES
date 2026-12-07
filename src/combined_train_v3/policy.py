"""Validation-only checkpoint/stopping policy 'smoothed-per-task' (protocol v2, see METRICS_AND_SELECTION.md).
Same tasks, primary metrics and equal weights as protocol v1; only smoothing, stopping and checkpointing differ.
- smoothed component(t, d, e) = mean of the primary metric over the last `window` evaluations (fewer at the start);
  smoothed task = mean over the task's datasets; smoothed composite = mean over main tasks.
- a task IMPROVES at epoch e if its smoothed value exceeds its best smoothed value so far by >= min_delta[t]
  (the first defined value always counts); best_<task> is saved at that epoch.
- the composite improves analogously (min_delta = mean of task deltas) -> best_overall.
- STOP when every main task has gone `patience` epochs without improving (and e >= window), or at max_epochs.
Undefined components (None) make that task's smoothed value undefined for the epoch (no improvement, no crash)."""
import numpy as np


class SelectionPolicy:
    def __init__(self, main_tasks, task_datasets, window=3, min_delta=0.002, patience=8):
        self.main, self.tds, self.w, self.p = list(main_tasks), {t: list(task_datasets[t]) for t in main_tasks}, int(window), int(patience)
        self.delta = {t: float(min_delta[t] if isinstance(min_delta, dict) else min_delta) for t in self.main}
        self.hist, self.best, self.best_ep, self.best_c, self.best_c_ep = [], {}, {}, None, None

    def _smooth(self, key):
        vals = [h.get(key) for h in self.hist[-self.w:]]
        return None if not vals or any(v is None for v in vals) else float(np.mean(vals))

    def update(self, epoch, comp):
        self.hist.append({k: v for k, v in comp.items()})
        st = {}
        for t in self.main:
            parts = [self._smooth(f"{t}/{d}") for d in self.tds[t]]
            st[t] = None if any(x is None for x in parts) else float(np.mean(parts))
        comp_s = None if any(st[t] is None for t in self.main) else float(np.mean([st[t] for t in self.main]))
        improved = []
        for t in self.main:
            if st[t] is not None and (t not in self.best or st[t] >= self.best[t] + self.delta[t]):
                self.best[t], self.best_ep[t] = st[t], epoch; improved.append(t)
        dc = float(np.mean(list(self.delta.values())))
        comp_imp = comp_s is not None and (self.best_c is None or comp_s >= self.best_c + dc)
        if comp_imp: self.best_c, self.best_c_ep = comp_s, epoch
        stalled = {t: (epoch - self.best_ep.get(t, 0)) for t in self.main}
        stop = epoch >= self.w and all(stalled[t] >= self.p for t in self.main)
        return {"smoothed_tasks": st, "smoothed_composite": comp_s, "improved": improved, "composite_improved": comp_imp,
                "epochs_since_improvement": stalled, "stop": stop}

    def state(self): return {"hist": self.hist, "best": self.best, "best_ep": self.best_ep, "best_c": self.best_c, "best_c_ep": self.best_c_ep}
    def load(self, s): self.hist, self.best, self.best_ep, self.best_c, self.best_c_ep = s["hist"], s["best"], s["best_ep"], s["best_c"], s["best_c_ep"]


def self_test():
    """deterministic checks used by the pilot gate"""
    P = SelectionPolicy(["a", "b"], {"a": ["x"], "b": ["x", "y"]}, window=2, min_delta=0.01, patience=2)
    seq = [{"a/x": .5, "b/x": .5, "b/y": .5}, {"a/x": .6, "b/x": .5, "b/y": .5}, {"a/x": .6, "b/x": .5, "b/y": None},
           {"a/x": .6, "b/x": .5, "b/y": .5}, {"a/x": .6, "b/x": .5, "b/y": .5}, {"a/x": .6, "b/x": .5, "b/y": .5}]
    out = [P.update(e + 1, c) for e, c in enumerate(seq)]
    # hand-traced: e1 both first; e2 a .55 (+.05); e3 a .60, b undefined (y=None in window); e4 nothing, a stalled 1;
    # e5 b defined again but .50 < .51, a stalled 2, b stalled 4 -> stop
    ok = ([o["improved"] for o in out] == [["a", "b"], ["a"], ["a"], [], [], []]
          and [o["stop"] for o in out] == [False, False, False, False, True, True]
          and out[2]["smoothed_tasks"]["b"] is None and abs(out[1]["smoothed_tasks"]["a"] - 0.55) < 1e-9)
    # resume: a policy restored from the state after epoch 3 must reproduce epochs 4-5 exactly
    Q = SelectionPolicy(["a", "b"], {"a": ["x"], "b": ["x", "y"]}, window=2, min_delta=0.01, patience=2)
    for e, c in enumerate(seq[:3]): Q.update(e + 1, c)
    R = SelectionPolicy(["a", "b"], {"a": ["x"], "b": ["x", "y"]}, window=2, min_delta=0.01, patience=2)
    import copy; R.load(copy.deepcopy(Q.state()))
    ok = ok and R.update(4, seq[3]) == out[3] and R.update(5, seq[4]) == out[4]
    return bool(ok), [o["improved"] for o in out], [o["stop"] for o in out]
