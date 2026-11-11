"""Batch 2 patch (run once, from src/newmodel, AFTER patch_ablation.py). Safe to re-run.
Adds train_v2.py --drop_feats GROUP[,GROUP]  with groups: demo, admit, codes, history, labs."""
import shutil, sys

M = "BATCH2 PATCH v1"
p = "train_v2.py"
s = open(p).read()
if "ABLATION PATCH v1" not in s:
    sys.exit("ERROR: run patch_ablation.py first")
if M in s:
    print(f"{p}: already patched"); sys.exit(0)
edits = [
    ('ap.add_argument("--cfeats", default="concept_feats_v2.pt"); ap.add_argument("--drop_rels", default="")\n',
     'ap.add_argument("--cfeats", default="concept_feats_v2.pt"); ap.add_argument("--drop_rels", default="")\n'
     'ap.add_argument("--drop_feats", default="")\n'),
    ('else: _keep = list(range(len(_names)))\n',
     'else: _keep = list(range(len(_names)))\n'
     '_GROUPS = {"demo": lambda n: n in ("age", "male"),\n'
     '           "admit": lambda n: n.startswith("adm_type=") or n.startswith("adm_loc="),\n'
     '           "codes": lambda n: n in ("log_n_dx", "log_n_px", "has_px"),\n'
     '           "history": lambda n: n in ("log_days_since_prev", "first_visit", "log_n_prev_visits", "log_visits_prev_365d", "log_prev_los"),\n'
     '           "labs": lambda n: n.startswith("lab_") or n == "no_labs"}\n'
     '_unk = [n for n in _names if not any(f(n) for f in _GROUPS.values())]\n'
     'assert not _unk, f"feature columns in no group: {_unk}"\n'
     'log("feature groups:", {k: sum(f(n) for n in _names) for k, f in _GROUPS.items()})\n'
     'for _gn in [x for x in args.drop_feats.split(",") if x]:\n'
     '    _keep = [i for i in _keep if not _GROUPS[_gn](_names[i])]\n'
     '    log("ablation: dropped feature group", _gn)\n'),
]
for old, new in edits:
    if s.count(old) != 1:
        sys.exit(f"ERROR {p}: expected one match for:\n{old}\nNothing was changed.")
shutil.copy(p, p + ".bak2")
for old, new in edits:
    s = s.replace(old, new)
open(p, "w").write(s + f"\n# {M}\n")
print(f"{p}: patched (backup {p}.bak2)")
