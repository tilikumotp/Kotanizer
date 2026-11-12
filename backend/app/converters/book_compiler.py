"""Compilation of an ordered set of documents into one study book."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from tempfile import TemporaryDirectory

import pymupdf as fitz
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from loguru import logger

from app.converters.converter_engine import (
    _add_docx_picture,
    _extract_section_images,
    _pdf_font,
    _word_docx_to_pdf,
    _write_pdf_from_ast,
    parse_document,
)
from app.models.ast_schema import DocumentAST


class BookCompiler:
    """Merges heterogeneous source documents without modifying them."""

    def compile(
        self,
        ordered_paths: list[Path],
        output_path: Path,
        title: str = "Çalışma Kitabı",
        asts: list[DocumentAST] | None = None,
        on_progress: Callable[[int, int, str], None] | None = None,
    ) -> Path:
        if not ordered_paths:
            raise ValueError("At least one source document is required")
        sources = [path.expanduser().resolve(strict=True) for path in ordered_paths]
        if len(set(sources)) != len(sources):
            raise ValueError("The same source document cannot appear more than once")
        output_path = output_path.expanduser().resolve()
        if output_path in sources:
            raise ValueError("The study book output cannot overwrite a source document")
        if output_path.exists():
            raise FileExistsError(f"Study book output already exists: {output_path}")
        output_path.parent.mkdir(parents=True, exist_ok=True)
        documents = asts if asts is not None and len(asts) == len(sources) else [parse_document(path) for path in sources]
        if output_path.suffix.casefold() == ".docx":
            self._compile_docx(documents, sources, output_path, title, on_progress)
        elif output_path.suffix.casefold() == ".pdf":
            self._compile_pdf(documents, sources, output_path, title, on_progress)
        else:
            raise ValueError("Study book output must be .docx or .pdf")
        logger.info("Compiled {} documents into {}", len(documents), output_path)
        return output_path

    def _compile_docx(
        self,
        documents: list[DocumentAST],
        sources: list[Path],
        target: Path,
        title: str,
        on_progress: Callable[[int, int, str], None] | None = None,
    ) -> None:
        output = Document()
        cover = output.add_heading(title, 0)
        cover.alignment = WD_ALIGN_PARAGRAPH.CENTER
        output.add_paragraph("İçindekiler").style = "Title"
        field_run = output.add_paragraph().add_run()
        field_begin = OxmlElement("w:fldChar")
        field_begin.set(qn("w:fldCharType"), "begin")
        field_run._r.append(field_begin)
        instruction = OxmlElement("w:instrText")
        instruction.set(qn("xml:space"), "preserve")
        instruction.text = ' TOC \\o "1-3" \\h \\z \\u '
        field_run._r.append(instruction)
        field_separator = OxmlElement("w:fldChar")
        field_separator.set(qn("w:fldCharType"), "separate")
        field_run._r.append(field_separator)
        field_text = OxmlElement("w:t")
        field_text.text = "İçindekiler Word açıldığında güncellenebilir."
        field_run._r.append(field_text)
        field_end = OxmlElement("w:fldChar")
        field_end.set(qn("w:fldCharType"), "end")
        field_run._r.append(field_end)
        output.add_page_break()
        total = len(documents)
        for index, (document, source_path) in enumerate(zip(documents, sources), start=1):
            if on_progress is not None:
                on_progress(index, total, document.title)
            section_images = _extract_section_images(document, source_path)
            output.add_heading(f"{index:02d} — {document.title}", level=1)
            for sec_idx, section in enumerate(document.sections):
                if section.heading:
                    heading = next((item for item in document.headings if item.text == section.heading), None)
                    output.add_heading(section.heading, level=min(3, heading.level if heading else 2))
                for img_bytes in section_images.get((sec_idx, 0), []):
                    _add_docx_picture(output, img_bytes)
                for p_idx, text in enumerate(section.paragraphs, start=1):
                    output.add_paragraph(text)
                    for img_bytes in section_images.get((sec_idx, p_idx), []):
                        _add_docx_picture(output, img_bytes)
                for table_data in section.tables:
                    if table_data:
                        columns = max(map(len, table_data))
                        table = output.add_table(rows=0, cols=columns)
                        table.style = "Table Grid"
                        for row_data in table_data:
                            row = table.add_row()
                            for column, value in enumerate(row_data):
                                row.cells[column].text = value
                for code in section.code_blocks:
                    output.add_paragraph(code, style="No Spacing")
                for equation in section.equations:
                    output.add_paragraph(equation, style="Quote")
            if index < len(documents):
                output.add_page_break()
        output.core_properties.title = title
        output.save(target)

    def _compile_pdf(
        self,
        documents: list[DocumentAST],
        sources: list[Path],
        target: Path,
        title: str,
        on_progress: Callable[[int, int, str], None] | None = None,
    ) -> None:
        combined = fitz.open()
        toc: list[list[object]] = []
        cover = combined.new_page()
        cover_font = _pdf_font(True)

        def insert_text(page: fitz.Page, position: tuple[float, float], text: str, size: float) -> None:
            writer = fitz.TextWriter(page.rect)
            writer.append(position, text, font=cover_font, fontsize=size)
            writer.write_text(page)

        insert_text(cover, (72, 90), title, 24)
        insert_text(cover, (72, 140), "İçindekiler", 16)
        current_page = 1
        extra_toc_pages = max(0, (len(documents) - 20 + 24) // 25)
        toc_page_indexes = list(range(extra_toc_pages + 1))
        for _ in range(extra_toc_pages):
            combined.new_page()
        current_page += extra_toc_pages
        total = len(documents)
        with TemporaryDirectory(prefix="kotanizer-book-") as temporary_directory:
            for index, (document, source_path) in enumerate(zip(documents, sources), start=1):
                if on_progress is not None:
                    on_progress(index, total, document.title)
                ext = source_path.suffix.casefold()
                if ext == ".pdf" and source_path.is_file():
                    with fitz.open(source_path) as source_pdf:
                        start_page = current_page + 1
                        toc.append([1, f"{index:02d} — {document.title}", start_page])
                        combined.insert_pdf(source_pdf)
                        current_page += len(source_pdf)
                    continue
                section_path = Path(temporary_directory) / f"section-{index}.pdf"
                if ext == ".docx" and source_path.is_file():
                    if not _word_docx_to_pdf(source_path, section_path):
                        _write_pdf_from_ast(document, section_path, source=source_path)
                else:
                    _write_pdf_from_ast(document, section_path, source=source_path)
                with fitz.open(section_path) as source_pdf:
                    start_page = current_page + 1
                    toc.append([1, f"{index:02d} — {document.title}", start_page])
                    combined.insert_pdf(source_pdf)
                    current_page += len(source_pdf)
            combined.set_toc(toc)
            for index, item in enumerate(toc):
                toc_page_index = 0 if index < 20 else 1 + (index - 20) // 25
                line_index = index if index < 20 else (index - 20) % 25
                y = 180 + line_index * 24 if toc_page_index == 0 else 72 + line_index * 24
                toc_page = combined[toc_page_indexes[toc_page_index]]
                insert_text(toc_page, (84, y), str(item[1]), 11)
                toc_page.insert_link({
                    "kind": fitz.LINK_GOTO,
                    "from": fitz.Rect(72, y - 16, 540, y + 8),
                    "page": int(item[2]) - 1,
                })
            combined.save(target, garbage=4, deflate=True)
            combined.close()
