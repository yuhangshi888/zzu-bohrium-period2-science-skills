"""Use real source files to compile an editable figure or presentation."""
from __future__ import annotations

import argparse
import csv
from decimal import Decimal, InvalidOperation
from fractions import Fraction
import json
from pathlib import Path
import re
import sys

from common import (INPUT_ROOT, OUTPUT_ROOT, confined, first_tool, pdf_page_text,
                    read_json, run, save_json, sequence)

TOPIC = "05"


def read_rows(spec, root):
    """Return actual input rows with physical coordinates."""
    if isinstance(spec, str):
        spec = {"path":spec}
    path = confined(root,spec["path"])
    relative = path.relative_to(root.resolve()).as_posix()
    start = spec.get("header_row",1)
    if type(start) is not int or start < 1:
        raise ValueError("header_row must be a positive integer")
    suffix = path.suffix.lower()
    if suffix in {".xlsx",".xlsm"}:
        from openpyxl import load_workbook
        book=load_workbook(path,read_only=True,data_only=True)
        try:
            sheet=book[spec.get("sheet") or book.sheetnames[0]]
            if sheet.max_row and sheet.max_row>150000:
                raise ValueError("Select a smaller source table")
            if sheet.max_column and sheet.max_column>256:
                raise ValueError("Select a source sheet with at most 256 populated columns")
            raw=sheet.iter_rows(min_row=start,values_only=True)
            header=next(raw,())
            source_rows=[(row, f"{sheet.title}!row {i}") for i,row in enumerate(raw,start+1)
                         if any(x is not None for x in row)]
        finally:
            book.close()
    elif suffix in {".csv",".tsv",".txt"}:
        with path.open(encoding=spec.get("encoding","utf-8-sig"),newline="") as f:
            reader=csv.reader(f,delimiter=spec.get("delimiter","\t" if suffix==".tsv" else ","))
            for _ in range(start-1):
                next(reader,())
            header=next(reader,())
            source_rows=[]
            while len(source_rows)<=150000:
                line=reader.line_num+1
                row=next(reader,None)
                if row is None:
                    break
                if row and any(str(x).strip() for x in row):
                    end=reader.line_num
                    source_rows.append((row,f"line {line}" if line==end else f"lines {line}-{end}"))
    elif suffix==".json":
        raw=read_json(path)
        for key in spec.get("records_key","").split("."):
            if key: raw=raw[key]
        if not isinstance(raw,list) or not raw or any(not isinstance(r,dict) for r in raw):
            raise ValueError("Select a JSON list of objects")
        header=list(raw[0])
        if any(set(record)!=set(header) for record in raw):
            raise ValueError("Use consistent fields in the JSON records")
        source_rows=[([row[k] for k in header], f"{spec.get('records_key','records')}[{i}]")
                     for i,row in enumerate(raw)]
    else:
        raise ValueError("Use a native source table, or transcribe a located PDF table explicitly")
    header=[str(c).strip() if c is not None else "" for c in header]
    if not 1<=len(source_rows)<=150000 or not header or "" in header or len(set(header))!=len(header):
        raise ValueError("Source table has no rows or lacks unique nonempty column names")
    rows=[]
    for row,locator in source_rows:
        if len(row)!=len(header):
            raise ValueError(f"Source columns differ from the header at {relative}#{locator}")
        rows.append((dict(zip(header,row)),{"path":relative,"locator":locator}))
    return header,rows


def cell(row,key):
    if key not in row:
        raise ValueError(f"No source field named {key!r}")
    return row[key]


def text(value):
    return "" if value is None else str(value).strip()


def matched(row, condition):
    return all(text(cell(row,k))==text(v) for k,v in condition.items())


def linked_row(select, root, cache):
    if not isinstance(select.get("where"),dict) or not select["where"]:
        raise ValueError("Choose source rows using an explicit nonempty where mapping")
    key=json.dumps(select["table"],sort_keys=True)
    if key not in cache:
        cache[key]=read_rows(select["table"],root)
    _, rows=cache[key]
    matches=[(row,ref) for row,ref in rows if matched(row,select["where"])]
    if len(matches)!=1:
        raise ValueError(f'Expected a single row for {select["where"]}, found {len(matches)}')
    row,ref=matches[0]
    value=cell(row,select["value"])
    if value is None or text(value)=="":
        raise ValueError(f'No recorded value at {ref["path"]}#{ref["locator"]}')
    return value,ref


def real(value):
    try:
        result=Decimal(str(value).strip())
    except InvalidOperation as e:
        raise ValueError(f"Source cell is not a number: {value!r}") from e
    if not result.is_finite():
        raise ValueError("A plotted source value must be finite")
    return result


def exact_value(old, new):
    if old is None:
        return
    if real(old)!=real(new):
        raise ValueError(f"Planned value {old!r} differs from original cell {new!r}")


def combine_refs(existing, source):
    refs=sequence(existing)
    return refs if source in refs else [*refs,source]


def graph_from_tables(plan, spec, root):
    """Translate an explicit entity/relation ledger without assigning new semantics."""
    if plan.get("nodes") or plan.get("edges"):
        raise ValueError("Choose one graph input, inline or source ledger")
    fields, nodes=read_rows(spec["nodes"],root)
    efields, edges=read_rows(spec["edges"],root)
    for required, available in (({"id","label"},fields), ({"id","source","target","kind"},efields)):
        if not required.issubset(available):
            raise ValueError(f"Missing graph columns {sorted(required-set(available))}")
    groups={}
    if spec.get("groups"):
        _, records=read_rows(spec["groups"],root)
        for row,ref in records:
            identity=text(cell(row,"id"))
            if not identity or identity in groups:
                raise ValueError(f"Duplicate or empty group at {ref['locator']}")
            groups[identity]={"id":identity,"label":text(cell(row,"label")),"refs":[ref]}
    elif plan.get("groups"):
        groups={g["id"]:g for g in plan["groups"]}
    compiled=[]
    for row,ref in nodes:
        node={key:text(row[key]) for key in ("id","label","group","kind","detail") if text(row.get(key))}
        identity=node.get("group")
        if identity and identity not in groups:
            if spec.get("groups") or plan.get("groups"):
                raise ValueError(f"Unknown listed group {identity}")
            groups[identity]={"id":identity,"label":text(row.get("group_label")) or identity,"refs":[ref]}
        elif identity and text(row.get("group_label")) and groups[identity]["label"]!=text(row["group_label"]):
            raise ValueError(f"Contradictory group label for {identity}")
        compiled.append({**node,"refs":[ref]})
    plan["nodes"]=compiled
    if groups:
        plan["groups"]=list(groups.values())
    plan["edges"]=[]
    for row,ref in edges:
        attributes={key:text(row[key]) for key in
                    ("id","source","target","kind","label","certainty","source_port","target_port")
                    if text(row.get(key))}
        if not {"id","source","target","kind"}.issubset(attributes):
            raise ValueError(f"Relation lacks its declared endpoint or type at {ref['locator']}")
        plan["edges"].append({**attributes,"refs":[ref]})


def expand_chart_groups(plan, root):
    for panel in plan.get("panels",[plan]):
        group=panel.pop("group_from_column",None)
        if group is None:
            continue
        if "series" in panel or "rows" in panel["source"]:
            raise ValueError("Use either explicit series or automatic groups from a native table")
        _,rows=read_rows(panel["source"],root)
        label=group["field"]
        where=group.get("where",{})
        if label in where:
            raise ValueError("Keep the grouping dimension out of auxiliary filters")
        candidates=list(dict.fromkeys(text(cell(row,label)) for row,_ in rows if matched(row,where)))
        if "" in candidates:
            raise ValueError("Blank group level in original data")
        include=[text(k) for k in group.get("levels",candidates)]
        if not include or len(include)>12 or len(set(include))!=len(include) or set(include)-set(candidates):
            raise ValueError("Select 1–12 distinct levels appearing in the named source column")
        error=group.get("error")
        panel["series"]=[{"label":str(group.get("labels",{}).get(k,k)),"y":group["y"],
                          "where":{**where,label:k},**({"error":error} if error else {})} for k in include]
        if panel.get("kind","line") in {"line","bar","stacked_bar"} and not group.get("allow_replicates",False):
            for item in panel["series"]:
                coords=[]
                for row,_ in rows:
                    if matched(row,item["where"]):
                        x=text(cell(row,panel["x"]))
                        if panel.get("x_type","number" if panel.get("kind","line")=="line" else "category")=="number":
                            x=real(x)
                        coords.append(x)
                if len(set(coords))!=len(coords):
                    raise ValueError("Repeated x in one series. Keep replicates separate or select a source-defined summary")


def bind_difference(panel,root,cache):
    """Match a pair of source cells within one condition and compute left minus right."""
    request=panel.pop("difference",None)
    if request is None:return
    if panel.get("metric"):
        raise ValueError("Choose the source metric or a computed difference for this panel")
    comp=panel["comparison"]
    groups=comp["values"]
    if len(groups)!=2 or groups[0]["label"]==groups[1]["label"] or not text(comp.get("unit")):
        raise ValueError("Use two labeled groups and one original unit for a difference")
    a,b=[item["source_cell"] for item in groups]
    field=request["group_by"]
    one,two=a["where"],b["where"]
    if (a["table"]!=b["table"] or a["value"]!=b["value"] or one.keys()!=two.keys()
            or {k for k in one if text(one[k])!=text(two[k])}!={field}):
        raise ValueError("Matched comparison requires the same source, measure and declared conditions")
    if a["value"]==field:
        raise ValueError("A group identifier cannot be the response")
    (v,r),(w,s)=[linked_row(sel,root,cache) for sel in (a,b)]
    d=real(v)-real(w)
    unit=comp["unit"]
    if unit.strip() in {"%","％","percent","百分比"}:
        unit="个百分点" if unit in {"％","百分比"} else "percentage points"
    label=groups[0]["label"]+" − "+groups[1]["label"]
    context=label+"  ·  "+comp["label"]
    panel["metric"]={"display":format(d,"+f").replace("-","−")+" "+unit,"context":context,
                     "refs":[r,s],"calculation":{"operation":"first minus second","source_field":a["value"],
                     "values":[text(v),text(w)],"matched_where":{k:v for k,v in one.items() if k!=field},
                     "group_by":field,"unit":unit,"exact":format(d,"f")}}

def bind_abstract(plan,root):
    cache={}
    for panel in plan.get("panels",[]):
        bind_difference(panel,root,cache)
        metric=panel.get("metric",{})
        if "source_cell" in metric:
            value,ref=linked_row(metric.pop("source_cell"),root,cache)
            real(value)
            if not text(metric.get("unit")):
                raise ValueError("A source-bound key number requires an explicit unit")
            expected=f'{text(value)} {metric["unit"]}'
            if "display" in metric and text(metric["display"])!=expected:
                raise ValueError("Key-number display differs from the specified source cell or unit")
            metric["display"]=expected
            metric["refs"]=combine_refs(metric.get("refs"),ref)
        for item in panel.get("comparison",{}).get("values",[]):
            if "source_cell" not in item:
                continue
            value,ref=linked_row(item.pop("source_cell"),root,cache)
            exact_value(item.get("value"),value)
            item["value"]=float(real(value))
            item["refs"]=combine_refs(item.get("refs"),ref)


def bind_slide_values(plan,root):
    cache={}
    for page in plan.get("slides",[]):
        for spec in sequence(page.get("charts",page.get("chart"))):
            for entry in spec.get("series",[]):
                if "source_cells" not in entry:
                    continue
                selections=entry.pop("source_cells")
                if len(selections)!=len(spec["categories"]):
                    raise ValueError("Every chart category needs a corresponding source cell")
                recorded=[linked_row(item,root,cache) for item in selections]
                if "values" in entry:
                    if len(entry["values"])!=len(recorded):
                        raise ValueError("Chart values and source selection differ in size")
                    for old,(new,_) in zip(entry["values"],recorded):
                        exact_value(old,new)
                entry["values"]=[float(real(value)) for value,_ in recorded]
                entry["point_refs"]=[[ref] for _,ref in recorded]
                entry["refs"]=sequence(entry.get("refs")) or [recorded[0][1]]
                spec["refs"]=sequence(spec.get("refs")) or [recorded[0][1]]
        for table in sequence(page.get("tables",page.get("table"))):
            if "source_table" not in table:
                continue
            source=table.pop("source_table")
            fields,rows=read_rows(source["table"],root)
            names=source["columns"]
            if not names or set(names)-set(fields):
                raise ValueError("Select actual source columns for an editable table")
            conditions=source.get("where",{})
            records=[(row,ref) for row,ref in rows if matched(row,conditions)]
            if not records:
                raise ValueError("No source rows matched the editable table")
            converted=[[text(row[k]) for k in names] for row,_ in records]
            if "rows" in table and table["rows"]!=converted:
                raise ValueError("Inline table differs from source rows")
            table["rows"]=converted
            table["headers"]=table.get("headers",names)
            if len(table["headers"])!=len(names):
                raise ValueError("Table display header count differs from source columns")
            table["refs"]=sequence(table.get("refs")) or [records[0][1]]
            table["cell_sources"]=[{"row":i,"column":j,"refs":[ref]} for i,(_,ref) in enumerate(records,1)
                                   for j in range(1,len(names)+1)]


def allocate_rehearsal(plan):
    """Allocate integer seconds with explicit lower/upper bounds and exact total."""
    rules=plan.pop("rehearsal",None)
    if rules is None:
        return None
    pages=plan["slides"]
    total=plan["duration_seconds"]
    if type(total) is not int or not 1<=total<=14400 or not 1<=len(pages)<=65:
        raise ValueError("Rehearsal needs a positive integer presentation duration")
    reserve=rules.get("reserve_seconds",0)
    minimum=rules.get("base_min_seconds",5)
    if type(reserve) is not int or reserve<0 or type(minimum) is not int or minimum<1:
        raise ValueError("Use nonnegative reserve and positive base minimum seconds")
    caps=rules.get("role_caps",{})
    weights={"title":1,"method":2,"results":3,"result":3,"discussion":2,"limits":2,"conclusion":2}
    weights.update(rules.get("role_weights",{}))
    lowers=[]; uppers=[]; priorities=[]
    for page in pages:
        role=page.get("role")
        low=page.pop("min_seconds",minimum)
        high=page.pop("max_seconds",caps.get(role,total))
        fixed=page.get("seconds")
        if fixed is not None:
            low=high=fixed
        weight=page.pop("priority",weights.get(role,2))
        priority=Fraction(str(weight))
        if type(low) is not int or type(high) is not int or not 0<low<=high or priority<=0:
            raise ValueError("Invalid per-page time bound or priority")
        lowers.append(low); uppers.append(high); priorities.append(priority)
    available=total-reserve
    if not sum(lowers)<=available<=sum(uppers):
        raise ValueError("The explicit time bounds cannot fit the speaking window")
    remaining=available-sum(lowers)
    allocated=lowers.copy()
    while remaining:
        eligible=[i for i,count in enumerate(allocated) if count<uppers[i]]
        choice=max(eligible,key=lambda i:(priorities[i]/(1+allocated[i]-lowers[i]),-i))
        allocated[choice]+=1
        remaining-=1
    for page,count in zip(pages,allocated):
        page["seconds"]=count
    plan["duration_seconds"]=available
    return {"requested_total_seconds":total,"reserve_seconds":reserve,"speaking_seconds":available,
            "allocation":[{"slide":i,"seconds":count,"minimum":lo,"maximum":hi}
                          for i,(count,lo,hi) in enumerate(zip(allocated,lowers,uppers),1)]}


def paper_index(root, source, pages):
    path=confined(root,source)
    relative=path.relative_to(root.resolve()).as_posix()
    report=[]
    if path.suffix.lower()==".pdf":
        if not pages:
            binary=first_tool("pdfinfo")
            meta=run([binary,path],timeout=20,check=False).stdout if binary else ""
            count=re.search(r"^Pages:\s*(\d+)\s*$",meta,re.M)
            if count:
                length=int(count[1])
            else:
                from pypdf import PdfReader
                length=len(PdfReader(str(path)).pages)
            pages=list(range(1,min(40,length)+1))
        if len(pages)>80 or any(type(n) is not int or n<1 for n in pages):
            raise ValueError("Select up to 80 actual, one-based page numbers")
        for number in pages:
            value=pdf_page_text(path,number)
            lines=[ln.strip() for ln in value.splitlines() if ln.strip()]
            captions=[]
            for i,ln in enumerate(lines):
                if re.match(r"^(?:Figure|Fig\.?|Table|图|表)\s*[.\s]*[A-Z]?\d",ln,re.I):
                    captions.append(" ".join(lines[i:i+2])[:240])
            headings=[ln for ln in lines if re.match(
                r"^(?:[1-9]\d*(?:\.\d+)*[\s.]+)?(?:abstract|introduction|results|methods|materials and methods|"
                r"discussion|conclusions?|limitations|references|摘要|方法|结果|讨论|结论)(?:\s|$|[：:])",
                ln,re.I) and len(ln)<130]
            report.append({"ref":{"path":relative,"locator":f"page {number}"},
                           "headings":headings,"caption_candidates":captions,
                           "text_layer_empty":not lines,"opening_excerpt":" ".join(lines[:6])[:420]})
    else:
        if path.suffix.lower() not in {".md",".txt",".tex"}:
            raise ValueError("Paper index accepts actual PDF, Markdown, TeX or text")
        for number,line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(),1):
            if re.match(r"^#|^\s*(?:Figure|Fig\.|Table|Abstract|Methods|Results|Conclusions?|摘要|方法|结果|结论)\b",line,re.I):
                report.append({"ref":{"path":relative,"locator":f"line {number}"},"candidate":line[:350]})
    return {"source":relative,"index":report,
            "scope":"Navigation aid based on the actual text layer. Reopen the original to verify selected evidence and figure boundaries."}


def edit_locator(plan,root):
    from pptx import Presentation
    source=Presentation(str(confined(root,plan["start_deck"])))
    def all_shapes(parent):
        for shape in parent.shapes:
            yield shape
            if hasattr(shape,"shapes"):
                yield from all_shapes(shape)
    for op in plan.get("edits",[]):
        if "selector" not in op:
            continue
        if "shape_id" in op:
            raise ValueError("Use exactly one stable shape ID or selector")
        criterion=op.pop("selector")
        if not isinstance(criterion,dict) or not criterion or set(criterion)-{"shape_name","old_text"}:
            raise ValueError("Select by exact shape_name, exact old_text, or both")
        page=op.get("slide")
        if type(page) is not int or not 1<=page<=len(source.slides):
            raise ValueError("Select a one-based existing slide")
        matches=[]
        for shape in all_shapes(source.slides[page-1]):
            if "shape_name" in criterion and shape.name!=criterion["shape_name"]:
                continue
            if "old_text" in criterion and (
                not shape.has_text_frame or shape.text!=criterion["old_text"]
            ):
                continue
            matches.append(shape)
        if len(matches)!=1:
            raise ValueError(f"Exact selector identifies {len(matches)} shapes on slide {page}")
        op["shape_id"]=matches[0].shape_id


def prepare_migration(plan,root):
    """Choose only real target layouts, using editable visual placeholders first."""
    if not plan.pop("auto_map",False):
        return
    from pptx import Presentation
    from pptx_parts import Package
    source=Presentation(str(confined(root,plan["start_deck"])))
    targets=Package(confined(root,plan["template"])).layouts()
    selectors=plan.setdefault("slide_layouts",{})
    if not targets:
        raise ValueError("The real target template has no usable layouts")
    editable={"chart":{"chart","obj"},"table":{"tbl","obj"},"picture":{"pic","obj"}}
    for number,slide in enumerate(source.slides,1):
        if str(number) in selectors:
            continue
        slide_shapes=list(slide.shapes)
        assets=[]
        for shape in slide_shapes:
            if shape.has_chart: assets.append("chart")
            elif shape.has_table: assets.append("table")
            elif getattr(shape.shape_type,"name","")=="PICTURE": assets.append("picture")
        body=sum(1 for shape in slide_shapes if shape.has_text_frame and shape.text.strip())
        def rank(pair):
            _, item=pair
            available=[p["type"] for p in item["placeholders"]]
            score=0
            for a in assets:
                special=next(iter(editable[a]-{"obj"}))
                if special in available:
                    available.remove(special); score+=10
                elif "obj" in available:
                    available.remove("obj"); score+=4
            if slide.shapes.title is not None and {"title","ctrTitle"}.intersection(available):
                score+=6
            if number==1 and not assets and "subTitle" in available:
                score+=5
            if body>1 and {"body","obj","subTitle"}.intersection(available):
                score+=3
            if number>1 and item["type"] in {"obj","tx","twoObj"}:
                score+=1
            return score
        selectors[str(number)]=max(targets.items(),key=rank)[0]


def compile_plan(plan,root,route):
    if TOPIC in {"01","03","04"} and "graph_ledger" in plan:
        graph_from_tables(plan,plan.pop("graph_ledger"),root)
    if TOPIC=="02":
        expand_chart_groups(plan,root)
    if TOPIC=="05":
        bind_abstract(plan,root)
    if TOPIC in {"06","08"} and route=="build":
        bind_slide_values(plan,root)
    if TOPIC in {"07","09"} and route in {"edit","adapt"}:
        edit_locator(plan,root)
    if TOPIC in {"07","09"} and route=="adapt":
        prepare_migration(plan,root)
    return allocate_rehearsal(plan) if TOPIC=="08" and route=="build" else None


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    commands=parser.add_subparsers(dest="command",required=True)
    overview=commands.add_parser("paper-index")
    overview.add_argument("source")
    overview.add_argument("--pages",type=int,nargs="+")
    overview.add_argument("--save",type=Path)
    select=commands.add_parser("table-index")
    select.add_argument("source")
    select.add_argument("--sheet")
    select.add_argument("--header-row",type=int,default=1)
    select.add_argument("--save",type=Path)
    compile_=commands.add_parser("run")
    compile_.add_argument("plan",type=Path)
    compile_.add_argument("--compiled",type=Path,default=Path("/app/work/compiled-plan.json"))
    compile_.add_argument("--output",type=Path,default=OUTPUT_ROOT)
    if TOPIC in {"06","07","08","09"}:
        compile_.add_argument("--mode",choices=("build","edit","adapt"),
                              default={"07":"edit","09":"adapt"}.get(TOPIC,"build"))
    for command in (overview,select,compile_):
        command.add_argument("--input-root",type=Path,default=INPUT_ROOT)
    args=parser.parse_args()
    root=args.input_root
    if args.command=="paper-index":
        result=paper_index(root,args.source,args.pages)
    elif args.command=="table-index":
        source={"path":args.source,"header_row":args.header_row}
        if args.sheet: source["sheet"]=args.sheet
        names,rows=read_rows(source,root)
        result={"fields":names,"rows":len(rows),"examples":[{"values":row,"ref":ref} for row,ref in rows[:8]]}
    else:
        plan=read_json(args.plan)
        mode=getattr(args,"mode",None)
        rehearsal=compile_plan(plan,root,mode)
        save_json(args.compiled,plan)
        if TOPIC=="02":
            from charts import render_chart
            result=render_chart(plan,root,args.output)
        elif mode:
            from slides import execute
            result=execute(plan,root,args.output,mode)
        else:
            from draw import build
            result=build(plan,root,args.output,{"01":"schematic","03":"pathway","04":"apparatus","05":"abstract"}[TOPIC])
        if rehearsal:
            save_json(args.output/"rehearsal.json",rehearsal)
            result["artifacts"]["rehearsal"]="rehearsal.json"
            save_json(args.output/"result.json",result)
        result={"status":result.get("status"),"compiled_plan":str(args.compiled),
                "result":str(args.output/"result.json"),"review":result.get("contract_review_required",[])}
        if rehearsal:
            result["rehearsal"]=str(args.output/"rehearsal.json")
    save=getattr(args,"save",None)
    if save: save_json(save,result)
    print(json.dumps(result,ensure_ascii=False,default=str,indent=2))


if __name__=="__main__":
    try:
        main()
    except (ValueError,KeyError,OSError,ImportError,IndexError) as error:
        sys.exit(f"Work stopped for source review: {error}")

