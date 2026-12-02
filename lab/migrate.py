"""Lossless local XLSX checkpoint import. Only aggregate reports may leave private storage."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path, PurePosixPath
import re
import sqlite3
import tempfile
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from .migrate_reconcile import reconcile
from .migrate_domains import summarize

VERSION = 1
BOOKS = {
    'primary': 'NFL Matchup Research Lab — 2026 | Player & Team Rankings',
    'secondary': 'NFL Matchup Research Lab — 2026',
    'audit': 'NFL matchup context audit',
}
# A header row of zero means the sheet is a mixed narrative/calculation layout.
AUDIT_HEADERS = {'Overview': 0, 'Player factors': 7, 'Dart case': 0, 'Conditions': 7}
NS = '{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
RNS = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'
CELL = re.compile(r'([A-Z]+)([1-9][0-9]*)')
SCHEMA = """
CREATE TABLE workbook (
    role TEXT PRIMARY KEY, title TEXT NOT NULL, sha256 TEXT NOT NULL UNIQUE,
    original_xlsx BLOB NOT NULL
);
CREATE TABLE sheet (
    id INTEGER PRIMARY KEY, book TEXT NOT NULL REFERENCES workbook, title TEXT NOT NULL,
    view_name TEXT NOT NULL UNIQUE, xml_sha256 TEXT NOT NULL,
    semantic_sha256 TEXT, header_row INTEGER NOT NULL, headers_json TEXT,
    UNIQUE (book,title)
);
CREATE TABLE source_row (
    sheet_id INTEGER NOT NULL REFERENCES sheet, row_number INTEGER NOT NULL,
    values_json TEXT NOT NULL, content_sha256 TEXT NOT NULL,
    PRIMARY KEY(sheet_id,row_number)
) WITHOUT ROWID;
CREATE TABLE formula_cell (
    sheet_id INTEGER NOT NULL, row_number INTEGER NOT NULL, cell TEXT NOT NULL,
    expression TEXT, formula_attributes TEXT NOT NULL, value_type TEXT NOT NULL,
    cached_lexeme TEXT, cache_present INTEGER NOT NULL CHECK(cache_present IN (0,1)),
    PRIMARY KEY(sheet_id,row_number,cell),
    FOREIGN KEY(sheet_id,row_number) REFERENCES source_row(sheet_id,row_number)
) WITHOUT ROWID;
"""


def digest(data):
    return hashlib.sha256(data).hexdigest()


def packed(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(',', ':'))


def view_name(book, title):
    return 'wb_' + book + '_' + re.sub('[^a-z0-9]+', '_', title.lower()).strip('_')


def quoted(identifier):
    return '"' + identifier.replace('"', '""') + '"'


def columns(reference, row_number):
    hit = CELL.fullmatch(reference)
    if not hit or int(hit[2]) != row_number:
        raise ValueError(f'Invalid worksheet coordinate {reference}')
    index = 0
    for letter in hit[1]:
        index = index * 26 + ord(letter) - 64
    if index > 16384:
        raise ValueError(f'Column exceeds Excel limits at {reference}')
    return index - 1


def read_value(cell, kind, value, strings):
    if kind == 'inlineStr':
        return ''.join(n.text or '' for n in cell.iter(NS + 't'))
    if value is None:
        return None
    if kind == 's':
        return strings[int(value)]
    if kind == 'b':
        if value not in ('0', '1'):
            raise ValueError(f'Invalid boolean {value}')
        return value == '1'
    if kind != 'n':
        return value
    number = float(value)
    if not math.isfinite(number):
        raise ValueError('Nonfinite numeric source cell')
    return int(value) if re.fullmatch('-?[0-9]+', value) else number


def rows(file, strings):
    for _, node in ET.iterparse(file, events=('end',)):
        if node.tag != NS + 'row':
            continue
        number = int(node.attrib['r'])
        values = []
        formulas = []
        for cell in node.findall(NS + 'c'):
            ref = cell.attrib['r']
            kind = cell.get('t', 'n')
            raw = cell.find(NS + 'v')
            lexeme = None if raw is None else raw.text
            f = cell.find(NS + 'f')
            value = read_value(cell, kind, lexeme, strings)
            if f is not None:
                formulas.append((ref, f.text, packed(sorted(f.attrib.items())), kind,
                                 lexeme, int(raw is not None)))
            if value is None and f is None:
                continue
            column = columns(ref, number)
            if column < len(values):
                raise ValueError(f'Duplicate or nonmonotone source cell {ref}')
            values.extend([None] * (column - len(values)))
            values.append(value)
        if values or formulas:
            yield number, values, formulas
        node.clear()


def source_view(db, name, sid, header_row, headers, width):
    labels = []
    seen = {'_row', '_sheet_id', '_content_sha256'}
    for i in range(width):
        display = str(headers[i]) if i < len(headers) and headers[i] is not None else f'col_{i+1}'
        while display.casefold() in seen:
            display += '_'
        seen.add(display.casefold())
        labels.append(f"json_extract(values_json,'$[{i}]') AS {quoted(display)}")
    projection = ', ' + ', '.join(labels) if labels else ''
    db.execute(f'CREATE VIEW {quoted(name)} AS SELECT row_number AS _row, '
               f'sheet_id AS _sheet_id,content_sha256 AS _content_sha256{projection} '
               f'FROM source_row WHERE sheet_id={sid} AND row_number>{header_row}')


def import_book(db, role, path):
    body = path.read_bytes()
    db.execute('INSERT INTO workbook VALUES (?,?,?,?)',
               (role, BOOKS[role], digest(body), body))
    with ZipFile(path) as book:
        if book.testzip() is not None:
            raise ValueError(f'{role} failed XLSX CRC verification')
        shared = []
        if 'xl/sharedStrings.xml' in book.namelist():
            root = ET.fromstring(book.read('xl/sharedStrings.xml'))
            shared = [''.join(x.text or '' for x in entry.iter(NS + 't')) for entry in root]
        rels = ET.fromstring(book.read('xl/_rels/workbook.xml.rels'))
        targets = {r.get('Id'): r.get('Target') for r in rels}
        workbook = ET.fromstring(book.read('xl/workbook.xml'))
        for tab in workbook.iter(NS + 'sheet'):
            title = tab.attrib['name']
            target = targets[tab.attrib[RNS + 'id']]
            part = target.lstrip('/') if target.startswith('/') else str(PurePosixPath('xl') / target)
            header = AUDIT_HEADERS.get(title, 0) if role == 'audit' else int(title != 'Read me')
            name = view_name(role, title)
            with book.open(part) as stream:
                xml_sha = hashlib.file_digest(stream, 'sha256').hexdigest()
            sid = db.execute('INSERT INTO sheet(book,title,view_name,xml_sha256,header_row) '
                             'VALUES (?,?,?,?,?)', (role,title,name,xml_sha,header)).lastrowid
            hh = hashlib.sha256()
            headings = []
            width = 0
            with book.open(part) as stream:
                for num, values, formulas in rows(stream, shared):
                    if num == header:
                        headings = values
                    width = max(width, len(values))
                    sha = digest(packed([values, formulas]).encode())
                    hh.update(f'{num}:{sha}\n'.encode())
                    db.execute('INSERT INTO source_row VALUES (?,?,?,?)',
                               (sid, num, packed(values), sha))
                    db.executemany('INSERT INTO formula_cell VALUES (?,?,?,?,?,?,?,?)',
                                   [(sid, num, *formula) for formula in formulas])
            db.execute('UPDATE sheet SET semantic_sha256=?,headers_json=? WHERE id=?',
                       (hh.hexdigest(), packed(headings), sid))
            source_view(db, name, sid, header, headings, width)


def inventory(db):
    sheets = []
    for s in db.execute('SELECT * FROM sheet ORDER BY id'):
        total, retained, distinct = db.execute(
            'SELECT COUNT(*),COUNT(CASE WHEN row_number>? THEN 1 END),'
            'COUNT(DISTINCT CASE WHEN row_number>? THEN content_sha256 END) '
            'FROM source_row WHERE sheet_id=?', (s['header_row'],s['header_row'],s['id'])
        ).fetchone()
        f_count, cached = db.execute(
            'SELECT COUNT(*),COUNT(cached_lexeme) FROM formula_cell WHERE sheet_id=?', (s['id'],)
        ).fetchone()
        sheets.append(dict(workbook=s['book'],tab=s['title'],destination=s['view_name'],
                           header_row=s['header_row'],nonempty_rows=total,
                           rows_after_header=retained,exact_repeated_rows=retained-distinct,
                           formula_cells=f_count,with_nonempty_cache=cached,
                           xml_sha256=s['xml_sha256'],records_sha256=s['semantic_sha256']))
    return {
        'schema_version': VERSION,
        'workbooks': [dict(r) for r in db.execute('SELECT role,title,sha256 FROM workbook ORDER BY role')],
        'sheets': sheets,
    }


def build(output, paths):
    output = Path(output)
    if any((p/'.git').is_file() or (p/'.git/HEAD').is_file()
           for p in (output.parent.resolve(), *output.parent.resolve().parents)):
        raise ValueError('Place the private workbook database outside the repository')
    output.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=output.parent, prefix='.workbooks-', suffix='.sqlite3')
    os.close(fd)
    try:
        with sqlite3.connect(tmp) as db:
            db.row_factory = sqlite3.Row
            db.execute('PRAGMA foreign_keys=ON')
            db.executescript(SCHEMA)
            db.execute(f'PRAGMA user_version={VERSION}')
            for role in BOOKS:
                import_book(db, role, paths[role])
            report = inventory(db)
            report.update(reconcile(db))
            report['source_coverage'] = summarize(db)
            if db.execute('PRAGMA foreign_key_check').fetchone():
                raise ValueError('Broken migration provenance')
            if db.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                raise ValueError('SQLite migration failed integrity check')
            db.commit()
        db.close()
        # Atomic no-clobber installation. An interrupted or parallel rebuild cannot replace a vintage.
        try:
            os.link(tmp, output)
        except FileExistsError:
            with open(output, 'rb') as a, open(tmp, 'rb') as b:
                if hashlib.file_digest(a, 'sha256').digest() != hashlib.file_digest(b, 'sha256').digest():
                    raise FileExistsError('Existing migration differs. Choose a new vintage path.')
        return report
    finally:
        os.unlink(tmp)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for role in BOOKS:
        parser.add_argument('--'+role, type=Path, required=True)
    parser.add_argument('--database', type=Path, required=True)
    parser.add_argument('--report', type=Path, required=True, help='Aggregate inventory JSON')
    args = parser.parse_args()
    report = build(args.database, {r:getattr(args,r) for r in BOOKS})
    args.report.write_text(json.dumps(report, sort_keys=True, indent=2, ensure_ascii=False)+'\n')


if __name__ == '__main__':
    main()
