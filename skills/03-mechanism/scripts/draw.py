"""Build an editable, source-linked scientific figure or modify an existing SVG."""
from __future__ import annotations

import argparse
import base64
from collections import Counter, defaultdict
from functools import lru_cache
from heapq import heappop, heappush
import json
from pathlib import Path
import re
import sys
import xml.etree.ElementTree as ET

from common import (INPUT_ROOT, OUTPUT_ROOT, Evidence, confined, digest, final_result, label_units,
                    numeric, read_json, save_json, sequence, wrap)
from exports import vector_export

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
    styles = {(shape, color) for shape, color, *_ in EDGES.values() if shape}
    if plan.get("_typed_pathway"):
        styles.add(("open","#4E586B"))
    for shape, color in sorted(styles):
        mark = element(defs, "marker", id=f"{shape}-{color[1:]}", markerWidth=12,
                       markerHeight=12, refX=10, refY=6, orient="auto",
                       markerUnits="userSpaceOnUse", viewBox="0 0 12 12")
        if shape == "arrow":
            element(mark, "path", d="M1 1 L11 6 L1 11 Z", fill=color)
        elif shape == "open":
            element(mark,"path",d="M2 1 L10 6 L2 11",fill="none",stroke=color,stroke_width=1.8,stroke_linejoin="round")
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


def cuts_box(a,b,box,padding=0):
    """Return whether a line segment enters the open interior of a box."""
    x,y,w,h=box
    low,high=0.,1.
    for start,stop,left,right in ((a[0],b[0],x-padding,x+w+padding),(a[1],b[1],y-padding,y+h+padding)):
        speed=stop-start
        if not speed:
            if not left<start<right:
                return False
            continue
        u,v=sorted(((left-start)/speed,(right-start)/speed))
        low,high=max(low,u),min(high,v)
        if low>=high:
            return False
    return True


def cubic_trace(a,b,c,d):
    return [tuple((1-t)**3*a[axis]+3*(1-t)**2*t*b[axis]+3*(1-t)*t*t*c[axis]+t**3*d[axis]
                  for axis in (0,1)) for t in (i/32 for i in range(33))]


def clear_route(source, target, boxes, first_side, second_side, shift, target_shift=None):
    end_shift=shift if target_shift is None else target_shift
    margin=11
    def port(box,side,distance,shift):
        x,y,w,h=box
        xx=x+w/2+max(-w*.3,min(w*.3,shift))
        yy=y+h/2+max(-h*.3,min(h*.3,shift))
        return {"left":(x-distance,yy),"right":(x+w+distance,yy),
                "top":(xx,y-distance),"bottom":(xx,y+h+distance)}[side]
    start,end=port(boxes[source],first_side,margin,shift),port(boxes[target],second_side,margin,end_shift)
    x_path=sorted({start[0],end[0]}|{p for x,_,w,_ in boxes.values() for p in (x-margin,x+w+margin)})
    y_path=sorted({start[1],end[1]}|{p for _,y,_,h in boxes.values() for p in (y-margin,y+h+margin)})
    start_index=(x_path.index(start[0]),y_path.index(start[1]),0)
    final_index=(x_path.index(end[0]),y_path.index(end[1]))

    @lru_cache(maxsize=None)
    def neighbors(i,j):
        origin=x_path[i],y_path[j]
        choices=[]
        for di,dj,direction in ((1,0,1),(-1,0,1),(0,1,2),(0,-1,2)):
            x,y=i+di,j+dj
            if 0<=x<len(x_path) and 0<=y<len(y_path):
                waypoint=x_path[x],y_path[y]
                if not any(cuts_box(origin,waypoint,box,margin) for box in boxes.values()):
                    choices.append(((x,y,direction),abs(waypoint[0]-origin[0])+abs(waypoint[1]-origin[1])))
        return choices

    queue=[(0.,start_index)]
    distances={start_index:0.}
    parents={}
    while queue:
        distance,point=heappop(queue)
        if distance!=distances[point]:
            continue
        if point[:2]==final_index:
            break
        for goal,length in neighbors(*point[:2]):
            score=distance+length+(26 if point[2] and point[2]!=goal[2] else 0)
            if score<distances.get(goal,float("inf")):
                distances[goal]=score
                parents[goal]=point
                heappush(queue,(score,goal))
    else:
        return None
    route=[port(boxes[target],second_side,3,end_shift)]
    while point!=start_index:
        route.append((x_path[point[0]],y_path[point[1]]))
        point=parents[point]
    route.extend((start,port(boxes[source],first_side,1,shift)))
    route.reverse()
    trimmed=[]
    for p in route:
        if len(trimmed)>1 and any(trimmed[-2][k]==trimmed[-1][k]==p[k] for k in (0,1)):
            trimmed[-1]=p
        elif not trimmed or p!=trimmed[-1]:
            trimmed.append(p)
    return trimmed


def draw_link(floor, captions, edge, boxes, horizontal, index, parallel_offset=0, offsets=None):
    a, b = edge["source"], edge["target"]
    ax, ay, aw, ah = boxes[a]
    bx, by, bw, bh = boxes[b]
    s_offset = offsets.get("source",0) if offsets is not None else parallel_offset
    t_offset = offsets.get("target",0) if offsets is not None else parallel_offset
    ac = ay+ah/2 + max(-ah*.35,min(ah*.35,s_offset))
    bc = by+bh/2 + max(-bh*.35,min(bh*.35,t_offset))
    shape, color, dash, _ = pathway_style(edge["kind"],offsets is not None)
    if edge.get("certainty") in {"uncertain", "hypothetical", "inferred"}:
        dash = "3 5"
    samples=[]
    sides=("right","left")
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
        samples=cubic_trace((start,ac),(bend,ac),(bend,bc),(end,bc))
    elif bx < ax-10:
        start, end = ax, bx+bw+3
        channel = min(ay, by)-15-(index%5)*6
        path = f"M{start} {ac} H{start-22} V{channel} H{end+18} V{bc} H{end}"
        lx, ly = (start+end)/2, channel-7
        samples=[(start,ac),(start-22,ac),(start-22,channel),(end+18,channel),(end+18,bc),(end,bc)]
        sides=("left","right")
    else:
        start, end = (ax+aw/2+14,bx+bw/2+14) if offsets is None else (ax+aw/2+s_offset,bx+bw/2+t_offset)
        direction = 1 if ac < bc else -1
        yy = ay+ah if direction == 1 else ay
        zz = by-3 if direction == 1 else by+bh+3
        waypoint = max(ax+aw, bx+bw)+16+(index%5)*5
        if offsets is not None and not edge.get("source_port") and not edge.get("target_port"):
            # Avoid signaling direction by a lateral detour at vertically aligned transfers.
            waypoint=(start+end)/2
        path = f"M{start} {yy} C{waypoint} {yy} {waypoint} {zz} {end} {zz}"
        lx, ly = waypoint+12, (yy+zz)/2-6+parallel_offset
        if offsets is not None:
            lx=(start+end)/2+88
            ly=(yy+zz)/2+1
        samples=cubic_trace((start,yy),(waypoint,yy),(waypoint,zz),(end,zz))
        sides=("bottom","top") if direction==1 else ("top","bottom")
    source_port=edge.get("source_port",sides[0])
    target_port=edge.get("target_port",sides[1])
    if any(port not in {"top","right","bottom","left"} for port in (source_port,target_port)):
        raise ValueError("Connection ports are top, right, bottom or left")
    obstacles=[box for name,box in boxes.items() if name not in (a,b)]
    blocked=any(cuts_box(u,v,box,4) for u,v in zip(samples,samples[1:]) for box in obstacles)
    routing="direct"
    if a!=b and (blocked or "source_port" in edge or "target_port" in edge):
        waypoints=clear_route(a,b,boxes,source_port,target_port,s_offset,t_offset)
        if waypoints:
            path=" ".join(f"{op}{x} {y}" for op,(x,y) in zip(["M"]+["L"]*(len(waypoints)-1),waypoints))
            lines=[(u,v) for u,v in zip(waypoints,waypoints[1:]) if u[1]==v[1]]
            if lines:
                u,v=max(lines,key=lambda line:abs(line[1][0]-line[0][0]))
                lx,ly=(u[0]+v[0])/2,u[1]-8
            routing="clearance_route"
        else:
            routing="requires_review"
    mark = f"url(#{shape}-{color[1:]})" if shape else None
    group = element(floor, "g", id="edge-"+edge["id"], data_source="node-"+a,
                    data_target="node-"+b, data_relation=edge["kind"], data_directed=str(bool(shape)).lower(),
                    data_routing=routing)
    title = f"{a} → {b}: {edge['kind']}" if shape else f"{a} — {b}: {edge['kind']}"
    if offsets is not None:
        group.set("data-source-offset",str(s_offset))
        group.set("data-target-offset",str(t_offset))
    element(group, "title").text = title
    element(group, "path", d=path, fill="none", stroke=color, stroke_width=2.45,
            stroke_dasharray=dash, marker_end=mark, stroke_linejoin="round")
    if edge.get("label"):
        label = str(edge["label"])
        widest = max(label_units(line) for line in label.split("\n"))
        label_width = min(widest*12.5+11, 114 if ax!=bx else 149)
        lx = min(max(lx, label_width/2+6), horizontal-label_width/2-6)
        if offsets is not None and a!=b and bx>ax+10 and routing=="direct":
            label_width=min(label_width,bx-(ax+aw)-18)
        count = len(wrap(label, (label_width-5)/12.0))
        if offsets is not None and a!=b and bx>ax+10 and routing=="direct":
            ly=min(ly,(ac+bc)/2-11-(count-1)*15)
        captions=element(captions,"g",id="caption-"+edge["id"])
        element(captions, "rect", x=lx-label_width/2, y=ly-12, width=label_width,
                height=17+(count-1)*15, rx=4, fill=PAPER, opacity=.94)
        words(captions, label, lx, ly, size=12, color=color, weight=700,
              max_width=label_width-5, anchor="middle")
    return routing


def pathway_style(kind, typed):
    if typed and kind=="flow":
        return ("open","#4E586B",None,"Sequence or material flow")
    return EDGES[kind]


def graph(plan, mode, recorder):
    groups, nodes, edges = normalize_nodes(plan, recorder)
    rank = ranked_columns(nodes, edges)
    # Align copies connected by an explicit compartment transfer when the column
    # is unoccupied. Preserve explicit columns, lateral order and in-band steps.
    if (plan.get("align_transport", True) and not plan.get("preserve_order")
            and not any("column" in n for n in nodes.values())):
        for boundary in sorted(set(rank.values())):
            left=[e for e in edges if rank[e["source"]]==boundary and rank[e["target"]]==boundary+1]
            if not left or not all(e["kind"]=="transport" for e in left):
                continue
            groups_left={nodes[k]["group"] for k in nodes if rank[k]==boundary}
            groups_right={nodes[k]["group"] for k in nodes if rank[k]==boundary+1}
            if groups_left.isdisjoint(groups_right):
                for k in rank:
                    if rank[k]>boundary:
                        rank[k]-=1
    columns = max(rank.values()) + 1
    by_band = {key: defaultdict(list) for key in groups}
    for token, node in nodes.items():
        by_band[node["group"]][rank[token]].append(token)
    from graph_order import reduce_crossings
    layout_diagnostics=reduce_crossings(by_band,rank,edges,preserve=bool(plan.get("preserve_order")),
                                        pinned=[k for k,n in nodes.items() if n.get("lock_order")])
    node_width = 208
    notation = mode=="pathway" and plan.get("entity_notation",True)
    labels = plan.get("entity_legend_labels") or {}
    if notation:
        from pathway_notation import edges_with_separate_ports, entity_kind, kinds, node_height, render_node, type_legend
        typed = kinds(nodes)
    else:
        typed = []
    node_heights = {}
    for key, node in nodes.items():
        label_size = 19
        lines = wrap(str(node["label"]), (node_width-28)/label_size)
        detail = wrap(str(node.get("detail", "")), (node_width-28)/13) if node.get("detail") else []
        node_heights[key] = max(64, 18+len(lines)*24+len(detail)*17+(5 if detail else 0))
        if notation and (entity_kind(node) or node.get("measurement")):
            node_heights[key] = node_height(node, node_width)

    max_width = max(900, (columns-1)*329 + node_width+150)
    if max_width > 5500:
        raise ValueError("The figure is too wide; separate the scientific story into panels")
    header_lines = len(wrap(str(plan["title"]), (max_width-100)/31))
    cursor = 78+max(0, header_lines-1)*40
    gap = 70 if typed else 42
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
    type_height = (len(typed)+legend_cols-1)//legend_cols*36
    height = cursor+legend_height+type_height+35
    svg = canvas(plan["title"], max_width, height, {**plan,"_typed_pathway":notation})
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
    edge_routes={}
    attachment_offsets=edges_with_separate_ports(edges,boxes) if notation else {}
    for index, edge in enumerate(edges):
        pair=(edge["source"],edge["target"])
        slot=parallel_index[pair]-(parallel_count[pair]-1)/2
        parallel_index[pair]+=1
        offsets=attachment_offsets.get(edge["id"],{}) if notation else None
        route=draw_link(paths,captions,edge,boxes,max_width,index,slot*17,offsets)
        edge_routes[edge["id"]]=route
        if route=="requires_review":
            recorder.warnings.append(f"edge-{edge['id']}: no clear route found at this layout")
    group_keys = list(groups)
    for key, node in nodes.items():
        x,y,w,h = boxes[key]
        index = group_keys.index(node["group"])%len(FILL)
        item = element(objects, "g", id="node-"+key, data_group=node["group"],
                       data_kind=node.get("kind", "entity"))
        if notation and render_node(element,words,item,node,(x,y,w,h),FILL[index],STROKE[index],SUBTLE,labels):
            if node.get("measurement"):
                recorder.add("node-"+key+"-measurement",node["measurement"].get("ref"),required=True)
            continue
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
        shape, color, dash, default = pathway_style(kind,notation)
        row, col = divmod(index, legend_cols)
        x, y = 53+col*205, cursor+7+row*35
        element(annotation_layer, "path", d=f"M{x} {y} h34", stroke=color, stroke_width=2.5,
                stroke_dasharray=dash, marker_end=f"url(#{shape}-{color[1:]})" if shape else None)
        words(annotation_layer, translations.get(kind, default), x+44, y+5, size=14, max_width=148)
    entity_legend = type_legend(element,words,annotation_layer,typed,cursor+legend_height,legend_cols,labels) if typed else {}
    record = {
        "kind": mode, "node_count": len(nodes), "edge_count": len(edges),
        "automatic_order":layout_diagnostics,
        "layout": {k: {"column": rank[k], "compartment": n["group"], "bounds": list(boxes[k])}
                   for k,n in nodes.items()},
        "semantic_legend": {kind: translations.get(kind, pathway_style(kind,notation)[3]) for kind in relation_kinds},
        "relations": [dict(id=e["id"], source=e["source"], target=e["target"],
                           kind=e["kind"], label=e.get("label"),certainty=e.get("certainty"),
                           routing=edge_routes[e["id"]],source_port=e.get("source_port"),target_port=e.get("target_port"))
                      for e in edges],
    }
    if typed or notation and any(node.get("measurement") for node in nodes.values()):
        record["entity_encoding"] = {k: entity_kind(node) for k,node in nodes.items() if entity_kind(node)}
        record["entity_legend"] = entity_legend
        record["attachment_offsets"] = attachment_offsets
        record["measurements"] = {k: n["measurement"] for k,n in nodes.items() if n.get("measurement")}
    return svg, record


def asset_image(parent, path, x, y, width, height):
    if path.stat().st_size > 16_000_000:
        raise ValueError("Embed a cropped preview of the source figure at a useful resolution")
    mime = {".png":"image/png", ".jpg":"image/jpeg", ".jpeg":"image/jpeg"}.get(path.suffix.lower())
    if not mime:
        raise ValueError("Original source image must be PNG or JPEG")
    node = element(parent, "image", x=x, y=y, width=width, height=height,
                   preserveAspectRatio="xMidYMid meet")
    node.set(f"{{{XLINK}}}href", f"data:{mime};base64,"+base64.b64encode(path.read_bytes()).decode("ascii"))


def comparison_bars(parent, panel_id, data, x, y, width, recorder):
    bars = data["values"]
    if not 2 <= len(bars) <= 5 or not str(data.get("unit","")).strip():
        raise ValueError("Comparison graphic needs 2–5 original observations in a stated common unit")
    values = [numeric(item["value"],"comparison value") for item in bars]
    if min(values)<0 or max(values)<=0:
        raise ValueError("Mini comparison bars require a meaningful common zero and positive span")
    if data.get("label"):
        words(parent,data["label"],x,y+7,size=12,weight=700,max_width=width)
    for index,(item,value) in enumerate(zip(bars,values)):
        key=f"{panel_id}-comparison-{index+1}"
        recorder.add(key,item.get("refs"),required=True)
        line=y+30+index*31
        group=element(parent,"g",id=key,data_value=item["value"],data_unit=data["unit"])
        words(group,item["label"],x,line,size=12,max_width=width*.55)
        display=str(item.get("display",item["value"]))+" "+str(data["unit"])
        words(group,display,x+width,line,size=12,weight=700,anchor="end",max_width=width*.38)
        element(group,"rect",x=x,y=line+5,width=width,height=5,rx=2.5,fill="#D7E6EA")
        if value>0:
            element(group,"rect",x=x,y=line+5,width=round(width*value/max(values),3),
                    height=5,rx=2.5,fill=TEAL if index==0 else SLATE)
    return 44+len(bars)*31


def abstract_figure(plan, recorder, root):
    panels = plan["panels"]
    if not 2 <= len(panels) <= 5:
        raise ValueError("Choose 2–5 source-supported panels for one-page reading")
    card_w = 309
    gap = 38
    width = len(panels)*(card_w+gap)+52-gap
    height = 363
    title_lines = len(wrap(plan["title"], (width-82)/32))
    content_y = 88+max(0,title_lines-1)*40
    layouts = []
    for index, panel in enumerate(panels):
        lines = len(wrap(panel["title"], (card_w-42)/22))
        evidence_lines = len(wrap(panel["claim"], (card_w-42)/17))
        statements = list(sequence(panel.get("statements")))
        detail = sum(len(wrap(str(item["text"]), (card_w-55)/15))*19+14 for item in statements)
        metric_space = 75 if panel.get("metric") else 0
        image_space = 172 if panel.get("source_image") else 0
        chart_space = 44+31*len(panel["comparison"]["values"]) if panel.get("comparison") else 0
        used = 74+lines*28+evidence_lines*22+detail+metric_space+image_space+chart_space
        height = max(height, content_y+used+43)
        layouts.append((lines, evidence_lines, statements))
    svg = canvas(plan["title"], width, height, plan)
    content = layer(svg, "panels", "Reading-order panels")
    links = layer(svg, "links", "Source-supported panel links")
    title = layer(svg, "title-and-scope", "Title and scope")
    words(title, plan["title"], 28, 51, size=32, weight=700, max_width=width-75)
    panel_ids = set()
    for index,(panel, layout) in enumerate(zip(panels, layouts)):
        token = str(panel.get("id", f"p{index+1}"))
        if token in panel_ids or not ID.fullmatch(token):
            raise ValueError("Panel ids must be stable and unique")
        panel_ids.add(token)
        panel_id = f"panel-{token}"
        recorder.add(panel_id, panel.get("refs"), required=True)
        x = 26+index*(card_w+gap)
        y = content_y
        _, _, statements = layout
        foreground = STROKE[index%len(STROKE)]
        current = element(content, "g", id=panel_id, data_role=panel.get("role", "evidence"))
        element(current, "rect", x=x, y=y, width=card_w, height=height-content_y-31, rx=17,
                fill=FILL[index%len(FILL)], stroke="#CCDAE5", stroke_width=1.2)
        if panel.get("role_label") or panel.get("role"):
            words(current, panel.get("role_label", panel.get("role", "")).upper(), x+20, y+30,
                  size=13, color=foreground, weight=700, max_width=card_w-42)
        cursor = y+59
        n = words(current, panel["title"], x+20, cursor, size=22, weight=700, max_width=card_w-42)
        cursor += n*28+7
        n = words(current, panel["claim"], x+20, cursor, size=17, color=SUBTLE, max_width=card_w-42)
        cursor += n*22+13
        if panel.get("source_image"):
            image = panel["source_image"]
            path = confined(root, image["path"])
            recorder.add(panel_id+"-image", image.get("refs"), required=True)
            asset_image(current, path, x+19, cursor-9, card_w-38, 150)
            cursor += 169
        if panel.get("metric"):
            metric = panel["metric"]
            recorder.add(panel_id+"-metric", metric.get("refs"), required=True)
            words(current, metric["display"], x+20, cursor+10, size=30, color=foreground, weight=700,
                  max_width=card_w-42)
            words(current, metric["context"], x+20, cursor+36, size=13, max_width=card_w-42,
                  color=SUBTLE)
            cursor += 75
        if panel.get("comparison"):
            cursor += comparison_bars(current,panel_id,panel["comparison"],x+20,cursor,
                                      card_w-42,recorder)
        for statement_index, item in enumerate(statements, 1):
            recorder.add(f"{panel_id}-e{statement_index}", item.get("refs"), required=True)
            element(current, "circle", cx=x+24, cy=cursor-4, r=3, fill=foreground)
            n = words(current, item["text"], x+36, cursor, size=15, color=INK_COLOR,
                      max_width=card_w-54)
            cursor += n*19+14
        if index<len(panels)-1 and panel.get("next_relation"):
            link = panel["next_relation"]
            recorder.add(panel_id+"-next", link.get("refs"), required=True)
            kind = link.get("kind", "temporal")
            shape, color, dash, _ = EDGES[kind]
            element(links, "path", d=f"M{x+card_w+5} {y+137} h27", fill="none", stroke=color,
                    stroke_width=2.4, stroke_dasharray=dash,
                    marker_end=f"url(#{shape}-{color[1:]})" if shape else None)
    return svg, {"kind":"abstract","panel_count":len(panels),"panels":sorted(panel_ids)}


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
    issues = []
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

