"""Training/evaluation target scheduling on top of combined_graph_v3's GraphV3 / TaskBatcher / PatientDisjointBatches.

Training sampling (documented in TRAINING_ARCHITECTURE.md):
- Per task t and dataset d there is a STREAM over the training targets of (t, d). A stream cycle is a fresh permutation
  (seeded by seed, task, dataset, cycle number) planned into patient-disjoint chunks of k_{t,d} targets with
  PatientDisjointBatches. Targets are drawn WITHOUT replacement within a cycle; when a cycle ends a new one starts, so
  over many steps small datasets are revisited (cycling), never sampled with replacement inside a cycle.
- k_{t,d} = per-step batch of task t split over its datasets proportionally to n_train_{t,d}^power (default power 0.5 = sqrt;
  config "alloc_power": {task: power}, e.g. 1.0 = proportional to size) (largest remainder).
- One optimiser step = one chunk from every stream of every active task. Datasets are namespaced, so the concatenation
  per task is patient-disjoint by construction.
- Tasks whose task-view specifications are IDENTICAL share one forward pass; the union of their targets must be
  patient-disjoint, so a target of task B whose patient already appears (with a different visit) among task A's targets
  in that step is dropped for this step and counted (`dropped_conflicts`). The same visit serving two tasks is kept once.
- An 'epoch' is a fixed number of optimiser steps (= the evaluation interval), independent of dataset sizes;
  exposure (examples and cycles per task/dataset) is logged.
State (cycle, position per stream) is saved in checkpoints for exact resumption."""
import json, hashlib
import numpy as np, torch
from graph_loader import PatientDisjointBatches


def view_key(spec):
    return json.dumps(spec, sort_keys=True)


def group_tasks(tasks):
    """tasks with byte-identical view specifications share a forward pass"""
    groups = {}
    for t, s in tasks.items(): groups.setdefault(view_key(s["view_spec"]), []).append(t)
    return [tuple(g) for g in groups.values()]


def allocate(total, weights):
    w = np.asarray(weights, float); q = total * w / w.sum(); k = np.floor(q).astype(int)
    for i in np.argsort(-(q - k))[: total - k.sum()]: k[i] += 1
    return k


class Stream:
    def __init__(self, G, vids, chunk, seed):
        self.G, self.vids, self.chunk, self.seed = G, vids, max(int(chunk), 1), seed
        self.cycle, self.pos, self.batches = 0, 0, None
    def _plan(self):
        self.batches = PatientDisjointBatches(self.G, self.vids, self.chunk, shuffle=True, seed=self.seed * 100003 + self.cycle)
    def next(self):
        if self.batches is None: self._plan()
        if self.pos >= len(self.batches):
            self.cycle += 1; self.pos = 0; self._plan()
        b = self.batches[self.pos]; self.pos += 1
        return b
    def state(self): return {"cycle": self.cycle, "pos": self.pos}
    def load(self, st): self.cycle, self.pos, self.batches = st["cycle"], st["pos"], None


class TrainSampler:
    def __init__(self, G, tasks, train_targets, batch_sizes, seed, alloc_power=None):
        """train_targets[t][d] = LongTensor of train vids eligible for task t in dataset d"""
        self.G, self.tasks = G, tasks; self.streams, self.alloc = {}, {}
        for ti, t in enumerate(tasks):
            ds = [d for d in tasks[t]["datasets"] if len(train_targets[t].get(d, [])) > 0]
            n = [len(train_targets[t][d]) for d in ds]
            k = allocate(batch_sizes[t], np.power(np.asarray(n, dtype=float), (alloc_power or {}).get(t, 0.5)))   # default sqrt(n)
            self.alloc[t] = {d: int(x) for d, x in zip(ds, k)}
            for di, (d, kk) in enumerate(zip(ds, k)):
                h = int(hashlib.sha256(f"{t}/{d}".encode()).hexdigest()[:6], 16)
                self.streams[(t, d)] = Stream(G, train_targets[t][d], kk, seed * 7919 + h)
        self.groups = group_tasks(tasks)
        self.exposure = {f"{t}/{d}": 0 for (t, d) in self.streams}; self.dropped = 0

    def step(self):
        """-> list of (group_tasks, union_vids, {task: vids}) for one optimiser step"""
        out = []
        for grp in self.groups:
            per, used_pat, used_vid = {}, set(), set()
            for t in grp:
                v = torch.cat([self.streams[(t, d)].next() for d in self.alloc[t]])
                pat = self.G.patient[v].tolist(); keep = []
                for vi, p in zip(v.tolist(), pat):
                    if vi in used_vid or p not in used_pat: keep.append(vi); used_pat.add(p); used_vid.add(vi)
                    else: self.dropped += 1
                per[t] = torch.tensor(keep, dtype=torch.long)
                for d in self.alloc[t]:
                    self.exposure[f"{t}/{d}"] += int((self.G.visits.ds.values[per[t].numpy()] == d).sum())
            union = torch.tensor(sorted(used_vid), dtype=torch.long)
            out.append((grp, union, per))
        return out

    def state(self): return {"streams": {f"{t}/{d}": s.state() for (t, d), s in self.streams.items()},
                             "exposure": dict(self.exposure), "dropped": self.dropped}
    def load(self, st):
        for (t, d), s in self.streams.items(): s.load(st["streams"][f"{t}/{d}"])
        self.exposure, self.dropped = dict(st["exposure"]), st["dropped"]
    def cycles(self): return {f"{t}/{d}": s.cycle + (s.pos / max(len(s.batches), 1) if s.batches else 0) for (t, d), s in self.streams.items()}


def eval_batches(G, vids, bs):
    """deterministic patient-disjoint evaluation batches covering every target exactly once"""
    return PatientDisjointBatches(G, vids, bs, shuffle=False)
