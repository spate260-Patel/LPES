"""PREPARED, NOT RUN: test-set evaluation of a FINAL, validation-selected checkpoint.
    python evaluate_test.py --run main_s612 --checkpoint best_overall --confirm_selection_frozen
    python evaluate_test.py --run p2_s612 --checkpoint best_overall,best_mort,... --confirm_selection_frozen   (several, one load)
Requires results/combined_train_v3/<run>/SELECTION_FROZEN.json (written by hand or by the selection step) naming the
checkpoint(s) (key "checkpoint" or list "checkpoints") and config; refuses otherwise, so test results cannot feed back into tuning. Uses validation-selected
thresholds stored in the checkpoint (never re-selected on test). Reports primary-evaluation datasets only
(G.targets(..., primary_only=True): no MIMIC-III). Writes results/combined_train_v3/<run>/test_<checkpoint>.json and test_pred_<checkpoint>.npz (vids + probabilities, for the
pre-declared seed ensemble and paired comparisons)."""
import numpy as np
import os, sys, json, argparse, torch
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from trainer import Trainer, BASE, log, GraphV3
from data import eval_batches
import metrics as M
ap = argparse.ArgumentParser(); ap.add_argument("--run", required=True); ap.add_argument("--checkpoint", default="best_overall")
ap.add_argument("--confirm_selection_frozen", action="store_true"); args = ap.parse_args()
OUT = f"{BASE}/results/combined_train_v3/{args.run}"; fz = f"{OUT}/SELECTION_FROZEN.json"
if not (args.confirm_selection_frozen and os.path.exists(fz)): sys.exit("selection not frozen: write SELECTION_FROZEN.json and pass --confirm_selection_frozen")
sel = json.load(open(fz)); frozen = sel.get("checkpoints") or [sel["checkpoint"]]
CKS = args.checkpoint.split(",")
for c in CKS: assert c in frozen, f"{c}: not in the frozen selection {frozen}"
T = None; D = None
for c in CKS:
    ck = torch.load(f"{BASE}/ckpt/combined_train_v3/{args.run}/{c}.pt", map_location="cuda", weights_only=False)
    if T is None:
        T = Trainer(ck["cfg"]); cfg0 = ck["cfg"]
        G = GraphV3(ck["cfg"]["graph"], device="cpu")                  # un-blanked labels, read only here
    assert ck["cfg"] == cfg0, f"{c}: config differs from the run's other checkpoints"
    T.model.load_state_dict(ck["model"]); T.model.eval()
    thr = {tuple(k.split("/")): v for k, v in ck["thresholds"].items()}
    res, preds = {}, {}
    for t, s in T.tasks.items():
        res[t] = {}
        for d in s["datasets"]:
            vids = G.targets(s["view"], "test", datasets=[d], primary_only=True)
            if len(vids) == 0: continue
            with torch.no_grad(): order, P = T.predict(t, vids, ck["cfg"]["eval_batch_size"])
            o = order.numpy(); preds[f"{t}/{d}/vid"] = o
            preds[f"{t}/{d}/p"] = P.numpy().astype(np.float16 if s["kind"] == "multilabel" else np.float32)
            if s["kind"] == "binary": res[t][d] = M.binary(G.label(s["view"])[o].numpy(), P.numpy(), thr.get((t, d)))
            elif s["kind"] == "ordinal": res[t][d] = M.ordinal(G.label(s["view"])[o].numpy(), P.numpy(), s["classes"])
            else:
                if D is None: D = G.drug_matrix()[:, s["graph_vocab_index"]]
                res[t][d] = M.multilabel(D[o].numpy(), P.numpy(), thr.get((t, d)))
    json.dump({"run": args.run, "checkpoint": c, "epoch": ck["epoch"], "test": res}, open(f"{OUT}/test_{c}.json", "w"), indent=1, default=str)
    np.savez(f"{OUT}/test_pred_{c}.npz", epoch=ck["epoch"], **preds)
    log("wrote", f"{OUT}/test_{c}.json", f"and test_pred_{c}.npz (epoch {ck['epoch']})")
