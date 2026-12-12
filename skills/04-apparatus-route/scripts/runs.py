"""Validate ordered, directed runs and expose physical interfaces on the drawing."""
from common import wrap

def routes(spec,nodes,edges,width):
    index={e["id"]:e for e in edges}
    lines=[]
    for i,decl in enumerate(spec,1):
        parts=decl["via"]
        if not parts or len(set(parts))!=len(parts) or any(k not in index for k in parts):
            raise ValueError("Route requires distinct existing connection IDs")
        links=[index[x] for x in parts]
        walk=[links[0]["source"]]+[e["target"] for e in links]
        if any(e["source"]!=a for a,e in zip(walk,links)) or walk!=decl["nodes"]:
            raise ValueError("Route endpoint order or connectivity disagrees with the specified path")
        family=decl["kind"]
        if family in {"binding","interaction"} or any(e["kind"]!=family for e in links):
            raise ValueError("Do not merge material, energy, signal or control links in one directed run")
        labels=[nodes[k]["label"] for k in walk]
        details=[]
        for j,e in enumerate(links):
            source=labels[j]; target=labels[j+1]
            if e.get("outlet"): source+=" ["+e["outlet"]+"]"
            if e.get("inlet"): target+=" ["+e["inlet"]+"]"
            details.append(source+" → "+target)
        text=("     /     ".join(details) if any(e.get("inlet") or e.get("outlet") for e in links)
              else " → ".join(labels))
        label=str(decl["label"])
        height=max(len(wrap(text,(width-330)/16)),len(wrap(label,175/16)))*21+16
        lines.append(dict(id=f"route-{i}",label=label,kind=family,nodes=walk,via=parts,
                          text=text,height=height,refs=[e.get("refs") for e in links]))
    return lines

def paint(lines,svg,element,layer,words,palette,width,y):
    if not lines:return
    box=layer(svg,"route-register","Verified connection runs")
    for info in lines:
        row=element(box,"g",id=info["id"],data_edges=" ".join(info["via"]))
        color=palette[info["kind"]][1]
        element(row,"path",d=f"M50 {y} H{width-50}",stroke="#CFDDE3")
        words(row,info["label"],53,y+22,size=16,color=color,weight=700,max_width=175)
        words(row,info["text"],243,y+22,size=16,max_width=width-330)
        y+=info["height"]
