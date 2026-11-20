#!/usr/bin/env python3
"""Read-only, aggregate-only MIMIC-IV v3.1 table audit.

Run on authorized local MIMIC files only. Prints population-level summaries,
never raw rows or patient identifiers. This is an EDA helper, not the existing
MiGHT-EHR model pipeline. Full scans can be expensive.
"""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import contextmanager
import gzip
from pathlib import Path
import zipfile

import pandas as pd

TABLE_GROUP = {
    "patients": "hosp",
    "admissions": "hosp",
    "diagnoses_icd": "hosp",
    "procedures_icd": "hosp",
    "prescriptions": "hosp",
    "labevents": "hosp",
    "icustays": "icu",
    "chartevents": "icu",
}

COLUMNS = {
    "patients": ["subject_id", "gender", "anchor_age", "dod"],
    "admissions": ["subject_id", "hadm_id", "hospital_expire_flag"],
    "diagnoses_icd": ["subject_id", "hadm_id", "icd_code"],
    "procedures_icd": ["subject_id", "hadm_id", "icd_code"],
    "prescriptions": ["subject_id", "hadm_id", "drug"],
    "labevents": [
        "subject_id", "hadm_id", "itemid", "valuenum", "charttime", "storetime"
    ],
    "icustays": ["subject_id", "stay_id", "los"],
    "chartevents": [
        "subject_id", "stay_id", "itemid", "valuenum", "charttime", "storetime"
    ],
}


@contextmanager
def open_table(source: Path, table: str):
    filename = f"{TABLE_GROUP[table]}/{table}.csv.gz"
    if source.is_file() and source.suffix.lower() == ".zip":
        with zipfile.ZipFile(source) as archive:
            matches = [
                name for name in archive.namelist()
                if name.endswith("/" + filename) or name == filename
            ]
            if len(matches) != 1:
                raise FileNotFoundError(
                    f"Expected exactly one {filename} in ZIP; found {len(matches)}"
                )
            with archive.open(matches[0]) as compressed:
                with gzip.GzipFile(fileobj=compressed) as stream:
                    yield stream
    else:
        matches = list(source.rglob(filename)) if source.is_dir() else []
        if len(matches) != 1:
            raise FileNotFoundError(
                f"Expected exactly one {filename} under {source}; found {len(matches)}"
            )
        with gzip.open(matches[0], "rb") as stream:
            yield stream


def summarize(source: Path, table: str, chunk_size: int) -> None:
    wanted = set(COLUMNS[table])
    n = 0
    missing = Counter()
    values = Counter()
    unique_subject = set()
    unique_stay = set()
    unique_codes = set()
    unique_item = set()
    negatives = 0
    numeric_values = []
    print(f"\n[{TABLE_GROUP[table]}/{table}]", flush=True)

    with open_table(source, table) as stream:
        chunks = pd.read_csv(
            stream,
            usecols=lambda name: name in wanted,
            chunksize=chunk_size,
            low_memory=False,
        )
        for chunk_number, df in enumerate(chunks, start=1):
            n += len(df)
            missing.update({c: int(df[c].isna().sum()) for c in df.columns})
            if "subject_id" in df:
                unique_subject.update(df["subject_id"].dropna().unique().tolist())
            if "stay_id" in df:
                unique_stay.update(df["stay_id"].dropna().unique().tolist())
            if "icd_code" in df:
                unique_codes.update(df["icd_code"].dropna().unique().tolist())
            if "itemid" in df:
                unique_item.update(df["itemid"].dropna().unique().tolist())
            if "gender" in df:
                values.update(df["gender"].value_counts().to_dict())
            if "hospital_expire_flag" in df:
                values.update(df["hospital_expire_flag"].value_counts().to_dict())
            if "los" in df:
                numeric_values.extend(
                    pd.to_numeric(df["los"], errors="coerce").dropna().tolist()
                )
            if "anchor_age" in df:
                numeric_values.extend(
                    pd.to_numeric(df["anchor_age"], errors="coerce").dropna().tolist()
                )
            if "charttime" in df and "storetime" in df:
                chart = pd.to_datetime(df["charttime"], errors="coerce")
                entered = pd.to_datetime(df["storetime"], errors="coerce")
                negatives += int(((entered < chart) & chart.notna() & entered.notna()).sum())
            if chunk_number % 20 == 0:
                print(f"  chunks={chunk_number:,}; rows={n:,}", flush=True)

    print(f"  rows: {n:,}")
    if unique_subject:
        print(f"  distinct subject_id: {len(unique_subject):,}")
    if unique_stay:
        print(f"  distinct stay_id: {len(unique_stay):,}")
    if unique_codes:
        print(f"  distinct ICD codes: {len(unique_codes):,}")
    if unique_item:
        print(f"  distinct item IDs: {len(unique_item):,}")
    for col, number in missing.items():
        if number:
            print(f"  missing {col}: {number:,}")
    if values:
        print(f"  categorical counts: {dict(values)}")
    if numeric_values:
        series = pd.Series(numeric_values)
        print(
            f"  numeric mean/median/min/max: "
            f"{series.mean():.4f} / {series.median():.4f} / "
            f"{series.min():.4f} / {series.max():.4f}"
        )
    if "charttime" in wanted:
        print(f"  storetime earlier than charttime: {negatives:,}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path,
                        help="MIMIC-IV v3.1 extracted directory or ZIP containing hosp/ and icu/")
    parser.add_argument("--tables", nargs="+", choices=list(TABLE_GROUP) + ["all"],
                        default=["patients", "admissions", "icustays"])
    parser.add_argument("--chunk-size", type=int, default=300_000)
    args = parser.parse_args()
    if args.chunk_size < 1:
        parser.error("--chunk-size must be positive")
    tables = list(TABLE_GROUP) if "all" in args.tables else args.tables
    for table in tables:
        summarize(args.source.expanduser(), table, args.chunk_size)


if __name__ == "__main__":
    main()
