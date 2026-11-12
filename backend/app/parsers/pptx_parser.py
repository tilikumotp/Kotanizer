"""PowerPoint parser retaining slide order, bullet depth, notes and tables."""

from __future__ import annotations

from pathlib import Path

from loguru import logger
from pptx import Presentation

from app.models.ast_schema import DocumentAST, HeadingNode, SectionNode
from app.parsers.base_parser import BaseParser, clean_title
from app.parsers.figure_utils import FigureCollector


class PPTXParser(BaseParser):
    def parse(self, path: Path, sha256_hash: str | None = None) -> DocumentAST:
        self.ensure_supported(path)
        try:
            presentation = Presentation(path)
        except (OSError, ValueError, KeyError) as exc:
            logger.warning("Unable to parse PPTX {}: {}", path, exc)
            raise ValueError(f"PPTX is corrupt or inaccessible: {path.name}") from exc
        sections: list[SectionNode] = []
        headings: list[HeadingNode] = []
        figures = FigureCollector()
        # pptx Length values are EMU: 914400 EMU per inch (96 px are 9525 EMU).
        slide_px = (float(presentation.slide_width) / 9525.0, float(presentation.slide_height) / 9525.0)
        for slide_number, slide in enumerate(presentation.slides, start=1):
            title_shape = slide.shapes.title
            # A picture placeholder can be the "title" shape and has no text.
            raw_title = (getattr(title_shape, "text", "") or "").strip() if title_shape is not None else ""
            title = clean_title(raw_title)
            if title:
                headings.append(HeadingNode(level=1, text=title, page=slide_number))
            section = SectionNode(heading=title or "")
            for shape in slide.shapes:
                if shape.has_table:
                    section.tables.append(
                        [[cell.text.strip() for cell in row.cells] for row in shape.table.rows]
                    )
                elif hasattr(shape, "image"):
                    try:
                        image = shape.image
                        width_px, height_px = image.size
                        figures.add(
                            page=slide_number,
                            width_px=width_px,
                            height_px=height_px,
                            raw=image.blob,
                            page_width_px=slide_px[0],
                            page_height_px=slide_px[1],
                            section=len(sections),
                        )
                    except (TypeError, ValueError, KeyError, OSError) as exc:
                        logger.debug("Skipping picture on slide {} of {}: {}", slide_number, path, exc)
                elif shape.has_text_frame and shape != slide.shapes.title:
                    for paragraph in shape.text_frame.paragraphs:
                        text = paragraph.text.strip()
                        if text:
                            section.paragraphs.append(f"{'  ' * min(paragraph.level, 8)}• {text}")
            if slide.has_notes_slide:
                notes = slide.notes_slide.notes_text_frame.text.strip()
                if notes and notes != raw_title:
                    section.paragraphs.append(f"Speaker notes: {notes}")
            sections.append(section)
        metadata_title = clean_title(getattr(presentation.core_properties, "title", "") or "")
        ast = self.build_ast(
            path, headings, sections, len(presentation.slides), metadata_title or (
                headings[0].text if headings else ""
            ), sha256_hash
        )
        return ast.model_copy(
            update={"figures": FigureCollector.nodes(figures.finish(len(presentation.slides)))}
        )
