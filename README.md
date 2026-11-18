# Kotanizer

Windows-first, local-first desktop software for document conversion, semantic course grouping, prerequisite sequencing, curriculum gap review, and reversible file organization. Documents and derived data stay on the local machine. Classification and conversion do not modify source files. File operations are only executed after the user reviews and confirms a dry-run plan.

## Download

The easiest way to use Kotanizer is the prebuilt installer from [GitHub Releases](https://github.com/tilikumotp/Kotanizer/releases): download `Kotanizer-Setup.exe`, run it, done. A portable `Kotanizer-Windows-x64.zip` (no installation required, extract and run `Kotanizer.exe`) is published alongside it. Both bundles ship the bundled Model2Vec model, so semantic search works out of the box. The installer is unsigned, so Windows SmartScreen will warn once — check the SHA-256 published in the release notes.

Prefer building from source? Follow the quick start below.

## Windows quick start

Requirements: 64-bit Python 3.11+, Node.js 20.19+ (or 22.12+), and Microsoft Word (optional, for highest-fidelity DOCX-to-PDF output).

```powershell
git clone https://github.com/tilikumotp/Kotanizer.git
cd Kotanizer
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
cd frontend
npm install
npm run build
cd ..
.\.venv\Scripts\python.exe backend\run_desktop.py
```

The desktop launcher starts FastAPI on `127.0.0.1:8765` and shows the built React UI in a native `pywebview` window. For browser development, run `python run_desktop.py` from `backend` and `npm run dev` from `frontend`; Vite proxies API and WebSocket requests. `python run_desktop.py --browser` uses the system browser instead of pywebview. Production assets in `frontend/dist` are served by FastAPI.

### Building the installer

To produce the PyInstaller bundle and the Inno Setup installer yourself:

```powershell
.\.venv\Scripts\python.exe packaging\build_package.py
```

The script builds the frontend, runs PyInstaller with `packaging/Kotanizer.spec`, and compiles `packaging/output/Kotanizer-Setup.exe`. It requires [Inno Setup 6](https://jrsoftware.org/isinfo.php) (installed under `%LOCALAPPDATA%\Programs\Inno Setup 6` or `C:\Program Files (x86)\Inno Setup 6`).

### Local inference setup

The app never uploads documents anywhere. Embeddings come from the bundled Model2Vec model, so search and clustering need no network access. The only network access is a one-time download of the Turkish OCR recognition model (~73 MB from ModelScope) the first time the v3 OCR route needs it; set `OCR_ALLOW_DOWNLOAD=0` to forbid that download and keep OCR fully offline (OCR then uses the legacy engine, which supports Chinese/English only, or stays disabled). Configure the following optional environment variables (prefix `KOTANIZER_`) or set them in a `.env` file:

| Name | Default | Meaning |
| --- | --- | --- |
| `DATA_DIR` | `%LOCALAPPDATA%\Kotanizer` | Local database and model directory |
| `DATABASE_PATH` | `<DATA_DIR>\kotanizer.sqlite3` | SQLite path override |
| `MODEL_ID` | `intfloat/multilingual-e5-small` | Tokenizer model ID matching the ONNX export |
| `ONNX_MODEL_PATH` | `<DATA_DIR>\models\model.onnx` when present | Local token-embedding ONNX model |
| `ENABLE_LLM_TIEBREAKER` | `false` | Enable local JSON-constrained ordering tie-breaks |
| `OLLAMA_BASE_URL` | unset | Local OpenAI-compatible endpoint, e.g. `http://127.0.0.1:11434/v1` |
| `OCR_MAX_PAGES` | `15` | Scanned-PDF OCR page limit (`0` disables OCR); skipped pages are logged |
| `OCR_DPI` | `150` | DPI of the raster pass used by the OCR fallback |
| `OCR_LANG` | `tr` | RapidOCR recognition language; `tr` selects the PP-OCRv6 medium route |
| `OCR_PREPROCESS` | `true` | Grayscale + percentile autocontrast before OCR rasters |
| `OCR_BLANK_SKIP` | `true` | Skip OCR on near-empty pages (ink fraction below 0.4%) |
| `OCR_ENGINE` | `auto` | `auto` \| `rapidocr` (v3 pack) \| `legacy` (rapidocr-onnxruntime, ch/en only) |
| `OCR_ALLOW_DOWNLOAD` | `true` | Let the v3 pack fetch the Turkish recognition model once from ModelScope; `false` keeps OCR fully offline (legacy engine) |
| `FIGURES_MIN_SIDE` | `96` | Rasters whose smaller side is below this are dropped from figures/outputs |
| `FIGURES_MAX_PER_DOC` | `100` | Maximum figures kept per document (largest first) |
| `FIGURES_REPEAT_RATIO` | `0.4` | Digests repeating on more than this share of pages are treated as logos/watermarks |
| `OLLAMA_MODEL` | `qwen2.5:3b` | Model served by Ollama or llama.cpp |

With an ONNX file and its matching tokenizer present locally, Windows initializes `DmlExecutionProvider` first (DirectML works with supported NVIDIA, AMD and Intel GPUs) and then falls back to `CPUExecutionProvider`. If the ONNX assets are absent, a deterministic local 384-dimensional hashing-vectorizer keeps the pipeline runnable; it is a lexical fallback, not equivalent to multilingual neural embeddings. This fallback is reported once at INFO level, not as an application error. The app does not download model files automatically. The selected provider is emitted with the analysis-complete WebSocket event. Model assets are kept outside the source tree.

## Core algorithms and behavior

### Unified document AST

`backend/app/models/ast_schema.py` defines `DocumentAST`, `HeadingNode`, `SectionNode` and sequence signals. It includes resolved path, SHA-256, file size, extension, page/slide count, title, ordered headings, paragraphs, tables, code blocks, equations, defined and referenced terms, filename/content sequence signals and modification time.

* **PDF:** PyMuPDF extracts text blocks and detects headings using page font-size distributions; metadata and first-page typography inform title inference. Native vector tables are searched only on pages containing vector drawings, avoiding the expensive table-finder pass on ordinary text-only pages. Embedded rasters are recorded as `FigureNode` metadata (full-page scan backgrounds, tiny rasters and per-page repeated logos are filtered out). Encrypted PDFs are reported as inaccessible. A textless, image-only PDF falls back to OCR (RapidOCR; Turkish uses the PP-OCRv6 recognition route, pages are preprocessed and near-empty pages are skipped, per-page results are cached under `<DATA_DIR>\ocr_cache`); OCR is not represented as successful text extraction.
* **DOCX:** `python-docx` reads body XML order so tables remain interleaved with paragraphs, maps heading styles and list indentation, extracts explicit page breaks and reads Office Math text.
* **PPTX:** `python-pptx` retains slide order/title, bullet depth, tables and speaker notes.
* **Markdown/TXT:** the parser retains headings, paragraphs, lists, pipe tables, fenced code and display equations without requiring Pandoc (Pandoc is optional and only used for richer HTML conversion output).

The shared term heuristics recognize headings, `Tanım:`, `Definition:`, `Theorem:` and patterns such as “X nedir” / “X is defined as”. Ordinal patterns include Turkish and English lesson/week/chapter/module/topic/part/lab words with Arabic or Roman numbers and date signals. Hash-keyed AST JSON and optional vector BLOBs are persisted in SQLite.

### Kitaplık (persistent cache + full-text search)

The **Kitaplık** tab exposes the persistent `documents_cache` corpus (Ctrl+K Spotlight stays session-scoped on the current folder). `GET /api/library` lists cached documents with their index status; `GET /api/search` runs BM25 full-text search over a SQLite FTS5 `documents_fts` projection, dense cosine similarity over cached embeddings, or a hybrid reciprocal-rank fusion of both (`mode=hybrid|fts|dense`). Turkish letter folding (`İ→i`, `I→ı`, combining dot stripped) is applied identically to the index and queries; FTS5-absent SQLite builds fall back to a LIKE search. `POST /api/library/reindex` rebuilds the projection from the cache. Snippets carry `\x01/\x02` sentinels that the UI renders as `<mark>` elements — document content never reaches the DOM as HTML.

### Unsupervised topic clustering

The document vector is weighted pooled from `title + headings + defined terms`, opening paragraphs, and body plus referenced terms:

`v_d = 0.45 × v_structure + 0.35 × v_intro + 0.20 × v_body`.

For sets with fewer than 20 documents, average-linkage agglomerative clustering uses precomputed cosine distances and a `0.35` distance threshold; this avoids dimensionality-reduction overhead and unstable projections on very small sets. For `N >= 20`, the pipeline centers the vectors, reduces them with PCA (`n_components=min(20, n_features)`, seed `42`) and runs HDBSCAN with `min_cluster_size=3`, Euclidean distance and EOM selection. PCA replaced UMAP to keep numba/llvmlite (~115 MB) out of the installer. Folder names come from high-scoring heading bigrams/trigrams, normalized to safe ASCII names. HDBSCAN noise is preserved as a separate unassigned group.

### Prerequisite DAG and lesson order

Within each cluster, the pairwise directional score is:

`W(i → j) = 0.55 × S_explicit + 0.30 × S_concept + 0.15 × S_complexity`.

Explicit ordinal/date signals are directional. The asymmetric concept score is `cos(T_i,K_j) - cos(T_j,K_i)`, where `T` contains definitions from title/headings/defined terms and `K` contains body and referenced terms. Complexity combines introductory/advanced markers, formula density and lexical density. If `|W| < 0.08` and the optional local LLM is enabled, the pairwise outlines are sent to that local OpenAI-compatible endpoint with a JSON schema response format. Positive edges form a weighted directed graph. Cycles are broken iteratively by removing the lowest-weight edge on a detected cycle; Kahn's topological sort prioritizes ready nodes by descending out-degree and stable path.

This is a reviewable heuristic, not a guarantee of pedagogical correctness. The API returns edge weights and rationale. The UI shows the resulting order and inferred gap warnings before any filesystem operation.

### Curriculum gaps and duplicate versions

* **Duplicates:** mark a pair if embedding cosine similarity is greater than `0.94` or normalized paragraph-term Jaccard similarity exceeds `0.85`. The longer text is the preferred primary; latest modification time breaks ties. The redundant file is proposed for `_Arsiv_Kopyalar`; it is not moved until the dry-run is accepted.
* **Explicit gaps:** detect ordinal jumps (for example, lesson 2 to lesson 4).
* **Inferred gaps:** compare consecutive-document cosine distance with the cluster's `mean + 1.5 × standard deviation`. When the threshold is exceeded, report referenced terms not previously defined as an inferred missing topic. These are prompts for review, not proof that a lesson is absent.

### Conversion and study-book compiler

Targets are PDF, DOCX, Markdown, HTML and TXT; PDF, DOCX, PPTX, Markdown and TXT are accepted as sources. PDF-to-DOCX first tries `pdf2docx` and falls back to the AST writer. DOCX-to-PDF uses Microsoft Word COM on Windows when available, otherwise a local PyMuPDF writer. HTML output uses Pandoc when it is installed and falls back to a pure-Python serializer otherwise. The fallback prioritizes readable text and structural elements over identical source-page geometry. AST serializers retain headings, tables, lists, code and extracted equations.

The study-book compiler consumes an explicit ordered path list. DOCX output contains a Word-updatable TOC field; PDF output contains a cover, linked contents entries and a PDF outline/TOC. Existing outputs and outputs that match an input source are rejected rather than overwritten.

### SQLite WAL and transaction safety

The required tables are created in WAL mode:

* `documents_cache(sha256 PRIMARY KEY, file_path, ast_json, embedding, updated_at)`
* `batches(batch_id PRIMARY KEY, created_at, root_folder, operation_type, status, summary_json)`
* `file_operations(op_id PRIMARY KEY, batch_id, original_path, new_path, op_type, file_hash, status)`

The planner resolves paths beneath the selected root, verifies every SHA-256, rejects source/destination identity and existing destinations, and returns a dry-run tree. Execution re-verifies hashes and collision state immediately before each atomic same-volume rename. Each completed operation is durably logged. A partial batch is automatically reverted in LIFO order where possible. Manual rollback verifies the moved file hash, rejects an occupied original path, reverses in LIFO order and removes only empty directories created by that batch. If recovery itself fails, the batch stays `recovery_required` for visible operator intervention.

The Windows context-menu endpoint only writes an importable `.reg` file in the current user's hive; registry import remains an explicit user action.

## Local API surface

The local service binds to loopback by default:

| Route | Function |
| --- | --- |
| `GET /api/health` | Service readiness |
| `POST /api/pick-folder` | Native Windows folder picker |
| `POST /api/scan` | Parse supported documents recursively |
| `GET /api/parse?path=...` | Parse one document |
| `POST /api/analyze` | Embed, cluster, sequence, detect gaps and duplicates |
| `POST /api/convert` | Batch/single conversion |
| `POST /api/compile` | Compile ordered documents into a study book |
| `POST /api/transactions/plan` | Create dry-run plan and visual tree |
| `POST /api/transactions/execute` | Apply the approved batch; optional `excluded_paths` leaves selected operations untouched |
| `POST /api/transactions/rollback` | Reverse a completed batch |
| `GET /api/transactions` | Transaction history |
| `GET /api/progress` | Current long-running operation status (restores progress after reconnects) |
| `POST /api/windows/context-menu` | Generate a `.reg` file |
| `WS /ws/progress` | Scan, analysis and transaction progress |

Schemas are in `backend/app/models/api_schema.py`. Folder scans parse up to four documents concurrently, keep results in path order, and report progress as each document completes. A file that is corrupt, encrypted, oversized, or permission-denied is logged and skipped without aborting the rest of the scan; individual parse requests return an explicit error. Cache misses reuse the initial SHA-256 digest during parsing to avoid reading the same file a second time.

### Organizer review controls

The Smart Organizer allows editing cluster-folder names and the `{order}_{title}` file-name template, filtering moves by extension and included/excluded keywords, manually reordering documents, assigning documents to existing or user-created groups, and pinning a file in its current location. Similar-document pairs let the user choose which version to keep. Before execution, the dry-run preview also allows individual planned moves to be unchecked; excluded files remain untouched while the checked operations are executed and remain rollbackable as one batch.

## License

MIT — see [LICENSE](LICENSE).