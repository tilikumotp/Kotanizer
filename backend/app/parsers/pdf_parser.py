"""PDF parser based on PyMuPDF text blocks, font sizes, table detection, and RapidOCR fallback."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pymupdf as fitz
from loguru import logger

from app.config import settings
from app.models.ast_schema import DocumentAST, HeadingNode, SectionNode
from app.parsers.base_parser import BaseParser, clean_title
from app.parsers.figure_utils import FigureCollector
from app.parsers.ocr_engine import OcrPageCache, get_ocr_engine, is_blank_page, preprocess_image

if hasattr(fitz, "no_recommend_layout"):
    fitz.no_recommend_layout()


class PDFParser(BaseParser):
    def parse(self, path: Path, sha256_hash: str | None = None) -> DocumentAST:
        self.ensure_supported(path)
        try:
            document = fitz.open(path)
        except (fitz.FileDataError, OSError) as exc:
            logger.warning("Unable to open PDF {}: {}", path, exc)
            raise ValueError(f"PDF is corrupt or inaccessible: {path.name}") from exc
        try:
            if document.needs_pass:
                raise PermissionError(f"Password-protected PDF cannot be parsed without a password: {path.name}")
            sections: list[SectionNode] = [SectionNode()]
            headings: list[HeadingNode] = []
            page_texts: list[str] = []
            first_page_title = ""
            figures = FigureCollector()
            # Raw byte cache per xref: one logo on 20 pages is extracted once.
            xref_bytes: dict[int, bytes] = {}
            title = clean_title(document.metadata.get("title", "") if document.metadata else "")
            for page_index, page in enumerate(document, start=1):
                data = page.get_text("dict")
                blocks: list[tuple[float, float, str, float]] = []
                sizes: list[float] = []
                for block in data.get("blocks", []):
                    if block.get("type") != 0:
                        continue
                    line_texts = [
                        "".join(span.get("text", "") for span in line.get("spans", [])).replace("\u00a0", " ").strip()
                        for line in block.get("lines", [])
                    ]
                    text = " ".join(part for part in line_texts if part).strip()
                    if not text:
                        continue
                    size = max(
                        (span.get("size", 0.0) for line in block.get("lines", []) for span in line.get("spans", [])),
                        default=0.0,
                    )
                    blocks.append((block["bbox"][1], block["bbox"][0], text, size))
                    sizes.append(size)
                page_texts.extend(item[2] for item in blocks)
                if page_index == 1 and blocks:
                    title_candidates = [item for item in blocks if clean_title(item[2])]
                    if title_candidates:
                        first_page_title = max(title_candidates, key=lambda item: item[3])[2]
                median_size = sorted(sizes)[len(sizes) // 2] if sizes else 0.0
                for _, _, text, size in sorted(blocks):
                    if size >= max(16.0, median_size * 1.45) and len(text) < 180 and clean_title(text):
                        level = 1 if size >= max(21.0, median_size * 1.8) else 2
                        headings.append(HeadingNode(level=level, text=text, page=page_index))
                        sections.append(SectionNode(heading=text))
                    else:
                        sections[-1].paragraphs.append(text)
                if page.get_drawings():
                    try:
                        table_finder = page.find_tables()
                        for table in table_finder.tables:
                            extracted = table.extract()
                            sections[-1].tables.append(
                                [[str(cell or "").strip() for cell in row] for row in extracted]
                            )
                    except (AttributeError, RuntimeError, ValueError) as exc:
                        logger.debug("PDF table detection unavailable on page {} of {}: {}", page_index, path, exc)
                self._collect_page_figures(document, page, page_index, len(sections) - 1, figures, xref_bytes)
            text = "\n".join(page_texts)
            if not text.strip():
                text = self._ocr_pages(document, path, page_texts, sections, first_page_title)
            if not text.strip():
                raise ValueError(f"PDF contains no extractable text and may be scanned: {path.name}")
            if not title:
                title = first_page_title.strip()
            ast = self.build_ast(path, headings, sections, len(document), title, sha256_hash)
            return ast.model_copy(update={"figures": FigureCollector.nodes(figures.finish(len(document)))})
        finally:
            document.close()

    @staticmethod
    def _collect_page_figures(
        document: fitz.Document,
        page: fitz.Page,
        page_index: int,
        section: int,
        figures: FigureCollector,
        xref_bytes: dict[int, bytes],
    ) -> None:
        """Record raster figures for this page; skip page-background scans."""
        page_area = float(page.rect.width) * float(page.rect.height)
        for img_info in page.get_images(full=True):
            try:
                xref = int(img_info[0])
                width_px = int(img_info[2]) if img_info[2] else 0
                height_px = int(img_info[3]) if img_info[3] else 0
                page_area_ratio: float | None = None
                if page_area > 0 and hasattr(page, "get_image_rects"):
                    placements = page.get_image_rects(xref)
                    if placements:
                        spot = max(placements, key=lambda rect: rect.width * rect.height)
                        page_area_ratio = (float(spot.width) * float(spot.height)) / page_area
                        if page_area_ratio > 0.9:
                            continue  # full-page raster: this page itself is a scan
                raw = xref_bytes.get(xref)
                if raw is None:
                    raw = document.extract_image(xref)["image"]
                    xref_bytes[xref] = raw
                figures.add(
                    page=page_index,
                    width_px=width_px,
                    height_px=height_px,
                    raw=raw,
                    page_area_ratio=page_area_ratio,
                    section=section,
                )
            except Exception as exc:
                logger.debug("Skipping PDF image xref {} on page {}: {}", img_info[0], page_index, exc)

    def _ocr_pages(
        self,
        document: fitz.Document,
        path: Path,
        page_texts: list[str],
        sections: list[SectionNode],
        first_page_title: str,
    ) -> str:
        """RapidOCR fallback for image-only PDFs; per-page cache prevents repeat work."""
        ocr = get_ocr_engine()
        if ocr is None:
            return ""
        cache = OcrPageCache()
        limit = settings.ocr_max_pages
        for page_index, page in enumerate(document, start=1):
            if 0 <= limit < page_index:
                break
            pix = page.get_pixmap(dpi=settings.ocr_dpi, colorspace=fitz.csRGB)
            img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3)
            if settings.ocr_preprocess:
                img = preprocess_image(img)
            if settings.ocr_blank_skip and is_blank_page(img):
                continue
            lines = cache.get(img)
            if lines is None:
                lines = ocr(img)
                cache.put(img, lines)
            if not lines:
                continue
            if page_index == 1 and not first_page_title:
                first_page_title = clean_title(lines[0])
            paragraph = " ".join(lines)
            page_texts.append(paragraph)
            sections[-1].paragraphs.append(paragraph)
        if 0 <= limit < len(document):
            logger.warning(
                "OCR fallback processed only the first {} of {} pages of {}; "
                "the remaining pages were skipped (raise KOTANIZER_OCR_MAX_PAGES in .env to OCR the whole book)",
                limit,
                len(document),
                path,
            )
        return "\n".join(page_texts)
