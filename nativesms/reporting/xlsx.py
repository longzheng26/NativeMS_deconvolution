"""Minimal dependency-free .xlsx writer (pure OOXML in a zip).

SEARCH: outputs-xlsx
--------------------
Excel workbooks are zip archives of XML parts; writing the minimum valid
set (content types, relationships, workbook, one sheet part per table,
inline strings) avoids the openpyxl dependency while producing files that
Excel/LibreOffice open normally.  Cells: numbers as ``<v>``, text as
``inlineStr``.  Column widths are set for readability.
"""

from __future__ import annotations

import zipfile
from typing import List, Sequence

_CONTENT_TYPES = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="xml" ContentType="application/xml"/>
<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>
{sheet_overrides}
</Types>"""

_RELS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>
</Relationships>"""

_WORKBOOK = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"
          xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
<sheets>{sheets}</sheets>
</workbook>"""

_WB_RELS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
{rels}
</Relationships>"""

_SHEET = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
<cols>{cols}</cols>
<sheetData>{rows}</sheetData>
</worksheet>"""


def _esc(s) -> str:
    return (str(s).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def _col_letter(i: int) -> str:
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def _cell_xml(row_idx: int, col_idx: int, value) -> str:
    ref = f"{_col_letter(col_idx)}{row_idx + 1}"
    if isinstance(value, bool):
        value = int(value)
    if isinstance(value, (int, float)):
        return f'<c r="{ref}"><v>{value!r}</v></c>'
    return (f'<c r="{ref}" t="inlineStr"><is><t xml:space="preserve">'
            f'{_esc(value)}</t></is></c>')


def write_xlsx(path, sheets: List[tuple]) -> str:
    """Write *path*; ``sheets`` = [(name, rows), ...], rows = list of lists."""
    overrides, wb_sheets, wb_rels, sheet_parts = [], [], [], []
    for n, (name, rows) in enumerate(sheets, start=1):
        safe = _esc(name)[:31] or f"Sheet{n}"
        overrides.append(
            f'<Override PartName="/xl/worksheets/sheet{n}.xml" '
            f'ContentType="application/vnd.openxmlformats-officedocument.'
            f'spreadsheetml.worksheet+xml"/>')
        wb_sheets.append(f'<sheet name="{safe}" sheetId="{n}" '
                         f'r:id="rId{n}"/>')
        wb_rels.append(
            f'<Relationship Id="rId{n}" Type="http://schemas.openxmlformats.'
            f'org/officeDocument/2006/relationships/worksheet" '
            f'Target="worksheets/sheet{n}.xml"/>')
        ncols = max((len(r) for r in rows), default=1)
        cols = "".join(
            f'<col min="{c}" max="{c}" width="16" customWidth="1"/>'
            for c in range(1, ncols + 1))
        body = []
        for ri, row in enumerate(rows):
            cells = "".join(_cell_xml(ri, ci, v) for ci, v in enumerate(row))
            body.append(f'<row r="{ri + 1}">{cells}</row>')
        sheet_parts.append((n, _SHEET.format(cols=cols,
                                             rows="".join(body))))

    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml",
                   _CONTENT_TYPES.format(sheet_overrides="".join(overrides)))
        z.writestr("_rels/.rels", _RELS)
        z.writestr("xl/workbook.xml",
                   _WORKBOOK.format(sheets="".join(wb_sheets)))
        z.writestr("xl/_rels/workbook.xml.rels",
                   _WB_RELS.format(rels="".join(wb_rels)))
        for n, xml in sheet_parts:
            z.writestr(f"xl/worksheets/sheet{n}.xml", xml)
    return str(path)
