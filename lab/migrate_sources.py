"""Read exact sheet views and linked upstream revisions in the private database."""
import re


def prior_revision(value):
    hit = re.search(r'(?<![0-9a-f])([0-9a-f]{40})(?![0-9a-f])', value or '')
    return hit[1] if hit else None


def read_rows(db, book, title):
    view, = db.execute('SELECT view_name FROM sheet WHERE book=? AND title=?',(book,title)).fetchone()
    yield from db.execute(f'SELECT * FROM "{view}" ORDER BY _row')


def meta_value(db, book, sheet, label):
    row = db.execute("""
        SELECT json_extract(r.values_json,'$[1]') FROM source_row r JOIN sheet s ON s.id=r.sheet_id
        WHERE s.book=? AND s.title=? AND json_extract(r.values_json,'$[0]')=?
    """, (book,sheet,label)).fetchone()
    return row[0] if row else None


def row_projection(row, headers, fields):
    return dict(zip(fields, [row[h] for h in headers], strict=True))


