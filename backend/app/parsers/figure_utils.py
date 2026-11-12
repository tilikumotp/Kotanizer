"""Shared figure-extraction rules used by the PDF/PPTX parsers and the converter.

Figures carry metadata only (never image bytes) in the AST: bytes would bloat
``documents_cache``. Renderers re-read the source file when they need pixels.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Any

from app.config import settings
from app.models.ast_schema import FigureNode

# A raster covering more than ~90% of its page area is a page background
# (typical for scans); it is not a figure the compiler should spread out.
_BACKGROUND_AREA_SHARE = 0.9
# Logos or watermarks seen on this many pages (with at least 4 pages total)
# are treated as document chrome rather than content.
_REPEAT_PAGE_RATIO = 0.4


def _digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


@dataclass
class FigureItem:
    """A candidate that survived the per-image filters (payload is not bytes-safe JSON)."""

    node: FigureNode
    payload: Any = field(default=None, repr=False, compare=False)


class FigureCollector:
    """Per-document collector applying min-side, background and repeated-digest filters."""

    def __init__(self, min_side: int | None = None, max_per_doc: int | None = None) -> None:
        self._min_side = settings.figures_min_side if min_side is None else min_side
        self._max_per_doc = settings.figures_max_per_doc if max_per_doc is None else max_per_doc
        self._items: list[FigureItem] = []
        self._page_seen: dict[str, set[int]] = {}  # digest -> pages showing it

    def add(
        self,
        *,
        page: int,
        width_px: int,
        height_px: int,
        raw: bytes,
        page_width_px: int | None = None,
        page_height_px: int | None = None,
        page_area_ratio: float | None = None,
        section: int = 0,
        caption: str = "",
        payload: Any = None,
    ) -> FigureItem | None:
        """Register one raster; returns None when the per-image filters reject it.

        ``page_area_ratio`` lets callers that already computed the placement
        share (PDF rects are in points, image dims in px) supply the consistent
        value; ``page_width_px``/``page_height_px`` require same-unit inputs.
        """
        if not raw or width_px < self._min_side or height_px < self._min_side:
            return None
        ratio = page_area_ratio
        if ratio is None and page_width_px and page_height_px:
            page_area = float(page_width_px) * float(page_height_px)
            if page_area > 0:
                ratio = (width_px * height_px) / page_area
        if ratio is not None and ratio > _BACKGROUND_AREA_SHARE:
            return None
        digest = _digest(raw)
        self._page_seen.setdefault(digest, set()).add(page)
        item = FigureItem(
            node=FigureNode(
                id=digest,
                page=page,
                width_px=int(width_px),
                height_px=int(height_px),
                section=section,
                caption=caption,
            ),
            payload=payload if payload is not None else raw,
        )
        self._items.append(item)
        return item

    def finish(self, page_count: int) -> list[FigureItem]:
        """Drop repeated digests, apply the per-document cap, return the survivors."""
        kept: list[FigureItem] = []
        check_pages = page_count >= 4
        for item in self._items:
            pages = self._page_seen.get(item.node.id, set())
            if check_pages and len(pages) > _REPEAT_PAGE_RATIO * page_count:
                continue
            kept.append(item)
        if len(kept) > self._max_per_doc:
            kept = sorted(
                kept,
                key=lambda item: (item.node.width_px * item.node.height_px, item.node.page),
                reverse=True,
            )[: self._max_per_doc]
            kept.sort(key=lambda item: (item.node.page, item.node.section))
        return kept

    @staticmethod
    def nodes(items: list[FigureItem]) -> list[FigureNode]:
        return [item.node for item in items]
