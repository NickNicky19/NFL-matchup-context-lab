"""Use an independent XLSX reader to compare all imported rows, values and formulas."""
import argparse
from collections import Counter
from datetime import date, datetime, time, timedelta
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sqlite3


def verify(database):
    from openpyxl import load_workbook
    from openpyxl.utils import get_column_letter
    from openpyxl.utils.datetime import from_excel, from_ISO8601

    receipts = []
    with sqlite3.connect(database.resolve().as_uri()+'?mode=ro',uri=True) as db:
        for role,expected,body in db.execute('SELECT role,sha256,original_xlsx FROM workbook ORDER BY role'):
            if sha256(body).hexdigest()!=expected:
                raise ValueError(f'{role} stored XLSX checksum mismatch')
            formulas = load_workbook(BytesIO(body),read_only=True,data_only=False,keep_links=False)
            cached = load_workbook(BytesIO(body),read_only=True,data_only=True,keep_links=False)
            counters = Counter()
            tabs = list(db.execute('SELECT id,title FROM sheet WHERE book=? ORDER BY id',(role,)))
            if formulas.sheetnames != [title for _,title in tabs]:
                raise ValueError(f'{role} tab inventory mismatch')
            for sid,title in tabs:
                source = {n:json.loads(v) for n,v in db.execute(
                    'SELECT row_number,values_json FROM source_row WHERE sheet_id=?',(sid,))}
                expr = dict(db.execute('SELECT cell,expression FROM formula_cell WHERE sheet_id=?',(sid,)))
                f_rows, c_rows = formulas[title].rows, cached[title].rows
                for n,(f_cells,c_cells) in enumerate(zip(f_rows,c_rows,strict=True),1):
                    if not any(cell.value is not None for cell in f_cells):
                        continue
                    migrated = source.pop(n)
                    used = set()
                    for i,(f,c) in enumerate(zip(f_cells,c_cells,strict=True)):
                        if f.value is None:
                            continue
                        used.add(i)
                        ref = f'{get_column_letter(i+1)}{n}'
                        if f.data_type=='f':
                            if f.value!='='+expr.pop(ref):
                                raise ValueError(f'{role}/{title}/{ref} formula mismatch')
                            counters['formula_strings'] += 1
                        if i>=len(migrated):
                            raise ValueError(f'{role}/{title}/{ref} source cell missing')
                        value = migrated[i]
                        if isinstance(c.value,(date,datetime,time,timedelta)) and isinstance(value,(int,float)):
                            value = from_excel(value,cached.epoch,timedelta=isinstance(c.value,timedelta))
                        elif c.data_type=='d' and isinstance(value,str):
                            value = from_ISO8601(value)
                        if value!=c.value:
                            raise ValueError(f'{role}/{title}/{ref} cached value mismatch')
                        counters['value_or_formula_cells'] += 1
                    if any(v is not None and i not in used for i,v in enumerate(migrated)):
                        raise ValueError(f'{role}/{title}/{n} unexpected nonempty DB cell')
                    counters['nonempty_rows'] += 1
                if source or expr:
                    raise ValueError(f'{role}/{title} extra imported rows/formulas')
            receipts.append({'workbook':role,'tabs':len(tabs),'sha256':expected,**counters})
            formulas.close()
            cached.close()
    return receipts


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--database',type=Path,required=True)
    p.add_argument('--report',type=Path,required=True)
    args = p.parse_args()
    import openpyxl
    receipts = verify(args.database)
    args.report.write_text(json.dumps({'reader':'openpyxl','reader_version':openpyxl.__version__,
                                       'verified':receipts},indent=2,sort_keys=True)+'\n')


if __name__=='__main__':
    main()
