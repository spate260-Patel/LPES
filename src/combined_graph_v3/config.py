"""Shared configuration for combined_graph_v3. Every path is verified at use; nothing here writes data."""
import os, hashlib, json, subprocess, time

VERSION = "combined_graph_v3"
SEED = 612                          # split seed, identical to v1/v2 (MIMIC-IV split is reused unchanged)
NPMI_TAU, NPMI_KAPPA = 0.10, 5      # v2 co-occurrence thresholds (train visits only)
MIN_TRAIN_VISITS_CONCEPT = 5        # data-derived concept node kept if seen in >= this many TRAIN visits
MIN_TRAIN_VISITS_LABEL = 10         # ATC-4 drug label kept if positive in >= this many TRAIN drug-task visits
PREFIX_MIN_PURITY = 0.5             # INSPIRE ICD-10 prefix -> CCS accepted only if the majority CCS covers >= 50% of codes
DATASETS = ["mimic4", "mimic3", "inspire", "hirid"]

BASE = os.path.expanduser(os.environ.get("MIGHTEHR_BASE", "~/lpes/mightehr"))
P, P2, EXT = f"{BASE}/processed", f"{BASE}/processed/v2", f"{BASE}/external"
RAW = {"mimic4": f"{BASE}/dataset/mimic-iv-3.1", "mimic3": f"{BASE}/dataset/mimic-iii-1.4",
       "inspire": f"{BASE}/dataset/inspire-1.4.2"}
HIRID_ROOT = os.environ.get("HIRID_ROOT", f"/scratch/{os.environ.get('USER', 'spate260')}/lpes/datasets/hirid")
OUT = os.environ.get("V3_OUT", f"{P}/{VERSION}")
STAGE = f"{OUT}/stage1_sources"
LOGS = os.environ.get("V3_LOGS", f"{BASE}/logs/{VERSION}")
# Official non-overlap evidence (optional): PhysioNet "MIMIC-III Clinical Database CareVue subset" v1.4 (2022) keeps only
# CareVue ICU stays (icustays.dbsource = 'carevue') with their subject_id / hadm_id / icustay_id, filters every table by its
# most specific identifier, and removes every subject with a hospitalisation in MIMIC-IV v2.0. Reproducing it needs the
# subset's PATIENTS.csv.gz AND ADMISSIONS.csv.gz (ICUSTAYS.csv.gz used when present): a subject list alone does not
# reproduce its admission restriction. Point MIMIC3_CAREVUE_SUBSET_DIR at the folder holding those files.
CAREVUE_SUBSET_DIR = os.environ.get("MIMIC3_CAREVUE_SUBSET_DIR", "")
MIMIC4_DB_END_YEAR = 2022           # MIMIC-IV v3.0+: "stays occurring between 2020 and 2022, inclusive, were added"
READM_WINDOW_DAYS = 15              # paper / v2 readmission window
READM_SHIFT_MARGIN_YEARS = 1        # extra year: MIMIC-IV date shifts are not documented as calendar-year aligned
HERE = os.path.dirname(os.path.abspath(__file__))

def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)

def need(*paths):
    """Fail fast with a clear message if an input is missing."""
    miss = [p for p in paths if not os.path.exists(p)]
    if miss:
        raise FileNotFoundError("missing inputs:\n  " + "\n  ".join(miss))

def code_version():
    """Git commit of the repo + sha256 of every v3 source file (recorded in the build manifest)."""
    try:
        commit = subprocess.check_output(["git", "-C", BASE, "rev-parse", "HEAD"], text=True).strip()
        dirty = bool(subprocess.check_output(["git", "-C", BASE, "status", "--porcelain", "src/combined_graph_v3"], text=True).strip())
    except Exception:
        commit, dirty = "unknown", None
    files = {}
    for f in sorted(os.listdir(HERE)):
        if f.endswith((".py", ".sh")):
            files[f] = hashlib.sha256(open(os.path.join(HERE, f), "rb").read()).hexdigest()[:16]
    return {"git_commit": commit, "v3_folder_uncommitted": dirty, "files_sha256_16": files}

def dump(obj, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    json.dump(obj, open(path, "w"), indent=1, default=str)
