"""Build an editable, source-linked scientific figure or modify an existing SVG."""
from __future__ import annotations

import argparse
import base64
from collections import Counter, defaultdict
import json
import math
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
import xml.etree.ElementTree as ET

from common import (INPUT_ROOT, OUTPUT_ROOT, Evidence, confined, digest, final_result, label_units,
                    numeric, read_json, save_json, sequence, wrap)
from exports import crop_panel, vector_export

SVG = "http://www.w3.org/2000/svg"
INK = "http://www.inkscape.org/namespaces/inkscape"
XLINK = "http://www.w3.org/1999/xlink"
for prefix, uri in (("", SVG), ("inkscape", INK), ("xlink", XLINK)):
    ET.register_namespace(prefix, uri)

INK_COLOR = "#172B43"
SUBTLE = "#496479"
PAPER = "#FFFFFF"
LINE = "#698496"
TEAL = "#087E78"
SLATE = "#365880"
GOLD = "#A76012"
PURPLE = "#6B4AA5"
RED = "#A22F54"
FILL = ("#ECF7F5", "#EFF4FC", "#FFF6E8", "#F4EFF9", "#F9F0F3")
STROKE = (TEAL, SLATE, GOLD, PURPLE, RED)
LATIN_FONT = "Arial" if sys.platform=="darwin" else "Liberation Sans"
CJK_FONT = "PingFang SC" if sys.platform=="darwin" else "Noto Sans CJK SC"
EDGES = {
    "flow": ("arrow", TEAL, None, "Flow"),
    "activation": ("arrow", TEAL, None, "Activation"),
    "inhibition": ("bar", RED, None, "Inhibition"),
    "binding": (None, PURPLE, None, "Association"),
    "interaction": (None, PURPLE, "6 4", "Interaction"),
    "modification": ("diamond", GOLD, None, "Modification"),
    "transport": ("arrow", SLATE, "9 5", "Transport"),
    "temporal": ("arrow", SLATE, None, "Sequence"),
    "feedback": ("arrow", PURPLE, "9 5", "Feedback"),
    "information": ("arrow", SLATE, "4 5", "Information"),
    "energy": ("arrow", GOLD, None, "Energy"),
    "dependency": ("arrow", SLATE, None, "Dependency"),
    "uncertain": ("arrow", LINE, "3 6", "Uncertain relation"),
}
ID = re.compile(r"^[A-Za-z_][\w.-]{0,75}$")
COLOR = re.compile(r"^(?:#[0-9A-Fa-f]{3}|#[0-9A-Fa-f]{6}|black|white|none|currentColor)$")


def element(parent, name, **attrs):
    return ET.SubElement(parent, f"{{{SVG}}}{name}", {
        key.replace("_", "-"): str(value) for key, value in attrs.items() if value is not None
    })


def layer(parent, identifier, label):
    group = element(parent, "g", id=identifier)
    group.set(f"{{{INK}}}groupmode", "layer")
    group.set(f"{{{INK}}}label", label)
    return group


def canvas(title, width, height, plan):
    if not str(title).strip():
        raise ValueError("Give the figure a source-grounded title")
    svg = ET.Element(f"{{{SVG}}}svg", {
        "viewBox": f"0 0 {width} {height}", "width": str(width), "height": str(height),
        "role": "img", "aria-labelledby": "figure-title",
    })
    for axis in ("width", "height"):
        if axis+"_mm" in plan:
            size = numeric(plan[axis+"_mm"], axis+"_mm")
            if size <= 0:
                raise ValueError("Physical output dimensions must be positive")
            svg.set(axis, f"{size:g}mm")
    element(svg, "title", id="figure-title").text = str(title)
    element(svg, "desc").text = str(plan.get("description") or title)
    defs = element(svg, "defs")
    styles = sorted({(shape, color) for shape, color, *_ in EDGES.values() if shape})
    for shape, color in styles:
        mark = element(defs, "marker", id=f"{shape}-{color[1:]}", markerWidth=12,
                       markerHeight=12, refX=10, refY=6, orient="auto",
                       markerUnits="userSpaceOnUse", viewBox="0 0 12 12")
        if shape == "arrow":
            element(mark, "path", d="M1 1 L11 6 L1 11 Z", fill=color)
        elif shape == "bar":
            element(mark, "path", d="M10 1 L10 11", stroke=color, stroke_width=2.8)
        else:
            element(mark, "path", d="M2 6 L6 2 L11 6 L6 10 Z", fill=color)
    if not plan.get("transparent"):
        surface = layer(svg, "background", "Canvas")
        element(surface, "rect", x=0, y=0, width=width, height=height, fill=PAPER)
    return svg


def words(parent, value, x, y, *, size, color=INK_COLOR, weight=400,
          max_width=None, line_spacing=1.27, anchor="start"):
    font = CJK_FONT if re.search(r"[\u2e80-\u9fff\uac00-\ud7af]",str(value)) else LATIN_FONT
    label = element(parent, "text", x=x, y=y, fill=color, font_family=font,
                    font_size=size, font_weight=weight, text_anchor=anchor)
    text_lines = wrap(str(value), max_width / size) if max_width else str(value).split("\n")
    for number, line_text in enumerate(text_lines):
        part = element(label, "tspan", x=x, dy=0 if number == 0 else round(size * line_spacing, 2))
        part.text = line_text
    return len(text_lines)


def normalize_nodes(plan, recorder):
    groups = plan.get("groups") or [{"id": "main", "label": ""}]
    group_map = {}
    if len(groups) > 12:
        raise ValueError("Split more than 12 compartments into separate panels")
    for group in groups:
        token = str(group["id"])
        if not ID.fullmatch(token) or token in group_map:
            raise ValueError(f"Invalid or duplicate group id {token!r}")
        group_map[token] = group
        if group.get("refs"):
            recorder.add("group-"+token, group["refs"])
    nodes = {}
    for node in plan["nodes"]:
        token = str(node["id"])
        if not ID.fullmatch(token) or token in nodes or not str(node["label"]).strip():
            raise ValueError(f"Invalid or duplicate node {token!r}")
        group = str(node.get("group", next(iter(group_map))))
        if group not in group_map:
            raise ValueError(f"Unknown compartment for {token}: {group}")
        nodes[token] = {**node, "id": token, "group": group}
        recorder.add("node-"+token, node.get("refs"), required=True)
    if not 1 <= len(nodes) <= 80:
        raise ValueError("Use 1–80 readable nodes per diagram")
    edges = []
    seen = set()
    for edge_no, raw in enumerate(plan.get("edges", []), 1):
        edge = dict(raw)
        token = str(edge.get("id", f"e{edge_no:03}"))
        kind = edge.get("kind", "flow")
        if token in seen or not ID.fullmatch(token) or kind not in EDGES:
            raise ValueError(f"Invalid/duplicate edge or unsupported relation: {token} / {kind}")
        a, b = edge["source"], edge["target"]
        if a not in nodes or b not in nodes:
            raise ValueError(f"Unknown endpoint for {token}: {a} → {b}")
        edge.update(id=token, kind=kind)
        if kind in {"inhibition", "activation", "modification", "transport"} and a == b:
            recorder.warnings.append(f"edge-{token}: verify self-interaction and direction")
        if edge.get("certainty") in {"uncertain", "hypothetical", "inferred"}:
            edge["label"] = (str(edge.get("label", "")).strip() + " [uncertain]").strip()
        recorder.add("edge-"+token, edge.get("refs"), required=True)
        seen.add(token)
        edges.append(edge)
    return group_map, nodes, edges


def ranked_columns(nodes, edges):
    incoming = {key: 0 for key in nodes}
    downstream = defaultdict(list)
    for edge in edges:
        a, b = edge["source"], edge["target"]
        if a != b and edge["kind"] not in {"binding", "interaction", "feedback"}:
            downstream[a].append(b)
            incoming[b] += 1
    rank = {key: 0 for key in nodes}
    pending = set(nodes)
    while pending:
        available = [key for key in nodes if key in pending and incoming[key] == 0]
        if not available:
            key = min(pending, key=lambda key: (incoming[key], list(nodes).index(key)))
            available = [key]
        for key in available:
            pending.remove(key)
            for related in downstream[key]:
                if related in pending:
                    incoming[related] -= 1
                    rank[related] = max(rank[related], rank[key] + 1)
    for key, node in nodes.items():
        if "column" in node:
            column = node["column"]
            if type(column) is not int or not 0 <= column <= 11:
                raise ValueError(f"{key}: column must be an integer in 0–11")
            rank[key] = column
    indexes = {rank: index for index, rank in enumerate(sorted(set(rank.values())))}
    return {key: indexes[value] for key, value in rank.items()}


def draw_link(floor, captions, edge, boxes, horizontal, index, parallel_offset=0):
    a, b = edge["source"], edge["target"]
    ax, ay, aw, ah = boxes[a]
    bx, by, bw, bh = boxes[b]
    ac = ay+ah/2 + max(-ah*.35,min(ah*.35,parallel_offset))
    bc = by+bh/2 + max(-bh*.35,min(bh*.35,parallel_offset))
    shape, color, dash, _ = EDGES[edge["kind"]]
    if edge.get("certainty") in {"uncertain", "hypothetical", "inferred"}:
        dash = "3 5"
    if a == b:
        stop = ax+aw*.72
        top = ay-17-(index%3)*5
        path = f"M{ax+aw*.35} {ay} Q{ax+aw*.25} {top-20} {ax+aw*.53} {top} Q{stop+30} {top-10} {stop} {ay-2}"
        lx, ly = ax+aw*.51, top-7
    elif bx > ax+10:
        start, end = ax+aw, bx-3
        bend = (start+end)/2 + (index%5-2)*8
        path = f"M{start} {ac} C{bend} {ac} {bend} {bc} {end} {bc}"
        lx, ly = (start+end)/2, (ac+bc)/2-9
    elif bx < ax-10:
        start, end = ax, bx+bw+3
        channel = min(ay, by)-15-(index%5)*6
        path = f"M{start} {ac} H{start-22} V{channel} H{end+18} V{bc} H{end}"
        lx, ly = (start+end)/2, channel-7
    else:
        start, end = ax+aw/2+14, bx+bw/2+14
        direction = 1 if ac < bc else -1
        yy = ay+ah if direction == 1 else ay
        zz = by-3 if direction == 1 else by+bh+3
        waypoint = max(ax+aw, bx+bw)+16+(index%5)*5
        path = f"M{start} {yy} C{waypoint} {yy} {waypoint} {zz} {end} {zz}"
        lx, ly = waypoint+12, (yy+zz)/2-6+parallel_offset
    mark = f"url(#{shape}-{color[1:]})" if shape else None
    group = element(floor, "g", id="edge-"+edge["id"], data_source="node-"+a,
                    data_target="node-"+b, data_relation=edge["kind"], data_directed=str(bool(shape)).lower())
    title = f"{a} → {b}: {edge['kind']}" if shape else f"{a} — {b}: {edge['kind']}"
    element(group, "title").text = title
    element(group, "path", d=path, fill="none", stroke=color, stroke_width=2.45,
            stroke_dasharray=dash, marker_end=mark, stroke_linejoin="round")
    if edge.get("label"):
        label = str(edge["label"])
        widest = max(label_units(line) for line in label.split("\n"))
        label_width = min(widest*12.5+11, 149)
        lx = min(max(lx, label_width/2+6), horizontal-label_width/2-6)
        count = len(wrap(label, (label_width-5)/12.0))
        element(captions, "rect", x=lx-label_width/2, y=ly-12, width=label_width,
                height=17+(count-1)*15, rx=4, fill=PAPER, opacity=.94)
        words(captions, label, lx, ly, size=12, color=color, weight=700,
              max_width=label_width-5, anchor="middle")


def graph(plan, mode, recorder):
    groups, nodes, edges = normalize_nodes(plan, recorder)
    rank = ranked_columns(nodes, edges)
    columns = max(rank.values()) + 1
    by_band = {key: defaultdict(list) for key in groups}
    for token, node in nodes.items():
        by_band[node["group"]][rank[token]].append(token)
    node_width = 208
    node_heights = {}
    for key, node in nodes.items():
        label_size = 19
        lines = wrap(str(node["label"]), (node_width-28)/label_size)
        detail = wrap(str(node.get("detail", "")), (node_width-28)/13) if node.get("detail") else []
        node_heights[key] = max(64, 18+len(lines)*24+len(detail)*17+(5 if detail else 0))
    max_width = max(900, (columns-1)*329 + node_width+150)
    if max_width > 5500:
        raise ValueError("The figure is too wide; separate the scientific story into panels")
    header_lines = len(wrap(str(plan["title"]), (max_width-100)/31))
    cursor = 78+max(0, header_lines-1)*40
    gap = 42
    bands = {}
    boxes = {}
    start_x = (max_width-((columns-1)*329+node_width))/2
    for group, row in by_band.items():
        label = str(groups[group].get("label", ""))
        inner = max((sum(node_heights[key]+gap for key in keys)-gap for keys in row.values()), default=0)
        height = max(108, inner+(72 if label else 54))
        bands[group] = (cursor, height)
        for column, keys in sorted(row.items()):
            used = sum(node_heights[key]+gap for key in keys)-gap
            start_y = cursor+(42 if label else 22)+(inner-used)/2
            for key in keys:
                boxes[key] = (start_x+column*329,start_y,node_width,node_heights[key])
                start_y += node_heights[key]+gap
        cursor += height+24
    relation_kinds = list(dict.fromkeys(edge["kind"] for edge in edges))
    legend_cols = max(1, int((max_width-96)//205))
    legend_height = max(0, (len(relation_kinds)+legend_cols-1)//legend_cols)*35
    height = cursor+legend_height+35
    svg = canvas(plan["title"], max_width, height, plan)
    bands_layer = layer(svg, "compartments", "Compartments and phases")
    for index, (key, (offset, band_height)) in enumerate(bands.items()):
        label = str(groups[key].get("label", ""))
        if label:
            element(bands_layer, "rect", id="group-"+key, x=33, y=offset,
                    width=max_width-66, height=band_height, rx=15, fill="#F7FAFC",
                    stroke="#CBDAE2", stroke_width=1.4)
            words(bands_layer, label, 50, offset+26, color=STROKE[index%len(STROKE)], size=17,
                  weight=700, max_width=max_width-100)
    paths = layer(svg, "relationships", "Relationships")
    captions = layer(svg, "relationship-labels", "Relationship labels")
    objects = layer(svg, "entities", "Entities and annotations")
    parallel_count = Counter((edge["source"],edge["target"]) for edge in edges)
    parallel_index = Counter()
    for index, edge in enumerate(edges):
        pair=(edge["source"],edge["target"])
        slot=parallel_index[pair]-(parallel_count[pair]-1)/2
        parallel_index[pair]+=1
        draw_link(paths, captions, edge, boxes, max_width, index,slot*17)
    group_keys = list(groups)
    for key, node in nodes.items():
        x,y,w,h = boxes[key]
        index = group_keys.index(node["group"])%len(FILL)
        item = element(objects, "g", id="node-"+key, data_group=node["group"],
                       data_kind=node.get("kind", "entity"))
        element(item, "rect", x=x, y=y, width=w, height=h, rx=11, fill=FILL[index],
                stroke=STROKE[index], stroke_width=1.8)
        element(item, "rect", x=x+1, y=y+8, width=4, height=h-16, rx=2, fill=STROKE[index])
        title_count = words(item, node["label"], x+13, y+26, size=19, weight=700, max_width=w-26)
        if node.get("detail"):
            words(item, node["detail"], x+13, y+32+title_count*24, size=13,
                  color=SUBTLE, max_width=w-26)
    annotation_layer = layer(svg, "figure-labels", "Title and legend")
    words(annotation_layer, plan["title"], 49, 49, size=31, weight=700, max_width=max_width-98)
    translations = plan.get("legend_labels", {})
    for index, kind in enumerate(relation_kinds):
        shape, color, dash, default = EDGES[kind]
        row, col = divmod(index, legend_cols)
        x, y = 53+col*205, cursor+7+row*35
        element(annotation_layer, "path", d=f"M{x} {y} h34", stroke=color, stroke_width=2.5,
                stroke_dasharray=dash, marker_end=f"url(#{shape}-{color[1:]})" if shape else None)
        words(annotation_layer, translations.get(kind, default), x+44, y+5, size=14, max_width=148)
    record = {
        "kind": mode, "node_count": len(nodes), "edge_count": len(edges),
        "layout": {k: {"column": rank[k], "compartment": n["group"], "bounds": list(boxes[k])}
                   for k,n in nodes.items()},
        "semantic_legend": {kind: translations.get(kind, EDGES[kind][3]) for kind in relation_kinds},
        "relations": [dict(id=e["id"], source=e["source"], target=e["target"],
                           kind=e["kind"], label=e.get("label"), certainty=e.get("certainty"))
                      for e in edges],
    }
    return svg, record


def asset_image(parent, path, x, y, width, height, identifier=None):
    if path.stat().st_size > 16_000_000:
        raise ValueError("Embed a cropped preview of the source figure at a useful resolution")
    mime = {".png":"image/png", ".jpg":"image/jpeg", ".jpeg":"image/jpeg"}.get(path.suffix.lower())
    if not mime:
        raise ValueError("Original source image must be PNG or JPEG")
    node = element(parent, "image", id=identifier, x=x, y=y, width=width, height=height,
                   preserveAspectRatio="xMidYMid meet")
    node.set(f"{{{XLINK}}}href", f"data:{mime};base64,"+base64.b64encode(path.read_bytes()).decode("ascii"))


def comparison_height(data, width):
    title_lines=len(wrap(data["label"],width/12)) if data.get("label") else 0
    rows=[]
    for item in data["values"]:
        display=f'{item.get("display",item["value"])} {data["unit"]}'
        count=max(len(wrap(item["label"],width*.55/12)),len(wrap(display,width*.38/12)))
        rows.append((20+15*count,display))
    return 15*title_lines+10+sum(height for height,_ in rows),title_lines,rows


def comparison_bars(parent, panel_id, data, x, y, width, recorder):
    bars = data["values"]
    if not 2 <= len(bars) <= 5 or not str(data.get("unit","")).strip():
        raise ValueError("Comparison graphic needs 2–5 original observations in a stated common unit")
    values = [numeric(item["value"],"comparison value") for item in bars]
    lo,hi=min(0,min(values)),max(0,max(values))
    span=hi-lo or 1
    normalized=lambda value: x + width*(value-lo)/span
    zero=normalized(0)
    total,title_lines,geometry=comparison_height(data,width)
    if title_lines:
        words(parent,data["label"],x,y+8,size=12,weight=700,max_width=width)
    line=y+15*title_lines+9
    for index,(item,value,(row_height,display)) in enumerate(zip(bars,values,geometry)):
        key=f"{panel_id}-comparison-{index+1}"
        recorder.add(key,item.get("refs"),required=True)
        group=element(parent,"g",id=key,data_value=item["value"],data_unit=data["unit"])
        words(group,item["label"],x,line,size=12,max_width=width*.55)
        words(group,display,x+width,line,size=12,weight=700,anchor="end",max_width=width*.38)
        bar_y=line+row_height-22
        element(group,"rect",x=x,y=bar_y,width=width,height=5,rx=2.5,fill="#D7E6EA")
        position=normalized(value)
        if value:
            element(group,"rect",x=min(zero,position),y=bar_y,width=abs(zero-position),
                    height=5,rx=2.5,fill=GOLD if value<0 else TEAL if index==0 else SLATE)
        else:
            element(group,"circle",cx=zero,cy=bar_y+2.5,r=2.5,fill=SLATE)
        if lo<0:
            element(group,"path",d=f"M{zero} {bar_y-3} v11",stroke=SUBTLE,stroke_width=1)
        line+=row_height
    return total


def step_layout(panel, width):
    steps=sequence(panel.get("steps"))
    if len(steps)>5:
        raise ValueError("Use at most five source-supported steps in one panel")
    return [(step, 20+15*len(wrap(step["label"],(width-88)/13))) for step in steps]


def abstract_dimensions(plan, body, card_width, gap, row_gap):
    def estimate(columns):
        width=columns*(card_width+gap)+52-gap
        top=88+max(0,len(wrap(plan["title"],(width-56)/32))-1)*41
        rows=[max(body[i:i+columns]) for i in range(0,len(body),columns)]
        footer=0
        if plan.get("takeaway"):
            footer=40+20*len(wrap(plan["takeaway"]["text"],(width-88)/17))
        height=top+sum(rows)+row_gap*(len(rows)-1)+footer+25
        return width,height,top,rows

    physical={axis:numeric(plan[axis+"_mm"],axis+"_mm") for axis in ("width","height")
              if axis+"_mm" in plan}
    if any(value<=0 for value in physical.values()):
        raise ValueError("Physical figure dimensions must be positive")
    if "columns" in plan:
        columns=plan["columns"]
        if type(columns) is not int or not 1<=columns<=len(body):
            raise ValueError("columns must be between 1 and the panel count")
    elif len(physical)==2:
        target=physical["width"]/physical["height"]
        def preference(count):
            w,h,*_=estimate(count)
            empty_slots=(-len(body))%count
            return abs(math.log(w/h/target))+.85*empty_slots/count
        columns=min(range(1,len(body)+1),key=preference)
    else:
        columns=len(body)
    width,height,top,rows=estimate(columns)
    outer_width,outer_height=width,height
    if len(physical)==2:
        target=physical["width"]/physical["height"]
        outer_width=max(width,math.ceil(height*target))
        outer_height=max(height,math.ceil(width/target))
    elif "width" in physical:
        physical["height"]=physical["width"]*height/width
    elif "height" in physical:
        physical["width"]=physical["height"]*width/height
    return columns,(width,height),(outer_width,outer_height),top,rows,physical


def abstract_boxes(panels, card_w):
    layouts = []
    body=[]
    for panel in panels:
        lines = len(wrap(panel["title"], (card_w-42)/22))
        evidence_lines = len(wrap(panel["claim"], (card_w-42)/17))
        statements = list(sequence(panel.get("statements")))
        detail = sum(len(wrap(str(item["text"]), (card_w-55)/15))*19+14 for item in statements)
        metric=panel.get("metric")
        metric_lines=len(wrap(metric["display"],(card_w-42)/30)) if metric else 0
        metric_space=(24+36*metric_lines+17*len(wrap(metric["context"],(card_w-42)/13))) if metric else 0
        image=panel.get("source_image")
        caption_lines=len(wrap(image["caption"],(card_w-42)/12)) if image and image.get("caption") else 0
        image_space=170+15*caption_lines if image else 0
        chart_space=comparison_height(panel["comparison"],card_w-42)[0] if panel.get("comparison") else 0
        steps=step_layout(panel,card_w)
        role=panel.get("role_label",panel.get("role",""))
        role_extra=max(0,len(wrap(role.upper(),(card_w-70)/13))-1)*17 if role else 0
        used=98+role_extra+lines*28+evidence_lines*22+detail+metric_space+image_space+chart_space+sum(n for _,n in steps)
        body.append(max(205,used))
        layouts.append((statements,metric_lines,metric_space,image_space,steps,role,role_extra))
    return body,layouts


def abstract_figure(plan, recorder, root):
    panels=plan["panels"]
    if not 2<=len(panels)<=5:
        raise ValueError("Choose 2–5 source-supported panels for one-page reading")
    gap,row_gap=38,46
    if "width_mm" in plan and "height_mm" in plan:
        counts=[plan["columns"]] if "columns" in plan else range(1,len(panels)+1)
        candidates=[]
        for card in (320,360,400,450,500,560):
            areas,details=abstract_boxes(panels,card)
            for count in counts:
                chosen=abstract_dimensions({**plan,"columns":count},areas,card,gap,row_gap)
                _,(iw,ih),(aw,ah),_,_,sizes=chosen
                scale=min(sizes["width"]/aw,sizes["height"]/ah)
                waste=1-(iw*ih)/(aw*ah)
                vacancies=((-len(panels))%count)/count
                fitness=math.log(scale)-.28*vacancies-.25*waste-.06*abs(math.log(card/320))
                candidates.append((fitness,card,areas,details,chosen))
        _,card_w,body,layouts,dimensions=max(candidates,key=lambda row:row[0])
    else:
        card_w=320
        body,layouts=abstract_boxes(panels,card_w)
        dimensions=abstract_dimensions(plan,body,card_w,gap,row_gap)
    ribbon=plan.get("composition")=="result-pair"
    if ribbon:
        roles=[p.get("role") for p in panels]
        if (len(roles)!=4 or roles[:3]!=["question","method","result"]
                or roles[-1] not in ("boundary","conclusion") or plan.get("columns",2)!=2
                or any(p.get("next_relation") for p in panels)):
            raise ValueError("Use question, method, result, boundary in the two-column result-pair composition without cross-row arrows")
        def paired(card):
            full=2*card+gap
            heights,items=abstract_boxes(panels,card)
            outer,expanded=abstract_boxes(panels,full)
            for i in [0,3]:
                heights[i]=157 if outer[i]==205 else outer[i]
                items[i]=expanded[i]
            w=full+52
            top=88+max(0,len(wrap(plan["title"],(w-56)/32))-1)*41
            rows=[heights[0],max(heights[1:3]),heights[3]]
            foot=40+20*len(wrap(plan["takeaway"]["text"],(w-88)/17)) if plan.get("takeaway") else 0
            h=top+sum(rows)+2*row_gap+foot+25
            physical={a:numeric(plan[a+"_mm"],a+"_mm") for a in ["width","height"] if a+"_mm" in plan}
            if len(physical)==1:
                physical.setdefault("width",physical.get("height",0)*w/h)
                physical.setdefault("height",physical["width"]*h/w)
            scale=min(physical["width"]/w,physical["height"]/h) if physical else 1
            size=(physical["width"]/scale,physical["height"]/scale) if physical else (w,h)
            return scale,card,heights,items,(2,(w,h),size,top,rows,physical)
        row_gap=22
        _,card_w,body,layouts,dimensions=max((paired(n) for n in [340,380,420,460,500,540,580]),key=lambda row:row[0])
    columns,(inner_w,inner_h),(width,height),top,row_heights,physical=dimensions
    offset_x=(width-inner_w)/2
    offset_y=(height-inner_h)/2
    canvas_plan={**plan,**{k+"_mm":v for k,v in physical.items()}}
    svg = canvas(plan["title"], width, height, canvas_plan)
    content = layer(svg, "panels", "Reading-order panels")
    links = layer(svg, "links", "Source-supported panel links")
    title = layer(svg, "title-and-scope", "Title and scope")
    words(title, plan["title"], offset_x+28, offset_y+51, size=32, weight=700, max_width=inner_w-56)
    panel_ids = set()
    records=[]
    positions=[]
    for index in range(len(panels)):
        row,col=divmod(index,columns)
        full_height=row_heights[row]
        short=panels[index].get("role") in {"question","boundary","conclusion"} and body[index]<.7*full_height
        positions.append((offset_x+26+col*(card_w+gap),offset_y+top+sum(row_heights[:row])+row*row_gap,
                          body[index] if short else full_height))
    narrow=card_w
    if ribbon:
        left=offset_x+26
        first=offset_y+top
        middle=first+row_heights[0]+row_gap
        positions=[(left,first,row_heights[0]),(left,middle,row_heights[1]),
                   (left+narrow+gap,middle,row_heights[1]),(left,middle+row_heights[1]+row_gap,row_heights[2])]
    for index,(panel, layout) in enumerate(zip(panels, layouts)):
        card_w=(narrow*2+gap) if ribbon and index in (0,3) else narrow
        token = str(panel.get("id", f"p{index+1}"))
        if token in panel_ids or not ID.fullmatch(token):
            raise ValueError("Panel ids must be stable and unique")
        panel_ids.add(token)
        panel_id = f"panel-{token}"
        recorder.add(panel_id, panel.get("refs"), required=True)
        x,y,card_h=positions[index]
        statements,metric_lines,metric_space,image_space,steps,role,role_extra=layout
        foreground = STROKE[index%len(STROKE)]
        current = element(content, "g", id=panel_id, data_role=panel.get("role", "evidence"))
        element(current, "rect", x=x, y=y, width=card_w, height=card_h, rx=13,
                fill=FILL[index%len(FILL)], stroke="#CCDAE5", stroke_width=1.2)
        words(current, f"{index+1:02}", x+card_w-20,y+30,size=13,color=foreground,anchor="end",weight=700)
        if role:
            words(current, role.upper(), x+20, y+30, size=13, color=foreground, weight=700, max_width=card_w-70)
        cursor = y+59+role_extra
        n = words(current, panel["title"], x+20, cursor, size=22, weight=700, max_width=card_w-42)
        cursor += n*28+7
        n = words(current, panel["claim"], x+20, cursor, size=17, color=SUBTLE, max_width=card_w-42)
        cursor += n*22+13
        info={"id":panel_id,"reading_order":index+1,"box":[x,y,card_w,card_h],"role":panel.get("role")}
        for step_index,(step,space) in enumerate(steps,1):
            key=f"{panel_id}-step-{step_index}"
            recorder.add(key,step.get("refs"),required=True)
            station=element(current,"g",id=key)
            element(station,"rect",x=x+19,y=cursor-9,width=card_w-38,height=space-8,rx=5,fill=PAPER)
            words(station,str(step_index),x+33,cursor+8,size=13,color=foreground,weight=700)
            words(station,step["label"],x+55,cursor+8,size=13,max_width=card_w-88)
            cursor+=space
        if panel.get("source_image"):
            image = panel["source_image"]
            path = confined(root, image["path"])
            image_id=panel_id+"-image"
            recorder.add(image_id, image.get("refs"), required=True)
            if path.suffix.lower()==".pdf":
                with TemporaryDirectory(prefix="zzu-abstract-asset-") as tmp:
                    cropped=Path(tmp)/"source-crop.png"
                    info["source_crop"]=crop_panel(path,int(image["page"]),image["box"],cropped,
                                                 int(image.get("dpi",220)))
                    asset_image(current,cropped,x+19,cursor-9,card_w-38,150,image_id)
            else:
                asset_image(current,path,x+19,cursor-9,card_w-38,150,image_id)
            info["source_asset"]=path.relative_to(root.resolve()).as_posix()
            if image.get("caption"):
                words(current,image["caption"],x+20,cursor+158,size=12,color=SUBTLE,max_width=card_w-42)
            cursor += image_space
        if panel.get("metric"):
            metric = panel["metric"]
            recorder.add(panel_id+"-metric", metric.get("refs"), required=True)
            measured=element(current,"g",id=panel_id+"-metric")
            if "calculation" in metric:
                info["calculation"]=metric["calculation"]
                measured.set("data-operation","first-minus-second")
            words(measured, metric["display"], x+20, cursor+10, size=30, color=foreground, weight=700,
                  max_width=card_w-42)
            words(measured, metric["context"], x+20, cursor+36*metric_lines, size=13, max_width=card_w-42,
                  color=SUBTLE)
            cursor += metric_space
        if panel.get("comparison"):
            cursor += comparison_bars(current,panel_id,panel["comparison"],x+20,cursor,
                                      card_w-42,recorder)
        for statement_index, item in enumerate(statements, 1):
            statement_id=f"{panel_id}-e{statement_index}"
            recorder.add(statement_id,item.get("refs"),required=True)
            statement=element(current,"g",id=statement_id)
            element(statement, "circle", cx=x+24, cy=cursor-4, r=3, fill=foreground)
            n = words(statement, item["text"], x+36, cursor, size=15, color=INK_COLOR,
                      max_width=card_w-54)
            cursor += n*19+14
        if index<len(panels)-1 and panel.get("next_relation"):
            link = panel["next_relation"]
            recorder.add(panel_id+"-next", link.get("refs"), required=True)
            kind = link.get("kind", "temporal")
            shape, color, dash, _ = EDGES[kind]
            nx,ny,_=positions[index+1]
            path=f"M{x+card_w+5} {y+123} H{nx-4}" if ny==y else (
                f"M{x+card_w/2} {y+card_h+4} V{ny-23} H{nx+card_w/2} V{ny-4}")
            element(links, "path", id=panel_id+"-next", d=path, fill="none", stroke=color,
                    stroke_width=2.4, stroke_dasharray=dash,
                    marker_end=f"url(#{shape}-{color[1:]})" if shape else None)
        info["remaining_vertical_space"]=round(y+card_h-cursor,2)
        records.append(info)
    takeaway=plan.get("takeaway")
    if takeaway:
        recorder.add("figure-takeaway",takeaway.get("refs"),required=True)
        info=element(title,"g",id="figure-takeaway")
        bottom=offset_y+top+sum(row_heights)+row_gap*(len(row_heights)-1)
        words(info,takeaway.get("label","Key conclusion"),offset_x+29,bottom+25,size=13,color=TEAL,weight=700)
        words(info,takeaway["text"],offset_x+29,bottom+49,size=17,weight=700,max_width=inner_w-88)
    metadata={"composition":plan.get("composition","grid"),"kind":"abstract","panel_count":len(panels),"panels":sorted(panel_ids),"columns":columns,
              "canvas":[width,height],"layout_boxes":records,"warnings":[]}
    if physical:
        smallest_pt=12*min(physical["width"]/width,physical["height"]/height)*(72/25.4)
        metadata["smallest_text_pt"]=round(smallest_pt,2)
        if smallest_pt<numeric(plan.get("min_text_pt",6),"min_text_pt"):
            metadata["warnings"].append("Figure text may be too small at the target size. Shorten the content, change the columns or check the permitted dimensions.")
    if any(row["remaining_vertical_space"]<0 for row in records):
        metadata["warnings"].append("Panel content may exceed its assigned height. Shorten the phrases and inspect the preview.")
    return svg, metadata


def checked_svg(path):
    data = path.read_bytes()
    if len(data)>30_000_000 or re.search(rb"<!DOCTYPE|<!ENTITY", data, re.I):
        raise ValueError("Only bounded, self-contained SVG is supported")
    svg = ET.fromstring(data)
    if svg.tag != f"{{{SVG}}}svg":
        raise ValueError("The starting asset must be SVG")
    def remote_resource(value):
        return any(not match.group(1).strip().strip("'\"").startswith(("#","data:image/"))
                   for match in re.finditer(r"url\(\s*([^)]+)\)",value,re.I))

    for item in svg.iter():
        local = item.tag.split("}")[-1]
        if local in {"script", "foreignObject", "iframe", "object"}:
            raise ValueError("Active content is unsupported in scientific SVG")
        if local=="style" and ("@import" in (item.text or "").lower() or remote_resource(item.text or "")):
            raise ValueError("External styles and resources are unsupported")
        for key, val in item.attrib.items():
            attr = key.split("}")[-1]
            if attr.startswith("on") or (attr == "href" and not val.startswith(("#", "data:image/"))):
                raise ValueError("SVG needs self-contained local assets")
            if remote_resource(val):
                raise ValueError("External SVG resource reference")
    return svg


def edit_svg(plan, recorder, root, scope=None):
    source = confined(root, plan["edit_source"])
    svg = checked_svg(source)
    by_id = {}
    for item in svg.iter():
        token = item.get("id")
        if token and token in by_id:
            raise ValueError(f"Duplicate SVG id {token}")
        if token:
            by_id[token] = item
    changes = []
    numeric_attrs = {
        "x","y","x1","x2","y1","y2","cx","cy","r","rx","ry","width","height",
        "stroke-width","font-size","opacity",
    }
    allowed = numeric_attrs|{"fill","stroke","stroke-dasharray","font-family","d","transform",
                             "marker-start","marker-end","visibility","text-anchor"}
    for edit in plan["edits"]:
        token = edit.get("id")
        if token:
            if token not in by_id:
                raise ValueError(f"Unknown element id {token}")
            target=by_id[token]
        elif edit.get("expect_text"):
            boundary=by_id.get(edit.get("within_id"),svg)
            if edit.get("within_id") and boundary is svg:
                raise ValueError("Unknown within_id for text lookup")
            matches=[n for n in boundary.iter()
                     if n.tag in {f"{{{SVG}}}text",f"{{{SVG}}}title",f"{{{SVG}}}desc"} and
                     "".join(n.itertext())==edit["expect_text"]]
            if len(matches)!=1:
                raise ValueError("Text lookup requires exactly one match; specify its element id or enclosing group")
            target=matches[0]
            token=target.get("id") or f"text:{edit['expect_text']}"
        else:
            raise ValueError("An exact original label or existing element id is required")
        if scope is not None:
            from scope_guard import permit
            permit(scope,svg,target,edit)
        if "replace_fragment" in edit:
            if "text" in edit or target.tag.split("}")[-1] not in {"text", "tspan", "title", "desc"}:
                raise ValueError("A fragment edit requires one real text node and one text operation")
            if edit.get("expect_text") != "".join(target.itertext()):
                raise ValueError("A fragment edit requires the exact original complete label")
            from svg_label_edit import fragment_edit
            before, after, fragments=fragment_edit(target, edit["replace_fragment"])
            changes.append({"id":token,"field":"text","before":before,"after":after,"text_slots_changed":fragments})
        if "text" in edit:
            if target.tag.split("}")[-1] not in {"text", "tspan", "title", "desc"}:
                raise ValueError("Text edit must target a text/tspan/title/desc id")
            before = "".join(target.itertext())
            if before != edit.get("expect_text", before):
                raise ValueError(f"Stale expected text for {token}: {before!r}")
            if len(target):
                fragments = list(target)
                replacements = str(edit["text"]).split("\n")
                if len(replacements)!=len(fragments) or any(item.tag!=f"{{{SVG}}}tspan" or len(item) for item in fragments):
                    raise ValueError("Supply one replacement line per flat tspan, or edit individual tspan ids")
                for item,line in zip(fragments,replacements):
                    item.text = line
            else:
                target.text = str(edit["text"])
            changes.append({"id":token,"field":"text","before":before,"after":edit["text"]})
        for name, value in edit.get("attributes", {}).items():
            if name not in allowed:
                raise ValueError(f"Unsupported edit attribute: {name}")
            value = str(value)
            if name in {"fill","stroke"} and not COLOR.fullmatch(value):
                raise ValueError("Use a simple SVG color for edits")
            if name == "d" and not re.fullmatch(r"[\s,.\-+\dAaCcEeHhLlMmQqSsTtVvZz]+", value):
                raise ValueError("Path geometry edit expects SVG commands")
            if name in numeric_attrs and not re.fullmatch(r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:mm|cm|px|in|pt|%)?",value):
                raise ValueError(f"Expected a numeric SVG length or scalar for {name}")
            if name=="transform" and not re.fullmatch(
                r"(?:\s*(?:matrix|translate|scale|rotate|skewX|skewY)\(\s*[\d.eE+\-,\s]+\)\s*)+",value
            ):
                raise ValueError("Unsupported SVG transform")
            if name.startswith("marker-") and value!="none":
                marker=re.fullmatch(r"url\(#([A-Za-z_][\w.-]*)\)",value)
                if not marker or marker[1] not in by_id or by_id[marker[1]].tag!=f"{{{SVG}}}marker":
                    raise ValueError("Choose an existing internal SVG marker id")
            before = target.get(name)
            target.set(name, value)
            changes.append({"id":token,"field":name,"before":before,"after":value})
        recorder.add("edit-"+token, edit.get("refs"), required=True)
    return svg, changes, {"source":source.relative_to(root.resolve()).as_posix(),
                          "source_sha256":digest(source),"retained_source_ids":len(by_id)}


def build(plan, root: Path, out: Path, mode):
    out.mkdir(parents=True, exist_ok=True)
    recorder = Evidence(root)
    if plan.get("title_refs"):
        recorder.add("figure-title", plan["title_refs"])
    if plan.get("edit_source"):
        scope={"allow":{}}
        svg, changes, metadata = edit_svg(plan,recorder,root,scope)
    else:
        svg, metadata = abstract_figure(plan, recorder, root) if mode=="abstract" else graph(plan, mode, recorder)
        changes = [{"action":"build source-linked vector layers","mode":mode}]
    source = out/"figure.svg"
    if plan.get("edit_source") and confined(root,plan["edit_source"]).resolve()==source.resolve():
        raise ValueError("Do not overwrite the original SVG")
    ET.ElementTree(svg).write(source, encoding="utf-8", xml_declaration=True)
    tree = checked_svg(source)
    if plan.get("edit_source"):
        from scope_guard import compare
        original=confined(root,plan["edit_source"])
        if original.resolve()==source.resolve():raise ValueError("Use separate input and output directories")
        metadata["scope_check"]=compare(checked_svg(original),tree,scope)
    ids = [p.get("id") for p in tree.iter() if p.get("id")]
    if len(ids)!=len(set(ids)):
        raise ValueError(f"Duplicate editable element id: {Counter(ids).most_common(1)[0][0]}")
    actual = {"editable_source":source.name,"output_files":[source.name]}
    checks = {"svg": {"valid": True, "elements_with_ids":len(ids),
                      "editable_text_items":sum(n.tag==f"{{{SVG}}}text" for n in tree.iter()),
                      "layer_count":sum(n.get(f"{{{INK}}}groupmode")=="layer" for n in tree.iter()),
                      "view_box":tree.get("viewBox"), "width":tree.get("width"),"height":tree.get("height")}}
    issues = list(metadata.get("warnings",()))
    try:
        pdf, png, report = vector_export(source, out, dpi=int(plan.get("dpi", 180)))
        actual.update(exports=[pdf.name,png.name],preview=png.name,
                      output_files=actual["output_files"]+[pdf.name,png.name])
        checks["rendered"] = report
    except (RuntimeError, OSError, ValueError, ImportError) as error:
        issues.append(f"Vector source saved. Export unavailable: {error}")
    save_json(out/"figure-map.json", metadata)
    report = recorder.record(out)
    return final_result(root,out,plan,{"figure":source.name,"figure_map":"figure-map.json",
                                      "description":plan.get("title","Edited source figure")},
                        actual,report,changes,checks,issues)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("--mode", choices=("schematic","pathway","apparatus","abstract"), required=True)
    parser.add_argument("--input-root", type=Path, default=INPUT_ROOT)
    parser.add_argument("--out", type=Path, default=OUTPUT_ROOT)
    options = parser.parse_args()
    try:
        result = build(read_json(options.plan),options.input_root,options.out,options.mode)
        print(json.dumps({"status":result["status"],"artifacts":result["artifacts"],
                          "uncertainties":result["uncertainties"]},ensure_ascii=False))
    except (KeyError, IndexError, TypeError, ValueError, RuntimeError, OSError) as error:
        print(f"Figure plan: {error}",file=sys.stderr)
        return 2
    return 0


if __name__=="__main__":
    raise SystemExit(main())

