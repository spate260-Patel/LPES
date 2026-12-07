"""GPU pilot with explicit acceptance gates.   python pilot.py --config configs/main.json [--steps 40] [--eval_cap 2048]
Writes results/combined_train_v3/pilot/pilot_result.json (machine-readable) and exits 1 if ANY gate fails, so the
dependent full-training job (afterok) never starts; train.py re-checks the file as a second gate.
Real optimiser updates; validation only (test labels are blanked in memory)."""
import os, sys, json, time, copy, argparse, traceback
import numpy as np, torch, dgl
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from trainer import Trainer, check_graph, environment, log, BASE
from tasks import EXCLUDED_DATASETS
from data import eval_batches

ap = argparse.ArgumentParser()
ap.add_argument("--config", required=True); ap.add_argument("--steps", type=int, default=40)
ap.add_argument("--eval_cap", type=int, default=2048); ap.add_argument("--overfit_steps", type=int, default=150)
ap.add_argument("--override", default="{}"); ap.add_argument("--tag", default="")
args = ap.parse_args()
cfg = json.load(open(args.config))
for k, v in json.loads(args.override).items(): cfg[k] = v                 # CPU smoke tests only (recorded in the result)
OUT = f"{BASE}/results/combined_train_v3/pilot_{cfg['run_name']}{args.tag}"; os.makedirs(OUT, exist_ok=True)
CKP = f"{BASE}/ckpt/combined_train_v3/pilot_{cfg['run_name']}{args.tag}"; os.makedirs(CKP, exist_ok=True)
DEV = "cuda" if torch.cuda.is_available() else "cpu"
cuda = torch.cuda.is_available()
def peak(): return torch.cuda.max_memory_allocated() / 2**30 if cuda else None
def reset(): cuda and torch.cuda.reset_peak_memory_stats()
G_ = []; R = {"config": cfg, "gates": {}, "measurements": {}, "device": None}
def gate(name, ok, detail=None):
    R["gates"][name] = {"pass": bool(ok), "detail": detail}; log(("PASS " if ok else "FAIL ") + name, json.dumps(detail, default=str)[:400] if detail is not None else "")

def finish():
    R["passed"] = all(g["pass"] for g in R["gates"].values()); R["failed"] = [k for k, g in R["gates"].items() if not g["pass"]]
    json.dump(R, open(f"{OUT}/pilot_result.json", "w"), indent=1, default=str)
    log("PILOT", "PASSED" if R["passed"] else f"FAILED {R['failed']}"); sys.exit(0 if R["passed"] else 1)

try:
    R["device"] = DEV; R["override"] = json.loads(args.override)
    R["environment"] = environment(); prov = check_graph(cfg["graph"]); R["provenance"] = prov
    gate("graph VALIDATED, report matches, graph code unchanged", True, {"validated": prov["validated"]})
    import policy as _pol
    ok_pol, imp_seq, stop_seq = _pol.self_test(); sel = cfg.get("selection")
    ok_cfg = sel is None or (sel.get("policy") == "smoothed_per_task" and all(k in sel for k in ("window", "min_delta", "task_patience")))
    gate("selection policy: deterministic self-test (smoothing, per-task improvement, undefined metrics, stop rule, resume) and config keys",
         ok_pol and ok_cfg, {"improved": imp_seq, "stop": stop_seq, "selection": sel})
    t0 = time.time(); T = Trainer(cfg, device=DEV, provenance=prov); R["measurements"]["init_sec"] = time.time() - t0
    R["cohort"] = T.cohort; R["groups"] = [list(g) for g in T.groups]; R["alloc"] = T.sampler.alloc
    # ---------------- static checks: shapes, class order, masks, cutoffs, excluded datasets
    tv = json.load(open(f"{T.G.path}/task_views.json"))
    shapes = {t: s["n_out"] for t, s in T.tasks.items()}
    ok = all(T.model.heads[t].out_features == s["n_out"] for t, s in T.tasks.items())
    if "drug" in T.tasks:
        voc = T.tasks["drug"]["vocab"]; ok &= voc == sorted(voc) and len(voc) == T.DR.shape[1]
        ok &= T.model.heads["drug"].out_features == len(voc) != T.G.g.num_nodes("drug")
    gate("head widths = label vocab sizes; drug classes sorted ATC-4, width != drug-node count", ok,
         {"widths": shapes, "drug_vocab_dropped": T.tasks.get("drug", {}).get("vocab_dropped"), "drug_nodes": T.G.g.num_nodes("drug")})
    cut_ok = all(T.batchers[T.group_of[t]].cutoff == tv["views"][s["view"]]["cutoff"] for t, s in T.tasks.items())
    gate("every task's batcher uses its own validated view (cutoff, hidden relations, masks)", cut_ok,
         {t: {"cutoff": T.batchers[T.group_of[t]].cutoff, "hidden": len(T.batchers[T.group_of[t]].hide),
              "masked_cols": int(len(T.batchers[T.group_of[t]].mask_cols))} for t in T.tasks})
    excl = all(d not in T.train_t[t] for t in T.tasks for d in EXCLUDED_DATASETS) and all(d not in T.val_t[t] for t in T.tasks for d in EXCLUDED_DATASETS)
    gate("MIMIC-III contributes no training/selection targets; test labels blanked", excl and T.test_blanked > 0 and
         not any(T.G.labels.loc[(T.G.visits.split == "test").values, [c for c in T.G.labels if c.startswith("m_")]].any()),
         {"test_rows_blanked": T.test_blanked, "train_datasets": {t: list(T.train_t[t]) for t in T.tasks}})
    # ---------------- gradient probe: each task alone -> finite, nonzero encoder and head gradients
    probe = {}
    for grp, union, per in T.sampler.step():
        outs = T.forward_group(grp, union, per)
        for t, (lg, v) in outs.items():
            T.opt.zero_grad(set_to_none=True); l = T.task_loss(t, lg, v); l.backward(retain_graph=True)
            ge = [p.grad for n, p in T.model.named_parameters() if n.startswith("encoder.") and p.grad is not None]
            gh = [p.grad for n, p in T.model.named_parameters() if n.startswith(f"heads.{t}.") and p.grad is not None]
            ne = float(torch.sqrt(sum((g.float() ** 2).sum() for g in ge))) if ge else 0.0
            nh = float(torch.sqrt(sum((g.float() ** 2).sum() for g in gh))) if gh else 0.0
            other = [n for n, p in T.model.named_parameters() if n.startswith("heads.") and not n.startswith(f"heads.{t}.") and p.grad is not None and p.grad.abs().sum() > 0]
            probe[t] = {"loss": float(l), "enc_grad_norm": ne, "head_grad_norm": nh, "other_heads_with_grad": other, "targets": len(v)}
    T.opt.zero_grad(set_to_none=True)
    gate("gradient probe: every task has finite nonzero encoder + own-head gradients, no other head touched",
         all(np.isfinite(p["loss"]) and p["enc_grad_norm"] > 0 and p["head_grad_norm"] > 0 and np.isfinite(p["enc_grad_norm"]) and not p["other_heads_with_grad"]
             for p in probe.values()) and set(probe) == set(T.sampler.tasks), probe)
    # ---------------- task-view protections in the GPU trainer (structural audit on real training batches)
    errs = []
    for grp, union, per in T.sampler.step():
        bat = T.batchers[grp]; (blocks, x, *_), D = bat.make(union.to(T.dev), debug=True); tg = union.to(T.dev)
        if T.G.patient[union].unique().numel() != len(union): errs.append("patient duplicated")
        for b in blocks:
            for c in b.canonical_etypes:
                if b.num_edges(c) == 0: continue
                su, dv = T.G.g.find_edges(b.edges[c].data[dgl.EID], etype=c)
                if c[1] in bat.hide and ((c[0] == "visit" and torch.isin(su, tg).any()) or (c[2] == "visit" and torch.isin(dv, tg).any())): errs.append(f"{grp}: hidden {c[1]}")
                if c[0] == "visit" and c[2] != "visit" and len(D["future"]) and torch.isin(su, D["future"]).any(): errs.append(f"{grp}: future edge")
        rows = torch.isin(D["inp"]["visit"], tg)
        if len(bat.mask_cols) and (x["visit"][rows][:, bat.mask_cols] != 0).any(): errs.append(f"{grp}: masked features visible")
        for t, v in per.items():
            ds = set(T.G.visits.ds.values[v.numpy()]); sp = set(T.G.visits.split.values[v.numpy()])
            if sp != {"train"} or not ds <= set(T.train_t[t]): errs.append(f"{t}: target from {sp}/{ds}")
            if not T.G.labels[T.tasks[t]["mask_col"]].values[v.numpy()].all(): errs.append(f"{t}: target fails its mask")
    any_b = next(iter(T.batchers.values())); one = next(iter(next(iter(T.train_t.values())).values()))[:1]
    try: any_b.make(torch.cat([one, one]).to(T.dev)); rej = False      # same patient twice -> must raise
    except ValueError: rej = True
    gate("view protections active in the GPU trainer; batches patient-disjoint, train-split, eligible; duplicate-patient batch rejected",
         not errs and rej, {"errors": sorted(set(errs))})
    # ---------------- real optimiser updates + resume test
    half = args.steps // 2; losses, gns, times, mem = [], [], [], []
    reset(); ds_seen = {}
    for i in range(args.steps):
        if i == half: T.save(f"{CKP}/resume_test.pt"); ref_state = copy.deepcopy(T.state())
        rec = []; ts = time.time(); l, gn = T.train_step(record=rec); (cuda and torch.cuda.synchronize()); times.append(time.time() - ts)
        losses.append(l); gns.append(gn)
        for grp, union, per in rec:
            for t, v in per.items():
                for d in T.G.visits.ds.values[v.numpy()]: ds_seen[(t, d)] = ds_seen.get((t, d), 0) + 1
        if i >= half and i < half + 5: G_.append([(g, u) for g, u, _ in rec])
    fin = all(np.isfinite(g) for g in gns) and all(np.isfinite(v) for l in losses for v in l.values())
    gate("finite losses and gradient norms over all pilot steps", fin, {"first": losses[0], "last": losses[-1], "grad_norm_range": [min(gns), max(gns)]})
    exp_ds = {(t, d) for t in T.sampler.tasks for d in T.sampler.alloc[t]}
    gate("every active task x dataset received optimisation targets; excluded datasets none",
         set(ds_seen) == exp_ds and not any(d in EXCLUDED_DATASETS for _, d in ds_seen), {f"{t}/{d}": n for (t, d), n in ds_seen.items()})
    R["measurements"].update({"step_sec_median": float(np.median(times[2:])), "step_sec_max": float(np.max(times)),
                              "peak_gpu_gb_train": peak(), "batch_sizes": cfg["batch_sizes"],
                              "dropped_conflicts": T.sampler.dropped, "gpu": R["environment"]["gpu"]})
    T2 = Trainer(cfg, device=DEV, provenance=prov); T2.load(f"{CKP}/resume_test.pt")
    eq = lambda a, b: torch.equal(a.detach().cpu(), b.detach().cpu())     # device-independent comparison
    same_params = all(eq(a, b) for a, b in zip(ref_state["model"].values(), T2.model.state_dict().values()))
    so, s2 = ref_state["opt"]["state"], T2.opt.state_dict()["state"]
    same_opt = set(so) == set(s2) and all(eq(so[k][q], s2[k][q]) for k in so for q in so[k] if torch.is_tensor(so[k][q]))
    dev_ok = all((q == "step") == (s2[k][q].device.type == "cpu") for k in s2 for q in s2[k] if torch.is_tensor(s2[k][q])) if cuda else True
    same_sched = ref_state["sched"]["last_epoch"] == T2.sched.state_dict()["last_epoch"]
    same_sampler = ref_state["sampler"] == T2.sampler.state() and T2.step == ref_state["step"]
    nb = []
    for _ in range(5): rec = []; T2.train_step(record=rec); nb.append([(g, u) for g, u, _ in rec])
    same_batches = all(len(a) == len(b) and all(ga == gb and torch.equal(ua, ub) for (ga, ua), (gb, ub) in zip(a, b)) for a, b in zip(G_, nb))
    gate("save/load resume restores model, optimiser, scheduler, sampler/RNG and training position; next 5 batches identical",
         same_params and same_opt and dev_ok and same_sched and same_sampler and same_batches,
         {"params": same_params, "optimizer": same_opt, "optimizer_devices_ok(step on CPU, moments on GPU)": dev_ok,
          "scheduler": same_sched, "sampler_and_step": same_sampler, "next_batches": same_batches})
    del T2; (cuda and torch.cuda.empty_cache())
    # ---------------- evaluation coverage on FULL validation sets (planning) + metric paths (capped)
    cov = {}
    for t in T.tasks:
        for d, v in T.val_t[t].items():
            bs = eval_batches(T.G, v, cfg["eval_batch_size"]); allv = torch.cat(bs)
            cov[f"{t}/{d}"] = {"targets": len(v), "covered_once": bool(len(allv) == len(v) and allv.unique().numel() == len(v) and torch.equal(allv.sort().values, v.sort().values)),
                               "patient_disjoint": all(T.G.patient[b].unique().numel() == len(b) for b in bs)}
    gate("validation planning covers every target exactly once, patient-disjoint (full validation sets)",
         all(c["covered_once"] and c["patient_disjoint"] for c in cov.values()), cov)
    te = time.time(); reset()
    res, score, comp, why = T.evaluate("val", cap=args.eval_cap)
    R["measurements"].update({"eval_sec_capped": time.time() - te, "eval_cap": args.eval_cap, "peak_gpu_gb_eval": peak()})
    paths = {f"{t}/{d}": sorted(k for k in r if not isinstance(r[k], dict)) for t, rr in res.items() for d, r in rr.items()}
    need = {"binary": "auroc", "ordinal": "macro_f1", "multilabel": "micro_f1@thr"}
    ok = all(res[t][d].get(need[T.tasks[t]["kind"]]) is not None for t in T.tasks for d in T.val_t[t])
    gate("all task x dataset metric paths execute; primary metrics defined; selection score computed",
         ok and score is not None, {"score": score, "components": comp, "undefined": why})
    R["val_metrics_capped"] = res
    # ---------------- overfit check on a small fixed TRAINING subset (learning, not generalisation)
    cfg2 = dict(cfg, lr=1e-3, dropout=0.0, warmup_steps=1); T3 = Trainer(cfg2, device=DEV, provenance=prov)
    fixed = T3.sampler.step(); first, last = None, None
    for i in range(args.overfit_steps):
        T3.model.train(); T3.opt.zero_grad(set_to_none=True); L = {}
        for grp, union, per in fixed:
            outs = T3.forward_group(grp, union, per); tot = 0
            for t, (lg, v) in outs.items():
                l = T3.task_loss(t, lg, v); L[t] = float(l); tot = tot + l
            tot.backward()
        torch.nn.utils.clip_grad_norm_(T3.model.parameters(), cfg["grad_clip"]); T3.opt.step()
        if i == 0: first = L
        last = L
    # criterion (chosen after attempt 4, see PILOT_RESULTS.md): final loss <= 95% of the best CONSTANT predictor's loss on
    # the same fixed batch, with the training loss definitions/weights -> evidence of input-dependent learning, not base rates
    const = {}
    for grp, union, per in fixed:
        for t, v in per.items():
            s_ = T3.tasks[t]; vd = v.to(T3.dev)
            if s_["kind"] == "binary":
                y = T3.Y[t][vd].double().cpu().numpy(); pw = np.array([T3.pos_w[(t, d)] for d in T3.G.visits.ds.values[v.numpy()]])
                ws = np.where(y == 1, pw, 1.0); q = (ws * y).sum() / ws.sum()
                if q <= 0 or q >= 1: const[t] = None; continue          # single-class batch: constant predictor is perfect
                const[t] = float((ws * -(y * np.log(q) + (1 - y) * np.log(1 - q))).sum() / len(y))
            elif s_["kind"] == "ordinal":
                y = T3.Y[t][vd].cpu().numpy(); w = T3.cls_w[t].cpu().numpy(); wy = w[y]
                pc = {c: wy[y == c].sum() / wy.sum() for c in np.unique(y)}
                const[t] = float(sum(w[c] * -np.log(pc[c]) for c in y) / wy.sum())
            else:
                Y = T3.DR[vd].double().cpu().numpy(); q = Y.mean(0).clip(1e-12, 1 - 1e-12)
                const[t] = float(-(Y * np.log(q) + (1 - Y) * np.log(1 - q)).mean())
    rel = {t: (last[t] / const[t] if const.get(t) else None) for t in last}
    # single-class binary batch (constant predictor undefined/perfect): fall back to the original <= 60%-of-start rule
    okt = {t: (rel[t] <= 0.95 if rel[t] is not None else last[t] <= 0.6 * first[t]) for t in last}
    gate("overfit check: on a fixed small training batch every task's loss falls to <= 95% of the best constant-predictor loss",
         set(okt) == set(T3.sampler.tasks) and all(okt.values()),
         {"first": first, "last": last, "constant_predictor": const, "last_over_constant": rel, "pass_by_task": okt,
          "fallback_single_class": [t for t in last if rel[t] is None],
          "ratio_to_start": {t: last[t] / first[t] for t in first}, "steps": args.overfit_steps})
except Exception as e:
    gate("pilot ran without exceptions", False, {"error": repr(e), "trace": traceback.format_exc()[-3000:]})
finish()
