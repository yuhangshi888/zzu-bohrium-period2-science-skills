"""Read a new case, deliver editable artifacts and verify the files actually written."""
from __future__ import annotations

import argparse
from collections import Counter
import csv
import json
from pathlib import Path
import posixpath
import re
import shutil
import subprocess
import sys
import tempfile
from zipfile import BadZipFile, ZipFile
import xml.etree.ElementTree as XML

from common import (INPUT_ROOT, OUTPUT_ROOT, confined, digest, first_tool,
                    normalize_text, numeric, read_json, run, save_json, source_excerpt)

TOPIC = "03"
WORK = Path("/app/work")
SCRIPTS = Path(__file__).resolve().parent
SLIDES = {"06", "07", "08", "09"}
FORMAT_TIPS = {
    "01": "Editable relationship graphic. Confirm the figure class and audience from the task, then bind each node and each directed relation to an input locator.",
    "02": "Editable source-value chart. Verify series conditions, axis units, missing observations and the meaning of intervals against the original source.",
    "03": "Editable non-pathogenic cell-biology figure. Check biological entities, compartments, supported direction, association, inhibition and genuine transport against the original study.",
    "04": "Editable apparatus or route diagram. Walk distinct paths from their physical source to terminal or feedback port and verify process settings and units.",
    "05": "Editable graphical abstract. Select findings supported by the full paper, directly bind the main quantitative contrast and preserve its conditions and limits.",
    "06": "Editable paper presentation. Read the full paper, connect a central question to methods, results and qualified conclusions, and use the actual required master.",
    "07": "Editable presentation. On a revision request, limit changes to the specified existing pages, shapes or data, and compare unrelated content with the original.",
    "08": "Editable talk with notes. Check audience, slide count, per-page evidence, transitions, actual available speaking time and the place for questions.",
    "09": "Editable presentation using the supplied template. Check original content, layout/master identity, font visibility, native charts and aspect ratio after migration.",
}


def obj(value):
    return value if isinstance(value, dict) else {}


def arr(value):
    return value if isinstance(value, list) else []


def tag(element):
    return element.tag.rsplit("}", 1)[-1]


def package_slides(path):
    """Read actual slide order and editable objects from the native OOXML package."""
    with ZipFile(path) as z:
        source = XML.fromstring(z.read("ppt/presentation.xml"))
        relationships = XML.fromstring(z.read("ppt/_rels/presentation.xml.rels"))
        targets = {r.get("Id"): str(r.get("Target")) for r in relationships
                   if r.get("TargetMode") != "External" and str(r.get("Type")).endswith("/slide")}
        listing = source.find("{*}sldIdLst")
        size = source.find("{*}sldSz")
        slides = []
        for index, entry in enumerate(listing if listing is not None else [], 1):
            rel = next((val for key, val in entry.attrib.items() if key.endswith("}id")), None)
            if rel not in targets:
                raise ValueError(f"Slide {index} has no internal package relationship")
            target = targets[rel]
            part = target.lstrip("/") if target.startswith("/") else posixpath.normpath("ppt/" + target)
            page = XML.fromstring(z.read(part))
            types = Counter(tag(el) for el in page.iter() if tag(el) in {"sp", "cxnSp", "pic", "tbl", "chart"})
            shaped = []
            for el in page.iter():
                if tag(el) not in {"sp", "cxnSp", "pic", "graphicFrame"}:
                    continue
                identity = next(el.iterfind(".//{*}cNvPr"), None)
                if identity is None:
                    continue
                text = " ".join(entry.text or "" for entry in el.iterfind(".//{*}t"))
                ph = next(el.iterfind(".//{*}ph"), None)
                shaped.append({"id": identity.get("id"), "name": identity.get("name"),
                               "text": text, "placeholder": ph.get("type", "body") if ph is not None else None})
            slides.append({"slide": index, "part": part, "types": dict(types), "shapes": shaped})
        root = {"slides": slides, "slide_count": len(slides)}
        if size is not None:
            root["slide_size_emu"] = [size.get("cx"), size.get("cy")]
        return root


def pdf_extract(path):
    """Produce physical page locators and preserve pages with missing text separately."""
    if tool := first_tool("pdftotext"):
        result = run([tool, "-layout", path, "-"], timeout=20, check=False)
        if result.returncode == 0 and result.stdout:
            parts = result.stdout.split("\f")
            if parts and not parts[-1].strip():
                parts.pop()
            if parts:
                return parts
    try:
        import pypdfium2
    except ImportError:
        from pypdf import PdfReader
        reader = PdfReader(path)
        if len(reader.pages) > 160:
            raise ValueError("Use explicitly selected PDF pages for documents over 160 pages")
        return [page.extract_text() or "" for page in reader.pages]
    doc = pypdfium2.PdfDocument(path)
    try:
        if len(doc) > 160:
            raise ValueError("Use explicitly selected PDF pages for documents over 160 pages")
        data = []
        for page in doc:
            text = page.get_textpage()
            try:
                data.append(text.get_text_range() or "")
            finally:
                text.close()
                page.close()
        return data
    finally:
        doc.close()


def pdf_count(path):
    if exe := first_tool("pdfinfo"):
        result = run([exe, path], timeout=10, check=False)
        match = re.search(r"^Pages:\s+(\d+)\s*$", result.stdout, re.M)
        if result.returncode == 0 and match:
            return int(match[1])
    try:
        import pypdfium2
    except ImportError:
        from pypdf import PdfReader
        return len(PdfReader(path).pages)
    doc = pypdfium2.PdfDocument(path)
    try:
        return len(doc)
    finally:
        doc.close()


def bounded_string(value, n=110):
    value = str(value or "")
    return value if len(value) <= n else value[: n - 1] + "…"


def table_open(path):
    limit = 8
    if path.suffix.lower() in {".csv", ".tsv"}:
        with path.open(encoding="utf-8-sig", newline="") as f:
            sample = f.read(8192)
            f.seek(0)
            sep = "\t" if path.suffix.lower() == ".tsv" else ","
            try:
                sep = csv.Sniffer().sniff(sample, delimiters=",\t;|").delimiter
            except csv.Error:
                pass
            reader = csv.reader(f, delimiter=sep)
            rows = []
            for vals in reader:
                rows.append({"line_end": reader.line_num, "cells": [bounded_string(v) for v in vals[:25]]})
                if len(rows) == limit:
                    break
        return {"delimiter": sep, "initial_rows": rows}
    from openpyxl import load_workbook
    doc = load_workbook(path, read_only=True, data_only=True)
    try:
        return {"sheets": [
            {"name": sheet.title, "rows": sheet.max_row, "columns": sheet.max_column,
             "initial_rows": [{"row": i, "cells": [bounded_string(v) for v in row]}
                              for i, row in enumerate(sheet.iter_rows(min_row=1, max_row=limit,
                                                                     max_col=min(sheet.max_column or 16, 25),
                                                                     values_only=True), 1)]}
            for sheet in doc.worksheets[:8]]}
    finally:
        doc.close()


def result_schema(contract):
    """Recognize the result schema or documented field list without inventing field values."""
    if isinstance(contract, list):
        specs = {}
        for item in contract:
            if isinstance(item, str):
                specs[item] = {}
            elif isinstance(item, dict):
                name = item.get("name") or item.get("field") or item.get("key")
                if isinstance(name, str):
                    specs[name] = item
        return {"type": "object", "required": list(specs), "properties": specs}
    if not isinstance(contract, dict):
        return {}
    for key in ("result_json_schema", "json_schema", "result_json", "schema"):
        if isinstance(contract.get(key), (dict, list)):
            wrapped = result_schema(contract[key])
            if wrapped:
                return wrapped
    if any(key in contract for key in ("properties", "allOf", "anyOf", "oneOf", "$ref")):
        return contract.copy()
    for key in ("required_output_fields", "required_result_fields", "required_fields", "result_fields", "fields", "required"):
        fields = contract.get(key)
        if isinstance(fields, dict):
            return {"type": "object", "required": list(fields), "properties": fields}
        if isinstance(fields, list):
            return result_schema(fields)
    return {}


def start(root, work, eager):
    case_path, task_path = root / "case.json", root / "task.md"
    if not case_path.is_file() or not task_path.is_file():
        raise ValueError("The case needs its original case.json and task.md. Inspect the real input mount.")
    case = read_json(case_path)
    if not isinstance(case, dict):
        raise ValueError("case.json must be a JSON object")
    task = task_path.read_text(encoding="utf-8-sig")
    work.mkdir(parents=True, exist_ok=True)
    (work / "task-original.md").write_text(task, encoding="utf-8")
    inventory = []
    max_file_inspection = 12
    for i, path in enumerate(sorted(root.rglob("*")), 1):
        if not path.is_file() or path.is_symlink():
            continue
        relative = path.relative_to(root).as_posix()
        if not path.resolve().is_relative_to(root.resolve()):
            continue
        suffix = path.suffix.lower()
        row = {"path": relative, "bytes": path.stat().st_size, "type": suffix.lstrip(".")}
        inventory.append(row)
        asset = f"source-{i:03d}"
        try:
            if eager and suffix in {".pdf", ".pptx", ".potx", ".csv", ".tsv", ".xlsx", ".xlsm"} and max_file_inspection > 0:
                max_file_inspection -= 1
                if suffix == ".pdf":
                    n = pdf_count(path)
                    row["pages"] = n
                    if n > 160 or row["bytes"] > 40_000_000:
                        row["read_status"] = "Read relevant pages through the page extraction tool."
                        continue
                    pages = pdf_extract(path)
                    row["empty_text_pages"] = [j for j, page in enumerate(pages, 1) if not page.strip()]
                    captions = []
                    for j, page in enumerate(pages, 1):
                        matches = re.findall(
                            r"^\s*((?:Extended Data\s+)?(?:Fig(?:ure)?\.?|Table)\s+[S]?[0-9]+[a-z]?\b[^\n]*)",
                            page, re.I | re.M)
                        captions.extend({"page": j, "candidate": bounded_string(line.strip(), 200)}
                                        for line in matches[:8])
                    if len(pages) != n:
                        row["read_status"] = f"Extracted {len(pages)} text sections for {n} physical pages. Verify page locators visually."
                    row["caption_candidates"] = captions[:20]
                    outfile = asset + "-pages.txt"
                    (work / outfile).write_text(
                        "".join(f"\n===== {relative} | page {j} =====\n{page}\n"
                                for j, page in enumerate(pages, 1)), encoding="utf-8")
                    row["reading_file"] = outfile
                elif suffix in {".pptx", ".potx"}:
                    native = package_slides(path)
                    row["slides"] = native["slide_count"]
                    row["reading_file"] = asset + "-slides.json"
                    save_json(work / row["reading_file"], native)
                else:
                    row["sample"] = table_open(path)
        except (OSError, ValueError, KeyError, RuntimeError, IndexError, ImportError, XML.ParseError,
                subprocess.TimeoutExpired, BadZipFile) as error:
            row["read_status"] = bounded_string(str(error), 230)
    schema = result_schema(case.get("output_contract"))
    order = {"case_id": case.get("case_id", case.get("id")), "task_path": "task-original.md",
             "input_root": str(root), "topic": FORMAT_TIPS[TOPIC],
             "result_contract": case.get("output_contract"), "required_result_keys": schema.get("required", []),
             "case_context": {k: v for k, v in case.items() if k != "output_contract"},
             "files": inventory}
    save_json(work / "work-order.json", order)
    brief = [{k: v for k, v in row.items() if k in {"path", "type", "pages", "slides", "reading_file", "read_status"}}
             for row in inventory[:60]]
    return {"order": str(work / "work-order.json"), "task": str(work / "task-original.md"),
            "case_id": order["case_id"], "files": brief, "explicit_result_keys": order["required_result_keys"],
            "next": "Read the original task and the primary materials before writing the editable plan."}


TYPE = {
    "object": lambda v: isinstance(v, dict), "array": lambda v: isinstance(v, list),
    "number": lambda v: type(v) in (float, int), "integer": lambda v: type(v) is int,
    "string": lambda v: isinstance(v, str), "boolean": lambda v: type(v) is bool,
    "null": lambda v: v is None,
}


def schema_issues(value, schema, path="$", base=None, depth=0):
    """Verify standard local structural constraints. Unknown formats need human review."""
    if schema is True or schema is None:
        return []
    if schema is False:
        return [f"{path} forbids any value"]
    if isinstance(schema, str):
        schema = {"type": schema} if schema in TYPE else {}
    if not isinstance(schema, dict):
        return []
    if depth > 24:
        return [f"{path} schema nesting exceeded the supported depth"]
    base = schema if base is None else base
    reasons = []
    if ref := schema.get("$ref"):
        target = base
        try:
            if not isinstance(ref, str) or not ref.startswith("#/"):
                raise KeyError
            for name in ref[2:].split("/"):
                target = target[name.replace("~1", "/").replace("~0", "~")]
        except (TypeError, KeyError, IndexError):
            return [f"{path} has a schema reference that needs review"]
        reasons.extend(schema_issues(value, target, path, base, depth + 1))
    kinds = schema.get("type")
    if isinstance(kinds, str):
        kinds = [kinds]
    if isinstance(kinds, list) and kinds:
        known = [kind for kind in kinds if isinstance(kind, str) and kind in TYPE]
        if known and not any(TYPE[kind](value) for kind in known):
            return reasons + [f"{path} has the wrong type, expected {' or '.join(known)}"]
    for op in ("allOf", "anyOf", "oneOf"):
        options = arr(schema.get(op))
        if options:
            matches = [schema_issues(value, option, path, base, depth + 1) for option in options]
            if op == "allOf":
                reasons.extend(reason for branch in matches for reason in branch)
            if (op == "anyOf" and all(matches)) or (op == "oneOf" and matches.count([]) != 1):
                reasons.append(f"{path} does not satisfy {op}")
    def same(left, right):
        return json.dumps(left, ensure_ascii=False, sort_keys=True) == json.dumps(right, ensure_ascii=False, sort_keys=True)

    if "const" in schema and not same(value, schema["const"]):
        reasons.append(f"{path} does not match its fixed value")
    if isinstance(schema.get("enum"), list) and not any(same(value, x) for x in schema["enum"]):
        reasons.append(f"{path} is outside the allowed values")
    if isinstance(value, dict):
        props = obj(schema.get("properties"))
        for key in arr(schema.get("required")):
            if isinstance(key, str) and key not in value:
                reasons.append(f"{path}.{key} missing")
        for key, item in value.items():
            if key in props:
                reasons.extend(schema_issues(item, props[key], f"{path}.{key}", base, depth + 1))
            elif schema.get("additionalProperties") is False:
                reasons.append(f"{path}.{key} is an extra field")
    if isinstance(value, list):
        if "items" in schema and not isinstance(schema["items"], list):
            for i, item in enumerate(value):
                reasons.extend(schema_issues(item, schema["items"], f"{path}[{i}]", base, depth + 1))
        if schema.get("uniqueItems") and len({json.dumps(x, sort_keys=True) for x in value}) < len(value):
            reasons.append(f"{path} contains duplicate entries")
    for name, typ, value_func in (("Length", str, len), ("Items", list, len), ("Properties", dict, len)):
        if isinstance(value, typ):
            for prefix, compare in (("min", lambda a,b: a < b), ("max", lambda a,b: a > b)):
                limit = schema.get(prefix + name)
                if isinstance(limit, int) and compare(value_func(value), limit):
                    reasons.append(f"{path} violates {prefix + name}={limit}")
    if type(value) in (float, int):
        for spec, invalid in (("minimum", lambda a,b: a < b), ("maximum", lambda a,b: a > b),
                              ("exclusiveMinimum", lambda a,b: a <= b), ("exclusiveMaximum", lambda a,b: a >= b)):
            criterion = schema.get(spec)
            if type(criterion) in (float, int) and invalid(value, criterion):
                reasons.append(f"{path} violates {spec}={criterion}")
    if isinstance(value, str) and isinstance(schema.get("pattern"), str):
        try:
            if len(schema["pattern"]) > 300 or re.search(schema["pattern"], value[:20000]) is None:
                reasons.append(f"{path} needs review against its declared pattern")
        except re.error:
            reasons.append(f"{path} has a pattern that needs review")
    return reasons


ART_NAME = re.compile(r"^[\w .@-]+(?:/[\w .@-]+)*\.(?:svg|png|pdf|pptx|json|csv|tsv|md|xlsx|tiff|tex|drawio|jpg)$", re.I)


def artifact_paths(initial):
    if isinstance(initial, str) and ART_NAME.fullmatch(initial.strip()):
        yield initial.strip()
    elif isinstance(initial, (list, dict)):
        for item in initial if isinstance(initial, list) else initial.values():
            yield from artifact_paths(item)


def real_path(directory, name):
    q = confined(directory, name)
    if not q.stat().st_size:
        raise ValueError(f"Empty output file {name}")
    return q


def svg_checks(path, out):
    root = XML.parse(path).getroot()
    if tag(root) != "svg":
        raise ValueError("The editable figure file has no SVG root")
    elems = list(root.iter())
    names = [el.get("id") for el in elems if el.get("id")]
    types = Counter(tag(el) for el in elems)
    errors = []
    if len(names) != len(set(names)):
        errors.append("SVG has duplicate IDs")
    if not (types["text"] or sum(types[k] for k in ("rect", "circle", "ellipse", "line", "path", "polyline", "polygon"))):
        errors.append("SVG has no inspectable editable graphic elements")
    counts = {"editable_text_objects": types["text"], "vector_path_objects": types["path"],
              "embedded_image_objects": types["image"], "identified_objects": len(names)}
    if (out / "figure-map.json").is_file():
        fmap = read_json(out / "figure-map.json")
        for relation in arr(fmap.get("relations")):
            ident = relation.get("id")
            el = next((e for e in elems if e.get("id") == ident or e.get("id") == f"edge-{ident}"), None)
            if el is None:
                errors.append(f"Mapped relation {ident} is absent from the actual SVG")
                continue
            marked = [e.get("marker-end") for e in el.iter() if e.get("marker-end")]
            kind = relation.get("kind")
            if kind in {"binding", "interaction"} and marked:
                errors.append(f"Undirected relation {ident} has a directional marker")
            if kind == "inhibition" and not any("bar-" in value for value in marked):
                errors.append(f"Inhibition {ident} lacks the inhibition marker")
            if el.get("data-source") != f"node-{relation.get('source')}" or el.get("data-target") != f"node-{relation.get('target')}":
                errors.append(f"Published relation {ident} disagrees with mapped endpoints")
        by_id = {el.get("id"): el for el in elems if el.get("id")}
        for node, entity_type in obj(fmap.get("entity_encoding")).items():
            drawing, legend = by_id.get("node-"+node), by_id.get("entity-legend-"+entity_type)
            if drawing is None or drawing.get("data-entity-type") != entity_type or legend is None:
                errors.append(f"Editable entity type or visible legend is missing for {node}")
        for node, measurement in obj(fmap.get("measurements")).items():
            drawing = by_id.get("node-"+node)
            if drawing is None or drawing.get("data-measurement") != str(measurement["value"]) or drawing.get("data-unit") != measurement["unit"]:
                errors.append(f"Published data badge differs from its recorded source for {node}")
        counts["typed_biological_entities"] = len(obj(fmap.get("entity_encoding")))
        counts["published_source_measurements"] = len(obj(fmap.get("measurements")))
        counts["mapped_relations"] = len(arr(fmap.get("relations")))
        counts["mapped_abstract_panels"] = len(arr(fmap.get("layout_boxes")))
    if (out / "chart-map.json").is_file():
        cmap = read_json(out / "chart-map.json")
        points = 0
        for panel in arr(cmap.get("panels")):
            for group in arr(panel.get("groups")):
                ident = str(group.get("id"))
                entries = arr(group.get("points"))
                points += len(entries)
                if panel.get("kind") in {"bar", "stacked_bar"}:
                    errors.extend(f"Mapped mark {point.get('id')} is absent from the actual SVG"
                                  for point in entries if point.get("id") not in names)
                elif entries and not any(key == ident or key.startswith(ident + "-") for key in names):
                    errors.append(f"Mapped series {ident} is absent from the actual SVG")
        counts["mapped_chart_points"] = points
    return counts, errors


def chart_source_check(root, out, plan):
    """Reconcile mapped values with another read of the original tabular records."""
    if not (out / "chart-map.json").is_file():
        return 0, []
    import math
    from charts import table_rows
    mapped = read_json(out / "chart-map.json")
    verified, errors = 0, []
    specs = plan.get("panels", [plan])
    for panel, spec in zip(arr(mapped.get("panels")), specs):
        if "source" not in spec:
            continue
        by_location = {(ref["path"], ref["locator"]): row
                       for row, refs in table_rows(spec["source"], root) for ref in refs}
        for j, group in enumerate(arr(panel.get("groups"))):
            choices = arr(spec.get("series"))
            interval = obj(obj(choices[j]).get("error")) if j < len(choices) else {}
            for point in arr(group.get("points")):
                refs = arr(point.get("refs"))
                candidates = [by_location[(ref["path"], ref["locator"])] for ref in refs
                              if (ref.get("path"), ref.get("locator")) in by_location]
                if len(candidates) != 1:
                    errors.append(f"Cannot resolve one original record for {point['id']}")
                    continue
                values, fields, row = point["values"], point["fields"], candidates[0]
                try:
                    x = row[fields["x"]]
                    x = numeric(x, "x") if panel.get("x_type") == "number" else str(x)
                    y = row[fields["y"]]
                    invalid = x != values["x"] or any(str(row[k]).strip() != str(w).strip()
                                                     for k, w in obj(group.get("selection")).items())
                    if values["y"] is not None:
                        invalid |= numeric(y, "y") != values["y"]
                    if "row_label" in fields:
                        invalid |= str(row[fields["row_label"]]) != values.get("row_label")
                    if "endpoints" in values:
                        lo, hi = values["endpoints"]
                        original_lo = numeric(row[fields["error_low"]], "lower interval source")
                        original_hi = numeric(row[fields["error_high"]], "upper interval source")
                        y = values["y"]
                        direct = math.isclose(lo, original_lo, abs_tol=1e-12) and math.isclose(hi, original_hi, abs_tol=1e-12)
                        delta = math.isclose(lo, y-original_lo, abs_tol=1e-12) and math.isclose(hi, y+original_hi, abs_tol=1e-12)
                        expected = delta if interval.get("column") or interval.get("mode") == "delta" else (
                            direct if interval.get("mode") == "bounds" else (direct or delta))
                        invalid |= not expected or not lo <= y <= hi
                except (TypeError, KeyError, ValueError):
                    invalid = True
                if invalid:
                    errors.append(f"Original coordinates, group or error bounds differ for {point['id']}")
                else:
                    verified += 1
    return verified, errors


def provenance_checks(root, out):
    path = out / "provenance.json"
    if not path.is_file():
        return {}, ["Provenance ledger is missing"], []
    ledger = obj(read_json(path))
    errors, observations, exact = [], [], set()
    for filename, details in obj(ledger.get("files")).items():
        try:
            file = confined(root, filename)
            if obj(details).get("sha256") != digest(file):
                errors.append(f"Source content changed for {filename}")
        except (OSError, ValueError):
            errors.append(f"Could not open catalogued input {filename}")
    raw = arr(ledger.get("by_target"))
    linked = set()
    excerpt_cache = {}
    for evidence in raw:
        if not isinstance(evidence, dict):
            errors.append("Malformed source reference")
            continue
        filename, locator, target = evidence.get("path"), evidence.get("locator"), evidence.get("target")
        if not all(isinstance(s, str) and s.strip() for s in [filename, locator, target]):
            errors.append("A source linkage is missing its path, locator or target ID")
            continue
        linked.add((filename, locator))
        quote = evidence.get("quote")
        if not isinstance(quote, str) or not quote.strip():
            continue
        try:
            key = (filename, locator)
            if key not in excerpt_cache:
                excerpt_cache[key] = source_excerpt(confined(root, filename), locator)
            excerpt = excerpt_cache[key]
            if not excerpt or not excerpt.strip():
                observations.append(f"Read the original image or page for {filename}#{locator}")
            elif normalize_text(quote) in normalize_text(excerpt):
                exact.add(key)
            else:
                errors.append(f"Quoted content could not be reproduced from {filename}#{locator}")
        except (OSError, ValueError, RuntimeError, ImportError, IndexError, subprocess.TimeoutExpired):
            observations.append(f"Repeat the source read for {filename}#{locator}")
    if not raw:
        errors.append("The artifact has no input-linked evidence in the ledger")
    return ({"distinct_source_locations": len(linked), "quotes_read_back": len(exact),
             "source_files": len(obj(ledger.get("files"))), "linked_objects": len(raw)},
            list(dict.fromkeys(errors)), list(dict.fromkeys(observations)))


def audit(root, out, plan, apply):
    case = obj(read_json(root / "case.json"))
    result_path = out / "result.json"
    if not result_path.is_file():
        return {"status": "blocked", "blocking": ["result.json is missing"]}
    initial = read_json(result_path)
    if not isinstance(initial, dict):
        return {"status": "blocked", "blocking": ["result.json does not contain a JSON object"]}
    doc = initial.copy()
    schema = result_schema(case.get("output_contract"))
    declared_id = case.get("case_id", case.get("id"))
    if doc.get("case_id") is not None and doc["case_id"] != declared_id:
        return {"status": "blocked", "blocking": ["result.json has a different case_id from the input"]}
    doc["case_id"] = declared_id
    problems = [] if declared_id is not None else ["Input case identifier is absent"]
    audit_checks = {}
    proof, ledger_issues, flags = provenance_checks(root, out)
    audit_checks["evidence"] = proof
    problems.extend(ledger_issues)
    artifacts = obj(initial.get("artifacts"))
    for key, value in obj(plan.get("contract_values")).items():
        if key not in {"case_id", "status"}:
            doc[key] = value
    if schema.get("additionalProperties") is False and isinstance(schema.get("properties"), dict):
        doc = {k: v for k, v in doc.items() if k in schema["properties"] or k == "case_id"}
    paths = set(artifact_paths(artifacts))
    for spec in (case, obj(case.get("output_contract"))):
        for key in ("required_artifacts", "required_files", "expected_artifacts"):
            paths.update(artifact_paths(spec.get(key)))
    if not artifacts:
        paths.update(p.relative_to(out).as_posix() for p in out.rglob("*")
                     if p.is_file() and p.suffix.lower() in {".svg", ".pptx", ".png", ".pdf"})
    editable = [name for name in sorted(paths) if name.lower().endswith(".pptx" if TOPIC in SLIDES else ".svg")]
    pdfs = [name for name in sorted(paths) if name.lower().endswith(".pdf")]
    pngs = [name for name in sorted(paths) if name.lower().endswith(".png")]
    preview_names = set(artifact_paths(artifacts.get("preview"))) or set(pngs)
    valid_previews = set()
    if not editable:
        problems.append("Expected editable source document is missing from the deliverables")
    if not pdfs:
        problems.append("There is no rendered PDF")
    if not pngs:
        problems.append("There is no rendered image preview")
    for name in sorted(paths):
        try:
            file = real_path(out, name)
            if name.lower().endswith(".png"):
                with file.open("rb") as f:
                    header = f.read(24)
                if header[:8] != b"\x89PNG\r\n\x1a\n" or header[12:16] != b"IHDR" or not all(
                        int.from_bytes(header[i:i+4], "big") > 0 for i in (16, 20)):
                    problems.append(f"PNG header or dimensions are invalid in {name}")
                elif name in preview_names:
                    valid_previews.add(name)
        except (OSError, ValueError) as error:
            problems.append(str(error))
    for name in editable:
        try:
            file = real_path(out, name)
            if TOPIC in SLIDES:
                native = package_slides(file)
                actual_count = native["slide_count"]
                count_contract = plan.get("expected_slides")
                audit_checks["editable_slides"] = {"pages": actual_count,
                                                   "native_elements": dict(sum((Counter(s["types"]) for s in native["slides"]), Counter()))}
                if count_contract is not None and actual_count != int(count_contract):
                    problems.append(f"Actual deck has {actual_count} pages, expected {count_contract}")
                if not actual_count:
                    problems.append("The editable presentation has no slides")
                if len(valid_previews) < actual_count:
                    problems.append("At least one actual slide has no rendered image preview")
                for pdf in pdfs:
                    count = pdf_count(real_path(out, pdf))
                    audit_checks["rendered_pages"] = count
                    if count != actual_count:
                        problems.append(f"PDF has {count} pages for {actual_count} editable slides")
                history = obj(read_json(out / "deck-audit.json")) if (out / "deck-audit.json").is_file() else {}
                if history.get("unexpected_changes"):
                    problems.append(f"Unexpected edits in source pages {history['unexpected_changes']}")
                if plan.get("template") and history.get("template_masters_retained") == 0:
                    problems.append("The actual deck retained no masters from the requested template")
                if (out / "rehearsal.json").is_file():
                    timing = obj(read_json(out / "rehearsal.json"))
                    speaking = sum(item["seconds"] for item in arr(timing.get("allocation")))
                    if speaking + timing.get("reserve_seconds", 0) != timing.get("requested_total_seconds"):
                        problems.append("Rehearsal time and reserve do not match the declared duration")
            else:
                audit_checks["editable_svg"], errors = svg_checks(file, out)
                problems.extend(errors)
                audit_checks["rendered_pages"] = [pdf_count(real_path(out, p)) for p in pdfs]
                if pdfs and not all(pages >= 1 for pages in audit_checks["rendered_pages"]):
                    problems.append("At least one figure PDF contains no pages")
        except (OSError, ValueError, RuntimeError, IndexError, KeyError, ImportError, XML.ParseError,
                subprocess.TimeoutExpired, BadZipFile) as error:
            problems.append(f"Independent output readback for {name} failed with {error}")
    if TOPIC == "02":
        try:
            count, errors = chart_source_check(root, out, plan)
            audit_checks["chart_rows_read_back"] = count
            problems.extend(errors)
        except (OSError, ValueError, KeyError, StopIteration, ImportError) as error:
            problems.append(f"Could not reconcile the plotted values with the original table. {error}")
    if "contract_review_required" in doc and schema and not schema_issues(doc, schema):
        doc.pop("contract_review_required", None)
    if schema:
        problems.extend(schema_issues(doc, schema))
    elif case.get("output_contract"):
        flags.append("Check the original narrative output contract field by field")
    if "status" in doc and (problems or flags) and doc.get("status") == "complete":
        declared = obj(obj(schema.get("properties")).get("status"))
        if not schema_issues("partial", declared):
            doc["status"] = "partial"
    report = {"status": "revise" if problems else "review_sources" if flags else "structural_checks_passed",
              "case_id": declared_id, "checks": audit_checks, "blocking": list(dict.fromkeys(problems)),
              "reader_review": list(dict.fromkeys(flags)),
              "review_scope": "The report checks actual files and exact quoted spans. The scientific meaning and rendered readability require independent review."}
    if apply:
        save_json(out / "verification.json", report)
        save_json(result_path, doc)
    return report


def build(root, out, work, plan_path, mode):
    plan = read_json(plan_path)
    if not isinstance(plan, dict):
        raise ValueError("The plan must be a JSON object")
    if TOPIC in SLIDES and not mode:
        if plan.get("start_deck") and plan.get("template"):
            raise ValueError("Select edit or adapt explicitly when both a starting deck and a template are supplied")
        mode = "edit" if plan.get("start_deck") else "build"
    command = [sys.executable, str(SCRIPTS / "studio.py"), "run", str(plan_path), "--input-root", str(root)]
    if mode and TOPIC in SLIDES:
        command += ["--mode", mode]
    work.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=work, prefix="attempt-") as attempt:
        stage = Path(attempt)
        command += ["--output", str(stage), "--compiled", str(work / "compiled-plan.json")]
        result = run(command, timeout=240, check=False)
        if result.returncode != 0 or not (stage / "result.json").is_file():
            return {"status": "generation_failed", "reason": (result.stderr or result.stdout)[-2200:],
                    "earlier_result_preserved": (out / "result.json").is_file()}
        report = audit(root, stage, read_json(work / "compiled-plan.json"), True)
        if report["status"] == "blocked":
            return report
        saved = out / "verification.json"
        if report["blocking"] and saved.is_file():
            earlier = read_json(saved)
            earlier_count = len(arr(obj(earlier).get("blocking")))
            if obj(earlier).get("case_id") == report.get("case_id") and earlier_count < len(report["blocking"]):
                save_json(work / "rejected-candidate-review.json", report)
                return {**report, "earlier_result_preserved": True}
        files = {p.relative_to(stage).as_posix(): p for p in stage.rglob("*") if p.is_file() and not p.is_symlink()}
        previous = work / "published-artifacts.json"
        known = obj(read_json(previous)) if previous.is_file() else {}
        # Keep unrelated files. Remove only unchanged outputs owned by this runner.
        for relative, checksum in known.items():
            if relative not in files:
                try:
                    prior = confined(out, relative)
                    if digest(prior) == checksum:
                        prior.unlink()
                except (ValueError, OSError):
                    pass
        published = {}
        for relative in sorted(files, key=lambda name: (name == "result.json", name)):
            destination = confined(out, relative, must_exist=False)
            destination.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(prefix=".delivery-", dir=destination.parent, delete=False) as temp:
                staged_file = Path(temp.name)
                try:
                    with files[relative].open("rb") as source:
                        shutil.copyfileobj(source, temp)
                    temp.close()
                    staged_file.replace(destination)
                finally:
                    staged_file.unlink(missing_ok=True)
            published[relative] = digest(destination)
        save_json(previous, published)
    return {**report, "result": str(out / "result.json"), "verification": str(out / "verification.json")}


def cli():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    prep = commands.add_parser("start")
    prep.add_argument("--inventory-only", action="store_true")
    make = commands.add_parser("build")
    make.add_argument("plan", type=Path)
    make.add_argument("--mode", choices=("build", "edit", "adapt"))
    check = commands.add_parser("review")
    check.add_argument("--plan", type=Path)
    check.add_argument("--apply", action="store_true")
    for sub in [prep, make, check]:
        sub.add_argument("--input-root", type=Path, default=INPUT_ROOT)
        sub.add_argument("--work", type=Path, default=WORK)
        sub.add_argument("--output", type=Path, default=OUTPUT_ROOT)
    args = parser.parse_args()
    if args.command == "start":
        report = start(args.input_root, args.work, not args.inventory_only)
    elif args.command == "build":
        report = build(args.input_root, args.output, args.work, args.plan, args.mode)
    else:
        plan = read_json(args.plan) if args.plan else {}
        report = audit(args.input_root, args.output, plan, args.apply)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 1 if report.get("status") in {"blocked", "generation_failed"} else 0


if __name__ == "__main__":
    try:
        sys.exit(cli())
    except (OSError, ValueError, KeyError, RuntimeError, TypeError, IndexError, ImportError,
            XML.ParseError, subprocess.TimeoutExpired, BadZipFile) as error:
        sys.exit(f"Read the case workspace before continuing. {error}")
