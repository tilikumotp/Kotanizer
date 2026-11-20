# Architecture

Kotanizer is a single-user desktop application. A Python service (FastAPI) runs on
loopback, a React frontend is rendered either in a native `pywebview` window or a
browser, and all state lives in a local SQLite database. There is no server-side
account, no cloud component and no telemetry.

```
frontend (React + Vite)
        │  REST + WebSocket
        ▼
backend/app/main.py ── parsers ── intelligence ── filesystem
        │                              │               │
        └──────── SQLite (WAL) ────────┴───────────────┘
                       documents_cache / batches / file_operations
```

## Unified document AST

`backend/app/models/ast_schema.py` defines `DocumentAST`, `HeadingNode`,
`SectionNode` and the sequence signals. It carries the resolved path, SHA-256,
file size, extension, page/slide count, title, ordered headings, paragraphs,
tables, code blocks, equations, defined and referenced terms, filename/content
sequence signals and modification time.

* **PDF:** PyMuPDF extracts text blocks and detects headings from per-page font
  size distributions; metadata and first-page typography inform title inference.
  Native vector tables are searched only on pages that contain vector drawings,
  so the expensive table-finder pass never runs on ordinary text-only pages.
  Embedded rasters are recorded as `FigureNode` metadata; full-page scan
  backgrounds, tiny rasters and per-page repeated logos are filtered out.
  Encrypted PDFs are reported as inaccessible. A textless, image-only PDF falls
  back to OCR (RapidOCR; Turkish uses the PP-OCRv6 recognition route, pages are
  preprocessed, near-empty pages are skipped and per-page results are cached
  under `<DATA_DIR>\ocr_cache`). OCR output is never reported as a successful
  text extraction.
* **DOCX:** `python-docx` reads body XML order so tables stay interleaved with
  paragraphs, maps heading styles and list indentation, extracts explicit page
  breaks and reads Office Math text.
* **PPTX:** `python-pptx` retains slide order and title, bullet depth, tables and
  speaker notes.
* **Markdown/TXT:** the parser retains headings, paragraphs, lists, pipe tables,
  fenced code and display equations without requiring Pandoc; Pandoc is optional
  and only used for richer HTML conversion output.

Shared term heuristics recognize headings, `Tanım:`, `Definition:`, `Theorem:`
and patterns such as "X nedir" / "X is defined as". Ordinal patterns cover
Turkish and English lesson/week/chapter/module/topic/part/lab words with Arabic
or Roman numerals and date signals. Hash-keyed AST JSON and optional vector BLOBs
are persisted in SQLite.

## Kitaplık: persistent cache and search

The **Kitaplık** tab exposes the persistent `documents_cache` corpus (Ctrl+K
Spotlight remains session-scoped to the current folder). `GET /api/library`
lists cached documents with their index status. `GET /api/search` supports three
ranking modes:

| Mode | Implementation |
| --- | --- |
| `fts` | BM25 over a SQLite FTS5 `documents_fts` projection |
| `dense` | cosine similarity over cached embeddings |
| `hybrid` | reciprocal-rank fusion of both |

Turkish letter folding (`İ→i`, `I→ı`, combining dot stripped) is applied
identically to the index and to queries. SQLite builds without FTS5 fall back to
a `LIKE` search. `POST /api/library/reindex` rebuilds the projection from the
cache. Snippets carry `\x01`/`\x02` sentinels that the UI renders as `<mark>`
elements, so document content never reaches the DOM as HTML.

## Unsupervised topic clustering

The document vector is a weighted pool of `title + headings + defined terms`,
opening paragraphs, and body plus referenced terms:

```
v_d = 0.45 × v_structure + 0.35 × v_intro + 0.20 × v_body
```

For sets with fewer than 20 documents, average-linkage agglomerative clustering
uses precomputed cosine distances and a `0.35` distance threshold; this avoids
dimensionality-reduction overhead and unstable projections on very small sets.
For `N >= 20`, the pipeline centers the vectors, reduces them with PCA
(`n_components=min(20, n_features)`, seed `42`) and runs HDBSCAN with
`min_cluster_size=3`, Euclidean distance and EOM selection. PCA replaced UMAP to
keep numba/llvmlite (~115 MB) out of the installer. Folder names come from
high-scoring heading bigrams and trigrams, normalized to safe ASCII names.
HDBSCAN noise is preserved as a separate unassigned group.

## Prerequisite DAG and lesson order

Within each cluster, the pairwise directional score is:

```
W(i → j) = 0.55 × S_explicit + 0.30 × S_concept + 0.15 × S_complexity
```

Explicit ordinal and date signals are directional. The asymmetric concept score
is `cos(T_i,K_j) - cos(T_j,K_i)`, where `T` contains definitions from the title,
headings and defined terms while `K` contains body and referenced terms.
Complexity combines introductory/advanced markers, formula density and lexical
density. If `|W| < 0.08` and the optional local LLM is enabled, the pairwise
outlines are sent to that local OpenAI-compatible endpoint with a JSON-schema
response format. Positive edges form a weighted directed graph. Cycles are
broken iteratively by removing the lowest-weight edge on each detected cycle;
Kahn's topological sort prioritizes ready nodes by descending out-degree and
stable path.

This is a reviewable heuristic, not a guarantee of pedagogical correctness. The
API returns edge weights and rationale, and the UI shows the resulting order and
inferred gap warnings before any filesystem operation.

## Curriculum gaps and duplicate versions

* **Duplicates:** a pair is marked when embedding cosine similarity exceeds
  `0.94` or normalized paragraph-term Jaccard similarity exceeds `0.85`. The
  longer text is the preferred primary and the latest modification time breaks
  ties. The redundant file is proposed for `_Arsiv_Kopyalar`; it is not moved
  until the dry-run is accepted.
* **Explicit gaps:** ordinal jumps (for example lesson 2 to lesson 4).
* **Inferred gaps:** consecutive-document cosine distance compared with the
  cluster's `mean + 1.5 × standard deviation`. When the threshold is exceeded,
  referenced terms that were never defined are reported as an inferred missing
  topic. These are review prompts, not proof that a lesson is absent.

## Conversion and study-book compiler

Targets are PDF, DOCX, Markdown, HTML and TXT; PDF, DOCX, PPTX, Markdown and TXT
are accepted as sources. PDF-to-DOCX first tries `pdf2docx` and falls back to the
AST writer. DOCX-to-PDF uses Microsoft Word COM on Windows when available and
otherwise a local PyMuPDF writer. HTML output uses Pandoc when installed and
falls back to a pure-Python serializer. The fallback prioritizes readable text
and structural elements over identical source-page geometry. AST serializers
retain headings, tables, lists, code and extracted equations.

The study-book compiler consumes an explicit ordered path list. DOCX output
contains a Word-updatable TOC field; PDF output contains a cover, linked contents
entries and a PDF outline. Existing outputs and outputs that match an input
source are rejected rather than overwritten.

## SQLite WAL and transaction safety

The required tables are created in WAL mode:

* `documents_cache(sha256 PRIMARY KEY, file_path, ast_json, embedding, updated_at)`
* `batches(batch_id PRIMARY KEY, created_at, root_folder, operation_type, status, summary_json)`
* `file_operations(op_id PRIMARY KEY, batch_id, original_path, new_path, op_type, file_hash, status)`

The planner resolves every path beneath the selected root, verifies each SHA-256,
rejects source/destination identity and existing destinations, and returns a
dry-run tree. Execution re-verifies hashes and collision state immediately before
each atomic same-volume rename and durably logs each completed operation. A
partial batch is automatically reverted in LIFO order where possible. Manual
rollback verifies the moved file hash, rejects an occupied original path,
reverses in LIFO order and removes only empty directories created by that batch.
If recovery itself fails, the batch stays `recovery_required` for visible
operator intervention.

The Windows context-menu endpoint only writes an importable `.reg` file in the
current user's hive; importing it into the registry remains an explicit user
action.

## Local API surface

The service binds to loopback by default:

| Route | Function |
| --- | --- |
| `GET /api/health` | Service readiness |
| `POST /api/pick-folder` | Native Windows folder picker |
| `POST /api/scan` | Parse supported documents recursively |
| `GET /api/parse?path=...` | Parse one document |
| `POST /api/analyze` | Embed, cluster, sequence, detect gaps and duplicates |
| `POST /api/convert` | Batch or single conversion |
| `POST /api/compile` | Compile ordered documents into a study book |
| `POST /api/transactions/plan` | Create a dry-run plan and visual tree |
| `POST /api/transactions/execute` | Apply the approved batch; optional `excluded_paths` leaves selected operations untouched |
| `POST /api/transactions/rollback` | Reverse a completed batch |
| `GET /api/transactions` | Transaction history |
| `GET /api/progress` | Current long-running operation status (restores progress after reconnects) |
| `POST /api/windows/context-menu` | Generate a `.reg` file |
| `WS /ws/progress` | Scan, analysis and transaction progress |

Schemas are in `backend/app/models/api_schema.py`. Folder scans parse up to four
documents concurrently, keep results in path order and report progress as each
document completes. A file that is corrupt, encrypted, oversized or
permission-denied is logged and skipped without aborting the rest of the scan;
individual parse requests return an explicit error. Cache misses reuse the
initial SHA-256 digest during parsing so the same file is never read twice.

## Organizer review controls

The Smart Organizer allows editing cluster-folder names and the
`{order}_{title}` file-name template, filtering moves by extension and
included/excluded keywords, manually reordering documents, assigning documents to
existing or user-created groups, and pinning a file in its current location.
Similar-document pairs let the user choose which version to keep. Before
execution, the dry-run preview also allows individual planned moves to be
unchecked; excluded files remain untouched while the checked operations run and
stay rollbackable as one batch.
