"""VALIDATION-only predictions of saved checkpoints (no test access; test labels stay blanked by Trainer).
   python dump_val_predictions.py --run main_s612 [--ckpts best_overall,best_mort,...]
Writes results/combined_train_v3/<run>/analysis/val_pred_<ckpt>.npz (patient-level; stays on Sol, git-ignored).
Does not modify the run's checkpoints, history or results."""
import os, sys, json, argparse, numpy as np, torch
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from trainer import Trainer, BASE, log
ap = argparse.ArgumentParser(); ap.add_argument("--run", required=True)
ap.add_argument("--ckpts", default="best_overall,best_mort,best_readm15_disch,best_los_admit,best_icu_los_24h,best_drug,last")
a = ap.parse_args()
CK = f"{BASE}/ckpt/combined_train_v3/{a.run}"; OUT = f"{BASE}/results/combined_train_v3/{a.run}/analysis"; os.makedirs(OUT, exist_ok=True)
T = None
for name in a.ckpts.split(","):
    ck = torch.load(f"{CK}/{name}.pt", map_location="cpu", weights_only=False)
    if T is None: T = Trainer(ck["cfg"])
    T.model.load_state_dict(ck["model"]); T.model.eval()
    arr = {"epoch": ck["epoch"]}
    for t, s in T.tasks.items():
        for d, vids in T.val_t[t].items():
            order, P = T.predict(t, vids, ck["cfg"]["eval_batch_size"])
            arr[f"{t}/{d}/vid"] = order.numpy(); arr[f"{t}/{d}/p"] = P.numpy().astype(np.float16 if s["kind"] == "multilabel" else np.float32)
    np.savez_compressed(f"{OUT}/val_pred_{name}.npz", **arr)
    json.dump({k: v for k, v in ck["thresholds"].items()}, open(f"{OUT}/thresholds_{name}.json", "w"))
    log(f"{name} (epoch {ck['epoch']}) -> {OUT}/val_pred_{name}.npz")
