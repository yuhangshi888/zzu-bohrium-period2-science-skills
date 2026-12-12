"""Bind SVG point glyphs by checking them against the renderer's axis transform."""
from pathlib import Path
from math import hypot, isfinite
import json
import xml.etree.ElementTree as ET

def explain(entry):
    groups=entry["groups"]
    pairs=[(g["label"],g.get("error_kind")) for g in groups
           if any("error_low" in p["values"] for p in g["points"])]
    if not pairs:
        return ""
    if any(not str(kind or "").strip() for _,kind in pairs):
        raise ValueError("Identify error meaning from the source, or explicitly label it unspecified")
    language=entry["options"].get("error_prefix") or "Error bars"
    text=(pairs[0][1] if len(groups)==len(pairs) and len({p[1] for p in pairs})==1
          else " · ".join(f"{name} ({err})" for name,err in pairs))
    return f"{language}  ·  {text}"

def positions(axes,panels):
    out={}
    for ax,entry in zip(axes,panels):
        if entry["kind"] not in ("line","scatter"):continue
        h=ax.figure.bbox.height
        scale=72.0/ax.figure.dpi
        labels=list(dict.fromkeys(p["values"]["x"] for g in entry["groups"] for p in g["points"]))
        for g in entry["groups"]:
            for p in g["points"]:
                v=p["values"]
                if v["y"] is None:continue
                x=labels.index(v["x"]) if entry["x_type"]=="category" else v["x"]
                u,w=ax.transData.transform((x,v["y"]))
                if isfinite(u) and isfinite(w):
                    out[p["id"]]=(float(u*scale),float((h-w)*scale))
    return out

def link(path,panels,locations):
    ns="http://www.w3.org/2000/svg"
    ET.register_namespace("",ns)
    ET.register_namespace("xlink","http://www.w3.org/1999/xlink")
    tree=ET.parse(path)
    lookup={e.get("id"):e for e in tree.iter() if e.get("id")}
    matched=[]
    for panel in panels:
        if panel["kind"] not in ("line","scatter"):continue
        for group in panel["groups"]:
            key=group["id"]
            parent=lookup.get(key+"-part-0")
            if parent is None:parent=lookup.get(key)
            uses=[] if parent is None else list(parent.iter("{"+ns+"}use"))
            points=[p for p in group["points"] if p["values"]["y"] is not None]
            if len(uses)!=len(points):
                group["mapping_note"]="Renderer uses another glyph representation. Inspect the point ledger."
                continue
            for mark,p in zip(uses,points):
                if p["id"] not in locations:continue
                x,y=float(mark.get("x")),float(mark.get("y"))
                u,v=locations[p["id"]]
                if hypot(x-u,y-v)>.025:
                    raise ValueError("SVG point location disagrees with source transform for "+p["id"])
                if p["id"] in lookup:raise ValueError("Duplicate source point id")
                mark.set("id",p["id"])
                mark.set("data-values",json.dumps(p["values"],ensure_ascii=False,separators=(",",":")))
                origin=" · ".join(str(r["path"])+" # "+str(r["locator"]) for r in p["refs"])
                mark.set("data-origin",origin)
                label=group["label"]+"  "+", ".join(str(p["fields"][k])+" = "+str(p["values"][k]) for k in ("x","y"))
                ET.SubElement(mark,"{"+ns+"}title").text=label+"  "+origin
                p["svg_center_pt"]=[x,y]
                matched.append(p["id"])
    if matched:tree.write(path,encoding="utf-8",xml_declaration=True)
    return len(matched)
