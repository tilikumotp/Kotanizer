<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/hero-dark.png">
    <img alt="Kotanizer — local-first document organizer and converter for Windows" src="docs/screenshots/hero-light.png" width="100%">
  </picture>
</p>

<p align="center">
  <a href="README.md">Türkçe</a> · <b>English</b>
</p>

<p align="center">
  <a href="https://github.com/tilikumotp/Kotanizer/releases"><b>Download</b></a> ·
  <a href="#screenshots">Screenshots</a> ·
  <a href="#how-it-works">How it works</a> ·
  <a href="#build-from-source">Build from source</a> ·
  <a href="docs/ARCHITECTURE.md">Architecture</a>
</p>

<p align="center">
  <img alt="Windows 10 and 11" src="https://img.shields.io/badge/Windows-10%20%7C%2011-0B0F19?style=flat-square&logo=windows11&logoColor=38BDF8">
  <img alt="Python 3.11+" src="https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square&logo=python&logoColor=white">
  <img alt="React" src="https://img.shields.io/badge/React-18-61DAFB?style=flat-square&logo=react&logoColor=0B0F19">
  <img alt="Runs offline" src="https://img.shields.io/badge/Runs-offline-22C55E?style=flat-square">
  <img alt="MIT license" src="https://img.shields.io/badge/License-MIT-6366F1?style=flat-square">
  <a href="https://github.com/tilikumotp/Kotanizer/actions/workflows/ci.yml"><img alt="CI status" src="https://github.com/tilikumotp/Kotanizer/actions/workflows/ci.yml/badge.svg"></a>
</p>

Kotanizer is a Windows desktop app for study material that has outgrown its
folders. Point it at a directory of PDFs, DOCX, PPTX, Markdown and text files and
it parses them, groups them by topic, proposes a study order, flags duplicate
versions and missing steps, converts between formats, and can compile an ordered
set into a single study book.

Every file move is staged as a dry-run plan, verified against SHA-256 hashes, and
can be rolled back as one batch. Documents and derived data never leave the
machine.

## Screenshots

<table>
  <tr>
    <td width="50%">
      <img src="docs/screenshots/polished-main.png" alt="Smart Organizer in light mode">
      <p align="center"><sub><b>Smart Organizer</b> — choose a folder, scan, review the proposed groups</sub></p>
    </td>
    <td width="50%">
      <img src="docs/screenshots/polished-dark.png" alt="Smart Organizer in dark mode">
      <p align="center"><sub>The same workspace in dark mode</sub></p>
    </td>
  </tr>
  <tr>
    <td width="50%">
      <img src="docs/screenshots/polished-library.png" alt="Library search results">
      <p align="center"><sub><b>Library</b> — full-text, semantic and hybrid search</sub></p>
    </td>
    <td width="50%">
      <img src="docs/screenshots/polished-convert.png" alt="Document converter">
      <p align="center"><sub><b>Converter</b> — single-file conversion and study-book compilation</sub></p>
    </td>
  </tr>
  <tr>
    <td width="50%">
      <img src="docs/screenshots/polished-history.png" alt="Transaction history with rollback">
      <p align="center"><sub><b>Transaction history</b> — every applied batch, reversible in one click</sub></p>
    </td>
    <td width="50%">
      <img src="docs/screenshots/polished-modal-dark.png" alt="Native folder picker">
      <p align="center"><sub><b>Folder picker</b> — native drives, quick access and per-folder filtering</sub></p>
    </td>
  </tr>
</table>

## Download

| File | Size | Notes |
| --- | --- | --- |
| [`Kotanizer-Setup.exe`](https://github.com/tilikumotp/Kotanizer/releases) | 341.8 MB | Per-user installer (Inno Setup) |
| [`Kotanizer-Windows-x64.zip`](https://github.com/tilikumotp/Kotanizer/releases) | 364.3 MB | Portable; extract and run `Kotanizer.exe` |

Requirements: Windows 10 or 11, 64-bit, and the Microsoft Edge WebView2 runtime
(usually included with Windows 10/11; install it free from Microsoft if missing).
Microsoft Word is optional and only used for the highest-fidelity DOCX → PDF
route. Both bundles ship the Model2Vec
embedding model, so semantic search and clustering work out of the box.

> [!WARNING]
> The installer is not code-signed. Windows SmartScreen will show *Windows
> protected your PC* on first run. Choose **More info → Run anyway**, then verify
> the download against the SHA-256 published in the
> [release notes](docs/RELEASE_NOTES_v1.0.0.md).

## What it does

**Smart Organizer.** Scans a folder recursively, parses each document into one
shared AST, embeds the text locally and clusters the corpus by topic. Folder
names are generated from the material's own headings. Existing folders can be
kept as seeds instead of being rebuilt from scratch.

**Study order and gaps.** Within each topic, a weighted directed graph orders
documents from introductory to advanced using explicit lesson numbering, concept
overlap and complexity signals. The UI shows the inferred gaps and the edge
weights behind the order.

**Duplicates.** Near-identical files are paired by embedding similarity and
paragraph-level overlap, with a recommendation for which version to keep.

**Kitaplık.** A persistent corpus with Turkish-aware full-text search (SQLite
FTS5 BM25), dense semantic search and a hybrid reciprocal-rank fusion of both.

**Converter and compiler.** PDF, DOCX, PPTX, Markdown and TXT inputs; PDF, DOCX,
Markdown, HTML and TXT outputs. An ordered set can be compiled into a study book
with a Word-updatable table of contents or a linked PDF outline.

**Reversible file operations.** The planner resolves every path beneath the
selected root, verifies hashes, rejects collisions, and returns a reviewable tree.
Execution re-verifies each file immediately before an atomic rename. Batches are
logged in SQLite and can be reversed in LIFO order; individual moves can be
unchecked before applying.

## How it works

```
select folder  →  scan & parse  →  embed & cluster  →  review  →  dry-run plan  →  apply  |  roll back
```

1. **Scan.** Supported documents are parsed four at a time. Unreadable files are
   logged and skipped rather than aborting the scan.
2. **Analyze.** Vectors are built from structure, opening paragraphs and body
   text, then clustered with HDBSCAN (or agglomerative clustering for small
   sets). Prerequisite edges and duplicate pairs are computed in the same pass.
3. **Review.** Rename groups, reorder documents, pin files in place, filter moves
   by extension or keyword, and choose which duplicate to keep.
4. **Apply or revert.** Nothing touches the filesystem until the dry-run plan is
   accepted. Every operation is hash-checked and logged.

The algorithms, their parameters and the API surface are documented in
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Privacy and safety

* The service binds to loopback only. `TrustedHostMiddleware` accepts
  `127.0.0.1` and `localhost`, which closes DNS-rebinding access from a browser
  page on another domain.
* `/api/open-file` launches only document, image and `.html` extensions, so the
  local API cannot be used as an arbitrary executable launcher.
* No document, embedding or query is uploaded anywhere, and there is no
  telemetry.
* The only network access is a one-time download of the Turkish OCR recognition
  model (~73 MB from ModelScope) the first time the v3 OCR route needs it. Set
  `OCR_ALLOW_DOWNLOAD=0` to forbid it and keep OCR fully offline.

## Build from source

Requirements: 64-bit Python 3.11+, and Node.js 20.19+ or 22.12+.

> **Note:** Instead of `py -3.11` below, use any installed 3.11+ interpreter
> (e.g. `py -3.12`, `py -3.13`, or `python -m venv .venv`).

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

The launcher starts FastAPI on `127.0.0.1:8765` and opens the built React UI in a
native `pywebview` window. For frontend development, run `python run_desktop.py`
from `backend` and `npm run dev` from `frontend`; Vite proxies API and WebSocket
requests. `python run_desktop.py --browser` uses the system browser instead of
pywebview. Production assets in `frontend/dist` are served by FastAPI.

Tests live in `backend/tests`. Install the development dependencies (including pytest) first:

```powershell
.\.venv\Scripts\python.exe -m pip install -r backend\requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest backend\tests -q
```

On the frontend side:

```powershell
cd frontend
npm run lint
npm test
npm run build
cd ..
```

The same checks run on GitHub Actions for every push and pull request
([CI status](https://github.com/tilikumotp/Kotanizer/actions/workflows/ci.yml)).
See [CONTRIBUTING.md](CONTRIBUTING.md) for contribution rules.

### Build the installer

The packaging script builds the frontend, runs PyInstaller with
`packaging/Kotanizer.spec`, and produces `packaging/output/Kotanizer-Setup.exe`
together with the portable `packaging/output/Kotanizer-Windows-x64.zip` from the
same build. It requires [Inno Setup 6](https://jrsoftware.org/isinfo.php).

```powershell
.\.venv\Scripts\python.exe packaging\build_package.py
```

README artwork is generated the same way:

```powershell
.\.venv\Scripts\python.exe packaging\generate_icon.py
.\.venv\Scripts\python.exe packaging\generate_brand_assets.py
```

## Configuration

The app works without configuration. To override defaults, set environment
variables with the `KOTANIZER_` prefix or place them in a `.env` file.

<details>
<summary><b>Environment variables</b></summary>

| Name | Default | Meaning |
| --- | --- | --- |
| `DATA_DIR` | `%LOCALAPPDATA%\Kotanizer` | Local database and model directory |
| `DATABASE_PATH` | `<DATA_DIR>\kotanizer.sqlite3` | SQLite path override |
| `MODEL_ID` | `intfloat/multilingual-e5-small` | Tokenizer model ID matching the ONNX export |
| `ONNX_MODEL_PATH` | `<DATA_DIR>\models\model.onnx` when present | Local token-embedding ONNX model |
| `ENABLE_LLM_TIEBREAKER` | `false` | Enable local JSON-constrained ordering tie-breaks |
| `OLLAMA_BASE_URL` | unset | Local OpenAI-compatible endpoint, e.g. `http://127.0.0.1:11434/v1` |
| `OLLAMA_MODEL` | `qwen2.5:3b` | Model served by Ollama or llama.cpp |
| `OCR_MAX_PAGES` | `15` | Scanned-PDF OCR page limit (`0` disables OCR) |
| `OCR_DPI` | `150` | DPI of the raster pass used by the OCR fallback |
| `OCR_LANG` | `tr` | RapidOCR recognition language; `tr` selects the PP-OCRv6 medium route |
| `OCR_PREPROCESS` | `true` | Grayscale + percentile autocontrast before OCR rasters |
| `OCR_BLANK_SKIP` | `true` | Skip OCR on near-empty pages (ink fraction below 0.4%) |
| `OCR_ENGINE` | `auto` | `auto`, `rapidocr` (v3 pack) or `legacy` (ch/en only) |
| `OCR_ALLOW_DOWNLOAD` | `true` | Allow the one-time Turkish OCR model download |
| `FIGURES_MIN_SIDE` | `96` | Rasters whose smaller side is below this are dropped |
| `FIGURES_MAX_PER_DOC` | `100` | Maximum figures kept per document (largest first) |
| `FIGURES_REPEAT_RATIO` | `0.4` | Digests repeating on more than this share of pages are treated as logos |

</details>

With an ONNX file and its matching tokenizer present locally, Windows
initializes `DmlExecutionProvider` first (DirectML works with supported NVIDIA,
AMD and Intel GPUs) and falls back to `CPUExecutionProvider`. Without ONNX assets
a deterministic hashing vectorizer keeps the pipeline runnable; it is a lexical
fallback, not equivalent to multilingual neural embeddings, and is reported once
at INFO level. The active provider is emitted with the analysis-complete
WebSocket event.

## Project layout

```
backend/
  app/
    main.py          FastAPI routes, WebSocket progress, lifespan
    models/          Document AST and API schemas
    parsers/         PDF, DOCX, PPTX, Markdown and text parsers
    intelligence/    Embeddings, clustering, sequencing, gap and duplicate detection
    filesystem/      Planner, transaction manager, rollback
    converters/      Format converters and study-book compiler
    database/        SQLite schema, repository, FTS5 projection
  tests/
  models/model2vec/  Bundled static embedding model
frontend/
  src/               React UI (Vite)
packaging/           PyInstaller spec, Inno Setup script, asset generators
docs/                Architecture, release notes, screenshots, usability review
```

## Documentation

* [Architecture](docs/ARCHITECTURE.md) — AST, clustering, sequencing, transactions and the local API
* [Release notes v1.0.0](docs/RELEASE_NOTES_v1.0.0.md) — assets, SHA-256 hashes and SmartScreen notes
* [Testing guide](docs/TESTING.md) — install, what to try and where the logs live (Turkish)
* [Usability review](docs/KULLANILABILIRLIK_RAPORU.md) — findings from a real corpus run (Turkish)
* [Changes](CHANGES.md) — implementation history
* [Contributing guide](CONTRIBUTING.md) — dev setup, tests and PR rules
* [Security policy](SECURITY.md) — supported versions and vulnerability reporting

## Known limitations

* Windows only: the shell uses `pywebview`, Word COM and native shell integration.
* The installer is unsigned, so SmartScreen warns on first run.
* OCR reads at most 15 scanned pages per document by default; raise
  `OCR_MAX_PAGES` for whole scanned books.
* Clustering and sequencing are reviewable heuristics, not guarantees. On the
  verified 464-document corpus, clustering produced 35 groups but silhouette
  scores stay low; a labelled evaluation set is still missing.
* Scan, analysis and the dry-run plan are verified on a real 464-document
  corpus. Applying and rolling back a large batch is covered by tests but has not
  yet been exercised end to end on that corpus.

## License

MIT — see [LICENSE](LICENSE).
