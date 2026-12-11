"""Generate an invented native chart with a source-bound one-point correction."""
import argparse
from io import BytesIO
import json
from pathlib import Path

from openpyxl import load_workbook
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE
from pptx.util import Inches


def main(root):
    inputs = root / 'input'
    inputs.mkdir(parents=True, exist_ok=True)
    deck = Presentation()
    first = deck.slides.add_slide(deck.slide_layouts[5])
    first.shapes.title.text = 'Field results'
    chart_data = CategoryChartData()
    chart_data.categories = ['Warm', 'Cold', 'Ambient']
    chart_data.add_series('Bench A', [12.6, 9.3, 10.15])
    chart_data.add_series('Bench B', [12.5, 10.0, 10.52])
    drawing = first.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(.9), Inches(1.5),
                                     Inches(8), Inches(4.75), chart_data)
    drawing.name = 'Recorded sensor measurements'
    fill = drawing.chart.series[0].format.fill
    fill.solid()
    fill.fore_color.rgb = RGBColor(12, 123, 108)
    embedded = drawing.chart.part.chart_workbook.xlsx_part
    workbook = load_workbook(BytesIO(embedded.blob))
    workbook.active['D1'] = 'Archived acquisition note'
    workbook.active['D2'] = 'Do not discard when correcting the chart.'
    workbook.active['B3'].number_format = '0.00'
    stream = BytesIO()
    workbook.save(stream)
    embedded.blob = stream.getvalue()
    first.notes_slide.notes_text_frame.text = 'Original first-slide speaker cue.'
    second = deck.slides.add_slide(deck.slide_layouts[5])
    second.shapes.title.text = 'Scope and limitations'
    second.notes_slide.notes_text_frame.text = 'Original second-slide speaker cue.'
    deck.save(inputs / 'starter.pptx')
    (inputs / 'case.json').write_text(json.dumps({'case_id': 'SYNTHETIC_CHART_POINT'}) + '\n')
    (inputs / 'corrections.csv').write_text('bench,condition,corrected_mm\nA,Cold,9.75\nB,Cold,10.0\n')
    target = {'slide': 1, 'selector': {'shape_name': drawing.name}}
    plan = {'start_deck': 'starter.pptx', 'expected_slides': 2}
    point = {**target, 'op': 'chart_point', 'series': 'Bench A', 'category': 'Cold', 'expected': '9.3',
             'source_cell': {'table': 'corrections.csv', 'where': {'bench': 'A', 'condition': 'Cold'},
                             'value': 'corrected_mm'}}
    bulk = {**target, 'op': 'chart_data', 'categories': ['Warm', 'Cold', 'Ambient'],
            'series': [{'name': 'Bench A', 'values': [12.6, 9.75, 10.15]},
                       {'name': 'Bench B', 'values': [12.5, 10.0, 10.52]}],
            'refs': [{'path': 'corrections.csv', 'locator': 'row 2 column corrected_mm'}]}
    for name, operation in [('point', point), ('bulk', bulk), ('wrong-expected', {**point, 'expected': '9.2'})]:
        (root / f'{name}.json').write_text(json.dumps({**plan, 'edits': [operation]}, indent=2) + '\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out', type=Path)
    main(parser.parse_args().out)
