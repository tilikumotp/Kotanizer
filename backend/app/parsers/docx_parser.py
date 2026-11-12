"""DOCX parser preserving heading styles, lists, tables and equation XML."""

from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph
from loguru import logger

from app.models.ast_schema import DocumentAST, HeadingNode, SectionNode
from app.parsers.base_parser import BaseParser


class DOCXParser(BaseParser):
    def parse(self, path: Path, sha256_hash: str | None = None) -> DocumentAST:
        self.ensure_supported(path)
        try:
            document = Document(path)
        except (OSError, ValueError, KeyError) as exc:
            logger.warning("Unable to parse DOCX {}: {}", path, exc)
            raise ValueError(f"DOCX is corrupt, encrypted, or inaccessible: {path.name}") from exc
        sections = [SectionNode()]
        headings: list[HeadingNode] = []
        title = ""
        page_breaks = 0
        for block in document.element.body.iterchildren():
            if block.tag.endswith("}p"):
                paragraph = Paragraph(block, document)
                text = paragraph.text.strip()
                page_breaks += len(paragraph._p.xpath(".//w:br[@w:type='page']"))
                equations = paragraph._p.xpath(".//m:oMath | .//m:oMathPara")
                for equation in equations:
                    equation_text = "".join(equation.itertext()).strip()
                    if equation_text:
                        sections[-1].equations.append(equation_text)
                style_name = paragraph.style.name if paragraph.style is not None else ""
                if style_name.casefold().startswith("heading"):
                    try:
                        level = min(6, max(1, int(style_name.split()[-1])))
                    except ValueError:
                        level = 1
                    if text:
                        headings.append(HeadingNode(level=level, text=text, page=page_breaks + 1))
                        sections.append(SectionNode(heading=text))
                        if level == 1 and not title:
                            title = text
                elif text:
                    if paragraph._p.pPr is not None and paragraph._p.pPr.numPr is not None:
                        left_indent = paragraph.paragraph_format.left_indent
                        level = int(left_indent.pt // 18) if left_indent is not None else 0
                        sections[-1].paragraphs.append(f"{'  ' * min(level, 8)}• {text}")
                    else:
                        sections[-1].paragraphs.append(text)
            elif block.tag.endswith("}tbl"):
                table = Table(block, document)
                sections[-1].tables.append(
                    [[cell.text.strip() for cell in row.cells] for row in table.rows]
                )
        title_property = document.core_properties.title
        if title_property:
            title = title_property.strip()
        return self.build_ast(path, headings, sections, page_breaks + 1, title, sha256_hash)
