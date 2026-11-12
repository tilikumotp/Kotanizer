"""Unified, format-independent document representation."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class HeadingNode(BaseModel):
    model_config = ConfigDict(extra="forbid")

    level: int = Field(ge=1, le=6)
    text: str
    page: int = Field(default=1, ge=1)


class SectionNode(BaseModel):
    model_config = ConfigDict(extra="forbid")

    heading: str = ""
    paragraphs: list[str] = Field(default_factory=list)
    tables: list[list[list[str]]] = Field(default_factory=list)
    code_blocks: list[str] = Field(default_factory=list)
    equations: list[str] = Field(default_factory=list)


class FigureNode(BaseModel):
    """Metadata for an embedded raster; image stays in the source file, not in the AST."""

    model_config = ConfigDict(extra="forbid")

    id: str  # sha256 of the image bytes, used by renderers to de-duplicate
    page: int = Field(default=1, ge=1)
    width_px: int = Field(default=0, ge=0)
    height_px: int = Field(default=0, ge=0)
    section: int = Field(default=0, ge=0)
    caption: str = ""


class SequenceSignal(BaseModel):
    kind: str
    value: str
    number: int | None = None
    date_iso: str | None = None
    source: str = "content"


class DocumentAST(BaseModel):
    model_config = ConfigDict(extra="forbid")

    file_path: str
    sha256_hash: str
    file_size: int = Field(ge=0)
    extension: str
    page_count: int = Field(default=1, ge=1)
    title: str
    headings: list[HeadingNode] = Field(default_factory=list)
    sections: list[SectionNode] = Field(default_factory=list)
    figures: list[FigureNode] = Field(default_factory=list)
    defined_terms: list[str] = Field(default_factory=list)
    referenced_terms: list[str] = Field(default_factory=list)
    explicit_sequence_signals: list[SequenceSignal] = Field(default_factory=list)
    modified_at: str | None = None

    @property
    def full_text(self) -> str:
        parts = [self.title]
        parts.extend(heading.text for heading in self.headings)
        for section in self.sections:
            parts.extend(section.paragraphs)
            parts.extend(section.code_blocks)
            parts.extend(section.equations)
            parts.extend(cell for table in section.tables for row in table for cell in row)
        return "\n".join(part for part in parts if part)
