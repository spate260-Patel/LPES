"""Full training run (one seed).  python train.py --config configs/main.json [--resume] [--time_budget_min 630]
Refuses to train unless the pilot result passed (--pilot_result, default results/combined_train_v3/pilot/pilot_result.json)
and matches this code + config. Validation only; never touches test labels. Exit code 3 = time budget reached (resubmit)."""
import os, sys, json, time, argparse
import numpy as np, torch
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from trainer import Trainer, check_graph, environment, log, BASE
from policy import SelectionPolicy

ap = argparse.ArgumentParser()
ap.add_argument("--config", required=True); ap.add_argument("--resume", action="store_true")
ap.add_argument("--time_budget_min", type=float, default=0.0)
ap.add_argument("--pilot_result", default=None, help="default results/combined_train_v3/pilot_<run_name>/pilot_result.json")
ap.add_argument("--skip_pilot_gate", action="store_true", help="ONLY for fine-tuning runs that start from a gated checkpoint")
args = ap.parse_args()
cfg = json.load(open(args.config)); RUN = cfg["run_name"]
OUT = f"{BASE}/results/combined_train_v3/{RUN}"; CK = f"{BASE}/ckpt/combined_train_v3/{RUN}"
os.makedirs(OUT, exist_ok=True); os.makedirs(CK, exist_ok=True)
env = environment()
if args.pilot_result is None: args.pilot_result = f"{BASE}/results/combined_train_v3/pilot_{RUN}/pilot_result.json"

# ---------------- gate: pilot must have passed with the same training code and compatible config
if not args.skip_pilot_gate:
    if not os.path.exists(args.pilot_result): sys.exit(f"pilot result missing: {args.pilot_result} -> not training")
    pr = json.load(open(args.pilot_result))
    if pr.get("device") != "cuda" or pr.get("override"): sys.exit("pilot result is not an un-overridden GPU pilot -> not training")
    if not pr.get("passed"): sys.exit(f"pilot did not pass ({pr.get('failed')}) -> not training")
    code_now = {k: v for k, v in env["train_code_sha256_16"].items() if k.endswith(".py")}
    code_pilot = {k: v for k, v in pr["environment"]["train_code_sha256_16"].items() if k.endswith(".py")}
    if code_now != code_pilot: sys.exit(f"training code changed since the pilot: {sorted(k for k in code_now if code_now.get(k) != code_pilot.get(k))}")
    for k in ("graph", "tasks", "main_tasks", "d", "heads", "layers", "fanout", "max_hist", "drug_filter", "selection"):
        if pr["config"].get(k) != cfg.get(k): sys.exit(f"config key {k} differs from the gated pilot -> rerun the pilot")
    if pr["provenance"]["files_sha256"] != check_graph(cfg["graph"])["files_sha256"]: sys.exit("graph artifacts changed since the pilot")

T = Trainer(cfg)
if args.resume and os.path.exists(f"{CK}/last.pt"):
    T.load(f"{CK}/last.pt"); log(f"resumed at step {T.step} epoch {T.epoch} best {T.best}")
else:
    json.dump({"config": cfg, "provenance": T.prov, "environment": env, "cohort": T.cohort,
               "groups": [list(g) for g in T.groups], "dataset_alloc": T.sampler.alloc,
               "drug_vocab_dropped": T.tasks.get("drug", {}).get("vocab_dropped"), "test_labels_blanked": T.test_blanked},
              open(f"{OUT}/run_manifest.json", "w"), indent=1, default=str)
    if "drug" in T.tasks: json.dump(T.tasks["drug"]["vocab"], open(f"{OUT}/drug_label_vocab.json", "w"))
log("groups:", T.groups, "| alloc:", T.sampler.alloc)
SEL = cfg.get("selection")                       # None -> protocol v1 (composite-only early stopping)
POL = None
if SEL and SEL.get("policy") == "smoothed_per_task":
    # optional "selection": {"datasets": {task: [datasets]}} restricts which datasets drive a task's selection (all are still evaluated/logged)
    SDS = {t: list(SEL.get("datasets", {}).get(t, list(T.val_t[t]))) for t in T.main}
    for t in T.main: assert set(SDS[t]) <= set(T.val_t[t]), f"selection datasets for {t} not evaluated"
    POL = SelectionPolicy(T.main, SDS, SEL["window"], SEL["min_delta"], SEL["task_patience"])
    if "policy" in T.extra: POL.load(T.extra["policy"])
    log("selection policy:", SEL)
def save_preds(name, keys):
    import numpy as _np
    _np.savez_compressed(f"{OUT}/val_pred_{name}.npz", epoch=T.epoch,
                         **{f"{k}/vid": T.last_preds[k][0] for k in keys}, **{f"{k}/p": T.last_preds[k][1].astype(_np.float16 if k.startswith("drug/") else _np.float32) for k in keys})
hist = open(f"{OUT}/history.jsonl", "a"); T0 = time.time()
while T.epoch < cfg["max_epochs"]:
    t0 = time.time(); torch.cuda.reset_peak_memory_stats(); L = {}
    for i in range(cfg["steps_per_epoch"]):
        l, gn = T.train_step()
        if not np.isfinite(gn) or not all(np.isfinite(v) for v in l.values()): raise RuntimeError(f"non-finite loss/grad at step {T.step}: {l} {gn}")
        for k, v in l.items(): L.setdefault(k, []).append(v)
    T.epoch += 1; tt = time.time() - t0
    res, score, comp, why = T.evaluate("val", keep_preds=POL is not None)
    rec = {"epoch": T.epoch, "step": T.step, "lr": T.sched.get_last_lr(), "train_loss": {k: float(np.mean(v)) for k, v in L.items()},
           "val_score": score, "val_components": comp, "undefined": why, "train_sec": tt, "eval_sec": time.time() - t0 - tt,
           "peak_gpu_gb": torch.cuda.max_memory_allocated() / 2**30, "exposure": T.sampler.exposure, "cycles": T.sampler.cycles(),
           "dropped_conflicts": T.sampler.dropped}
    json.dump({"epoch": T.epoch, "val": res, "score": score, "components": comp, "thresholds": {f"{a}/{b}": v for (a, b), v in T.thresholds.items()}},
              open(f"{OUT}/val_epoch{T.epoch:03d}.json", "w"), indent=1, default=str)
    log(f"epoch {T.epoch} step {T.step} | loss {rec['train_loss']} | val score {score} | {comp} | {tt:.0f}s train, peak {rec['peak_gpu_gb']:.1f} GB")
    if POL is None:                                                   # protocol v1 (unchanged)
        if score is not None and (T.best is None or score > T.best):
            T.best, T.bad_epochs = score, 0; T.save(f"{CK}/best_overall.pt"); log("   new best overall", score)
        else: T.bad_epochs += 1
        for t in T.main:
            if comp.get(t) is not None and comp[t] > T.best_task.get(t, -1): T.best_task[t] = comp[t]; T.save(f"{CK}/best_{t}.pt")
        stop_now = T.bad_epochs >= cfg["patience"]
    else:                                                             # protocol v2: smoothed per-task policy
        dec = POL.update(T.epoch, comp); T.extra["policy"] = POL.state(); rec["policy"] = dec
        for t in dec["improved"]:
            T.best_task[t] = dec["smoothed_tasks"][t]; T.save(f"{CK}/best_{t}.pt")
            save_preds(f"best_{t}", [k for k in T.last_preds if k.startswith(t + "/")])
        if dec["composite_improved"]:
            T.best = dec["smoothed_composite"]; T.save(f"{CK}/best_overall.pt"); save_preds("best_overall", list(T.last_preds))
            log("   new best smoothed composite", T.best)
        log("   policy:", {"improved": dec["improved"], "since": dec["epochs_since_improvement"], "smoothed": dec["smoothed_tasks"]})
        stop_now = dec["stop"]
    T.save(f"{CK}/last.pt"); hist.write(json.dumps(rec, default=str) + "\n"); hist.flush()
    if stop_now: log("early stop:", "composite patience" if POL is None else "every main task stalled for task_patience epochs"); break
    if args.time_budget_min and (time.time() - T0) / 60 > args.time_budget_min: log("time budget reached; exiting for resubmission"); sys.exit(3)
json.dump({"best_overall": T.best, "best_per_task": T.best_task, "epochs": T.epoch, "steps": T.step}, open(f"{OUT}/DONE.json", "w"), indent=1)
log("done", T.best)
