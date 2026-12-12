"""Editable visual notation for explicitly typed entities in a biological diagram."""
from __future__ import annotations

from collections import Counter
from decimal import Decimal, InvalidOperation
import re

from common import wrap

# Names are accepted only when they appear in an explicit ontology field in the plan.
CLASSES = {
    "gene": ("Gene", "#395D86", "gene"),
    "rna": ("RNA", "#42686C", "rna"),
    "protein": ("Protein", "#34715F", "protein"),
    "complex": ("Molecular complex", "#775488", "complex"),
    "receptor": ("Receptor", "#684D85", "receptor"),
    "membrane-receptor": ("Membrane-spanning receptor", "#735189", "membrane"),
    "ligand": ("Ligand", "#A56634", "ligand"),
    "small-molecule": ("Small molecule", "#995A33", "small"),
    "phenotype": ("Phenotype or readout", "#76563A", "readout"),
    "cell": ("Cell type", "#536B63", "cell"),
}
ALIASES = {"m-rna": "rna", "mrna": "rna", "messenger-rna": "rna", "ncrna": "rna",
           "protein-complex": "complex", "molecular-complex": "complex", "transmembrane-receptor": "membrane-receptor",
           "metabolite": "small-molecule", "readout": "phenotype", "cell-type": "cell"}


def entity_kind(node):
    term = re.sub(r"[\s_]+", "-", str(node.get("kind", "")).strip().casefold())
    if term == "receptor" and node.get("topology") == "transmembrane":
        term = "membrane-receptor"
    term = ALIASES.get(term, term)
    return term if term in CLASSES else None


def kinds(nodes):
    return list(dict.fromkeys(k for node in nodes.values() if (k := entity_kind(node))))


def edges_with_separate_ports(edges, boxes):
    """Allocate each incident edge a place on its original side of the node."""
    slots = {}
    offsets = {}
    for edge in edges:
        a,b = edge["source"],edge["target"]
        if a == b:
            continue
        ax,ay,aw,ah = boxes[a]
        bx,by,bw,bh = boxes[b]
        if bx > ax+10:
            sides = ("right","left")
        elif bx < ax-10:
            sides = ("left","right")
        else:
            sides = ("bottom","top") if ay+ah/2 < by+bh/2 else ("top","bottom")
        for endpoint,node,other,side in (("source",a,b,sides[0]),("target",b,a,sides[1])):
            side=edge.get(endpoint+"_port",side)
            x,y,w,h=boxes[other]
            coordinate=y+h/2 if side in {"left","right"} else x+w/2
            slots.setdefault((node,side),[]).append((coordinate,edge["id"],endpoint))
    for (node,side),entries in slots.items():
        span=boxes[node][3 if side in {"left","right"} else 2]
        count=len(entries)
        gap=min(17.,span*.55/max(1,count-1))
        for i,(_,identity,endpoint) in enumerate(sorted(entries)):
            offsets.setdefault(identity,{})[endpoint]=round((i-(count-1)/2)*gap,3)
    return offsets


def glyph(make, parent, key, x, y, color, scale=1):
    """Add a vector symbol with an independent outline and editable pieces."""
    line = lambda x0,y0,x1,y1: make(parent, "line", x1=x+x0*scale, y1=y+y0*scale,
        x2=x+x1*scale, y2=y+y1*scale, stroke=color, stroke_width=1.5*scale, stroke_linecap="round")
    point = lambda u,v: f"{x+u*scale:g},{y+v*scale:g}"
    if key == "gene":
        for v in (-5, 2):
            line(-8,v,8,v)
        for u in (-6,0,6):
            line(u,-5,u,2)
    elif key == "rna":
        points = " ".join(point(u,v) for u,v in [(-9,3),(-6,-3),(-3,-5),(0,3),(3,4),(5,-3),(9,-1)])
        make(parent,"polyline",points=points,fill="none",stroke=color,stroke_width=1.8*scale,stroke_linecap="round",
             stroke_linejoin="round")
    elif key in {"protein", "complex"}:
        coords=[(0,0,7)] if key=="protein" else [(-4.8,2.4,4.5),(4.8,2.4,4.5),(0,-3.5,4.5)]
        for u,v,r in coords:
            make(parent,"circle",cx=x+u*scale,cy=y+v*scale,r=r*scale,fill="#FFFFFF",
                 stroke=color,stroke_width=1.55*scale)
    elif key in {"receptor", "membrane"}:
        if key == "membrane":
            line(-9,-3,9,-3)
            line(-9,3,9,3)
        make(parent,"polyline",points=" ".join(point(u,v) for u,v in [(-5,-7),(0,-2),(5,-7)]),
             fill="none",stroke=color,stroke_width=2.2*scale,stroke_linecap="round")
        line(0,-2,0,8)
    elif key in {"ligand", "small"}:
        coords = [(0,-7),(7,0),(0,7),(-7,0)] if key=="ligand" else [
            (-7,-3.8),(0,-7),(7,-3.8),(7,3.8),(0,7),(-7,3.8)]
        make(parent,"polygon",points=" ".join(point(u,v) for u,v in coords),fill="#FFFFFF",
             stroke=color,stroke_width=1.65*scale)
    elif key == "cell":
        make(parent,"ellipse",cx=x,cy=y,rx=8*scale,ry=6*scale,fill="#FFFFFF",stroke=color,stroke_width=1.65*scale)
        make(parent,"circle",cx=x+1.3*scale,cy=y,r=2.5*scale,fill=color)
    else:
        line(-9,5,-9,-5)
        line(-9,5,9,5)
        for u,v in [(-5,1),(0,-1),(5,-4)]:
            line(u,5,u,v)


def measurement_line(measurement):
    raw = measurement["value"]
    d = Decimal(str(raw))
    signed = format(d, "f") if -5 <= d.adjusted() < 7 else format(d, "g")
    return f'{signed} {measurement["unit"]} · {measurement["context"]}'


def text_details(node):
    other = str(node.get("detail", "")).strip()
    if node.get("measurement"):
        lines = [part for part in [other, measurement_line(node["measurement"])] if part]
        return "\n".join(lines)
    return other


def node_height(node, width):
    left = 37 if entity_kind(node) else 13
    line_width = width-left-13
    detail = text_details(node)
    labels = wrap(node["label"], line_width / 19)
    details = wrap(detail, line_width / 13) if detail else []
    return max(64, 21 + len(labels)*24 + len(details)*17 + (5 if details else 0))


def render_node(make, words, item, node, box, fill, stroke, subtle, locale):
    x,y,w,h = box
    typ = entity_kind(node)
    if typ is None and not node.get("measurement"):
        return False
    title, accent, symbol = CLASSES[typ] if typ else ("", stroke, None)
    if typ:
        item.set("data-entity-type", typ)
    make(item,"rect",x=x,y=y,width=w,height=h,rx=10,fill=fill,
         stroke=accent if typ else stroke,stroke_width=1.7)
    left=37 if typ else 13
    if typ:
        box_color = make(item,"rect",x=x+9,y=y+12,width=21,height=22,rx=5,fill="#FFFFFF",
                         stroke=accent,stroke_width=.75)
        box_color.set("aria-hidden","true")
        symbol_group = make(item,"g",data_symbol=symbol)
        glyph(make,symbol_group,symbol,x+19.5,y+23,accent,.88)
        make(symbol_group,"title").text = locale.get(typ, title)
    count=words(item,node["label"],x+left,y+26,size=19,weight=700,max_width=w-left-13)
    detail=text_details(node)
    if detail:
        words(item,detail,x+left,y+32+count*24,size=13,color=subtle,max_width=w-left-13)
    if node.get("measurement"):
        m = node["measurement"]
        item.set("data-measurement", str(m["value"]))
        item.set("data-unit", m["unit"])
        item.set("data-measurement-context", m["context"])
    return True


def type_legend(make, words, parent, types, cursor, columns, locale):
    for i,key in enumerate(types):
        label,color,shape=CLASSES[key]
        row,column=divmod(i,columns)
        x,y = 53 + 205*column, cursor + 18 + row*36
        item=make(parent,"g",id="entity-legend-"+key,data_entity_type=key)
        glyph(make,item,shape,x+11,y,color,.98)
        words(item,locale.get(key,label),x+29,y+4,size=13,max_width=165)
    return {typ: locale.get(typ,CLASSES[typ][0]) for typ in types}


def explicit_measurements(plan, root, bind_cell):
    """Bind the shown number directly to a selected input cell, with no calculation or imputation."""
    specs = plan.get("pathway_measurements") or {}
    if not isinstance(specs, dict):
        raise ValueError("Pathway measurements must be an object keyed by real node IDs")
    ids=Counter(str(node["id"]) for node in plan.get("nodes", []))
    cache={}
    for node in plan.get("nodes", []):
        current_id=str(node["id"])
        if current_id not in specs:
            continue
        spec=specs[current_id]
        if not isinstance(spec,dict) or not all(isinstance(spec.get(key),str) and spec[key].strip() for key in ("unit","context")):
            raise ValueError(f"Measurement at {current_id} needs source units and context")
        raw,ref=bind_cell(spec["source_cell"],root,cache)
        try:
            val=Decimal(str(raw).strip().replace("−","-"))
            expected=Decimal(str(spec["expected"]).strip().replace("−","-")) if "expected" in spec else val
        except InvalidOperation as error:
            raise ValueError(f"Non-numeric measurement at {current_id}") from error
        if not val.is_finite():
            raise ValueError(f"Nonfinite measurement at {current_id}")
        if expected!=val:
            raise ValueError(f"Source value disagrees with the expected measurement for {current_id}")
        node["measurement"]={"value":str(val), "unit":spec["unit"], "context":spec["context"],"ref":ref}
    missing = sorted(key for key in specs if ids[key] != 1)
    if missing:
        raise ValueError(f"Measurements need a unique existing entity for {missing}")
