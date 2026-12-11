"""Generate only the invented source attachments for the published example."""
from pathlib import Path
import runpy

TOPIC="05"
root=Path(__file__).resolve().parent
workspace=root/"input"
workspace.mkdir(exist_ok=True)

if TOPIC=="05":
    from reportlab.pdfgen import canvas
    paper=canvas.Canvas(str(workspace/"paper.pdf"),pagesize=(440,330))
    paper.setFont("Helvetica-Bold",18)
    paper.drawString(28,287,"Prism metrology laboratory note")
    paper.setFont("Helvetica",12)
    paper.drawString(28,253,"Station A: 1.4 dB at 450 nm in this configuration.")
    paper.drawString(28,230,"Fig. 1. The prism disperses the incident beam.")
    paper.setStrokeColorRGB(.02,.45,.38)
    paper.rect(168,69,72,83,fill=0)
    for x1,y1,x2,y2 in ((88,95,168,105),(240,120,325,149),(240,120,331,131)):
        paper.line(x1,y1,x2,y2)
    paper.showPage()
    paper.save()
elif TOPIC=="09":
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.util import Inches

    runpy.run_path(str(root/"make_assets.py"))
    original=Presentation(workspace/"starter.pptx")
    chart=CategoryChartData()
    chart.categories=["low","high"]
    chart.add_series("Reference",(2.7,3.4))
    original.slides[1].shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED,Inches(6.2),Inches(3.1),
                                       Inches(3),Inches(1.65),chart)
    original.save(workspace/"charted.pptx")
    template=Presentation(workspace/"target-template.pptx")
    layout=template.slide_masters[0].slide_layouts[7]
    layout.name="Editable chart and title"
    holder=next(shape for shape in layout.placeholders if shape.placeholder_format.idx!=0)
    holder._element.xpath(".//p:ph")[0].set("type","chart")
    template.save(workspace/"chart-template.pptx")
else:
    raise SystemExit("No generated attachments are needed for this Skill.")

