"""Filesystem, source evidence, and result contract utilities for Playground Skills."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from typing import Any
import unicodedata


OUTPUT_ROOT = Path("/app/output")
INPUT_ROOT = Path("/input")
MAX_TEXT = 24_000
ALLOWED_FILES = {
    ".csv", ".tsv", ".xlsx", ".xlsm", ".json", ".jsonl", ".xml", ".md", ".txt",
    ".tex", ".pdf", ".pptx", ".potx", ".docx", ".svg", ".png", ".jpg", ".jpeg",
    ".tif", ".tiff", ".drawio", ".bib", ".npy", ".npz", ".parquet", ".yaml", ".yml",
}


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def save_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(value, stream, indent=2, ensure_ascii=False, allow_nan=False)
            stream.write("\n")
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.remove(temporary)


def digest(path: Path) -> str:
    checksum = hashlib.sha256()
    with path.open("rb") as stream:
        for data in iter(lambda: stream.read(65536), b""):
            checksum.update(data)
    return checksum.hexdigest()


def confined(root: Path, label: str | Path, must_exist: bool = True) -> Path:
    root = root.resolve()
    child = (root / label).resolve()
    if not child.is_relative_to(root):
        raise ValueError(f"Path leaves {root.name}: {label}")
    if must_exist and not child.is_file():
        raise FileNotFoundError(f"Missing input file: {label}")
    return child


def run(command, timeout=60, *, check=True):
    response = subprocess.run(
        [str(part) for part in command], capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=timeout,
    )
    if check and response.returncode:
        explanation = (response.stderr or response.stdout).strip()
        raise RuntimeError(f"{Path(str(command[0])).name}: {explanation[:650]}")
    return response


def first_tool(*names):
    return next((path for name in names if (path := shutil.which(name))), None)


def normalize_text(text: str) -> str:
    text = unicodedata.normalize("NFKC", str(text))
    return re.sub(r"\s+", "", text).casefold()


def sequence(value: Any) -> list:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def unique(items):
    seen = set()
    for item in items:
        key = json.dumps(item, sort_keys=True, ensure_ascii=False)
        if key not in seen:
            yield item
            seen.add(key)


def label_units(text):
    """Approximate visual units; actual PPT and PDF are rendered separately."""
    return sum(
        1.0 if unicodedata.east_asian_width(ch) in "WF" else
        0.28 if ch in " ilI.,:;'|" else 0.8 if ch in "MW@%" else 0.56
        for ch in text if not unicodedata.combining(ch)
    )


def wrap(text: str, capacity: float, max_lines=None) -> list[str]:
    groups = re.findall(r"[A-Za-z0-9_.%μÅ±+−]+(?:-[A-Za-z0-9_.]+)*|.", str(text), re.S)
    result = []
    line = ""
    for group in groups:
        if group == "\n":
            result.append(line.rstrip())
            line = ""
            continue
        if label_units(line + group) > capacity and line.strip():
            result.append(line.rstrip())
            line = group.lstrip()
        else:
            line += group
    if line.strip() or not result:
        result.append(line.rstrip())
    if max_lines is not None and len(result) > max_lines:
        raise ValueError(f"Label requires {len(result)} lines, limit {max_lines}: {text}")
    return result


def numeric(value: Any, name: str) -> float:
    if isinstance(value, bool) or value is None:
        raise ValueError(f"{name}: finite numeric value required")
    val = float(str(value).strip().replace("−", "-"))
    if not math.isfinite(val):
        raise ValueError(f"{name}: finite numeric value required")
    return val


def pdf_page_text(path: Path, page: int) -> str:
    if page < 1:
        raise ValueError("Page numbers are one-based")
    if (program := first_tool("pdftotext")):
        return run([program, "-f", page, "-l", page, "-layout", path, "-"]).stdout
    try:
        from pypdf import PdfReader
        reader = PdfReader(path)
        return reader.pages[page - 1].extract_text() or ""
    except ImportError:
        import pypdfium2
        document = pypdfium2.PdfDocument(path)
        try:
            return document[page - 1].get_textpage().get_text_range()
        finally:
            document.close()


def source_excerpt(path: Path, locator: str) -> str | None:
    page = re.search(r"(?:\bpage|(?:^|[ #])p)\s*[.= ]*\s*(\d+)", locator, re.I)
    if path.suffix.lower() == ".pdf":
        return pdf_page_text(path, int(page[1])) if page else None
    if path.suffix.lower() not in {".csv", ".tsv", ".json", ".md", ".txt", ".tex", ".svg"}:
        return None
    if path.stat().st_size > 16_000_000:
        return None
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    lines = re.search(r"\b(?:line|lines|row|rows|L)\s*[ =:]?\s*(\d+)(?:\s*(?:-|–|:)\s*(\d+))?", locator, re.I)
    if lines:
        start, end = int(lines[1]), int(lines[2] or lines[1])
        if start < 1 or end < start:
            raise ValueError("Text line ranges use one-based coordinates")
        text = "\n".join(text.splitlines()[start - 1:end])
    return text


class Evidence:
    """Keep many-to-many links between artifact objects and actual input."""

    def __init__(self, root: Path):
        self.root = root.resolve()
        self.links: list[dict] = []
        self.warnings: list[str] = []
        self._located: dict = {}
        self._files: dict = {}

    def add(self, target: str, value, required=False) -> list[dict]:
        validated = []
        for ref in sequence(value):
            if not isinstance(ref, dict) or not ref.get("path") or not ref.get("locator"):
                self.warnings.append(f"{target}: expected a source path and locator")
                continue
            path = confined(self.root, ref["path"])
            locator = str(ref["locator"])
            display = path.relative_to(self.root).as_posix()
            out = {"path": display, "locator": locator}
            if ref.get("quote"):
                quote = str(ref["quote"]).strip()
                key = (path, locator)
                if key not in self._located:
                    try:
                        self._located[key] = source_excerpt(path, locator)
                    except (IndexError, OSError, ValueError, RuntimeError, ImportError) as error:
                        self._located[key] = None
                        self.warnings.append(f"{target}: text-layer access: {error}")
                excerpt = self._located[key]
                out["quote"] = quote
                if excerpt is None or not excerpt.strip():
                    out["quote_check"] = "visual_review_required"
                elif normalize_text(quote) in normalize_text(excerpt):
                    out["quote_check"] = "verified_in_located_text"
                else:
                    out["quote_check"] = "not_found_in_text_layer"
                    self.warnings.append(f"{target}: verify quote visually at {display}#{locator}")
            if display not in self._files:
                self._files[display] = {"sha256": digest(path), "bytes": path.stat().st_size}
            validated.append(out)
            self.links.append({"target": target, **out})
        if required and not validated:
            self.warnings.append(f"{target}: source locator missing")
        return validated

    def record(self, directory: Path) -> dict:
        links = list(unique(self.links))
        by_source: dict[str, list] = {}
        for ref in links:
            by_source.setdefault(f'{ref["path"]}#{ref["locator"]}', []).append(ref["target"])
        record = {
            "files": self._files,
            "by_target": links,
            "source_to_targets": {key: sorted(set(names)) for key, names in by_source.items()},
            "warnings": sorted(set(self.warnings)),
        }
        save_json(directory / "provenance.json", record)
        return record


def case_data(root):
    path = Path(root) / "case.json"
    return read_json(path) if path.is_file() else {}


def inspect_case(root: Path, text_limit: int) -> dict:
    case = case_data(root)
    task = root / "task.md"
    paths = []
    for path in sorted(root.rglob("*")):
        if (path.is_file() and not path.is_symlink() and not path.name.startswith(".")
                and (path.suffix.lower() in ALLOWED_FILES or path.name in {"LICENSE"})):
            entry = {"path": path.relative_to(root).as_posix(), "bytes": path.stat().st_size}
            if path.suffix.lower() == ".pdf" and (tool := first_tool("pdfinfo")):
                meta = run([tool, path], timeout=15, check=False).stdout
                match = re.search(r"^Pages:\s*(\d+)", meta, re.M)
                if match:
                    entry["pages"] = int(match[1])
            paths.append(entry)
    resources = next((path for path in (
        Path("/app/environment/resources.yaml"), Path("/environment/resources.yaml"),
        root / "environment/resources.yaml", Path.cwd() / "environment/resources.yaml",
    ) if path.is_file()), None)
    return {
        "case": case,
        "task": task.read_text(encoding="utf-8-sig")[:text_limit] if task.is_file() else None,
        "files": paths,
        "tools": {name: first_tool(name) is not None for name in (
            "pdftotext", "pdftoppm", "pdfinfo", "pdffonts", "soffice", "libreoffice",
            "inkscape", "rsvg-convert", "tesseract", "fc-match",
        )},
        "resources": resources.read_text(encoding="utf-8")[:text_limit] if resources else None,
    }


def contract_fields(value):
    if isinstance(value, list):
        names = [
            item if isinstance(item, str) else item.get("name") or item.get("field") or item.get("key")
            for item in value if isinstance(item, (str, dict))
        ]
        return [name for name in names if name], {}
    if not isinstance(value, dict):
        return [], {}
    if isinstance(value.get("properties"), dict):
        return list(value.get("required", list(value["properties"]))), value["properties"]
    explicit = next((value.get(key) for key in (
        "required_fields","required_result_fields","required_output_fields","result_fields","fields","required"
    )
                     if isinstance(value.get(key), (list, dict))), None)
    if explicit is not None:
        if not isinstance(explicit, dict):
            return contract_fields(explicit)
        return list(explicit), explicit
    for section in ("result_json","result_json_schema","json_schema"):
        if isinstance(value.get(section), dict):
            return contract_fields(value[section])
    return [], {}


def valid_type(value, schema):
    if not isinstance(schema, dict) or "type" not in schema:
        return value is not None
    checks = {
        "object": lambda: isinstance(value, dict),
        "array": lambda: isinstance(value, list),
        "string": lambda: isinstance(value, str),
        "number": lambda: type(value) in (int, float),
        "integer": lambda: type(value) is int,
        "boolean": lambda: isinstance(value, bool),
        "null": lambda: value is None,
    }
    return any(checks.get(kind, lambda: True)() for kind in sequence(schema["type"]))


def final_result(root, out, plan, primary, artifacts, evidence, changes, checks, uncertainty=()):
    case = case_data(root)
    state = list(unique([*sequence(plan.get("uncertainties")), *uncertainty, *evidence["warnings"]]))
    located = evidence["by_target"]
    result = {
        "case_id": case.get("case_id", case.get("id", plan.get("case_id"))),
        "input_id": case.get("input_id", case.get("case_id", case.get("id", plan.get("case_id")))),
        "status": "partial" if state or not primary else "complete",
        "main_result": primary,
        "artifacts": artifacts,
        "sources": located,
        "provenance_file": "provenance.json",
        "change_log": changes,
        "checks": checks,
        "uncertainties": state,
    }
    supplied = plan.get("contract_values") or {}
    if not isinstance(supplied, dict):
        raise ValueError("contract_values must be an object")
    fields, properties = contract_fields(case.get("output_contract"))
    for field in fields:
        if field not in {"case_id","status"} and field in supplied:
            result[field] = supplied[field]
        elif field not in result:
            evidence_aliases = {"evidence", "source_locations", "source_refs", "evidence_map"}
            if field in evidence_aliases:
                result[field] = located
            elif field in {"result", "primary_result"}:
                result[field] = primary
            elif field in {"uncertainty", "limitations"}:
                result[field] = state
            elif field in {"exports", "editable_source", "preview", "output_files"} and field in artifacts:
                result[field] = artifacts[field]
    missing = [field for field in fields if field not in result or not valid_type(result[field], properties.get(field))]
    if not result["case_id"]:
        missing.append("case_id")
    if missing:
        result["status"] = "partial"
        result["contract_review_required"] = list(dict.fromkeys(missing))
    save_json(out / "result.json", result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    children = parser.add_subparsers(dest="cmd", required=True)
    inspect = children.add_parser("inspect")
    inspect.add_argument("--input-root", type=Path, default=INPUT_ROOT)
    inspect.add_argument("--text-limit", type=int, default=MAX_TEXT)
    extract = children.add_parser("pages")
    extract.add_argument("source")
    extract.add_argument("--input-root", type=Path, default=INPUT_ROOT)
    extract.add_argument("--from-page", type=int, default=1)
    extract.add_argument("--to-page", type=int, default=1)
    extract.add_argument("--text-limit", type=int, default=MAX_TEXT)
    extract.add_argument("--save", type=Path)
    args = parser.parse_args()
    if args.cmd == "inspect":
        print(json.dumps(inspect_case(args.input_root, args.text_limit), ensure_ascii=False, indent=2))
    else:
        if not 0 < args.from_page <= args.to_page or args.to_page - args.from_page > 200:
            parser.error("Choose an explicit range of at most 201 pages")
        path = confined(args.input_root, args.source)
        parts = []
        for page in range(args.from_page, args.to_page + 1):
            raw = pdf_page_text(path, page)
            header = f"\n===== {path.name} | page {page} =====\n"
            parts.extend([header, raw.strip() or "[No extractable text. Inspect page visually or OCR.]"])
        data = "\n".join(parts) + "\n"
        if args.save:
            args.save.parent.mkdir(parents=True, exist_ok=True)
            args.save.write_text(data, encoding="utf-8")
            print(f"Extracted {args.to_page - args.from_page + 1} pages to {args.save.name}")
        else:
            sys.stdout.write(data[:args.text_limit])


if __name__ == "__main__":
    main()

