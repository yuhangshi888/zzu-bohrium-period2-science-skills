"""Render real visual artifacts with installed local tools and report the output."""
from __future__ import annotations

import argparse
from pathlib import Path
import re
import shutil
from tempfile import TemporaryDirectory

from common import INPUT_ROOT, confined, first_tool, run, save_json


def render_office(source: Path, directory: Path, filter_name: str = "") -> tuple[Path, dict]:
    program = first_tool("soffice", "libreoffice")
    if not program:
        raise RuntimeError("LibreOffice headless renderer is unavailable")
    directory.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="zzu-office-") as tmp:
        temporary = Path(tmp)
        name = "pdf" + (f":{filter_name}" if filter_name else "")
        response = run(
            [program, f"-env:UserInstallation={(temporary / 'profile').as_uri()}",
             "--headless", "--convert-to", name, "--outdir", temporary, source.resolve()],
            timeout=100,
        )
        generated = temporary / (source.stem + ".pdf")
        if not generated.is_file() or generated.read_bytes()[:5] != b"%PDF-":
            raise RuntimeError(f"No valid PDF was rendered: {response.stdout[:500]}")
        target = directory / generated.name
        shutil.copyfile(generated, target)
    return target, {"renderer": Path(program).name, "format": "PDF", "diagnostics": response.stderr.strip()[-500:]}


def pdf_check(path: Path) -> dict:
    if path.read_bytes()[:5] != b"%PDF-":
        raise ValueError(f"Not a PDF: {path.name}")
    detail = {"path": path.name, "bytes": path.stat().st_size}
    if (pdfinfo := first_tool("pdfinfo")):
        output = run([pdfinfo, path], check=False).stdout
        for label, field in (("Pages", "pages"), ("Page size", "page_size")):
            match = re.search(rf"^{label}:\s+(.+)$", output, re.M)
            if match:
                detail[field] = int(match[1]) if field == "pages" else match[1]
    if "pages" not in detail:
        try:
            from pypdf import PdfReader
            reader = PdfReader(path)
            detail["pages"] = len(reader.pages)
            detail["page_size_pt"] = [float(reader.pages[0].mediabox.width), float(reader.pages[0].mediabox.height)]
        except ImportError:
            try:
                import pypdfium2
                with pypdfium2.PdfDocument(path) as document:
                    detail["pages"] = len(document)
                    detail["page_size_pt"] = list(document[0].get_size())
            except ImportError:
                pass
    if (pdffonts := first_tool("pdffonts")):
        report = run([pdffonts, path], check=False).stdout
        detail["fonts"] = report.splitlines()[2:]
    if "fonts" not in detail:
        try:
            from pypdf import PdfReader
            summary = set()
            for page in PdfReader(path).pages:
                resources = page.get("/Resources") or {}
                font_table = resources.get_object().get("/Font", {})
                for ref in font_table.get_object().values() if hasattr(font_table, "get_object") else font_table.values():
                    obj = ref.get_object()
                    descendants = obj.get("/DescendantFonts")
                    physical = descendants[0].get_object() if descendants else obj
                    attrs = physical.get("/FontDescriptor")
                    embedded = bool(attrs and any(
                        key in attrs.get_object() for key in ("/FontFile", "/FontFile2", "/FontFile3")
                    ))
                    summary.add((str(obj.get("/BaseFont", "?")), embedded))
            detail["fonts"] = [{"name": name, "embedded": embedded} for name, embedded in sorted(summary)]
        except (ImportError, AttributeError, IndexError, KeyError, TypeError):
            pass
    return detail


def png_check(path: Path) -> dict:
    import struct
    with path.open("rb") as stream:
        header = stream.read(29)
    if len(header) != 29 or header[:8] != b"\x89PNG\r\n\x1a\n" or header[12:16] != b"IHDR":
        raise ValueError(f"Invalid PNG: {path.name}")
    width, height = struct.unpack("!II", header[16:24])
    return {
        "path": path.name, "width_px": width, "height_px": height, "bit_depth": header[24],
        "color_type": {0: "gray", 2: "RGB", 3: "indexed", 4: "gray+alpha", 6: "RGBA"}.get(header[25]),
        "bytes": path.stat().st_size,
    }


def rasterize_pdf(path: Path, directory: Path, *, dpi=130, pages: list[int] | None=None) -> list[Path]:
    if not 40 <= dpi <= 480:
        raise ValueError("Preview DPI must be within 40–480")
    directory.mkdir(parents=True, exist_ok=True)
    if pages is None:
        count = pdf_check(path).get("pages")
        if not count:
            raise RuntimeError("Cannot discover PDF page count")
        pages = list(range(1, count + 1))
    if any(page < 1 for page in pages):
        raise ValueError("Page numbers start at 1")
    result = []
    tool = first_tool("pdftoppm")
    if tool:
        for page in pages:
            prefix = directory / f"page-{page:03d}"
            run([tool, "-r", dpi, "-f", page, "-l", page, "-singlefile", "-png", path, prefix],
                timeout=40)
            output = prefix.with_suffix(".png")
            png_check(output)
            result.append(output)
        return result
    import pypdfium2
    with pypdfium2.PdfDocument(path) as document:
        for page in pages:
            target = directory / f"page-{page:03d}.png"
            document[page - 1].render(scale=dpi / 72).to_pil().save(target, dpi=(dpi, dpi))
            png_check(target)
            result.append(target)
    return result


def vector_export(source: Path, out: Path, *, dpi=180):
    pdf = out / (source.stem + ".pdf")
    png = out / (source.stem + ".png")
    inkscape = first_tool("inkscape")
    rsvg = first_tool("rsvg-convert")
    diagnostics = []
    if inkscape:
        try:
            for target in (pdf, png):
                run([inkscape, source, f"--export-filename={target}", f"--export-dpi={dpi}"], timeout=45)
            return pdf, png, {"engine": "inkscape", "pdf": pdf_check(pdf), "png": png_check(png)}
        except (RuntimeError, OSError, ValueError) as error:
            diagnostics.append(f"Inkscape: {error}")
    if rsvg:
        try:
            for target in (pdf, png):
                run([rsvg, "-d", dpi, "-p", dpi, "-f", target.suffix[1:], "-o", target, source], timeout=45)
            return pdf, png, {"engine": "librsvg", "pdf": pdf_check(pdf), "png": png_check(png)}
        except (RuntimeError, OSError, ValueError) as error:
            diagnostics.append(f"librsvg: {error}")
    try:
        import cairosvg
        cairosvg.svg2pdf(url=str(source), write_to=str(pdf))
        cairosvg.svg2png(url=str(source), write_to=str(png), scale=dpi / 96)
        return pdf, png, {"engine": "cairosvg", "pdf": pdf_check(pdf), "png": png_check(png)}
    except (ImportError, OSError, ValueError, RuntimeError) as error:
        diagnostics.append(f"CairoSVG: {error}")
    try:
        pdf, exported = render_office(source, out, "draw_pdf_Export")
        with TemporaryDirectory(prefix="zzu-raster-") as tmp:
            generated = rasterize_pdf(pdf, Path(tmp), dpi=dpi, pages=[1])[0]
            shutil.copyfile(generated, png)
        return pdf, png, {"engine": exported["renderer"], "pdf": pdf_check(pdf), "png": png_check(png)}
    except (RuntimeError, OSError, ValueError, ImportError) as error:
        diagnostics.append(f"Office: {error}")
    raise RuntimeError(" / ".join(diagnostics))


def crop_panel(source: Path, page: int, box, out: Path, dpi: int) -> dict:
    from PIL import Image
    if len(box) != 4 or not 0 <= box[0] < box[2] <= 1 or not 0 <= box[1] < box[3] <= 1:
        raise ValueError("Crop uses x0 y0 x1 y1 in [0,1], origin top left")
    with TemporaryDirectory(prefix="zzu-panel-") as tmp:
        png = rasterize_pdf(source, Path(tmp), dpi=dpi, pages=[page])[0]
        with Image.open(png) as image:
            width, height = image.size
            bounds = (round(box[0]*width), round(box[1]*height), round(box[2]*width), round(box[3]*height))
            out.parent.mkdir(parents=True, exist_ok=True)
            image.crop(bounds).save(out, dpi=(dpi, dpi))
    return {"source": source.name, "page": page, "crop_fraction": box, "dpi": dpi, "preview": png_check(out)}


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("source")
    args.add_argument("--input-root", type=Path, default=INPUT_ROOT)
    args.add_argument("--page", type=int, required=True)
    args.add_argument("--box", type=float, nargs=4, required=True)
    args.add_argument("--dpi", type=int, default=220)
    args.add_argument("--out", type=Path, required=True)
    options = args.parse_args()
    report = crop_panel(confined(options.input_root, options.source), options.page, options.box,
                        options.out, options.dpi)
    save_json(options.out.with_suffix(".json"), report)
    print(report)


if __name__ == "__main__":
    main()

