"""Place editable or raster slide objects inside free matching template slots."""


def fit_template_assets(slide, record, pres, audit):
    known = {"CHART":"chart", "TABLE":"table", "PICTURE":"picture"}

    def box(shape):
        values = [getattr(shape, k, None) for k in ("left","top","width","height")]
        return tuple(int(n) for n in values) if all(v is not None for v in values) else None

    def area(a,b):
        return max(0,min(a[0]+a[2],b[0]+b[2])-max(a[0],b[0])) * max(
            0,min(a[1]+a[3],b[1]+b[3])-max(a[1],b[1])
        )

    def asset_type(shape):
        if shape.has_chart:
            return "chart"
        if shape.has_table:
            return "table"
        if getattr(shape.shape_type,"name","")=="PICTURE":
            return "picture"
        return None

    slots={}
    occupied={shape.placeholder_format.idx for shape in slide.placeholders}
    for shape in slide.slide_layout.placeholders:
        kind=known.get(shape.placeholder_format.type.name)
        dimensions=box(shape)
        if (kind and dimensions and dimensions[2]>0 and dimensions[3]>0 and dimensions[0]>=0
                and dimensions[1]>=0 and dimensions[0]+dimensions[2]<=pres.slide_width
                and dimensions[1]+dimensions[3]<=pres.slide_height):
            slots[shape.placeholder_format.idx]=(kind,dimensions)

    chosen=[]
    for shape in slide.shapes:
        kind=asset_type(shape)
        before=box(shape)
        if not kind or not before or before[2]<=0 or before[3]<=0 or shape.is_placeholder:
            continue
        if kind=="table":
            # OOXML table geometry is tied to the actual column/row dimensions.
            # Preserve it unless a task explicitly defines editable reflow.
            continue
        candidates=[]
        for idx,(expected,target) in slots.items():
            if idx in occupied or kind!=expected:
                continue
            # Same visible aspect, with a modest internal safe margin.
            x,y,w,h=target
            scale=min(w*.94/before[2],h*.94/before[3])
            nw,nh=round(before[2]*scale),round(before[3]*scale)
            fit=(round(x+(w-nw)/2),round(y+(h-nh)/2),nw,nh)
            obstacles=[box(other) for other in slide.shapes if other.shape_id!=shape.shape_id and
                       ((other.has_text_frame and other.text.strip()) or asset_type(other))]
            if any(area(fit,b)>0 for b in obstacles if b is not None):
                continue
            candidates.append((nw*nh, -idx, idx, fit))
        if candidates:
            _,_,idx,new=max(candidates)
            shape.left,shape.top,shape.width,shape.height=new
            occupied.add(idx)
            chosen.append({"shape_id":shape.shape_id,"asset":kind,"template_placeholder_idx":idx,
                           "source_bounds_emu":list(before),"target_bounds_emu":list(new)})
        elif any(expected==kind for expected,_ in slots.values()):
            audit.append(f"{shape.name}: kept existing bounds because no non-overlapping matching template slot was free")
    record["asset_placement"]=chosen

