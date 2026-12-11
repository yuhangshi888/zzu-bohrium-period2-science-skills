"""Generate the original synthetic PDF, PPTX and target template used by this example."""
from pathlib import Path
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.util import Inches, Pt
from reportlab.pdfgen import canvas

root=Path(__file__).resolve().parent/"input"
root.mkdir(exist_ok=True)
f=Presentation()
first=f.slides.add_slide(f.slide_layouts[0])
first.shapes.title.text="Prism metrology"
first.placeholders[1].text="Bench demonstration"
second=f.slides.add_slide(f.slide_layouts[1])
second.shapes.title.text="Observed values"
para=second.placeholders[1].text_frame.paragraphs[0]
for n,part in enumerate(("Calibration ","value: 12"," cm at station A.")):
    run=para.add_run()
    run.text=part
    run.font.bold=n!=0
    run.font.size=Pt(20)
for i,slide in enumerate(f.slides,1):
    slide.notes_slide.notes_text_frame.text=f"Original cue {i}."
f.save(root/"starter.pptx")
template=Presentation()
template.slide_width=Inches(13.333)
template.slide_height=Inches(7.5)
example=template.slides.add_slide(template.slide_layouts[0])
example.shapes.title.text="Template sample"
bg=template.slide_masters[0].background.fill
bg.solid()
bg.fore_color.rgb=RGBColor(249,252,250)
template.save(root/"target-template.pptx")
c=canvas.Canvas(str(root/"paper.pdf"),pagesize=(440,330))
c.setFont("Helvetica-Bold",18)
c.drawString(28,287,"Prism metrology laboratory note")
c.setFont("Helvetica",12)
c.drawString(28,253,"Station A: 1.4 dB at 450 nm in this configuration.")
c.drawString(28,230,"Fig. 1. The prism disperses the incident beam.")
c.setStrokeColorRGB(.02,.45,.38)
c.setFillColorRGB(.1,.31,.43)
c.rect(168,69,72,83,fill=0)
c.line(88,95,168,105)
c.line(240,120,325,149)
c.line(240,120,331,131)
c.showPage()
c.save()

