"""Strict parser for the small preprocessed-variable reference, not clinical tables.

DuckDB dialect sniffing is unnecessary for this known five-column lookup. Read
UTF-8-sig/standard CSV explicitly. If source IDs contain unquoted commas, only
that middle field may be reconstructed, and only when its contents are numeric IDs.
The original source bytes are never rewritten and no nonempty record is skipped.
"""
import csv
from pathlib import Path
import re

FILENAME = 'hirid_variable_reference_preprocessed.csv'
COLUMNS = ['Variable id', 'Name', 'Type', 'raw variable ids', 'Unit']
NUMERIC_IDS = re.compile(r'\s*\d+(?:\.0)?(?:\s*,\s*\d+(?:\.0)?)*\s*')
NUMERIC_TYPES = {'double', 'float', 'long', 'int', 'integer', 'float64', 'int64'}


def parse_reference(path):
    path = Path(path)
    if path.name != FILENAME:
        raise ValueError(f'This parser only accepts {FILENAME}')
    if path.stat().st_size > 8 * (1 << 20):
        raise ValueError(f'Reference CSV unexpectedly exceeds 8 MiB: {path}')
    rows = []
    repairs = []
    empty_records = 0
    with path.open('rb') as raw:
        had_bom = raw.read(3) == b'\xef\xbb\xbf'
    with path.open('r', encoding='utf-8-sig', newline='') as stream:
        reader = csv.reader(stream, delimiter=',', quotechar='"', doublequote=True, strict=True)
        try:
            header = next(reader)
        except StopIteration:
            raise ValueError(f'Empty reference CSV: {path}') from None
        if header != COLUMNS:
            raise ValueError(f'Unexpected reference header in {path}: {header!r}')
        try:
            for row in reader:
                if not row:
                    empty_records += 1
                    continue
                if len(row) > len(COLUMNS):
                    joined_ids = ','.join(row[3:-1])
                    ids_to_validate = joined_ids.strip()
                    if ids_to_validate.startswith('[') and ids_to_validate.endswith(']'):
                        ids_to_validate = ids_to_validate[1:-1]
                    if (row[2].strip().lower() not in NUMERIC_TYPES
                            or not NUMERIC_IDS.fullmatch(ids_to_validate)):
                        raise ValueError(f'Ambiguous extra CSV fields in {path}, line {reader.line_num}; '
                                         'only unquoted numeric source-ID lists can be reconstructed')
                    repairs.append({'ending_line': reader.line_num, 'original_fields': len(row),
                                    'action': 'rejoin numeric raw-variable-ID field'})
                    row = row[:3] + [joined_ids, row[-1]]
                if len(row) != len(COLUMNS):
                    raise ValueError(f'Expected five fields in {path}, line {reader.line_num}; got {len(row)}')
                rows.append(row)
        except csv.Error as exc:
            raise ValueError(f'Invalid CSV quoting in {path}, line {reader.line_num}: {exc}') from exc
    if not rows:
        raise ValueError(f'Reference CSV contains no variable records: {path}')
    return rows, {'parser': 'explicit UTF-8-sig, comma-delimited, five text columns',
                  'source': str(path), 'utf8_bom': had_bom, 'records': len(rows),
                  'empty_line_records': empty_records, 'reconstructed_id_lists': repairs,
                  'source_modified': False}


def reference_relation(path):
    rows, _ = parse_reference(path)
    quote = lambda value: "'" + value.replace("'", "''") + "'"
    ident = lambda name: '"' + name.replace('"', '""') + '"'
    selects = []
    for index, row in enumerate(rows):
        fields = [quote(value) + (f' AS {ident(name)}' if index == 0 else '')
                  for name, value in zip(COLUMNS, row)]
        selects.append('SELECT ' + ', '.join(fields))
    return '(' + ' UNION ALL '.join(selects) + ')'
