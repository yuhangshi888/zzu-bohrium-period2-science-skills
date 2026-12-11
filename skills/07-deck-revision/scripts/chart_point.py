"""Update one verified editable chart point without rebuilding its series or other cells."""
from decimal import Decimal, InvalidOperation
from io import BytesIO
import math
import posixpath
import re
from zipfile import ZipFile, ZIP_DEFLATED

from lxml import etree


C = 'http://schemas.openxmlformats.org/drawingml/2006/chart'
S = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
R = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'


def one(items, description):
    if len(items) != 1:
        raise ValueError(f'Expected one {description}, found {len(items)}')
    return items[0]


def xml(data):
    return etree.fromstring(data, parser=etree.XMLParser(resolve_entities=False, no_network=True))


def links(package, part):
    return sum(not rel.is_external and rel.target_part is part for rel in package.iter_rels())


def finite(item):
    try:
        result = Decimal(str(item))
        if not result.is_finite() or not math.isfinite(float(result)):
            raise ValueError('Chart cells require finite numerical values')
        return result
    except (InvalidOperation, OverflowError) as error:
        raise ValueError('Chart cells require finite numerical values') from error


def coordinate(formula, index):
    if formula.count('!') != 1 or '[' in formula:
        raise ValueError('Use an embedded single-sheet numeric chart data range')
    sheet, bounds = formula.split('!')
    sheet = sheet[1:-1].replace("''", "'") if sheet.startswith("'") and sheet.endswith("'") else sheet
    match = re.fullmatch(r'\$?([A-Z]{1,3})\$?([1-9]\d*)(?::\$?([A-Z]{1,3})\$?([1-9]\d*))?', bounds)
    if not match:
        raise ValueError('Use a contiguous embedded chart cell range')
    col, first, last_col, last = match.groups()
    first = int(first)
    last = int(last) if last else first
    if (last_col is not None and col != last_col) or not first <= first + index <= last:
        raise ValueError('The point is outside a single explicit numeric column')
    return sheet, f'{col}{first + index}'


def same_workbook_number(first, second):
    # Excel serializes binary64 values. Writers can choose adjacent decimal
    # spellings of the same reported point, for example 9.3 and 9.300000000000001.
    a, b = float(first), float(second)
    return first == second or (a != 0 and b != 0 and abs(a - b) <= max(math.ulp(a), math.ulp(b)))


def rewrite_cell(blob, sheet, cell, expected, value):
    with ZipFile(BytesIO(blob)) as source:
        entries = source.infolist()
        names = {item.filename for item in entries}
        if len(entries) > 5000 or len(entries) != len(names) or sum(i.file_size for i in entries) > 60_000_000:
            raise ValueError('Unexpected embedded spreadsheet size or duplicate parts')
        workbook = xml(source.read('xl/workbook.xml'))
        sheets = workbook.findall(f'{{{S}}}sheets/{{{S}}}sheet')
        item = one([row for row in sheets if row.get('name') == sheet], 'target workbook sheet')
        rid = item.get(f'{{{R}}}id')
        rel = one([row for row in xml(source.read('xl/_rels/workbook.xml.rels')) if row.get('Id') == rid],
                  'internal worksheet relationship')
        raw = rel.get('Target', '')
        path = raw.lstrip('/') if raw.startswith('/') else posixpath.normpath(posixpath.join('xl', raw))
        if rel.get('TargetMode') == 'External' or not path.startswith('xl/worksheets/') or path not in names:
            raise ValueError('Use a worksheet inside the embedded spreadsheet')
        worksheet = xml(source.read(path))
        target = one(worksheet.xpath('.//s:sheetData/s:row/s:c[@r=$address]',
                                     namespaces={'s': S}, address=cell), 'embedded numeric cell')
        if target.get('t', 'n') != 'n' or target.find(f'{{{S}}}f') is not None:
            raise ValueError('The editable cell must contain a numeric constant independent of formulas')
        numeric = one(target.findall(f'{{{S}}}v'), 'old embedded cell value')
        if not same_workbook_number(finite(numeric.text), expected):
            raise ValueError('The embedded workbook and chart cache disagree with the expected value')
        numeric.text = str(value)
        transformed = etree.tostring(worksheet, encoding='UTF-8', xml_declaration=True)
        output = BytesIO()
        with ZipFile(output, mode='w', compression=ZIP_DEFLATED) as target_zip:
            for item in entries:
                target_zip.writestr(item, transformed if item.filename == path else source.read(item))
        return output.getvalue()


def change_chart_point(shape, action):
    if not shape.has_chart:
        raise ValueError('The selected object must be an editable PowerPoint chart')
    chart = shape.chart
    part = chart.part
    workbook = part.chart_workbook.xlsx_part
    if workbook is None or links(part.package, part) != 1 or links(part.package, workbook) != 1:
        raise ValueError('A linked or shared chart requires a separate reviewed workflow')
    ns = {'c': C}
    root = part._element
    series = one([row for row in etree.XPath('.//c:ser', namespaces=ns)(root)
                  if str(action['series']) in etree.XPath('./c:tx/c:v/text()|./c:tx/c:strRef/c:strCache/c:pt/c:v/text()',
                                                           namespaces=ns)(row)], 'series with that exact title')
    evaluate = lambda expression, **variables: etree.XPath(expression, namespaces=ns)(series, **variables)
    category = one(evaluate('./c:cat/c:strRef/c:strCache/c:pt[c:v=$category]|./c:cat/c:strLit/c:pt[c:v=$category]',
                            category=str(action['category'])), 'category with that exact label')
    index = int(category.get('idx'))
    if index < 0:
        raise ValueError('Chart point index must be non-negative')
    point = one(evaluate('./c:val/c:numRef/c:numCache/c:pt[@idx=$index]/c:v', index=str(index)), 'cached numeric chart point')
    formula = one(evaluate('./c:val/c:numRef/c:f/text()'), 'embedded numeric data formula')
    previous, replacement = finite(action['expected']), finite(action['new'])
    if finite(point.text) != previous:
        raise ValueError('The existing chart point differs from the expected value')
    sheet, cell = coordinate(formula, index)
    updated = rewrite_cell(workbook.blob, sheet, cell, previous, replacement)
    point.text = str(replacement)
    workbook.blob = updated
    identity = {'series': action['series'], 'category': action['category'], 'embedded_cell': f'{sheet}!{cell}'}
    return {**identity, 'value': str(previous)}, {**identity, 'value': str(replacement)}
