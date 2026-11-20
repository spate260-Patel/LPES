#!/usr/bin/env python3
"""Read-only, aggregate-only HiRID raw-stage exploratory audit.

Works on HiRID.zip with nested reference_data.tar.gz and raw Parquet tarballs.
Runs on an authorized machine, prints aggregates only, and does not save any
patient-level data or features. Reproduces *checks*, not the full notebook
history. Full observation scan is large (776M+ rows).
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import io
from pathlib import Path
import tarfile
import zipfile

import pandas as pd

OBS_ARCHIVE = "raw_stage/observation_tables_parquet.tar.gz"
PHARMA_ARCHIVE = "raw_stage/pharma_records_parquet.tar.gz"
REF_ARCHIVE = "reference_data.tar.gz"


def load_reference(zip_path: Path, filename: str) -> pd.DataFrame:
    with zipfile.ZipFile(zip_path) as outer:
        with outer.open(REF_ARCHIVE) as compressed:
            with tarfile.open(fileobj=compressed, mode="r|gz") as tar:
                for member in tar:
                    if member.isfile() and member.name == filename:
                        raw = tar.extractfile(member).read()
                        return pd.read_csv(io.BytesIO(raw))
    raise FileNotFoundError(filename)


def iter_partitions(zip_path: Path, archive: str, columns, max_parts=None):
    with zipfile.ZipFile(zip_path) as outer:
        with outer.open(archive) as compressed:
            with tarfile.open(fileobj=compressed, mode="r|gz") as tar:
                count = 0
                for member in tar:
                    if not member.isfile() or not member.name.endswith(".parquet"):
                        continue
                    if max_parts is not None and count >= max_parts:
                        break
                    payload = tar.extractfile(member).read()
                    df = pd.read_parquet(io.BytesIO(payload), columns=columns)
                    count += 1
                    yield count, df


def general_summary(general: pd.DataFrame) -> None:
    print("\n[HiRID general table]")
    print(f"  admissions: {len(general):,}")
    print(f"  unique admission IDs: {general['patientid'].nunique():,}")
    print(f"  sex counts: {general['sex'].value_counts(dropna=False).to_dict()}")
    print(f"  age mean/median: {general['age'].mean():.2f} / {general['age'].median():.1f}")
    print(f"  discharge outcomes: {general['discharge_status'].value_counts(dropna=False).to_dict()}")


def observation_summary(zip_path: Path, general: pd.DataFrame, max_parts=None):
    counts = Counter()
    statuses = Counter()
    admissions = set()
    last_observation = {}
    total = missing_value = missing_dt = missing_entry = 0
    negative = more_5m = more_1h = partitions = 0

    for partitions, df in iter_partitions(
        zip_path, OBS_ARCHIVE,
        ["patientid", "variableid", "datetime", "entertime", "status", "value"],
        max_parts,
    ):
        total += len(df)
        admissions.update(df["patientid"].dropna().unique().tolist())
        counts.update(df["variableid"].value_counts().to_dict())
        statuses.update(df["status"].value_counts().to_dict())
        missing_value += int(df["value"].isna().sum())
        missing_dt += int(df["datetime"].isna().sum())
        missing_entry += int(df["entertime"].isna().sum())

        delta = (df["entertime"] - df["datetime"]).dt.total_seconds()
        negative += int((delta < 0).sum())
        more_5m += int((delta < -300).sum())
        more_1h += int((delta < -3600).sum())

        # Exploratory status screen from the notebook; must be validated
        # against the source status bit definitions before final modeling.
        status = df["status"].fillna(0).astype("int64")
        valid = (status >= 0) & ((status & 2) == 0) & ((status & 32) == 0)
        latest = df.loc[valid].groupby("patientid")["datetime"].max()
        for patient_id, stamp in latest.items():
            if pd.isna(stamp):
                continue
            prior = last_observation.get(patient_id)
            if prior is None or stamp > prior:
                last_observation[patient_id] = stamp

        if partitions % 25 == 0:
            print(f"  observations processed {partitions} partitions / {total:,} records", flush=True)

    print("\n[Raw observations]")
    print(f"  partitions: {partitions:,}; rows: {total:,}")
    print(f"  admissions: {len(admissions):,}; distinct variable IDs: {len(counts):,}")
    print(f"  missing value / datetime / entertime: {missing_value:,} / {missing_dt:,} / {missing_entry:,}")
    print(f"  negative entry lag: {negative:,} ({negative / total * 100:.2f}%)" if total else "  no rows")
    print(f"  negative >5min: {more_5m:,}; negative >1h: {more_1h:,}")
    print(f"  top IDs by records: {counts.most_common(10)}")
    print(f"  status counts: {statuses.most_common()}")

    # Observation-evidence cohort, NOT a verified ICU-stay cohort.
    candidate = general[["patientid", "admissiontime", "discharge_status"]].copy()
    candidate["admissiontime"] = pd.to_datetime(candidate["admissiontime"])
    candidate["last_observation"] = candidate["patientid"].map(last_observation)
    at_least_24 = (
        candidate["last_observation"] >=
        candidate["admissiontime"] + pd.Timedelta(hours=24)
    )
    eligible = candidate.loc[
        at_least_24 &
        candidate["discharge_status"].isin(["alive", "dead"])
    ]
    print("\n[24h observation-evidence proxy, not verified ICU eligibility]")
    print(f"  admissions with >=24h evidence: {int(at_least_24.sum()):,}")
    print(f"  with evidence and known outcome: {len(eligible):,}")
    print(f"  outcome counts: {eligible['discharge_status'].value_counts().to_dict()}")
    return admissions


def pharma_summary(zip_path: Path, general: pd.DataFrame, reference: pd.DataFrame, max_parts=None):
    pharma_names = (
        reference.loc[reference["Source Table"] == "Pharma", ["ID", "Variable Name"]]
        .drop_duplicates("ID").set_index("ID")["Variable Name"].to_dict()
    )
    admission_times = pd.to_datetime(
        general.set_index("patientid")["admissiontime"]
    )
    counts, kind_counts = Counter(), Counter()
    exposures = defaultdict(set)
    early_exposures = defaultdict(set)
    all_patients = set()
    total = drug_records = excluded = early_rows = 0
    negative = more_5m = more_1h = flagged_invalid = flagged_not_given = 0
    partitions = 0

    for partitions, df in iter_partitions(
        zip_path, PHARMA_ARCHIVE,
        ["patientid", "pharmaid", "typeid", "recordstatus",
         "givenat", "enteredentryat"],
        max_parts,
    ):
        total += len(df)
        all_patients.update(df["patientid"].dropna().unique().tolist())
        counts.update(df["pharmaid"].value_counts().to_dict())
        kind_counts.update(df["typeid"].value_counts().to_dict())
        delta = (df["enteredentryat"] - df["givenat"]).dt.total_seconds()
        negative += int((delta < 0).sum())
        more_5m += int((delta < -300).sum())
        more_1h += int((delta < -3600).sum())
        flags = df["recordstatus"].fillna(0).astype("int64")
        flagged_invalid += int(((flags & 2) != 0).sum())
        flagged_not_given += int(((flags & 32) != 0).sum())

        drugs = df.loc[df["typeid"] == 1].copy()
        drug_records += len(drugs)
        flags = drugs["recordstatus"].fillna(0).astype("int64")
        keep = ((flags & 2) == 0) & ((flags & 32) == 0)
        excluded += int((~keep).sum())
        drugs = drugs.loc[keep]

        for drug_id, part in drugs.groupby("pharmaid"):
            exposures[int(drug_id)].update(part["patientid"].unique().tolist())

        admission = drugs["patientid"].map(admission_times)
        cutoff = admission + pd.Timedelta(hours=24)
        available = drugs[["givenat", "enteredentryat"]].max(axis=1)
        early = drugs.loc[
            admission.notna() &
            (drugs["givenat"] >= admission) &
            (drugs["givenat"] <= cutoff) &
            drugs["givenat"].notna() &
            drugs["enteredentryat"].notna() &
            (available <= cutoff)
        ]
        early_rows += len(early)
        for drug_id, part in early.groupby("pharmaid"):
            early_exposures[int(drug_id)].update(part["patientid"].unique().tolist())

        if partitions % 25 == 0:
            print(f"  pharma processed {partitions} partitions / {total:,} records", flush=True)

    all_drug_patients = set().union(*exposures.values()) if exposures else set()
    early_drug_patients = set().union(*early_exposures.values()) if early_exposures else set()
    print("\n[Raw pharmaceutical records]")
    print(f"  partitions: {partitions:,}; rows: {total:,}")
    print(f"  admissions with any pharma row: {len(all_patients):,}")
    print(f"  typeid counts: {dict(kind_counts)}; unique pharma IDs: {len(counts):,}")
    print(f"  negative entry lag: {negative:,} ({negative / total * 100:.2f}%)" if total else "  no rows")
    print(f"  negative >5min / >1h: {more_5m:,} / {more_1h:,}")
    print(f"  flagged invalid / not-administered bits: {flagged_invalid:,} / {flagged_not_given:,}")
    print(f"  drug rows: {drug_records:,}; excluded flagged drug rows: {excluded:,}")
    print(f"  first-24h qualifying drug rows: {early_rows:,}")
    print(f"  admissions with qualifying drug rows: {len(all_drug_patients):,}")
    print(f"  admissions with early drug rows: {len(early_drug_patients):,}")
    print("  top early-exposure IDs (admission count):")
    ranking = sorted(early_exposures, key=lambda k: len(early_exposures[k]), reverse=True)
    for drug_id in ranking[:15]:
        print(f"    {pharma_names.get(drug_id, 'Unknown')}: {len(early_exposures[drug_id]):,}")

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--zip", required=True, type=Path, help="Local path to HiRID.zip")
    p.add_argument("--section", choices=["general", "observations", "pharma", "all"],
                   default="general")
    p.add_argument("--max-parts", type=int, default=None,
                   help="Optional quick test cap; omit for complete 250-partition scan")
    args = p.parse_args()
    path = args.zip.expanduser()
    general = load_reference(path, "general_table.csv")
    general_summary(general)
    if args.section in ("observations", "all"):
        observation_summary(path, general, args.max_parts)
    if args.section in ("pharma", "all"):
        reference = load_reference(path, "hirid_variable_reference.csv")
        pharma_summary(path, general, reference, args.max_parts)


if __name__ == "__main__":
    main()
