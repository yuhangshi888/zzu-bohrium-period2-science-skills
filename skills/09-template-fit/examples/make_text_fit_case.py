"""Create an invented narrow-template case and plans for a paired comparison."""
import argparse
import json
from pathlib import Path

from pptx import Presentation
from pptx.enum.text import MSO_AUTO_SIZE
from pptx.util import Inches, Pt


def make(root):
    inputs = root / 'input'
    inputs.mkdir(parents=True, exist_ok=True)
    source = Presentation()
    slide = source.slides.add_slide(source.slide_layouts[1])
    slide.shapes.title.text = 'Temperature stability'
    frame = slide.placeholders[1].text_frame
    frame.word_wrap = True
    frame.auto_size = MSO_AUTO_SIZE.NONE
    paragraph = frame.paragraphs[0]
    paragraph.space_after = Pt(6)
    paragraph.space_before = Pt(0)
    sentences = ('Method. ',
                 'The sensor was held at 295 K while its reference circuit was recalibrated for each acquisition. ',
                 'The three runs used the same integration time and bias voltage.', ' END ALPHA.')
    for i, text in enumerate(sentences):
        font_run = paragraph.add_run()
        font_run.text = text
        font_run.font.name = 'Liberation Sans'
        font_run.font.size = Pt(26)
        font_run.font.bold = i == 0
    slide.notes_slide.notes_text_frame.text = 'Unchanged notes.'
    source.save(inputs / 'starter.pptx')

    template = Presentation()
    slot = template.slide_layouts[1].placeholders[1]
    slot.left, slot.top, slot.width, slot.height = map(Inches, (0.65, 2.1, 6.25, 1.72))
    template.save(inputs / 'target.pptx')

    (inputs / 'case.json').write_text(json.dumps({'case_id': 'SYNTHETIC_TEMPLATE_FIT'}) + '\n')
    baseline = {'template': 'target.pptx', 'start_deck': 'starter.pptx',
                'slide_layouts': {'1': '1:2'}, 'expected_slides': 1}
    for name, plan in [('baseline', baseline),
                       ('candidate', {**baseline, 'fit_text_to_template': True}),
                       ('fixed-font', {**baseline, 'fit_text_to_template': {'minimum_body_pt': 26}})]:
        (root / f'{name}.json').write_text(json.dumps(plan, indent=2) + '\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out', type=Path)
    make(parser.parse_args().out)
