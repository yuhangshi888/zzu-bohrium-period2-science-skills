"""Create, edit, or genuinely migrate an academic PowerPoint and render every page."""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import contextmanager
import json
import math
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION
from pptx.enum.text import MSO_AUTO_SIZE, MSO_ANCHOR
from pptx.enum.shapes import PP_PLACEHOLDER
from pptx.util import Inches, Pt

from common import (INPUT_ROOT, OUTPUT_ROOT, Evidence, confined, digest, final_result,
                    label_units, normalize_text, numeric, pdf_page_text, read_json, save_json, sequence, wrap)
from exports import crop_panel, pdf_check, png_check, rasterize_pdf, render_office, vector_export
from pptx_parts import (P, Package, choose_layout, input_report, migrate_deck, package_errors,
                        pptx_copy, tag)

EMU_IN = 914400
TITLE_TYPES = (PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.CENTER_TITLE)
BODY_TYPES = (PP_PLACEHOLDER.BODY, PP_PLACEHOLDER.OBJECT, PP_PLACEHOLDER.SUBTITLE)


def bounds(shape):
    values = [getattr(shape, name, None) for name in ("left","top","width","height")]
    return tuple(int(a) for a in values) if all(a is not None for a in values) else None


def overlap(a,b):
    return max(0,min(a[0]+a[2],b[0]+b[2])-max(a[0],b[0])) * max(
        0,min(a[1]+a[3],b[1]+b[3])-max(a[1],b[1])
    )


def set_bounds(shape,coords):
    shape.left,shape.top,shape.width,shape.height = map(int,coords)


def source_url(ref):
    return f"{ref['path']}#{ref['locator']}"


def scaled(slide_width,slide_height,relative):
    return tuple(round(n*(slide_width if i%2==0 else slide_height)) for i,n in enumerate(relative))


def text_at(slide, name, box):
    shape = slide.shapes.add_textbox(*box)
    shape.name = name
    return shape


def report_paragraphs(shape, paragraphs, *, size, minimum, preserve=False, bold_first=False, audit):
    frame = shape.text_frame
    frame.clear()
    frame.word_wrap = True
    frame.auto_size = MSO_AUTO_SIZE.NONE
    bb = bounds(shape)
    if bb is None:
        raise ValueError(f"Shape has no text geometry: {shape.name}")
    width_pt = (bb[2]-frame.margin_left-frame.margin_right)/EMU_IN*72
    height_pt = (bb[3]-frame.margin_top-frame.margin_bottom)/EMU_IN*72
    selected = size
    for trial in range(size,minimum-1,-1):
        line_count = sum(len(wrap(text,max(1,width_pt/trial*.85))) for text in paragraphs)
        need = line_count*trial*1.15+max(0,len(paragraphs)-1)*trial*.28
        selected = trial
        if need<=height_pt:
            break
    if need>height_pt:
        audit.append(f"{shape.name}: text needs ~{need:.0f} pt, available {height_pt:.0f} pt; rephrase or expand frame")
    for idx,text in enumerate(paragraphs):
        para = frame.paragraphs[0] if idx==0 else frame.add_paragraph()
        para.text = text
        para.level=0
        if not preserve or selected<size:
            para.font.size = Pt(selected)
        if not preserve:
            para.space_after = Pt(4)
            para.line_spacing = 1.09
        if bold_first and idx==0:
            para.font.bold = True
    return selected


def payload_text(item):
    return str(item["text"]) if isinstance(item,dict) else str(item)


def slide_record(number, item, recorder, required=True):
    refs = recorder.add(f"slide-{number}-claim",item.get("refs"),required=required)
    takeaways = []
    for i,point in enumerate(item.get("bullets",[]),1):
        v = {"text":payload_text(point)}
        if isinstance(point,dict):
            v["refs"] = recorder.add(f"slide-{number}-point-{i}",point.get("refs"),required=True)
        else:
            v["refs"] = refs
        takeaways.append(v)
    cards = []
    for i,visual in enumerate(sequence(item.get("figures",item.get("figure"))),1):
        cards.append({**visual,"refs":recorder.add(f"slide-{number}-figure-{i}",visual.get("refs"),
                                                 required=True)})
    tables=[]
    for i,table in enumerate(sequence(item.get("tables",item.get("table"))),1):
        refs_table=recorder.add(f"slide-{number}-table-{i}",table.get("refs"),required=True)
        separate=[]
        for row in table.get("cell_sources",[]):
            target=f"slide-{number}-table-{i}-r{row['row']}-c{row['column']}"
            separate.append({**row,"refs":recorder.add(target,row.get("refs"),required=True)})
        tables.append({**table,"refs":refs_table,"cell_sources":separate})
    charts=[]
    for i,chart in enumerate(sequence(item.get("charts",item.get("chart"))),1):
        key=f"slide-{number}-chart-{i}"
        category_labels=[str(label).strip() for label in chart["categories"]]
        if not 2<=len(category_labels)<=20 or "" in category_labels or len(set(category_labels))!=len(category_labels):
            raise ValueError("A slide chart requires 2–20 distinct source categories")
        chart_refs=recorder.add(key,chart.get("refs"),required=True)
        series_list=[]
        for j,series in enumerate(chart["series"],1):
            values=series["values"]
            if len(values)!=len(category_labels):
                raise ValueError("Each series needs the source number of category values")
            points=series.get("point_refs")
            if points is not None and len(points)!=len(values):
                raise ValueError("Point references must correspond to the category order")
            refs=recorder.add(f"{key}-s{j}",series.get("refs") or chart_refs,required=True)
            linked=[]
            for k,value in enumerate(values,1):
                loc=points[k-1] if points else refs
                point=recorder.add(f"{key}-s{j}-p{k}",loc,required=value is not None)
                linked.append({"category":category_labels[k-1],"value":numeric(value,"chart value")
                               if value is not None else None,"refs":point})
            series_list.append({"name":str(series["name"]),"points":linked})
        if not 1<=len(series_list)<=5 or len({s["name"] for s in series_list})!=len(series_list):
            raise ValueError("Choose one to five uniquely labelled native data series")
        charts.append({**chart,"categories":category_labels,"refs":chart_refs,"series":series_list})
    return {"slide":number,"title":str(item["title"]),
            "claim":str(item.get("claim") or item["title"]),"refs":refs,"bullets":takeaways,
            "figures":cards,"tables":tables,"charts":charts,"role":item.get("role"),"limits":item.get("limits")}


def seconds_per_slide(items, total):
    if not items:
        return []
    fixed = [item.get("seconds") for item in items]
    if any(t is not None and (type(t) is not int or t<=0) for t in fixed):
        raise ValueError("Slide seconds must be positive integers")
    if total is None:
        return fixed
    if type(total) is not int or total < len(items):
        raise ValueError("duration_seconds must be an integer allowing at least one second per slide")
    remaining = total-sum(t or 0 for t in fixed)
    flexible = [i for i,t in enumerate(fixed) if t is None]
    if remaining<len(flexible) or (not flexible and remaining):
        raise ValueError("Per-slide durations are incompatible with the requested total")
    if not flexible:
        return fixed
    weights = {"title":.55,"background":.85,"method":1.15,
               "results":1.38,"limitation":.9,"conclusion":.75,"questions":.65}
    weigh = [weights.get(items[i].get("role",""),1.0) for i in flexible]
    extra = remaining-len(flexible)
    quotas = [extra*w/sum(weigh) for w in weigh]
    left = extra-sum(int(q) for q in quotas)
    take = sorted(range(len(flexible)),key=lambda i:(-(quotas[i]-int(quotas[i])),i))
    added = set(take[:left])
    for index,slide in enumerate(flexible):
        fixed[slide]=1+int(quotas[index])+(index in added)
    return fixed


def visual_sources(spec):
    """Keep figure, table, chart-point and claim evidence in first-use order."""
    import re
    seen={}
    def collect(obj):
        if isinstance(obj,list):
            for entry in obj:collect(entry)
        if isinstance(obj,dict):
            if "path" in obj and "locator" in obj:
                loc=source_url(obj)
                text=str(obj.get("quote",""))
                tag=re.search(r"(?:Fig(?:ure)?[.]?|Table|图|表)\s*[A-Za-z]?\d+(?:[a-zA-Z])?",text,re.I)
                seen.setdefault(loc,loc+(" "+tag[0] if tag else ""))
            else:
                for k,v in obj.items():
                    if k not in {"actual","notes"}:collect(v)
    for key in ["figure","figures","table","tables","chart","charts","refs","bullets"]:collect(spec.get(key))
    # Collapse only consecutive line numbers. Do not mislabel a noncontiguous range.
    result=[]
    lines=[]
    def flush():
        if not lines:return
        base,first=lines[0]
        last=lines[-1][1]
        result.append(base+" "+str(first)+("–"+str(last) if first!=last else ""))
        lines.clear()
    for entry in seen.values():
        row=re.fullmatch(r"(.+#line) (\d+)",entry)
        if row:
            base,n=row[1],int(row[2])
            if lines and lines[-1]!=(base,n-1):flush()
            lines.append((base,n))
        else:
            flush()
            result.append(entry)
    flush()
    return result

def notes_value(item, record, seconds):
    note = item.get("notes") or {}
    if isinstance(note,str):
        note = {"explain":note}
    parts = []
    if seconds is not None:
        parts.append(f"Time window: {seconds} s")
    for key, label in (("explain","Tell"),("emphasis","Point to"),
                       ("transition","Next"),("question","Expect"),
                       ("answer","Respond"),("limits","Scope")):
        if note.get(key):
            parts.append(f"{label} — {note[key]}")
    if record.get("evidence_locations"):
        parts.append("Check — " + "  |  ".join(record["evidence_locations"]))
    if record.get("limits"):
        parts.append("Boundary — "+str(record["limits"]))
    return "\n".join(parts)


def set_notes(slide,text):
    frame = slide.notes_slide.notes_text_frame
    if frame is None:
        raise ValueError("The notes master has no editable text placeholder")
    frame.text = text


@contextmanager
def original_presentation(path):
    if not path or path.suffix.lower()!=".potx":
        yield Presentation(str(path)) if path else Presentation()
        return
    with TemporaryDirectory(prefix="zzu-potx-") as tmp:
        file = Path(tmp)/"template.pptx"
        pptx_copy(path,file)
        yield Presentation(str(file))


def remove_sample_slides(pres):
    for entry in list(pres.slides._sldIdLst):
        pres.part.drop_rel(entry.rId)
        pres.slides._sldIdLst.remove(entry)


def layout_objects(pres):
    return {f"{i}:{j}":layout for i,master in enumerate(pres.slide_masters,1)
            for j,layout in enumerate(master.slide_layouts,1)}


def title_slot(slide,pres,text):
    title = next((shape for shape in slide.placeholders
                  if shape.placeholder_format.type in TITLE_TYPES and shape.has_text_frame),None)
    upper = scaled(pres.slide_width,pres.slide_height,(.063,.083,.874,.155))
    if title is not None and bounds(title) and title.width>pres.slide_width*.3:
        frame=title.text_frame
        capacity=(title.width-frame.margin_left-frame.margin_right)/EMU_IN*72/29*.85
        required=len(wrap(text,max(1,capacity)))*29*1.15
        room=(title.height-frame.margin_top-frame.margin_bottom)/EMU_IN*72
        if room>=required:
            return title,True
        set_bounds(title,upper)
        return title,False
    return text_at(slide,"Claim title",upper),False


def body_slot(slide,pres,title,has_visual,cover=False):
    body = [shape for shape in slide.placeholders if shape.placeholder_format.type in BODY_TYPES
            and shape.has_text_frame and bounds(shape)]
    body.sort(key=lambda shape:-(shape.width*shape.height))
    title_bb=bounds(title)
    ratio= (title_bb[1]+title_bb[3])/pres.slide_height if cover else .24
    fallback_y=max(.295,min(.75,ratio+.05))
    fallback = scaled(pres.slide_width,pres.slide_height,
                      (.068,fallback_y,.355 if has_visual else .857,min(.55,.9-fallback_y)))
    for shape in body:
        bb = bounds(shape)
        if (overlap(title_bb,bb)>0 or shape.width<fallback[2]*.7 or shape.height<Pt(40)
                or (cover and bb[1]<title_bb[1]+title_bb[3])):
            continue
        if not has_visual:
            return shape,True
        for fraction in (.52,.49,.45):
            if shape.left+shape.width<pres.slide_width*fraction:
                return shape,True
    return text_at(slide,"Evidence narrative",fallback),False


def clear_unused_placeholders(slide,keep):
    for shape in list(slide.placeholders):
        if shape.shape_id not in keep and shape.placeholder_format.type not in {
            PP_PLACEHOLDER.DATE,PP_PLACEHOLDER.FOOTER,PP_PLACEHOLDER.SLIDE_NUMBER,
        }:
            raw = shape._element
            raw.getparent().remove(raw)


def add_visual(slide, pres, visual, box, root, tmp, counter):
    from PIL import Image
    original = confined(root,visual["path"])
    current = original
    geoms = []
    if original.suffix.lower()==".pdf":
        if not visual.get("box") or not visual.get("page"):
            raise ValueError("A paper figure requires the actual page number and normalized figure crop")
        current = tmp/f"crop-{counter}.png"
        geoms.append(crop_panel(original,int(visual["page"]),visual["box"],current,220))
    if original.suffix.lower()==".svg":
        from draw import checked_svg
        checked_svg(original)
        portable = tmp/f"art-{counter}.svg"
        portable.write_bytes(original.read_bytes())
        _,current,stats = vector_export(portable,tmp,dpi=190)
        geoms.append(stats)
    if current.suffix.lower() not in {".png",".jpg",".jpeg",".gif",".bmp",".tif",".tiff"}:
        raise ValueError("Figure is not a supported visual input")
    with Image.open(current) as image:
        w,h=image.size
    if w<=0 or h<=0:
        raise ValueError("Invalid source figure dimensions")
    x,y,width,height = box
    fit = min(width/w,height/h)
    iw,ih=round(w*fit),round(h*fit)
    pic = slide.shapes.add_picture(str(current),x+(width-iw)//2,y+(height-ih)//2,width=iw,height=ih)
    pic.name = str(visual.get("label") or original.stem)
    if visual.get("caption"):
        pic._element.nvPicPr.cNvPr.set("descr",str(visual["caption"]))
    return {"shape_id":pic.shape_id,"source_sha256":digest(original),
            "fit":"contain","source_size_px":[w,h],"bounds_emu":[pic.left,pic.top,iw,ih],"processing":geoms}


def add_native_table(slide,table,box,audit):
    header=[str(cell) for cell in table["headers"]]
    body=[[str(cell) if cell is not None else "—" for cell in row] for row in table["rows"]]
    if not 1<=len(header)<=8 or not 1<=len(body)<=8 or any(len(row)!=len(header) for row in body):
        raise ValueError("A native table must fit 1–8 columns and 1–8 data rows with explicit headers")
    shape=slide.shapes.add_table(len(body)+1,len(header),*box)
    shape.name=str(table.get("label","Source data table"))
    obj=shape.table
    obj.first_row=True
    rows=[header]+body
    weights=[min(35,max(5,max(label_units(row[i]) for row in rows))) for i in range(len(header))]
    for index,weight in enumerate(weights):
        obj.columns[index].width=round(box[2]*weight/sum(weights))
    for row,texts in enumerate(rows):
        for column,value in enumerate(texts):
            cell=obj.cell(row,column)
            cell.text=value
            frame=cell.text_frame
            frame.word_wrap=True
            cell.vertical_anchor=MSO_ANCHOR.MIDDLE
            cell.margin_left=cell.margin_right=Pt(4)
            cell.margin_top=cell.margin_bottom=Pt(2)
            max_points=12 if box[2]/EMU_IN>=4.3 else 10
            p=frame.paragraphs[0]
            p.font.size=Pt(max_points)
            p.font.bold=row==0
            col_pt=obj.columns[column].width/EMU_IN*72-8
            row_pt=obj.rows[row].height/EMU_IN*72-4
            if len(wrap(value,max(1,col_pt/max_points*.85)))*max_points*1.15>row_pt:
                audit.append(f"{shape.name}: review fit at row {row+1}, column {column+1}")
    return {"shape_id":shape.shape_id,"rows":len(body),"columns":len(header),"bounds_emu":list(box)}


def add_native_chart(slide,spec,box):
    kind=spec.get("kind","column")
    types={"column":XL_CHART_TYPE.COLUMN_CLUSTERED,"bar":XL_CHART_TYPE.BAR_CLUSTERED,
           "line":XL_CHART_TYPE.LINE_MARKERS}
    if kind not in types:
        raise ValueError("Native chart kind must be column, bar or line")
    if not all(str(spec.get(key,"")).strip() for key in ("category_label","value_label")):
        raise ValueError("State both chart axes and any source units")
    data=CategoryChartData()
    data.categories=spec["categories"]
    all_values=[point["value"] for series in spec["series"] for point in series["points"]]
    if not any(item is not None for item in all_values):
        raise ValueError("A native chart needs at least one measured value")
    for series in spec["series"]:
        data.add_series(series["name"],[point["value"] for point in series["points"]])
    frame=slide.shapes.add_chart(types[kind],*box,data)
    frame.name=spec.get("label","Editable source chart")
    chart=frame.chart
    if spec.get("point_labels",False):
        from pptx.enum.chart import XL_LABEL_POSITION
        if len(all_values)>20:
            raise ValueError("For dense charts choose a smaller set of values or omit point labels")
        chart.plots[0].has_data_labels=True
        labels=chart.plots[0].data_labels
        labels.show_value=True
        labels.font.size=Pt(11)
        if kind=="line":labels.position=XL_LABEL_POSITION.ABOVE
    chart.has_legend=len(spec["series"])>1 or bool(spec.get("show_legend"))
    if chart.has_legend:
        chart.legend.position=XL_LEGEND_POSITION.BOTTOM
        chart.legend.font.size=Pt(10)
    for axis,key in ((chart.category_axis,"category_label"),(chart.value_axis,"value_label")):
        axis.has_title=True
        text=axis.axis_title.text_frame
        text.text=spec[key]
        text.paragraphs[0].font.size=Pt(11)
        axis.tick_labels.font.size=Pt(9)
    if kind!="line":
        if min(v for v in all_values if v is not None)>=0:
            chart.value_axis.minimum_scale=0
        elif max(v for v in all_values if v is not None)<=0:
            chart.value_axis.maximum_scale=0
    return {"shape_id":frame.shape_id,"kind":kind,"categories":len(spec["categories"]),
            "series":len(spec["series"]),"bounds_emu":list(box)}


def build(pres, package, plan, root, recorder, temp, audit):
    remove_sample_slides(pres)
    templates = package.layouts() if package else {
        key:{"name":obj.name,"type":obj._element.get("type","obj"),
             "placeholders":[{"idx":p.placeholder_format.idx,
                              "type":p._element.xpath(".//p:ph")[0].get("type","body")}
                             for p in obj.placeholders]}
        for key,obj in layout_objects(pres).items()
    }
    layouts = layout_objects(pres)
    if plan.get("width_in") and not package:
        pres.slide_width = Inches(float(plan["width_in"]))
        pres.slide_height = Inches(float(plan["height_in"]))
    pages = plan["slides"]
    if not 1<=len(pages)<=65:
        raise ValueError("Number of slides must be between 1 and 65")
    timing = seconds_per_slide(pages,plan.get("duration_seconds"))
    records = []
    for i,spec in enumerate(pages,1):
        record = slide_record(i,spec,recorder)
        record["seconds"]=timing[i-1]
        present_assets=[(item,kind) for kind,group in (("figure",record["figures"]),("table",record["tables"]),
                                                       ("chart",record["charts"])) for item in group]
        selection = choose_layout(templates,spec.get("layout"),
                                  kind="figure" if present_assets else "title" if i==1 else "body")
        slide = pres.slides.add_slide(layouts[selection])
        title, native_title = title_slot(slide,pres,record["title"])
        selected = report_paragraphs(title,[record["title"]],size=31,minimum=25,
                                     preserve=native_title,bold_first=not native_title,audit=audit)
        record["title_fit_pt_estimate"] = selected
        has_visual = bool(present_assets)
        keep = {title.shape_id}
        if spec.get("number") is not None:
            record["display_number"] = spec["number"]
        body, native_body = body_slot(slide,pres,title,has_visual,cover=i==1 and not has_visual)
        keep.add(body.shape_id)
        texts = [point["text"] for point in record["bullets"]]
        if normalize_text(record["claim"])!=normalize_text(record["title"]):
            texts.insert(0,record["claim"])
        visual_layout=spec.get("visual_layout","auto")
        if visual_layout not in {"auto","side","wide"}:
            raise ValueError("visual_layout must be auto, side or wide")
        wide=has_visual and (not texts or visual_layout=="wide" or
                             visual_layout=="auto" and len(present_assets)>1 and len(texts)<=2
                             and sum(label_units(text) for text in texts)<=110)
        if wide and texts:
            set_bounds(body,scaled(pres.slide_width,pres.slide_height,(.066,.25,.87,.133)))
            native_body=False
        if texts:
            original_geometry = bounds(body)
            if original_geometry[2]<=0 or original_geometry[3]<=0:
                raise ValueError(f"Slide {i}: body placeholder has no usable dimensions")
            report_paragraphs(body,texts,size=19,minimum=15,preserve=native_body,audit=audit)
        else:
            raw = body._element
            raw.getparent().remove(raw)
            keep.discard(body.shape_id)
        clear_unused_placeholders(slide,keep)
        if has_visual:
            count = len(present_assets)
            if count>3:
                raise ValueError(f"Slide {i}: place no more than three independently readable figures")
            record["visual_layout"]="wide" if wide else "side"
            for j,(visual,kind) in enumerate(present_assets):
                start_x = .069 if wide else .514
                one = (.876 if wide else .42)
                x = start_x
                if wide and count>1:
                    one = (.876-.045*(count-1))/count
                    x += j*(one+.045)
                top = (.412 if texts else .276) if wide else .276 if count==1 else .277+j*(.61/count)
                box_h = (.433 if texts else .56) if wide else .56 if count==1 else .59/count
                box = scaled(pres.slide_width,pres.slide_height,(x,top,one,box_h-.045))
                visual["actual"]=(add_native_table(slide,visual,box,audit) if kind=="table" else
                                  add_native_chart(slide,visual,box) if kind=="chart" else
                                  add_visual(slide,pres,visual,box,root,temp,f"{i}-{j}"))
                if visual.get("caption"):
                    caption = text_at(slide,"Source figure caption",scaled(pres.slide_width,pres.slide_height,
                                      (x,top+box_h-.036,one,.071 if count==1 else .048)))
                    report_paragraphs(caption,[str(visual["caption"])],size=11,minimum=9,audit=audit)
        locations=visual_sources(spec)
        record["evidence_locations"]=locations
        if spec.get("source_footer",plan.get("source_footer",True)) and locations:
            slot=scaled(pres.slide_width,pres.slide_height,(.071,.911,.85,.051))
            if any(bounds(s) and overlap(bounds(s),slot)>0 for s in slide.shapes):
                audit.append(f"Slide {i}: occupied footer area. Full references remain in speaker notes.")
            else:
                strip=text_at(slide,"Evidence locator",slot)
                shown=[]
                for loc in locations:
                    if shown and label_units("   ·   ".join(shown+[loc]))>55:break
                    shown.append(loc)
                record["citation_footer"]="   ·   ".join(shown)
                report_paragraphs(strip,[record["citation_footer"]],size=11,minimum=9,audit=audit)
        record["layout"]=selection
        record["notes"] = notes_value(spec,record,timing[i-1])
        if not spec.get("notes"):
            audit.append(f"Slide {i}: add a brief delivery cue beyond the slide wording")
        if record["notes"]:
            set_notes(slide,record["notes"])
        records.append(record)
    return records,[{"action":"generate editable slide objects using actual layouts","slides":len(records)}]


def replace_fragment(paragraph, old, new, occurrence=None):
    runs=paragraph.runs
    merged="".join(r.text for r in runs)
    if not old:
        raise ValueError("Enter exact text to replace")
    positions=[]
    cursor=0
    while (at:=merged.find(old,cursor))>=0:
        positions.append(at)
        cursor=at+len(old)
    if not positions:
        return False
    if len(positions)!=1 and occurrence is None:
        raise ValueError("Ambiguous text match in paragraph; specify one-based occurrence")
    if occurrence is not None and not 1<=int(occurrence)<=len(positions):
        raise ValueError("Requested occurrence is missing")
    start=positions[int(occurrence or 1)-1]
    end=start+len(old)
    added=False
    cursor=0
    for part in runs:
        value=part.text
        next_cursor=cursor+len(value)
        if cursor<end and start<next_cursor:
            leading=value[:max(0,start-cursor)]
            trailing=value[max(0,end-cursor):]
            part.text=leading+(new if not added else "")+trailing
            added=True
        cursor=next_cursor
    return True


def find_shape(slide, shape_id):
    def walk(parent):
        for shape in parent.shapes:
            yield shape
            if hasattr(shape,"shapes"):
                yield from walk(shape)
    results=[shape for shape in walk(slide) if shape.shape_id==int(shape_id)]
    if len(results)!=1:
        raise ValueError(f"Missing or duplicate shape id {shape_id}")
    return results[0]


def update_content(pres, plan, root, recorder):
    changes = []
    updated=set()
    for action in plan.get("edits",[]):
        number=int(action["slide"])
        if not 1<=number<=len(pres.slides):
            raise ValueError(f"Unknown edit page {number}")
        slide=pres.slides[number-1]
        mode=action["op"]
        if mode=="notes":
            before=slide.notes_slide.notes_text_frame.text if slide.has_notes_slide else ""
            if "expected" in action and action["expected"]!=before:
                raise ValueError("Speaker notes have changed since the edit was planned")
            set_notes(slide,str(action["new"]))
            after=str(action["new"])
            shape_id=None
        else:
            shape_id=action["shape_id"]
            shape=find_shape(slide,shape_id)
            if mode in {"replace_text","table_cell"}:
                frame=shape.text_frame if mode=="replace_text" else shape.table.cell(
                    int(action["row"])-1,int(action["column"])-1).text_frame
                old=str(action["old"])
                new=str(action["new"])
                if "paragraph" in action:
                    paragraphs=[frame.paragraphs[int(action["paragraph"])-1]]
                else:
                    paragraphs=[p for p in frame.paragraphs if old in p.text]
                if len(paragraphs)!=1 or not replace_fragment(paragraphs[0],old,new,action.get("occurrence")):
                    raise ValueError(f"Slide {number}, shape {shape_id}: expected a single exact text match")
                before,after=old,new
            elif mode=="picture":
                if not hasattr(shape,"image"):
                    raise ValueError("Selected shape is not a picture")
                source=confined(root,action["path"])
                before=shape.image.sha1
                picture,rid=slide.part.get_or_add_image_part(str(source))
                x,y,w,h=bounds(shape)
                pw,ph=picture.image.size
                if action.get("fit","contain")=="contain":
                    ratio=min(w/pw,h/ph)
                    ww,hh=round(pw*ratio),round(ph*ratio)
                    set_bounds(shape,(x+(w-ww)//2,y+(h-hh)//2,ww,hh))
                    shape.crop_left=shape.crop_top=shape.crop_right=shape.crop_bottom=0.0
                else:
                    fill=max(w/pw,h/ph)
                    shape.crop_left=shape.crop_right=max(0.0,(1-w/(pw*fill))/2)
                    shape.crop_top=shape.crop_bottom=max(0.0,(1-h/(ph*fill))/2)
                shape._pic.blipFill.blip.embed=rid
                after=picture.image.sha1
            elif mode=="chart_data":
                if not shape.has_chart:
                    raise ValueError("Selected graphic frame is not an editable chart")
                data=CategoryChartData()
                data.categories=action["categories"]
                for series in action["series"]:
                    if len(series["values"])!=len(action["categories"]):
                        raise ValueError("Each series must match the source category count")
                    data.add_series(series["name"],series["values"])
                before={"series":[str(s.name) for s in shape.chart.series]}
                shape.chart.replace_data(data)
                after={"series":[str(s.name) for s in shape.chart.series]}
            else:
                raise ValueError(f"Unknown edit operation {mode}")
        updated.add(number)
        links=recorder.add(f"slide-{number}-edit-{len(changes)+1}",action.get("refs"),required=True)
        changes.append({"slide":number,"shape_id":shape_id,"op":mode,"before":before,"after":after,
                        "refs":links})
    if plan.get("slide_order") is not None:
        order=plan["slide_order"]
        elements=pres.slides._sldIdLst
        snapshots=list(elements)
        if sorted(order)!=list(range(1,len(snapshots)+1)):
            raise ValueError("slide_order must be an explicit permutation of the existing deck")
        for entry in snapshots:
            elements.remove(entry)
        for number in order:
            elements.append(snapshots[number-1])
        changes.append({"action":"reorder slides","source_page_order":order})
    return changes,updated


def fit_migrated(pres, original, migration, plan, audit):
    before=(original.slide_width,original.slide_height)
    after=(pres.slide_width,pres.slide_height)
    scale=min(after[0]/before[0],after[1]/before[1])
    delta=[(w-old*scale)/2 for w,old in zip(after,before)]
    for i,(src, dest) in enumerate(zip(original.slides,pres.slides)):
        old = {shape.shape_id:shape for shape in src.shapes}
        decisions=migration[i]["placeholders"]
        for shape in dest.shapes:
            previous=old.get(shape.shape_id)
            if previous is None:
                continue
            bb=bounds(previous)
            if bb is None:
                continue
            if shape.is_placeholder and previous.is_placeholder:
                idx=previous.placeholder_format.idx
                decision=next((record for record in decisions if record["old"]==idx),None)
                if decision and decision["action"]=="unmatched":
                    ph=shape._element.xpath("./*/p:nvPr/p:ph")
                    if ph:
                        node=ph[0]
                        node.getparent().remove(node)
                        audit.append(f"Slide {i+1}, placeholder {idx}: retained as ordinary editable shape")
                elif plan.get("follow_placeholders",True) and shape.has_text_frame:
                    for xfrm in shape._element.xpath("./p:spPr/a:xfrm"):
                        xfrm.getparent().remove(xfrm)
                    continue
            if before!=after:
                x,y,w,h=bb
                set_bounds(shape,(delta[0]+x*scale,delta[1]+y*scale,w*scale,h*scale))


def slide_bounds_report(pres):
    result=[]
    tolerance=Pt(2)
    for i,slide in enumerate(pres.slides,1):
        for shape in slide.shapes:
            bb=bounds(shape)
            if bb is None or bb[2]<=1 or bb[3]<=1:
                continue
            x,y,w,h=bb
            if x<-tolerance or y<-tolerance or x+w>pres.slide_width+tolerance or y+h>pres.slide_height+tolerance:
                if shape.has_text_frame and not shape.text_frame.text.strip():
                    continue
                result.append({"slide":i,"shape_id":shape.shape_id,"name":shape.name,"bounds_emu":list(bb)})
    return result


def note_map(plan, records, out, recorder):
    start = 0
    lines=["# Delivery and source map",""]
    for field,title in (("audience","Audience"),("goal","Talk objective")):
        if plan.get(field):
            lines.append(f"**{title}**  {plan[field]}")
    for record in records:
        i=record["slide"]
        lines += ["",f"## {i}. {record['title']}","",record["claim"]]
        if record.get("seconds") is not None:
            stop=start+record["seconds"]
            stamp=lambda second:f"{second//60:02d}:{second%60:02d}"
            lines += ["",f"Delivery {stamp(start)}–{stamp(stop)}"]
            start=stop
        if record["refs"]:
            lines += ["","**Source**  " + " · ".join(source_url(r) for r in record["refs"])]
        if record.get("notes"):
            lines += ["",record["notes"]]
        if record.get("limits"):
            lines += ["",f"Scope  {record['limits']}"]
    if plan.get("questions"):
        lines += ["","## Questions",""]
        for i,item in enumerate(plan["questions"],1):
            evidence=recorder.add(f"qa-{i}",item.get("refs"),required=True)
            lines += [f"**{item['question']}**",str(item["answer"]),
                      " · ".join(source_url(r) for r in evidence),"",]
    (out/"delivery.md").write_text("\n".join(lines)+"\n",encoding="utf-8")


def check_render(source,out,expected,records,verify_pages=True):
    pdf,engine=render_office(source,out)
    info=pdf_check(pdf)
    count=info.get("pages")
    if count!=expected:
        raise RuntimeError(f"PDF page count {count} differs from source deck {expected}")
    pngs=rasterize_pdf(pdf,out/"preview",dpi=117)
    checks=[]
    for number,file in enumerate(pngs,1):
        expected_title=next((r["title"] for r in records if r["slide"]==number),"")
        data={"slide":number,"png":str(file.relative_to(out)),"dimensions":png_check(file)}
        if expected_title and verify_pages:
            try:
                extracted=pdf_page_text(pdf,number)
                match=normalize_text(expected_title) in normalize_text(extracted)
                data["expected_title_in_pdf_text_layer"]=match
                data["pdf_characters"]=len(extracted)
            except (RuntimeError,OSError,ImportError,IndexError):
                data["text_layer"]="unavailable"
        checks.append(data)
    return pdf,pngs,{"pdf":info,"export":engine,"pages":checks}


def execute(plan, root, out, mode):
    out.mkdir(parents=True,exist_ok=True)
    recorder=Evidence(root)
    template=confined(root,plan["template"]) if plan.get("template") else None
    source=confined(root,plan["start_deck"]) if plan.get("start_deck") else None
    if mode in {"edit","adapt"} and source is None:
        raise ValueError("Use the actual starting deck for an edit or migration")
    if mode=="adapt" and template is None:
        raise ValueError("Use the actual target template for migration")
    audit=[]
    migrated=[]
    updated=set()
    plan_records=[]
    changes=[]
    output=out/"presentation.pptx"
    before=None
    with TemporaryDirectory(prefix="zzu-deck-") as directory:
        scratch=Path(directory)
        if mode=="build":
            with original_presentation(template) as pres:
                plan_records,changes=build(pres,Package(template) if template else None,
                                           plan,root,recorder,scratch,audit)
                box_issues=slide_bounds_report(pres)
                pres.save(output)
        elif mode in {"edit","adapt"}:
            before=input_report(Package(source))
            if mode=="adapt":
                temporary=scratch/"migrated.pptx"
                migrated=migrate_deck(source,template,temporary,plan)
                pres=Presentation(str(temporary))
                fit_migrated(pres,Presentation(str(source)),migrated,plan,audit)
            else:
                pres=Presentation(str(source))
            changes,updated=update_content(pres,plan,root,recorder)
            if mode=="edit" and not changes:
                raise ValueError("Supply the requested operations for the starting deck")
            for i, item in enumerate(plan.get("evidence_pages",[]),1):
                plan_records.append(slide_record(int(item.get("slide",i)),item,recorder))
            pres.save(output)
            box_issues=slide_bounds_report(pres)
    if box_issues:
        audit.append(f"{len(box_issues)} shape(s) exceed the target canvas. Review preview and deck-audit.json")
    package=Package(output)
    problem=package_errors(package)
    if problem:
        raise RuntimeError("Invalid OOXML relationships: " + "; ".join(problem[:5]))
    meta=input_report(package)
    meta["out_of_canvas"]=box_issues
    meta["layout_migration"]=migrated
    meta["source_inputs"]={key:{"path":p.relative_to(root.resolve()).as_posix(),"sha256":digest(p)}
                           for key,p in (("start_deck",source),("template",template)) if p}
    if template:
        for number,entry in enumerate(meta["slides"],1):
            layout = migrated[number-1]["template_key"] if migrated else entry["layout"]
            recorder.add(f"slide-{number}-layout",[
                {"path":meta["source_inputs"]["template"]["path"],"locator":f"layout {layout}"}])
    if source:
        actual_source = meta["source_inputs"]["start_deck"]["path"]
        order = plan.get("slide_order") or list(range(1,len(meta["slides"])+1))
        recorded = {item["slide"]:item for item in plan_records}
        for i,original_i in enumerate(order,1):
            published = meta["slides"][i-1]
            ref = recorder.add(f"slide-{i}-editable-original",[
                {"path":actual_source,"locator":f"slide {original_i}"}])
            if i not in recorded:
                title = next((s["text"] for s in published["shapes"]
                              if (s.get("placeholder") or {}).get("type") in {"title","ctrTitle"}),"")
                plan_records.append({"slide":i,"title":title,"claim":title,"refs":ref,
                                     "notes":published["notes"],"source_deck_page":original_i})
            prior = before["slides"][original_i-1]
            current = {(item["id"],item["text"]) for item in published["shapes"]}
            expected = {(item["id"],item["text"]) for item in prior["shapes"]}
            published["same_source_shape_text"] = expected==current
            published["same_source_notes"] = published["notes"]==prior["notes"]
            if mode=="adapt" and original_i not in updated and not (
                published["same_source_shape_text"] and published["same_source_notes"]
            ):
                audit.append(f"Source content or notes changed on migrated slide {i}; compare with the original")
        plan_records.sort(key=lambda item:item["slide"])
    if plan.get("expected_slides") and len(meta["slides"])!=int(plan["expected_slides"]):
        audit.append(f"Page count {len(meta['slides'])} differs from specified {plan['expected_slides']}")
    if template:
        expected_report=input_report(Package(template))
        missing=set(expected_report["masters"].values())-set(meta["masters"].values())
        meta["template_masters_retained"]=len(set(expected_report["masters"].values()) & set(meta["masters"].values()))
        if missing and mode=="build":
            audit.append("Some template master XML fingerprints changed")
    if mode=="edit" and before:
        source_order=plan.get("slide_order") or list(range(1,len(before["slides"])+1))
        untouched=[]
        differences=[]
        for result_index,original_index in enumerate(source_order,1):
            if original_index in updated:
                continue
            first=before["slides"][original_index-1]
            after=meta["slides"][result_index-1]
            if first["content_sha256"]==after["content_sha256"] and first["notes"]==after["notes"]:
                untouched.append(original_index)
            else:
                differences.append(original_index)
        meta["unchanged_source_pages"]=untouched
        meta["unexpected_changes"]=differences
        if differences:
            audit.append(f"Unrequested change detected on source pages {differences}")
        if set(before["masters"].values())!=set(meta["masters"].values()):
            audit.append("Starting presentation master changed during targeted edit")
    save_json(out/"slide-evidence.json",plan_records)
    if mode=="build" or plan_records or plan.get("questions"):
        note_map(plan,plan_records,out,recorder)
    rendered=None
    artifacts={"editable_source":output.name,"output_files":[output.name]}
    try:
        pdf,pngs,rendered=check_render(output,out,len(meta["slides"]),plan_records)
        artifacts.update(exports=[pdf.name],preview=[str(p.relative_to(out)) for p in pngs],
                         output_files=[output.name,pdf.name]+[str(p.relative_to(out)) for p in pngs])
        titles=[entry["slide"] for entry in rendered["pages"] if entry.get("expected_title_in_pdf_text_layer") is False]
        if titles:
            audit.append(f"Inspect page rendering or font fallback for titles on pages {titles}")
    except (RuntimeError,OSError,ValueError,ImportError) as error:
        audit.append(f"Editable PPTX saved. Preview failed: {error}")
    meta["render"]=rendered
    meta["review"]=audit
    save_json(out/"deck-audit.json",meta)
    checks={"slide_count":len(meta["slides"]),"package_relationships_valid":True,
            "real_pdf_and_previews":bool(rendered),"audit":"deck-audit.json",
            "evidence_pages":len(plan_records)}
    if migrated:
        checks["migrated_layouts"]=len(migrated)
    return final_result(root,out,plan,{"presentation":output.name,"slide_evidence":"slide-evidence.json",
                                      "delivery":"delivery.md" if (out/"delivery.md").is_file() else None},
                        artifacts,recorder.record(out),migrated+changes,checks,audit)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    choices=parser.add_subparsers(dest="mode",required=True)
    query=choices.add_parser("inspect")
    query.add_argument("file")
    query.add_argument("--input-root",type=Path,default=INPUT_ROOT)
    query.add_argument("--save",type=Path)
    for mode in ("build","edit","adapt"):
        command=choices.add_parser(mode)
        command.add_argument("plan",type=Path)
        command.add_argument("--input-root",type=Path,default=INPUT_ROOT)
        command.add_argument("--out",type=Path,default=OUTPUT_ROOT)
    options=parser.parse_args()
    try:
        if options.mode=="inspect":
            report=input_report(Package(confined(options.input_root,options.file)))
            if options.save:
                save_json(options.save,report)
            else:
                print(json.dumps(report,indent=2,ensure_ascii=False))
        else:
            result=execute(read_json(options.plan),options.input_root,options.out,options.mode)
            print(json.dumps({"status":result["status"],"checks":result["checks"],
                              "uncertainties":result["uncertainties"]},ensure_ascii=False))
    except (ImportError,KeyError,IndexError,TypeError,ValueError,RuntimeError,OSError) as error:
        print(f"Slides: {error}",file=sys.stderr)
        return 2
    return 0


if __name__=="__main__":
    raise SystemExit(main())

