"""AST-backed document conversion with source-safe output handling."""

from __future__ import annotations

import base64
import html
import io
import os
import re
import shutil
import tempfile
from functools import lru_cache
from pathlib import Path

import pymupdf as fitz
from docx import Document
from docx.shared import Inches, Pt
from loguru import logger

from app.models.ast_schema import DocumentAST
from app.parsers.docx_parser import DOCXParser
from app.parsers.figure_utils import FigureCollector, FigureItem
from app.parsers.pdf_parser import PDFParser
from app.parsers.pptx_parser import PPTXParser
from app.parsers.text_parser import TextParser

PARSER_BY_EXTENSION = {
    ".pdf": PDFParser(),
    ".docx": DOCXParser(),
    ".pptx": PPTXParser(),
    ".md": TextParser(),
    ".markdown": TextParser(),
    ".txt": TextParser(),
}
TARGET_FORMATS = {"pdf", "docx", "md", "markdown", "html", "txt"}


def parse_document(path: Path, sha256_hash: str | None = None) -> DocumentAST:
    parser = PARSER_BY_EXTENSION.get(path.suffix.casefold())
    if parser is None:
        raise ValueError(f"Unsupported source format: {path.suffix}")
    return parser.parse(path, sha256_hash)


def _duplicates_title(ast: DocumentAST, section: object) -> bool:
    """The parsers use the first H1 as title; do not emit it a second time."""
    first = next((item for item in ast.sections if item.heading), None)
    return first is section and section.heading.strip() == ast.title.strip()  # type: ignore[attr-defined]


def ast_to_markdown(ast: DocumentAST) -> str:
    output = [f"# {ast.title}", ""]
    for section in ast.sections:
        if section.heading and not _duplicates_title(ast, section):
            heading = next((item for item in ast.headings if item.text == section.heading), None)
            output.extend([f"{'#' * (heading.level if heading else 2)} {section.heading}", ""])
        output.extend(section.paragraphs)
        if section.paragraphs:
            output.append("")
        for table in section.tables:
            if not table:
                continue
            width = max(map(len, table))
            padded = [row + [""] * (width - len(row)) for row in table]
            output.append("| " + " | ".join(padded[0]) + " |")
            output.append("| " + " | ".join("---" for _ in range(width)) + " |")
            output.extend("| " + " | ".join(row) + " |" for row in padded[1:])
            output.append("")
        for block in section.code_blocks:
            output.extend(["```", block, "```", ""])
        for equation in section.equations:
            output.extend([f"$$\n{equation}\n$$", ""])
    return "\n".join(output).rstrip() + "\n"


def _normalize_png_bytes(raw: bytes) -> bytes | None:
    try:
        pix = fitz.Pixmap(raw)
        if pix.width < 8 or pix.height < 8:
            return None
        if pix.colorspace is None or (pix.n - pix.alpha) not in (1, 3):
            pix = fitz.Pixmap(fitz.csRGB, pix)
        return pix.tobytes("png")
    except Exception as exc:
        logger.debug("Skipping unsupported embedded image stream: {}", exc)
        return None


def _raw_mime_dims(raw: bytes) -> tuple[int, int] | None:
    """Pixel dimensions of any raster PyMuPDF can decode (surfaces that are dropped return None)."""
    try:
        pix = fitz.Pixmap(raw)
        return int(pix.width), int(pix.height)
    except Exception as exc:
        logger.debug("Skipping unsupported embedded image stream: {}", exc)
        return None


def _extract_section_images(ast: DocumentAST, source: Path | None = None) -> dict[tuple[int, int], list[bytes]]:
    src = source or (Path(ast.file_path) if ast.file_path else None)
    if src is None or not src.is_file() or not ast.sections:
        return {}
    ext = src.suffix.casefold()
    images: dict[tuple[int, int], list[bytes]] = {}
    max_sec = len(ast.sections) - 1
    try:
        candidates: list[tuple[FigureItem, int, int, int]] = []  # (item, page, sec, para)
        if ext == ".docx":
            from docx.text.paragraph import Paragraph

            doc = Document(src)
            sec_idx = 0
            p_count = 0
            collector = FigureCollector()
            for block in doc.element.body.iterchildren():
                if block.tag.endswith("}p"):
                    paragraph = Paragraph(block, doc)
                    text = paragraph.text.strip()
                    style_name = paragraph.style.name if paragraph.style is not None else ""
                    if style_name.casefold().startswith("heading") and text:
                        if sec_idx + 1 <= max_sec:
                            sec_idx += 1
                            p_count = 0
                    elif text:
                        p_count += 1
                block_rids: list[str] = []
                for elem in block.iter():
                    local_tag = elem.tag.rsplit("}", 1)[-1]
                    if local_tag in ("blip", "imagedata"):
                        for attr_name, attr_val in elem.attrib.items():
                            if attr_name.endswith(("}embed", "}id")) or attr_name in ("embed", "id"):
                                if attr_val and attr_val not in block_rids:
                                    block_rids.append(attr_val)
                target_p = min(p_count, len(ast.sections[sec_idx].paragraphs))
                for rid in block_rids:
                    part = doc.part.related_parts.get(rid)
                    if part is None or not getattr(part, "blob", None):
                        continue
                    raw = part.blob
                    dims = _raw_mime_dims(raw)
                    if dims is None:
                        continue
                    item = collector.add(
                        page=1,
                        width_px=dims[0],
                        height_px=dims[1],
                        raw=raw,
                        payload=raw,
                    )
                    if item is not None:
                        candidates.append((item, 1, sec_idx, target_p))
            # DOCX has no per-page layout: page-count filters stay off.
            kept_items = [(item, sec, para) for item, _page, sec, para in candidates]
            page_total = 1
        elif ext == ".pdf":
            collector = FigureCollector()
            with fitz.open(src) as pdf_doc:
                for page_index, page in enumerate(pdf_doc, start=1):
                    sec_idx = 0
                    for h_idx, heading in enumerate(ast.headings):
                        if heading.page <= page_index and h_idx + 1 <= max_sec:
                            sec_idx = h_idx + 1
                    target_p = len(ast.sections[sec_idx].paragraphs)
                    page_area = float(page.rect.width) * float(page.rect.height)
                    seen_xrefs: set[int] = set()
                    for img_info in page.get_images(full=True):
                        xref = int(img_info[0])
                        if xref in seen_xrefs:
                            continue
                        seen_xrefs.add(xref)
                        try:
                            width_px = int(img_info[2]) if img_info[2] else 0
                            height_px = int(img_info[3]) if img_info[3] else 0
                            page_area_ratio: float | None = None
                            if page_area > 0:
                                placements = page.get_image_rects(xref)
                                if placements:
                                    spot = max(placements, key=lambda rect: rect.width * rect.height)
                                    page_area_ratio = (float(spot.width) * float(spot.height)) / page_area
                            raw = pdf_doc.extract_image(xref)["image"]
                            dims = (width_px, height_px) if width_px and height_px else _raw_mime_dims(raw)
                            if dims is None:
                                continue
                            item = collector.add(
                                page=page_index,
                                width_px=dims[0],
                                height_px=dims[1],
                                raw=raw,
                                page_area_ratio=page_area_ratio,
                                payload=raw,
                            )
                            if item is not None:
                                candidates.append((item, page_index, sec_idx, target_p))
                        except Exception as exc:
                            logger.debug("Skipping PDF image xref {} in {}: {}", xref, src.name, exc)
                pdf_pages = len(pdf_doc)
            kept_items = [(item, sec, para) for item, _page, sec, para in candidates]
            page_total = pdf_pages
        elif ext == ".pptx":
            from pptx import Presentation

            prs = Presentation(src)
            collector = FigureCollector()
            slide_px = (float(prs.slide_width) / 9525.0, float(prs.slide_height) / 9525.0)
            for slide_idx, slide in enumerate(prs.slides):
                sec_idx = min(slide_idx, max_sec)
                target_p = len(ast.sections[sec_idx].paragraphs)
                for shape in slide.shapes:
                    if not hasattr(shape, "image"):
                        continue
                    try:
                        img = shape.image
                        raw = img.blob
                        dims = _raw_mime_dims(raw)
                        if dims is None:
                            continue
                        item = collector.add(
                            page=slide_idx + 1,
                            width_px=dims[0],
                            height_px=dims[1],
                            raw=raw,
                            page_width_px=slide_px[0],
                            page_height_px=slide_px[1],
                            payload=raw,
                        )
                        if item is not None:
                            candidates.append((item, slide_idx + 1, sec_idx, target_p))
                    except Exception as exc:
                        logger.debug("Skipping PPTX slide image in {}: {}", src.name, exc)
            kept_items = [(item, sec, para) for item, _page, sec, para in candidates]
            page_total = len(prs.slides)
        else:
            return {}
        kept = collector.finish(max(1, page_total))
        allowed = {item.node.id for item in kept}
        for item, sec_idx, para in kept_items:
            if item.node.id not in allowed:
                continue
            png = _normalize_png_bytes(item.payload)
            if png is not None:
                images.setdefault((sec_idx, para), []).append(png)
    except Exception as exc:
        logger.warning("Unable to extract embedded images from {}: {}", src, exc)
    return images


def ast_to_html(ast: DocumentAST, source: Path | None = None) -> str:
    section_images = _extract_section_images(ast, source)
    output = [
        "<!doctype html><html lang=\"tr\"><head><meta charset=\"utf-8\">",
        "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">",
        "<style>body{font:11pt/1.55 Arial,sans-serif;max-width:900px;margin:3rem auto;color:#172033}"
        "table{border-collapse:collapse;width:100%;margin:1rem 0}th,td{border:1px solid #9aa4b2;padding:.45rem}"
        "pre{background:#f1f4f8;padding:1rem;white-space:pre-wrap}.equation{text-align:center}"
        "img.doc-image{max-width:100%;height:auto;margin:.75rem 0;display:block;border-radius:4px}</style></head><body>",
        f"<h1>{html.escape(ast.title)}</h1>",
    ]
    for sec_idx, section in enumerate(ast.sections):
        if section.heading and not _duplicates_title(ast, section):
            heading = next((item for item in ast.headings if item.text == section.heading), None)
            level = heading.level if heading else 2
            output.append(f"<h{level}>{html.escape(section.heading)}</h{level}>")
        for img_bytes in section_images.get((sec_idx, 0), []):
            b64 = base64.b64encode(img_bytes).decode("ascii")
            output.append(f"<img class=\"doc-image\" src=\"data:image/png;base64,{b64}\" alt=\"\">")
        for p_idx, paragraph in enumerate(section.paragraphs, start=1):
            output.append(f"<p>{html.escape(paragraph)}</p>")
            for img_bytes in section_images.get((sec_idx, p_idx), []):
                b64 = base64.b64encode(img_bytes).decode("ascii")
                output.append(f"<img class=\"doc-image\" src=\"data:image/png;base64,{b64}\" alt=\"\">")
        for table in section.tables:
            output.append("<table>")
            for row_index, row in enumerate(table):
                tag = "th" if row_index == 0 else "td"
                output.append("<tr>" + "".join(f"<{tag}>{html.escape(cell)}</{tag}>" for cell in row) + "</tr>")
            output.append("</table>")
        output.extend(f"<pre><code>{html.escape(block)}</code></pre>" for block in section.code_blocks)
        output.extend(f"<div class=\"equation\">\\({html.escape(eq)}\\)</div>" for eq in section.equations)
    output.append("</body></html>")
    return "\n".join(output)


def _add_docx_picture(document: Document, img_bytes: bytes) -> None:
    try:
        pix = fitz.Pixmap(img_bytes)
        width_inches = min(5.8, max(0.8, pix.width / 96.0))
        document.add_picture(io.BytesIO(img_bytes), width=Inches(width_inches))
    except Exception as exc:
        logger.debug("Unable to add picture to DOCX: {}", exc)


def _write_docx(ast: DocumentAST, path: Path, source: Path | None = None) -> None:
    section_images = _extract_section_images(ast, source)
    document = Document()
    # When the title is the document's own H1, keep it a real Heading 1 so DOCX -> AST round trips keep the heading.
    title_is_heading = any(_duplicates_title(ast, section) for section in ast.sections)
    document.add_heading(ast.title, level=1 if title_is_heading else 0)
    for sec_idx, section in enumerate(ast.sections):
        if section.heading and not _duplicates_title(ast, section):
            heading = next((item for item in ast.headings if item.text == section.heading), None)
            document.add_heading(section.heading, level=min(9, heading.level if heading else 2))
        for img_bytes in section_images.get((sec_idx, 0), []):
            _add_docx_picture(document, img_bytes)
        for p_idx, text in enumerate(section.paragraphs, start=1):
            paragraph = document.add_paragraph(text)
            if text.lstrip().startswith(("• ", "- ", "* ")):
                paragraph.style = "List Bullet"
            elif re.match(r"^\s*\d+[.)]\s+", text):
                paragraph.style = "List Number"
            for img_bytes in section_images.get((sec_idx, p_idx), []):
                _add_docx_picture(document, img_bytes)
        for rows in section.tables:
            if not rows:
                continue
            columns = max(map(len, rows))
            table = document.add_table(rows=0, cols=columns)
            table.style = "Table Grid"
            for row_data in rows:
                row = table.add_row()
                for index, value in enumerate(row_data):
                    row.cells[index].text = value
        for block in section.code_blocks:
            paragraph = document.add_paragraph()
            run = paragraph.add_run(block)
            run.font.name = "Consolas"
            run.font.size = Pt(9)
        for equation in section.equations:
            paragraph = document.add_paragraph(equation)
            paragraph.alignment = 1
            paragraph.style = "Quote"
    document.core_properties.title = ast.title
    document.save(path)


@lru_cache(maxsize=262144)
def _word_width(font: fitz.Font, size: float, word: str) -> float:
    """Per-word glyph width; course documents repeat the same words constantly."""
    return font.text_length(word, fontsize=size)


def _write_pdf_from_ast(ast: DocumentAST, path: Path, source: Path | None = None) -> None:
    section_images = _extract_section_images(ast, source)
    pdf = fitz.open()
    page = pdf.new_page()
    y = 54.0
    x = 54.0
    width = page.rect.width - 2 * x
    regular_font = _pdf_font(False)
    bold_font = _pdf_font(True)

    def add_text(text: str, size: float, bold: bool = False) -> None:
        nonlocal page, y
        font = bold_font if bold else regular_font
        line_height = size * 1.55
        space_width = font.text_length(" ", fontsize=size)
        words = text.split()
        # Measure each word once (previously the cumulative prefix was re-measured
        # for every word: O(paragraph^2) text sizing froze large books).
        widths = [_word_width(font, size, word) for word in words]
        chunks: list[str] = []
        current_parts: list[str] = []
        current_width = 0.0
        for word, word_width in zip(words, widths):
            join_width = word_width if not current_parts else space_width + word_width
            if current_parts and current_width + join_width > width:
                chunks.append(" ".join(current_parts))
                current_parts = [word]
                current_width = word_width
            else:
                current_parts.append(word)
                current_width += join_width
        if current_parts:
            chunks.append(" ".join(current_parts))
        # One TextWriter per page: a mid-paragraph page break must first flush the
        # accumulated lines onto the old page (they were silently dropped before).
        writer = fitz.TextWriter(page.rect)
        for chunk in chunks or [""]:
            if y + line_height > page.rect.height - 48:
                writer.write_text(page)
                page = pdf.new_page()
                y = 54.0
                writer = fitz.TextWriter(page.rect)
            writer.append((x, y), chunk, font=font, fontsize=size)
            y += line_height
        writer.write_text(page)

    def add_image(img_bytes: bytes) -> None:
        nonlocal page, y
        try:
            pix = fitz.Pixmap(img_bytes)
            draw_w = float(pix.width) * 0.75
            draw_h = float(pix.height) * 0.75
            max_h = page.rect.height - 140.0
            scale = min(1.0, width / max(1.0, draw_w), max_h / max(1.0, draw_h))
            draw_w *= scale
            draw_h *= scale
            if y + draw_h > page.rect.height - 48:
                page = pdf.new_page()
                y = 54.0
            page.insert_image(fitz.Rect(x, y, x + draw_w, y + draw_h), stream=img_bytes)
            y += draw_h + 12.0
        except Exception as exc:
            logger.debug("Unable to insert image into PDF: {}", exc)

    add_text(ast.title, 20, True)
    y += 12
    for sec_idx, section in enumerate(ast.sections):
        if section.heading and not _duplicates_title(ast, section):
            heading = next((item for item in ast.headings if item.text == section.heading), None)
            add_text(section.heading, max(12, 18 - (heading.level if heading else 2)), True)
        for img_bytes in section_images.get((sec_idx, 0), []):
            add_image(img_bytes)
        for p_idx, paragraph in enumerate(section.paragraphs, start=1):
            add_text(paragraph, 10)
            y += 4
            for img_bytes in section_images.get((sec_idx, p_idx), []):
                add_image(img_bytes)
        for table in section.tables:
            for row in table:
                add_text("   |   ".join(row), 9)
            y += 5
        for code in section.code_blocks:
            add_text(code, 9)
        for equation in section.equations:
            add_text(equation, 11)
    pdf.save(path, garbage=4, deflate=True)
    pdf.close()


@lru_cache(maxsize=2)
def _pdf_font(bold: bool) -> fitz.Font:
    candidates = (
        [Path("C:/Windows/Fonts/arialbd.ttf"), Path("C:/Windows/Fonts/segoeuib.ttf")]
        if bold else
        [Path("C:/Windows/Fonts/arial.ttf"), Path("C:/Windows/Fonts/segoeui.ttf")]
    )
    candidates += (
        [Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf")] if bold
        else [Path("/System/Library/Fonts/Supplemental/Arial.ttf")]
    )
    candidates += (
        [Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")] if bold
        else [Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")]
    )
    for candidate in candidates:
        if candidate.is_file():
            return fitz.Font(fontfile=str(candidate))
    return fitz.Font(fontname="cjk")


_WORD_COM_UNAVAILABLE = False


def _word_docx_to_pdf(source: Path, target: Path) -> bool:
    """Export via Microsoft Word COM; remembers permanent absence (no Word installed).

    A missing Word registration used to cost seconds per document and repeat 123x
    during a compile; the first registration error is cached for the whole process.
    """
    global _WORD_COM_UNAVAILABLE
    if _WORD_COM_UNAVAILABLE:
        return False
    if os.name != "nt":
        _WORD_COM_UNAVAILABLE = True
        return False
    try:
        import pythoncom
        import win32com.client
    except ImportError:
        _WORD_COM_UNAVAILABLE = True
        return False
    word = None
    document = None
    initialized = False
    try:
        pythoncom.CoInitialize()
        initialized = True
        word = win32com.client.DispatchEx("Word.Application")
        word.Visible = False
        document = word.Documents.Open(str(source.resolve()), ReadOnly=True)
        document.ExportAsFixedFormat(str(target.resolve()), 17)
        return target.exists()
    except Exception as exc:
        # -2147221005 (0x80040154) "class not registered": Word is not installed.
        error_code = getattr(exc, "args", [None, None])[0] if exc.args else None
        if error_code == -2147221005:
            _WORD_COM_UNAVAILABLE = True
            logger.info("Microsoft Word is not installed; DOCX to PDF uses the local PyMuPDF writer for this session")
        else:
            # Transient (file lock, license dialog, etc.): try again on the next document.
            logger.warning("Microsoft Word PDF export unavailable; using local fallback: {}", exc)
        return False
    finally:
        if document is not None:
            try:
                document.Close(False)
            except Exception as exc:
                logger.warning("Unable to close the temporary Word document cleanly: {}", exc)
        if word is not None:
            try:
                word.Quit()
            except Exception as exc:
                logger.warning("Unable to close the temporary Word process cleanly: {}", exc)
        if initialized:
            pythoncom.CoUninitialize()


class ConverterEngine:
    """Converts supported inputs to PDF, DOCX, Markdown, HTML or TXT."""

    def convert(
        self,
        source: Path,
        target_format: str,
        output_folder: Path | None = None,
        ast: DocumentAST | None = None,
    ) -> Path:
        source = source.expanduser().resolve(strict=True)
        if not source.is_file():
            raise ValueError(f"Source is not a file: {source}")
        target_format = target_format.casefold().lstrip(".")
        if target_format not in TARGET_FORMATS:
            raise ValueError(f"Unsupported target format: {target_format}")
        target_format = {"markdown": "md"}.get(target_format, target_format)
        output_dir = (output_folder or source.parent).expanduser().resolve()
        output_dir.mkdir(parents=True, exist_ok=True)
        target = output_dir / f"{source.stem}.{target_format}"
        if target == source:
            target = output_dir / f"{source.stem}_converted.{target_format}"
        counter = 2
        while target.exists():
            target = output_dir / f"{source.stem}_converted_{counter}.{target_format}"
            counter += 1

        def get_ast() -> DocumentAST:
            nonlocal ast
            if ast is None:
                ast = parse_document(source)
            return ast

        temporary_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                suffix=f".{target_format}", prefix=".kotanizer-", dir=output_dir, delete=False
            ) as temporary:
                temporary_path = Path(temporary.name)
            temporary_path.unlink()
            if source.suffix.casefold() == ".pdf" and target_format == "docx":
                try:
                    from pdf2docx import Converter
                    converter = Converter(str(source))
                    try:
                        converter.convert(str(temporary_path))
                    finally:
                        converter.close()
                except (ImportError, OSError, RuntimeError, ValueError) as exc:
                    logger.warning("Layout conversion failed; rebuilding DOCX from AST: {}", exc)
                    _write_docx(get_ast(), temporary_path, source=source)
            elif source.suffix.casefold() == ".docx" and target_format == "pdf":
                if not _word_docx_to_pdf(source, temporary_path):
                    _write_pdf_from_ast(get_ast(), temporary_path, source=source)
            elif target_format == "docx":
                _write_docx(get_ast(), temporary_path, source=source)
            elif target_format == "pdf":
                _write_pdf_from_ast(get_ast(), temporary_path, source=source)
            elif target_format == "md":
                temporary_path.write_text(ast_to_markdown(get_ast()), encoding="utf-8")
            elif target_format == "html":
                temporary_path.write_text(_pandoc_html(get_ast(), source=source), encoding="utf-8")
            elif target_format == "txt":
                temporary_path.write_text(get_ast().full_text, encoding="utf-8")
            os.rename(temporary_path, target)
            temporary_path = None
            return target
        finally:
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)


def _pandoc_html(ast: DocumentAST, source: Path | None = None) -> str:
    """Prefer Pandoc when installed, retaining an AST-backed Python fallback."""
    if _extract_section_images(ast, source) or shutil.which("pandoc") is None:
        return ast_to_html(ast, source=source)
    try:
        import pypandoc

        pypandoc.get_pandoc_path()
    except (ImportError, OSError) as exc:
        logger.info("Pandoc is unavailable; using the pure-Python HTML serializer: {}", exc)
        return ast_to_html(ast, source=source)
    fragment = pypandoc.convert_text(ast_to_markdown(ast), to="html", format="md")
    shell = ast_to_html(ast.model_copy(update={"title": ast.title, "sections": []}))
    head, _, _ = shell.partition("<h1>")
    return f"{head}{fragment}\n</body></html>"
