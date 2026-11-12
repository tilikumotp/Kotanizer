"""Strict request and response models for the local API."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from app.models.ast_schema import DocumentAST


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ScanRequest(StrictModel):
    root_folder: str
    recursive: bool = True


class AnalyzeRequest(StrictModel):
    root_folder: str
    recursive: bool = True


class ConvertRequest(StrictModel):
    source_paths: list[str] = Field(min_length=1)
    target_format: str
    output_folder: str | None = None


class PlanOperation(StrictModel):
    original_path: str
    new_path: str
    op_type: str
    file_hash: str
    reason: str = ""


class PlanRequest(StrictModel):
    root_folder: str
    operation_type: str = "organize"
    operations: list[PlanOperation]


class ExecuteRequest(StrictModel):
    batch_id: str
    excluded_paths: list[str] = Field(default_factory=list)


class RollbackRequest(StrictModel):
    batch_id: str


class DiffTreeNode(StrictModel):
    name: str
    path: str
    action: str = "unchanged"
    children: list["DiffTreeNode"] = Field(default_factory=list)


class DryRunDiffTree(StrictModel):
    batch_id: str
    root_folder: str
    operations: list[PlanOperation]
    current_tree: list[DiffTreeNode]
    tree: list[DiffTreeNode]


class ParseResponse(StrictModel):
    document: DocumentAST
    cached: bool


class ClusterSimilarDoc(StrictModel):
    path: str
    similarity: float


class ClusterResult(StrictModel):
    cluster_id: int
    folder_name: str
    document_paths: list[str]
    existing_folder: str | None = None
    confidence: dict[str, float] = Field(default_factory=dict)
    reasons: dict[str, str] = Field(default_factory=dict)
    similar: dict[str, list[ClusterSimilarDoc]] = Field(default_factory=dict)


class SequenceEdge(StrictModel):
    source: str
    target: str
    weight: float
    reason: str


class GapWarning(StrictModel):
    kind: str
    before_path: str | None = None
    after_path: str | None = None
    missing_number: int | None = None
    inferred_topic: str | None = None
    details: str


class DuplicatePair(StrictModel):
    first_path: str
    second_path: str
    similarity: float
    recommended_primary: str
    archive_path: str


class AnalysisResponse(StrictModel):
    clusters: list[ClusterResult]
    ordered_paths: list[str]
    edges: list[SequenceEdge]
    gaps: list[GapWarning]
    duplicates: list[DuplicatePair]
    embedding_provider: str = ""


class LibraryRow(StrictModel):
    sha256: str
    file_path: str
    title: str = ""
    updated_at: str = ""
    chars: int = 0


class LibraryStatus(StrictModel):
    documents: int
    fts_indexed: int
    fts_available: bool
    needs_reindex: bool
    embedding_provider: str = ""


class LibraryResponse(StrictModel):
    documents: list[LibraryRow]
    status: LibraryStatus


class ReindexResponse(StrictModel):
    reindexed: int
    documents: int


class SearchHit(StrictModel):
    sha256: str
    file_path: str
    title: str = ""
    # Raw text with \x01/\x02 sentinels around matches; the UI escapes and renders
    # <mark> so no HTML ever flows from SQLite content into the DOM.
    snippet: str = ""
    fts_score: float | None = None
    dense_score: float | None = None
    score: float = 0.0


class SearchResponse(StrictModel):
    query: str
    mode: str
    engine: str = "fts"
    total: int = 0
    hits: list[SearchHit]
