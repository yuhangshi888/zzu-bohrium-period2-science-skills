"""Render data-bound, editable scientific figures with a mark-to-source ledger."""
from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path
import sys
import warnings
import xml.etree.ElementTree as ET

from common import (INPUT_ROOT, OUTPUT_ROOT, Evidence, confined, digest, final_result,
                    numeric, read_json, save_json, sequence)
from exports import pdf_check, png_check

PALETTE = ["#087D80", "#33588A", "#A35413", "#7051A5", "#9C3658", "#50792C"]
SHAPES = ["o","s","^","D","v","P","X"]
MISSING = {"", "na", "n/a", "nan", "null", "—", "--", "nd"}


def table_rows(source, root):
    if "rows" in source:
        if not isinstance(source["rows"], list):
            raise ValueError("Transcribed rows must be an array")
        return [(item["values"], item["refs"]) for item in source["rows"]]
    path = confined(root, source["path"])
    rel = path.relative_to(root.resolve()).as_posix()
    suffix = path.suffix.lower()
    if suffix in (".xlsx", ".xlsm"):
        from openpyxl import load_workbook
        workbook = load_workbook(path, data_only=True, read_only=True)
        try:
            sheet = workbook[source.get("sheet") or workbook.sheetnames[0]]
            start = int(source.get("header_row", 1))
            lines = sheet.iter_rows(min_row=start, values_only=True)
            header = [str(value).strip() if value is not None else None for value in next(lines)]
            validate_header(header)
            rows = [(dict(zip(header,row)), [{"path":rel,"locator":f"{sheet.title}!row {i}"}])
                    for i,row in enumerate(lines, start+1) if any(a is not None for a in row)]
        finally:
            workbook.close()
        return rows
    if suffix == ".json":
        records = read_json(path)
        keys = source.get("records_key")
        if keys:
            for key in keys.split("."):
                records = records[key]
        if not isinstance(records, list) or any(not isinstance(x,dict) for x in records):
            raise ValueError("JSON records must be an array of objects")
        return [(row,[{"path":rel,"locator":f"{keys or 'records'}[{i}]"}])
                for i,row in enumerate(records)]
    default_delimiter = "\t" if suffix == ".tsv" else ","
    if suffix not in (".csv", ".tsv", ".txt"):
        raise ValueError("For PDF, image or uncommon data, transcribe only warranted values with precise refs")
    delimiter = source.get("delimiter", default_delimiter)
    with path.open(encoding=source.get("encoding","utf-8-sig"), newline="") as stream:
        reader = csv.reader(stream, delimiter=delimiter)
        start = int(source.get("header_row",1))
        if start < 1:
            raise ValueError("Header row is one-based")
        for _ in range(start-1):
            next(reader)
        header = [name.strip() for name in next(reader)]
        validate_header(header)
        rows = []
        while True:
            line = reader.line_num+1
            row = next(reader, None)
            if row is None:
                break
            if row and any(part.strip() for part in row):
                if len(row) != len(header):
                    raise ValueError(f"{rel} line {line}: variable column count")
                locator = f"line {line}" if reader.line_num == line else f"lines {line}-{reader.line_num}"
                rows.append((dict(zip(header,row)),[{"path":rel,"locator":locator}]))
    return rows


def validate_header(header):
    names = [name for name in header if name is not None]
    if not names or len(names) != len(set(names)) or "" in names:
        raise ValueError("Table header requires distinct, nonempty names")


def get_value(row, field):
    if field not in row:
        raise ValueError(f"Required column absent: {field}")
    return row[field]


def maybe_number(row, field, missing):
    value = get_value(row,field)
    if value is None or str(value).strip().lower() in MISSING:
        if missing in {"gap","skip"}:
            return None
        raise ValueError(f"Missing numeric value in {field}")
    return numeric(value,field)


def dimension(value, numeric_axis):
    if value is None or str(value).strip()=="":
        raise ValueError("Missing coordinate")
    return numeric(value,"x coordinate") if numeric_axis else str(value)


def read_panels(plan, root, recorder):
    panels = plan.get("panels",[plan])
    if not 1 <= len(panels) <= 6:
        raise ValueError("Render 1–6 panels per figure")
    measured = []
    for i,panel in enumerate(panels,1):
        kind = panel.get("kind", "line")
        if kind not in {"line","scatter","bar","stacked_bar","box","heatmap"}:
            raise ValueError(f"Unsupported chart type: {kind}")
        x_type = panel.get("x_type", "category" if kind in {"bar","stacked_bar","box","heatmap"} else "number")
        if x_type not in {"number","category"}:
            raise ValueError("x_type must be number or category")
        if not panel.get("x_label") or not panel.get("y_label"):
            raise ValueError("Axis labels must come from the source and distinguish units when supplied")
        rows = table_rows(panel["source"],root)
        if not rows or len(rows)>150000:
            raise ValueError(f"Panel {i}: empty or exceptionally large source table")
        options = panel.get("series",[{"y":panel.get("y"), "label":panel.get("series_label","")}])
        if kind=="heatmap" and len(options)!=1:
            raise ValueError("Use a separate panel for each heatmap variable")
        groups = []
        missing = str(panel.get("missing","error"))
        if missing not in {"error","skip","gap"}:
            raise ValueError("Unknown missing-value policy")
        skipped = []
        for j,series in enumerate(options,1):
            points = []
            y_field = series["y"]
            filters = series.get("where") or {}
            error = series.get("error") or {}
            if error:
                if kind in {"box","heatmap","stacked_bar"}:
                    raise ValueError("This chart type does not support overlaid error bars")
                if not error.get("kind"):
                    raise ValueError("State what interval or error the supplied columns represent")
                if error.get("column") and (error.get("lower") or error.get("upper")):
                    raise ValueError("Select symmetric or asymmetric interval, not both")
            label = str(series.get("label") or y_field)
            matches = [(r,refs) for r,refs in rows
                       if all(str(get_value(r,k)).strip()==str(v).strip() for k,v in filters.items())]
            for k,(row, refs) in enumerate(matches,1):
                target = f"p{i}-s{j}-m{k}"
                values = {
                    "x": dimension(get_value(row,panel["x"]), x_type=="number"),
                    "y": maybe_number(row,y_field,missing),
                }
                fields = {"x":panel["x"],"y":y_field}
                if kind == "heatmap":
                    y_label = panel["heatmap_y"]
                    values["row_label"] = dimension(get_value(row,y_label),False)
                    fields["row_label"] = y_label
                if values["y"] is None and missing!="gap":
                    skipped.append({"target":target,"refs":refs,"reason":"absent measurement"})
                    continue
                if error and values["y"] is not None:
                    values.update(error_values(row,values["y"],error,fields))
                refs = recorder.add(target,refs,required=True)
                points.append({"id":target,"values":values,"fields":fields,"refs":refs})
            if not points or all(point["values"]["y"] is None for point in points):
                raise ValueError(f"Panel {i}, {label}: empty series after filtering")
            if panel.get("sort_x", x_type=="number" and kind=="line"):
                points.sort(key=lambda item:item["values"]["x"])
            groups.append({"id":f"p{i}-s{j}","label":label,"selection":filters,
                           "error_kind":error.get("kind"),"points":points})
        if len(groups)>1 and len({g["label"] for g in groups})!=len(groups):
            raise ValueError("Legend series labels must uniquely identify the source groups")
        measured.append({"kind":kind,"number":i,"groups":groups,"options":panel,"x_type":x_type,
                         "source_rows":len(rows),"omitted":skipped})
    return measured


def error_values(row, y, options, fields):
    kind = options.get("mode","delta")
    if options.get("column"):
        field = options["column"]
        lo = hi = numeric(get_value(row,field),field)
        fields["error_low"] = fields["error_high"] = field
    else:
        lo_col, hi_col = options["lower"], options["upper"]
        lo, hi = numeric(get_value(row,lo_col),lo_col), numeric(get_value(row,hi_col),hi_col)
        fields.update(error_low=lo_col,error_high=hi_col)
        if kind=="bounds":
            lo,hi = y-lo,hi-y
    if lo<0 or hi<0 or kind not in {"bounds","delta"}:
        raise ValueError("Error intervals must enclose the plotted value and use a declared encoding")
    return {"error_low":lo,"error_high":hi,"endpoints":[y-lo,y+hi]}


def fixed_categories(groups, value):
    return list(dict.fromkeys(p["values"][value] for group in groups for p in group["points"]))


def attach_ids(output, prefix):
    if hasattr(output,"set_gid"):
        output.set_gid(prefix)
    elif isinstance(output,(tuple,list)):
        for i,item in enumerate(output):
            attach_ids(item,f"{prefix}-{i+1}")


def style_axis(ax, entry):
    options = entry["options"]
    axis_types = {"x":options.get("xscale","linear"),"y":options.get("yscale","linear")}
    if set(axis_types.values())-{"linear","log","symlog"}:
        raise ValueError("Unsupported scale")
    for name, scale in axis_types.items():
        if scale=="log":
            if name=="x" and entry["x_type"]!="number":
                raise ValueError("A categorical axis cannot be logarithmic")
            if name=="y" and entry["kind"] in {"bar","stacked_bar","heatmap","box"}:
                raise ValueError("Use an explicit task-specific plotting method for this logarithmic chart")
            coordinates = [p["values"][name] for g in entry["groups"] for p in g["points"]]
            if any(v is not None and (isinstance(v,str) or v<=0) for v in coordinates):
                raise ValueError(f"Logarithmic {name} axis has nonpositive or nonnumeric data")
            if name=="y" and any(p["values"].get("endpoints",[1])[0]<=0
                                  for g in entry["groups"] for p in g["points"]):
                raise ValueError("Logarithmic y axis has a nonpositive interval endpoint")
        getattr(ax,f"set_{name}scale")(scale)
        limits = options.get(name+"_limits")
        if limits:
            lo, hi = [numeric(v,name+"_limits") for v in limits]
            if lo>=hi or (scale=="log" and lo<=0):
                raise ValueError("Axis limits must be strictly increasing and compatible with the scale")
            if entry["kind"] in {"bar","stacked_bar"} and name=="y" and not lo<=0<=hi:
                if not options.get("nonzero_bar_baseline_reason"):
                    raise ValueError("Truncated bar baselines require a stated source or task rationale")
            getattr(ax,f"set_{name}lim")(lo,hi)
        ticks=options.get(name+"_ticks")
        if ticks is not None:
            getattr(ax,f"set_{name}ticks")([numeric(v,name+"_ticks") for v in ticks])
    ax.set_xlabel(options["x_label"],labelpad=8)
    ax.set_ylabel(options["y_label"],labelpad=8)
    title = options.get("title","")
    if options.get("panel_label"):
        title = options["panel_label"]+"   "+title
    if title:
        ax.set_title(title,loc="left",fontweight="bold",pad=11)
    if entry["kind"]!="heatmap":
        ax.grid(axis="y",color="#E0E8ED",linewidth=.65,alpha=.95)
        ax.set_axisbelow(True)
        ax.spines[["top","right"]].set_visible(False)


def cell_boundaries(centers, logarithmic=False):
    if logarithmic and any(x<=0 for x in centers):
        raise ValueError("Logarithmic heatmap coordinates must be positive")
    work=[math.log(x) for x in centers] if logarithmic else centers
    if len(work)==1:
        bounds=[work[0]-.5,work[0]+.5]
    else:
        inner=[(a+b)/2 for a,b in zip(work,work[1:])]
        bounds=[2*work[0]-inner[0],*inner,2*work[-1]-inner[-1]]
    return [math.exp(x) for x in bounds] if logarithmic else bounds


def plot_panel(fig, ax, entry):
    kind, groups, options = entry["kind"],entry["groups"],entry["options"]
    colors = options.get("colors") or PALETTE
    if not isinstance(colors,list) or not colors:
        raise ValueError("Color mapping must be a nonempty ordered palette")
    categorical = entry["x_type"]=="category"
    labels = fixed_categories(groups,"x") if categorical else sorted(set(fixed_categories(groups,"x")))
    if categorical and len(labels)>55:
        raise ValueError("Split overcrowded categorical plots or use a task-appropriate plot type")
    index = {value:i for i,value in enumerate(labels)}
    if kind=="heatmap":
        import numpy as np
        row_labels = fixed_categories(groups,"row_label")
        yindex = {v:i for i,v in enumerate(row_labels)}
        matrix = np.full((len(row_labels),len(labels)),np.nan)
        occupied = set()
        for point in groups[0]["points"]:
            v = point["values"]
            cell = (yindex[v["row_label"]], index[v["x"]])
            if cell in occupied:
                raise ValueError("Repeated heatmap cell requires an explicitly supplied aggregation")
            occupied.add(cell)
            if v["y"] is not None:
                matrix[cell] = v["y"]
            point["display_slot"]=list(cell)
        map_color = str(options.get("cmap","viridis"))
        centers=list(range(len(labels))) if categorical else labels
        xe=cell_boundaries(centers, options.get("xscale")=="log")
        ye=[i-.5 for i in range(len(row_labels)+1)]
        mesh = ax.pcolormesh(xe,ye,np.ma.masked_invalid(matrix),cmap=map_color,
                             shading="flat",rasterized=False)
        attach_ids(mesh,groups[0]["id"])
        ax.set_ylim(ye[-1],ye[0])
        ax.set_yticks(range(len(row_labels)),row_labels)
        key=fig.colorbar(mesh,ax=ax,shrink=.83,label=options.get("color_label") or groups[0]["label"])
        if key.solids is not None:
            key.solids.set_rasterized(False)
    elif kind=="box":
        positions = list(range(len(labels))) if categorical else labels
        spacing=min((b-a for a,b in zip(positions,positions[1:])),default=1.0)
        for j,g in enumerate(groups):
            values = [[p["values"]["y"] for p in g["points"]
                       if p["values"]["x"]==x and p["values"]["y"] is not None] for x in labels]
            usable = [(i,v) for i,v in zip(positions,values) if v]
            if not usable:
                continue
            width = .8*spacing/len(groups)
            shifts = [i+(j-(len(groups)-1)/2)*width for i,_ in usable]
            result = ax.boxplot([v for _,v in usable],positions=shifts,widths=width*.82,
                                patch_artist=True,manage_ticks=False,showfliers=True)
            for box in result["boxes"]:
                box.set_facecolor(colors[j%len(colors)])
                box.set_alpha(.36)
            for name, elements in result.items():
                attach_ids(elements,g["id"]+"-"+name)
            ax.plot([],[],color=colors[j%len(colors)],linewidth=3,label=g["label"])
    else:
        stack_pos, stack_neg = {}, {}
        for j,g in enumerate(groups):
            color = colors[j%len(colors)]
            shape = SHAPES[j%len(SHAPES)]
            symbol = next((p["values"] for p in g["points"] if "error_low" in p["values"]),None)
            ys = [p["values"]["y"] for p in g["points"]]
            plotted = [float("nan") if value is None else value for value in ys]
            xs = [index[p["values"]["x"]] if categorical else p["values"]["x"] for p in g["points"]]
            err = None
            if symbol:
                err = [[p["values"].get(k, 0.0) for p in g["points"]] for k in ("error_low","error_high")]
            if kind in {"bar","stacked_bar"}:
                if len(xs)!=len(set(xs)):
                    raise ValueError("Multiple values for one bar require an explicit grouping or source summary")
                if any(x is None for x in ys):
                    raise ValueError("A missing bar must be explicitly skipped or resolved")
                width = numeric(options.get("bar_width",.78),"bar_width")
                if kind=="bar":
                    width /= len(groups)
                    xx = [x+(j-(len(groups)-1)/2)*width for x in xs]
                    baseline = [0]*len(ys)
                else:
                    xx = xs
                    baseline = []
                    for x,y in zip(xs,ys):
                        stack = stack_pos if y>=0 else stack_neg
                        bottom = stack.get(x,0)
                        baseline.append(bottom)
                        stack[x] = bottom+y
                result = ax.bar(xx,ys,bottom=baseline,width=width*.90,label=g["label"],color=color,
                                alpha=.89,yerr=err,capsize=2.7,edgecolor="#213D52",linewidth=.4)
                for mark, point, x, y, bottom in zip(result.patches,g["points"],xx,ys,baseline):
                    mark.set_gid(point["id"])
                    if abs(mark.get_height()-y)>1e-12:
                        raise RuntimeError("Bar height differs from the mapped value")
                    point["display_slot"]=[x,bottom,y]
            elif kind=="scatter" and err is None:
                artist = ax.scatter(xs,plotted,label=g["label"],s=33,marker=shape,color=color,
                                    alpha=.85,edgecolors="white",linewidth=.4)
                attach_ids(artist,g["id"])
                for pos,point in enumerate(g["points"]):
                    point["display_slot"]=pos
            else:
                did = "none" if kind=="scatter" else ("-" if j%2==0 else "--")
                if err:
                    result = ax.errorbar(xs,plotted,yerr=err,marker=shape,linestyle=did,
                                         label=g["label"],color=color,markersize=4.6,capsize=2.6)
                    for part,thing in enumerate(result.lines):
                        attach_ids(thing,f"{g['id']}-part-{part}")
                else:
                    line, = ax.plot(xs,plotted,linestyle=did,marker=shape,color=color,
                                    label=g["label"],linewidth=1.8,markersize=4.6)
                    attach_ids(line,g["id"])
                    data=list(line.get_ydata())
                    if len(data)!=len(ys) or any(not math.isnan(a) if b is None else a!=b
                                                 for a,b in zip(data,ys)):
                        raise RuntimeError("Line y data differs from the mapped values")
                for pos,point in enumerate(g["points"]):
                    point["display_slot"]=pos
    if categorical:
        rotation = 27 if any(len(label)>12 for label in labels) or len(labels)>8 else 0
        ax.set_xticks(range(len(labels)),labels,rotation=rotation,
                      ha="right" if rotation else "center")
    if kind!="heatmap" and (len(groups)>1 or options.get("show_legend")):
        ax.legend(frameon=False,loc=options.get("legend_location","best"),
                  fontsize=8,labelspacing=.45,handlelength=1.7)
    style_axis(ax,entry)
    from mark_sources import explain
    note=explain(entry)
    if note and options.get("show_error_key",True):
        from textwrap import fill
        entry["error_key"]=note
        ax.set_xlabel(ax.get_xlabel()+"\n"+fill(note,width=max(20,int(ax.get_position().width*fig.get_figwidth()*12))))



def render_chart(plan, root, out):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.font_manager as fm
    from matplotlib import pyplot as plt

    out.mkdir(parents=True,exist_ok=True)
    recorder = Evidence(root)
    panels = read_panels(plan,root,recorder)
    dpi = int(plan.get("dpi",300))
    if not 80<=dpi<=600:
        raise ValueError("Choose 80–600 DPI")
    palette = str(plan.get("font","Noto Sans CJK SC"))
    fonts = {row.name for row in fm.fontManager.ttflist}
    selected = palette if palette in fonts else next((x for x in (
        "Noto Sans CJK SC","WenQuanYi Micro Hei","Arial Unicode MS","DejaVu Sans") if x in fonts),"sans-serif")
    columns = int(plan.get("columns",1 if len(panels)==1 else 2))
    if not 1<=columns<=3:
        raise ValueError("Choose 1–3 columns")
    rows = math.ceil(len(panels)/columns)
    width = numeric(plan.get("width_mm",165 if len(panels)==1 else 222),"width_mm")/25.4
    height = numeric(plan.get("height_mm",100+max(0,rows-1)*78),"height_mm")/25.4
    if not 1.7<=width<=20 or not 1.5<=height<=19:
        raise ValueError("Physical dimensions exceed readable figure limits")
    captured = []
    options = {
        "font.family": selected,"font.size": float(plan.get("font_pt",9)),
        "svg.fonttype":"none","svg.hashsalt":"zzu-tables","pdf.fonttype":42,
        "text.color":"#182F45","axes.labelcolor":"#182F45",
        "xtick.color":"#3B5267","ytick.color":"#3B5267",
        "axes.edgecolor":"#8B9DAB","axes.linewidth":.7,"axes.titlecolor":"#182F45",
        "axes.unicode_minus":False,
    }
    with matplotlib.rc_context(options), warnings.catch_warnings(record=True) as received:
        warnings.simplefilter("always")
        fig, axes = plt.subplots(rows,columns,squeeze=False,figsize=(width,height),layout="constrained")
        try:
            if plan.get("figure_title"):
                fig.suptitle(str(plan["figure_title"]),x=.005,ha="left",fontsize=13,fontweight="bold")
            for i,ax in enumerate(axes.flat):
                if i<len(panels):
                    plot_panel(fig,ax,panels[i])
                else:
                    ax.remove()
            files = {}
            from mark_sources import link,positions
            locations={}
            def capture(event):
                locations.update(positions(axes.flat,panels))
            conn=fig.canvas.mpl_connect("draw_event",capture)
            for suffix in ("svg","pdf","png"):
                path = out/f"chart.{suffix}"
                metadata = {"Date":None} if suffix=="svg" else {"CreationDate":None,"ModDate":None} if suffix=="pdf" else {}
                fig.savefig(path,metadata=metadata,dpi=dpi,transparent=bool(plan.get("transparent")))
                if suffix=="svg":
                    fig.canvas.mpl_disconnect(conn)
                    mapped=link(path,panels,locations)
                files[suffix]=path
            captured = sorted({str(item.message) for item in received
                               if "Glyph" in str(item.message) or "layout" in str(item.message).lower()})
        finally:
            plt.close(fig)
    ledger = {
        "panels": [{k:v for k,v in item.items() if k!="options"} for item in panels],
        "totals": {"marks":sum(len(g["points"]) for item in panels for g in item["groups"]),
                   "omitted":sum(len(item["omitted"]) for item in panels)},
    }
    save_json(out/"chart-map.json",ledger)
    checks = {
        "svg_text_objects": sum(node.tag.endswith("}text") for node in ET.parse(files["svg"]).iter()),
        "pdf":pdf_check(files["pdf"]),"png":png_check(files["png"]),"dpi":dpi,
        "verified_svg_point_centers":mapped,"font":selected,"source_bound_marks":ledger["totals"]["marks"],
    }
    actual = {"editable_source":files["svg"].name,"exports":[files["pdf"].name,files["png"].name],
              "preview":files["png"].name,"output_files":[v.name for v in files.values()]}
    changes = [{"action":"plot source values without replacing missing or rounding quantities",
                "panels":len(panels)}] + sequence(plan.get("change_log"))
    return final_result(root,out,plan,{"chart":files["svg"].name,"mark_ledger":"chart-map.json",
                                      "panels":len(panels)},
                        actual,recorder.record(out),changes,checks,captured)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan",type=Path)
    parser.add_argument("--input-root",type=Path,default=INPUT_ROOT)
    parser.add_argument("--out",type=Path,default=OUTPUT_ROOT)
    options=parser.parse_args()
    try:
        result = render_chart(read_json(options.plan),options.input_root,options.out)
        print(json.dumps({"status":result["status"],"checks":result["checks"]},
                         ensure_ascii=False,default=str))
    except (ImportError,KeyError,IndexError,TypeError,ValueError,RuntimeError,OSError) as error:
        print(f"Chart plan: {error}",file=sys.stderr)
        return 2
    return 0


if __name__=="__main__":
    raise SystemExit(main())

