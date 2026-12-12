"""HiRID discovery and disk-backed SQL; never read clinical tables into one dataframe."""
import json
import os
from pathlib import Path
from reference_csv import FILENAME as PREPROCESSED_REFERENCE, reference_relation

ROOT = Path(os.environ.get("HIRID_ROOT", f"/scratch/{os.environ.get('USER', '')}/lpes/datasets/hirid"))


def ident(s):
    return '"' + s.replace('"', '""') + '"'


def literal(s):
    return "'" + str(s).replace("'", "''") + "'"


def connect(root):
    import duckdb
    tmp = root / "tmp"; tmp.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    con.execute("SET memory_limit='20GB'")
    con.execute(f"SET threads={int(os.environ.get('SLURM_CPUS_PER_TASK', '4'))}")
    con.execute(f"SET temp_directory={literal(tmp)}")
    con.execute("SET preserve_insertion_order=false")
    return con


def reader(paths):
    if all(Path(p).name == PREPROCESSED_REFERENCE for p in paths):
        if len(paths) != 1:
            raise ValueError('Expected exactly one preprocessed-variable reference file')
        return reference_relation(paths[0])
    items = '[' + ','.join(literal(p) for p in paths) + ']'
    if paths[0].suffix == '.parquet':
        return f"read_parquet({items}, union_by_name=true)"
    return f"read_csv_auto({items}, header=true, union_by_name=true, sample_size=100000)"


def describe_files(con, paths):
    try:
        return con.execute(f"DESCRIBE SELECT * FROM {reader(paths)}").fetchall()
    except Exception as exc:
        raise RuntimeError('Cannot parse table file(s): ' + ', '.join(str(p) for p in paths)
                           + '. Run inspect_frozen.py for per-file schema diagnostics. '
                           + 'No parsing errors have been ignored.') from exc


def discover(con, root):
    groups = {}
    for path in sorted((root / "tables").rglob('*')):
        if not path.is_file() or not (path.name.endswith('.parquet') or path.name.endswith('.csv') or path.name.endswith('.csv.gz')):
            continue
        schema = describe_files(con, [path])
        names = {r[0].lower() for r in schema}
        if {'patientid', 'variableid', 'datetime', 'value'} <= names:
            kind = 'observations'
        elif {'patientid', 'pharmaid', 'givenat'} <= names:
            kind = 'pharma'
        elif {'patientid', 'admissiontime', 'age'} <= names:
            kind = 'general'
        elif 'patientid' in names and 'reldatetime' in names:
            kind = 'imputed'
        elif 'patientid' in names and 'datetime' in names and 'vm1' in names:
            kind = 'merged'
        else:
            kind = 'reference_' + path.name.removesuffix('.gz').removesuffix('.csv')
        groups.setdefault(kind, []).append(path)
    if not groups:
        raise ValueError(f"No tables found under {root / 'tables'}; run recover.py first")
    for name, paths in groups.items():
        if any(p.suffix == '.parquet' for p in paths):
            paths = [p for p in paths if p.suffix == '.parquet']
            groups[name] = paths
        expression = reader(paths)
        schema = describe_files(con, paths)
        lowered = [r[0].lower() for r in schema]
        if len(lowered) != len(set(lowered)):
            raise ValueError(f"Ambiguous columns in {name}")
        columns = ','.join(f"{ident(r[0])} AS {ident(r[0].lower())}" for r in schema)
        con.execute(f"CREATE OR REPLACE VIEW {ident(name)} AS SELECT {columns} FROM {expression}")
    return groups


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, default=str, allow_nan=False))
