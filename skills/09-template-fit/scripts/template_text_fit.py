"""Verify and optionally fit editable template text against actual PDF glyph bounds."""
from __future__ import annotations

from pathlib import Path
import re
import unicodedata
from xml.etree import ElementTree

from pptx.enum.shapes import PP_PLACEHOLDER as Placeholder
from pptx.util import Pt

from common import first_tool, run
from exports import render_office


TITLE = {Placeholder.TITLE, Placeholder.CENTER_TITLE}
BODY = {Placeholder.BODY, Placeholder.OBJECT, Placeholder.SUBTITLE}


def canonical(text):
    return ''.join(c for c in unicodedata.normalize('NFKC', text)
                   if not c.isspace() and unicodedata.category(c) != 'Cf')


def pdfium_positions(pdf):
    import pypdfium2

    result = []
    with pypdfium2.PdfDocument(pdf) as doc:
        for page in doc:
            width, height = page.get_size()
            characters, positions = [], []
            text_page = page.get_textpage()
            try:
                for i in range(text_page.count_chars()):
                    text = canonical(text_page.get_text_range(i, 1))
                    if not text:
                        continue
                    left, bottom, right, top = text_page.get_charbox(i)
                    characters.append(text)
                    positions.extend([(left, height - top, right, height - bottom)] * len(text))
                result.append((width, height, ''.join(characters), positions))
            finally:
                text_page.close()
                page.close()
    return result


def poppler_positions(pdf):
    program = first_tool('pdftotext')
    if program is None:
        raise RuntimeError('Need either pypdfium2 or Poppler pdftotext to verify visible text')
    try:
        document = ElementTree.fromstring(run([program, '-bbox-layout', pdf, '-'], timeout=45).stdout)
    except ElementTree.ParseError as error:
        raise RuntimeError('The renderer did not provide parseable text positions') from error
    result = []
    for page in document.iterfind('.//{*}page'):
        characters, positions = [], []
        for word in page.iterfind('.//{*}word'):
            text = canonical(''.join(word.itertext()))
            positions.extend([tuple(float(word.attrib[k]) for k in ('xMin', 'yMin', 'xMax', 'yMax'))] * len(text))
            characters.append(text)
        result.append((float(page.attrib['width']), float(page.attrib['height']), ''.join(characters), positions))
    return result


def positions(pdf):
    try:
        return pdfium_positions(pdf)
    except (ImportError, OSError, RuntimeError, ValueError):
        return poppler_positions(pdf)


def extent(page, shape, deck, tolerance=2.0):
    width, height, rendered, boxes = page
    if not any(c.isalnum() for c in rendered):
        return {'state': 'no_text_layer'}
    text = canonical(shape.text)
    if not text:
        return {'state': 'no_visible_text_requested'}
    start = rendered.find(text)
    if start < 0:
        return {'state': 'text_match_unavailable'}
    if rendered.find(text, start + 1) >= 0:
        return {'state': 'ambiguous_text_match'}
    if any(getattr(shape, name) is None for name in ('left', 'top', 'width', 'height')):
        return {'state': 'no_shape_geometry'}
    x_scale, y_scale = width / deck.slide_width, height / deck.slide_height
    allowed = (shape.left * x_scale, shape.top * y_scale,
               (shape.left + shape.width) * x_scale, (shape.top + shape.height) * y_scale)
    points = boxes[start:start + len(text)]
    actual = (min(b[0] for b in points), min(b[1] for b in points),
              max(b[2] for b in points), max(b[3] for b in points))
    excess = tuple(max(0.0, n) for n in (allowed[0] - actual[0], allowed[1] - actual[1],
                                          actual[2] - allowed[2], actual[3] - allowed[3]))
    return {'state': 'within_frame' if max(excess) <= tolerance else 'outside_frame',
            'frame_pt': [round(v, 2) for v in allowed], 'glyphs_pt': [round(v, 2) for v in actual],
            'overflow_pt': [round(v, 2) for v in excess], 'tolerance_pt': tolerance}


def text_shapes(deck):
    for page, slide in enumerate(deck.slides, 1):
        for shape in slide.placeholders:
            kind = shape.placeholder_format.type
            if kind in TITLE | BODY and shape.has_text_frame and shape.text.strip():
                yield page, shape, 'title' if kind in TITLE else 'body'


def choices(spec):
    if spec is True:
        spec = {}
    if not isinstance(spec, dict):
        raise ValueError('fit_text_to_template expects true or an options object')
    unexpected = set(spec) - {'minimum_title_pt', 'minimum_body_pt', 'slides'}
    if unexpected:
        raise ValueError('Unknown text fitting options: ' + ', '.join(sorted(unexpected)))
    minima = {'title': spec.get('minimum_title_pt', 24), 'body': spec.get('minimum_body_pt', 18)}
    if any(type(n) not in (int, float) or not 8 <= n <= 96 for n in minima.values()):
        raise ValueError('Set either minimum font size to a finite value between 8 and 96 pt')
    slides = spec.get('slides')
    if slides is not None and (not isinstance(slides, list) or not slides or
                               any(type(i) is not int or i < 1 for i in slides)):
        raise ValueError('Specify an optional non-empty list of one-based slides')
    return minima, None if slides is None else set(slides)


def candidate_font_runs(shape, threshold):
    # Only explicit font sizes may be adjusted. Theme, inherited formatting and all
    # text, paragraphs, emphasis, hyperlinks, footer, and notes remain untouched.
    runs = [r for p in shape.text_frame.paragraphs for r in p.runs if r.text.strip()]
    normalized = lambda s: re.sub(r'\s+', '', s)
    if not runs or normalized(''.join(r.text for r in runs)) != normalized(shape.text):
        return []
    if any(r.font.size is None or r.font.size.pt <= threshold for r in runs):
        return []
    return [(r, r.font.size) for r in runs]


def editable_geometry(shape):
    # A renderer may fall back to a different master geometry when the slide
    # has no local transform. Set the exact same target frame explicitly,
    # while retaining the placeholder tag and its template relationship.
    geometry = tuple(getattr(shape, name) for name in ('left', 'top', 'width', 'height'))
    if any(value is None for value in geometry) or shape._element.xpath('./p:spPr/a:xfrm'):
        return None
    return geometry


def restore_trial(item):
    _, shape, _, runs, geometry, _ = item
    for font_run, size in runs:
        font_run.font.size = size
    if geometry is not None:
        for node in shape._element.xpath('./p:spPr/a:xfrm'):
            node.getparent().remove(node)


def fit_rendered_text(deck, scratch: Path, spec):
    minimum, only = choices(spec)
    if only and max(only) > len(deck.slides):
        raise ValueError('A selected slide is outside the deck')
    selected = [(i, shape, kind) for i, shape, kind in text_shapes(deck) if only is None or i in only]
    if not selected:
        return []

    def render(label):
        source = scratch / (label + '.pptx')
        deck.save(source)
        pdf, _ = render_office(source, scratch)
        pages = positions(pdf)
        if len(pages) != len(deck.slides):
            raise RuntimeError('Rendered page count differs from the editable document')
        return pages

    initial = render('fit-before')
    work, report = [], []
    for i, shape, kind in selected:
        before = extent(initial[i - 1], shape, deck)
        row = {'slide': i, 'shape_id': shape.shape_id, 'type': kind, 'before': before, 'action': 'unchanged'}
        report.append(row)
        if before['state'] == 'outside_frame':
            runs = candidate_font_runs(shape, minimum[kind])
            geometry = editable_geometry(shape)
            if runs or geometry is not None:
                work.append((i, shape, kind, runs, geometry, row))
            else:
                row['action'] = 'review_inherited_or_minimum_font'
        elif before['state'] != 'within_frame':
            row['action'] = 'review_rendered_text'

    remaining = work
    try:
        for pass_no, scale in enumerate((1.0, 0.91, 0.80), 1):
            if not remaining:
                break
            trial, again = [], []
            for item in remaining:
                i, shape, kind, runs, geometry, row = item
                if scale == 1 and geometry is None:
                    again.append(item)
                    continue
                if scale < 1 and not runs:
                    restore_trial(item)
                    row['action'] = 'restored_no_verified_fit'
                    continue
                if geometry is not None:
                    shape.left, shape.top, shape.width, shape.height = geometry
                if scale < 1:
                    for font_run, size in runs:
                        font_run.font.size = Pt(max(minimum[kind], round(size.pt * scale, 2)))
                trial.append(item)
            if trial:
                pages = render(f'fit-trial-{pass_no}')
                for item in trial:
                    i, shape, _, runs, geometry, row = item
                    after = extent(pages[i - 1], shape, deck)
                    if after['state'] == 'within_frame':
                        row.update(action='fit_verified', after=after,
                                   explicit_target_frame=geometry is not None,
                                   original_font_pt=[r.pt for _, r in runs],
                                   final_font_pt=[r.font.size.pt for r, _ in runs])
                    else:
                        again.append(item)
            remaining = again
    except Exception:
        for item in work:
            restore_trial(item)
        raise

    for item in remaining:
        restore_trial(item)
        item[-1]['action'] = 'restored_no_verified_fit'

    return report


def final_text_check(deck, pdf, report):
    if not report:
        return []
    pages = positions(pdf)
    shapes = {(i, shape.shape_id): shape for i, shape, _ in text_shapes(deck)}
    warnings = []
    for row in report:
        i, index = row['slide'], row['shape_id']
        row['exported'] = extent(pages[i - 1], shapes[i, index], deck)
        if row['exported']['state'] != 'within_frame':
            warnings.append(f'Slide {i}, placeholder {index}: inspect PDF text fit ({row["exported"]["state"]})')
    return warnings
