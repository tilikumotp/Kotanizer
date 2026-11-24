"""FastAPI REST and WebSocket service for the local Kotanizer desktop app."""

from __future__ import annotations

import asyncio
import io
import json
import os
import sys
import threading
from collections.abc import Callable
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Any
from zipfile import BadZipFile

import numpy as np
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect, Response, Query
from fastapi.middleware.cors import CORSMiddleware
from loguru import logger
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.config import settings
from app.converters.book_compiler import BookCompiler
from app.converters.converter_engine import ConverterEngine, parse_document
from app.database.db import Database, FTS5_AVAILABLE
from app.database.repository import Repository
from app.filesystem.transaction_manager import TransactionManager
from app.filesystem.windows_shell import generate_context_menu_reg
from app.intelligence.clusterer import Clusterer
from app.intelligence.embedder import Embedder
from app.intelligence.gap_detector import GapDetector
from app.intelligence.sequencer_dag import PrerequisiteSequencer
from app.intelligence.text_utils import center_normalize
from app.models.api_schema import (
    AnalysisResponse,
    ClusterResult,
    ConvertRequest,
    DryRunDiffTree,
    ExecuteRequest,
    GapWarning,
    LibraryResponse,
    LibraryRow,
    LibraryStatus,
    ParseResponse,
    PlanRequest,
    ReindexResponse,
    RollbackRequest,
    ScanRequest,
    SearchHit,
    SearchResponse,
    SequenceEdge,
)
from app.models.ast_schema import DocumentAST, SectionNode
from app.parsers.base_parser import SUPPORTED_EXTENSIONS, sha256_file


class CompileRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_paths: list[str] = Field(min_length=1)
    output_path: str
    title: str = "Çalışma Kitabı"


class ContextMenuRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    output_path: str | None = None


class OpenFileRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str
    reveal_in_folder: bool = False


class PickFolderResponse(BaseModel):
    path: str


class FolderEntry(BaseModel):
    name: str
    path: str
    doc_count: int = 0


class QuickLocation(BaseModel):
    label: str
    path: str
    kind: str


class BrowseFoldersResponse(BaseModel):
    current_path: str
    parent_path: str | None
    folders: list[FolderEntry]
    current_doc_count: int
    quick_locations: list[QuickLocation]


_PROGRESS_TYPES = {"scan_progress", "analysis_progress", "convert_progress", "compile_progress"}


class ConnectionManager:
    def __init__(self) -> None:
        self.connections: set[WebSocket] = set()
        self.last_payload: dict[str, Any] | None = None

    def current_status(self) -> dict[str, Any]:
        """Last known activity for clients that connect late (WS replay substitute)."""
        return dict(self.last_payload) if self.last_payload else {"type": "idle"}

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        self.connections.add(websocket)

    def disconnect(self, websocket: WebSocket) -> None:
        self.connections.discard(websocket)

    async def broadcast(self, payload: dict[str, Any]) -> None:
        message_type = payload.get("type")
        if message_type in _PROGRESS_TYPES:
            self.last_payload = payload
        stale: list[WebSocket] = []
        for connection in tuple(self.connections):
            try:
                await connection.send_json(payload)
            except (RuntimeError, WebSocketDisconnect):
                stale.append(connection)
        for connection in stale:
            self.disconnect(connection)


manager = ConnectionManager()
database = Database(settings.db_path)
repository = Repository(database)
transaction_manager = TransactionManager(repository)
converter = ConverterEngine()
compiler = BookCompiler()


@asynccontextmanager
async def lifespan(_: FastAPI):
    database.initialize()
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    logger.info("Kotanizer API initialized; database={}", settings.db_path)
    yield
    logger.info("Kotanizer API stopped")


app = FastAPI(title=settings.app_name, version="1.0.0", lifespan=lifespan)
# DNS-rebinding defence: a page served from an attacker domain that resolves to
# 127.0.0.1 still sends its own domain in the Host header; only loopback names pass.
# "testserver" is Starlette's TestClient host and cannot resolve from a browser.
app.add_middleware(
    TrustedHostMiddleware,
    allowed_hosts=["127.0.0.1", "localhost", "testserver"],
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        f"http://127.0.0.1:{settings.port}",
        f"http://localhost:{settings.port}",
        "http://127.0.0.1:5173",
        "http://localhost:5173",
    ],
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


def _resolve_directory(value: str) -> Path:
    try:
        path = Path(value).expanduser().resolve(strict=True)
    except OSError as exc:
        raise HTTPException(status_code=400, detail=f"Folder is unavailable: {value}") from exc
    if not path.is_dir():
        raise HTTPException(status_code=400, detail=f"Expected a directory: {path}")
    return path


def _parse_cached(path: Path) -> tuple[DocumentAST, bool]:
    if path.stat().st_size > settings.max_upload_bytes:
        raise ValueError(f"File exceeds configured size limit ({settings.max_upload_bytes} bytes)")
    digest = sha256_file(path)
    record = repository.get_cached_document(digest)
    if record is not None:
        try:
            document = DocumentAST.model_validate(record["ast_json"])
            if document.file_path != str(path):
                document = document.model_copy(update={
                    "file_path": str(path),
                    "modified_at": datetime.fromtimestamp(path.stat().st_mtime).astimezone().isoformat(),
                })
                repository.save_cached_document(
                    digest, str(path), document.model_dump_json(), record["embedding"]
                )
            return document, True
        except ValidationError as exc:
            logger.warning("Discarding invalid cached AST for {}: {}", path, exc)
    document = parse_document(path, digest)
    repository.save_cached_document(digest, str(path), document.model_dump_json())
    return document, False


# ---------------------------------------------------------------------------
# Kitaplık (FTS5 + dense hybrid search over the cached document corpus)
# ---------------------------------------------------------------------------

_search_embedder: Embedder | None = None
_search_embedder_lock = threading.Lock()
# Reciprocal rank fusion constant (Cormack et al.); the plan's hybrid recipe.
_RRF_K = 60
_FTS_WEIGHT = 1.0
_DENSE_WEIGHT = 0.8


def _get_search_embedder() -> Embedder:
    """Shared module-level embedder (repository=None: no cache side effects)."""
    global _search_embedder
    if _search_embedder is None:
        with _search_embedder_lock:
            if _search_embedder is None:
                _search_embedder = Embedder(repository=None)
    return _search_embedder


def _query_vector(query: str) -> np.ndarray:
    """Embed the query with the same views the indexer used (title + intro + body)."""
    pseudo = DocumentAST(
        file_path="",
        sha256_hash="0" * 64,
        file_size=0,
        extension=".txt",
        title=query[:120],
        sections=[SectionNode(paragraphs=[query[:600]])],
    )
    return _get_search_embedder().embed_documents([pseudo])[0]


def _dense_candidates(query_vector: np.ndarray) -> list[tuple[str, float]]:
    """Cosine over cached npz embeddings whose signature matches this embedder."""
    embedder = _get_search_embedder()
    hits: list[tuple[str, float]] = []
    for sha256, blob in repository.list_embedding_rows():
        try:
            archive = np.load(io.BytesIO(blob), allow_pickle=False)
            try:
                if "vector" not in archive.files or "signature" not in archive.files:
                    continue
                if str(archive["signature"].item()) != embedder.cache_signature:
                    continue  # model changed since this row was embedded
                stored = archive["vector"]
                if stored.ndim != 1 or stored.shape[0] != query_vector.shape[0]:
                    continue
                den = float(np.linalg.norm(stored) * np.linalg.norm(query_vector))
                if den > 0:
                    hits.append((sha256, float(np.dot(stored, query_vector) / den)))
            finally:
                archive.close()
        except (OSError, ValueError, KeyError) as exc:
            logger.debug("Skipping unreadable embedding for {}: {}", sha256, exc)
    return hits


async def _parse_documents(paths: list[Path], progress_type: str) -> list[ParseResponse]:
    if not paths:
        return []
    results: list[ParseResponse | None] = [None] * len(paths)
    queue: asyncio.Queue[tuple[int, Path]] = asyncio.Queue()
    for index, path in enumerate(paths):
        queue.put_nowait((index, path))
    progress_lock = asyncio.Lock()
    completed = 0

    async def worker() -> None:
        nonlocal completed
        while not queue.empty():
            index, path = queue.get_nowait()
            try:
                document, cached = await asyncio.to_thread(_parse_cached, path)
                results[index] = ParseResponse(document=document, cached=cached)
            except Exception as exc:
                if isinstance(exc, (OSError, ValueError, PermissionError, BadZipFile)):
                    logger.warning("Skipping unreadable document {}: {}", path, exc)
                else:
                    logger.exception("Skipping document after an unexpected parser error {}: {}", path, exc)
                await manager.broadcast({
                    "type": "scan_error",
                    "path": str(path),
                    "message": str(exc),
                })
            finally:
                async with progress_lock:
                    completed += 1
                    await manager.broadcast({
                        "type": progress_type,
                        "completed": completed,
                        "total": len(paths),
                        "path": str(path),
                    })
                queue.task_done()

    await asyncio.gather(*(worker() for _ in range(min(4, len(paths)))))
    return [result for result in results if result is not None]


def _fold_for_search(value: str) -> str:
    return (
        value.replace("\u0307", "")
        .replace("İ", "i")
        .replace("I", "ı")
        .lower()
    )


def _first_snippet(payload: str | dict[str, Any], query: str) -> str:
    """Sentinel-wrapped plain-text snippet from the raw AST for lanes without FTS."""
    if not isinstance(payload, dict):
        try:
            payload = json.loads(payload)
        except (json.JSONDecodeError, TypeError):
            return ""
    try:
        paragraphs = [
            str(part)
            for section in payload.get("sections", []) or []
            for part in (section.get("paragraphs", []) or [])
        ]
    except AttributeError:
        paragraphs = []
    folded = _fold_for_search(query)
    for paragraph in paragraphs:
        flat = _fold_for_search(paragraph)
        if not folded or folded not in flat:
            continue
        start = flat.find(folded)
        start_index = max(0, start - 50)
        prefix = "… " if start_index > 0 else ""
        window = flat[start_index : start + 150]
        return f"{prefix}\x01{window}\x02"
    return paragraphs[0][:180] if paragraphs else ""


def _rrf(rank: float, weight: float) -> float:
    """Reciprocal rank fusion component: weight / (k + rank), 1-based ranks."""
    return weight / (_RRF_K + rank + 1.0)


def _search_sync(query: str, mode: str, limit: int) -> SearchResponse:
    query = query.strip()
    if mode not in ("fts", "dense", "hybrid"):
        mode = "hybrid"
    rows: dict[str, dict[str, Any]] = {}
    fts_rank: dict[str, float] = {}
    dense_rank: dict[str, tuple[int, float]] = {}

    if mode in ("fts", "hybrid"):
        for index, row in enumerate(repository.search_full_text(query, limit)):
            rows[row["sha256"]] = row
            fts_rank[row["sha256"]] = float(index)

    if mode in ("dense", "hybrid"):
        dense_limit = limit if mode == "dense" else max(limit, 40)
        try:
            candidates = _dense_candidates(_query_vector(query))
        except Exception as exc:
            logger.warning("Dense search lane unavailable: {}", exc)
            candidates = []
        candidates.sort(key=lambda item: item[1], reverse=True)
        candidates = candidates[:dense_limit]
        meta = repository.library_rows_for([sha for sha, _ in candidates])
        for position, (sha, score) in enumerate(candidates):
            dense_rank[sha] = (position, score)
            if sha in rows:
                continue
            title, file_path = meta.get(sha, ("", ""))
            rows[sha] = {
                "sha256": sha,
                "file_path": file_path,
                "snippet": "",
                "updated_at": "",
            }

    hits: list[SearchHit] = []
    for sha256, row in rows.items():
        snippet = str(row.get("snippet") or "")
        if not snippet:
            record = repository.get_cached_document(sha256)
            snippet = _first_snippet(record["ast_json"] if record else "{}", query)
        dense_entry = dense_rank.get(sha256)
        dense_score = dense_entry[1] if dense_entry else None
        if mode == "dense":
            final_score = dense_score or 0.0
        elif mode == "fts":
            final_score = _rrf(fts_rank.get(sha256, _RRF_K), _FTS_WEIGHT)
        else:
            final_score = 0.0
            if sha256 in fts_rank:
                final_score += _rrf(fts_rank[sha256], _FTS_WEIGHT)
            if dense_entry:
                final_score += _rrf(dense_entry[0], _DENSE_WEIGHT)
        hits.append(
            SearchHit(
                sha256=sha256,
                file_path=str(row.get("file_path") or ""),
                title=str(row.get("title") or ""),
                snippet=snippet,
                fts_score=None if sha256 not in fts_rank else _rrf(fts_rank[sha256], _FTS_WEIGHT),
                dense_score=dense_score,
                score=final_score,
            )
        )
    if mode != "fts":
        hits.sort(key=lambda hit: hit.score, reverse=True)
    hits = hits[:limit]
    return SearchResponse(
        query=query,
        mode=mode,
        engine="fts" if FTS5_AVAILABLE else "like-fallback",
        total=len(hits),
        hits=hits,
    )


@app.get("/api/search", response_model=SearchResponse)
async def search_library(
    q: str = Query(..., min_length=1, max_length=256),
    mode: str = Query(default="hybrid"),
    limit: int = Query(default=20, ge=1, le=100),
) -> SearchResponse:
    """Kitaplık Search: full text (FTS5), dense (cosine) or a hybrid RRF of both."""
    return await asyncio.to_thread(_search_sync, q, mode, limit)


@app.get("/api/library", response_model=LibraryResponse)
async def library_status_page() -> LibraryResponse:
    """All cached documents plus the index status for the Kitaplık tab."""
    def build() -> LibraryResponse:
        documents, indexed, fts = repository.fts_status()
        rows = repository.list_library()
        items = [LibraryRow(
            sha256=row["sha256"],
            file_path=row["file_path"],
            title=str(row.get("title") or ""),
            updated_at=str(row.get("updated_at") or ""),
            chars=int(row.get("chars") or 0),
        ) for row in rows]
        provider = ""
        try:
            provider = _get_search_embedder().provider
        except Exception as exc:
            logger.debug("Embedder provider lookup failed: {}", exc)
        return LibraryResponse(
            documents=items,
            status=LibraryStatus(
                documents=documents,
                fts_indexed=indexed,
                fts_available=fts,
                needs_reindex=documents > 0 and indexed < documents,
                embedding_provider=provider,
            ),
        )

    return await asyncio.to_thread(build)


@app.post("/api/library/reindex", response_model=ReindexResponse)
async def reindex_library() -> ReindexResponse:
    """Rebuild the FTS5 projection from documents_cache (one click in the UI)."""
    def build() -> ReindexResponse:
        reindexed = repository.reindex_full_text()
        documents, _indexed, _fts = repository.fts_status()
        return ReindexResponse(reindexed=reindexed, documents=documents)

    return await asyncio.to_thread(build)


_IGNORED_SCAN_DIRS = {
    "_arsiv_kopyalar",
    "venv",
    ".venv",
    "env",
    ".env",
    "node_modules",
    "site-packages",
    "__pycache__",
    ".git",
}


def _collect_documents(root: Path, recursive: bool) -> list[Path]:
    paths: list[Path] = []
    if recursive:
        for current, directories, filenames in os.walk(root, onerror=lambda error: logger.warning("Cannot scan {}: {}", error.filename, error)):
            directories[:] = [
                name
                for name in directories
                if name.casefold() not in _IGNORED_SCAN_DIRS and not name.startswith(".")
            ]
            for filename in filenames:
                path = Path(current) / filename
                if path.suffix.casefold() in SUPPORTED_EXTENSIONS:
                    paths.append(path)
    else:
        paths = [path for path in root.iterdir() if path.is_file() and path.suffix.casefold() in SUPPORTED_EXTENSIONS]
    return sorted(paths, key=lambda path: str(path).casefold())


@app.get("/api/progress")
async def progress_status() -> dict[str, Any]:
    """Current long-running operation status for REST clients and reconnected UIs."""
    return manager.current_status()


@app.get("/api/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "app": settings.app_name}


def _pick_folder_native() -> str:
    # 1. Try pywebview window on the UI STA thread via WinForms Invoke
    try:
        import webview
        import webview.platforms.winforms as wf
        from System import Action

        if getattr(webview, "windows", None):
            window = webview.active_window() or (webview.windows[0] if webview.windows else None)
            if window is not None:
                instance = wf.BrowserView.instances.get(window.uid)
                if instance is not None:
                    result_holder: list[str] = []

                    def _show_on_ui() -> None:
                        try:
                            instance.Activate()
                        except Exception:
                            pass
                        res = wf.OpenFolderDialog.show(
                            instance,
                            str(Path.home()),
                            False,
                            "Kotanizer - Klasör Seçin",
                        )
                        result_holder.append(str(res[0]) if res and len(res) > 0 else "")

                    if instance.InvokeRequired:
                        instance.Invoke(Action(_show_on_ui))
                    else:
                        _show_on_ui()
                    return result_holder[0] if result_holder else ""
    except Exception as exc:
        logger.debug("pywebview STA window dialog fallback triggered: {}", exc)

    # 2. Try in-process Tkinter with a topmost window
    try:
        import tkinter as tk
        from tkinter import filedialog

        root = tk.Tk()
        root.withdraw()
        root.wm_attributes("-topmost", True)
        root.update()
        try:
            folder = filedialog.askdirectory(title="Kotanizer - Klasör Seçin", parent=root)
            return str(folder) if folder else ""
        finally:
            try:
                root.destroy()
            except Exception:
                pass
    except Exception as exc:
        logger.debug("in-process tkinter dialog fallback triggered: {}", exc)

    # 3. Fallback to PowerShell FolderBrowserDialog
    try:
        import subprocess

        ps_cmd = (
            "Add-Type -AssemblyName System.Windows.Forms; "
            "$d = New-Object System.Windows.Forms.FolderBrowserDialog; "
            "$d.Description = 'Kotanizer - Klasor Secin'; "
            "$d.ShowNewFolderButton = $true; "
            "$f = New-Object System.Windows.Forms.Form; "
            "$f.TopMost = $true; "
            "$f.StartPosition = 'CenterScreen'; "
            "$f.Size = New-Object System.Drawing.Size(1,1); "
            "$f.ShowInTaskbar = $false; "
            "$f.Opacity = 0; "
            "$f.Show(); "
            "$f.Activate(); "
            "[System.Windows.Forms.Application]::DoEvents(); "
            "$res = $d.ShowDialog($f); "
            "if ($res -eq [System.Windows.Forms.DialogResult]::OK) { "
            "  [Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
            "  [Console]::Write($d.SelectedPath) "
            "}; "
            "$f.Close(); $f.Dispose(); $d.Dispose()"
        )
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-STA", "-Command", ps_cmd],
            capture_output=True,
            text=True,
            encoding="utf-8",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            timeout=180,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout:
            return proc.stdout.strip()
    except Exception as exc:
        logger.debug("powershell folder dialog failed: {}", exc)

    return ""


def _quick_doc_count(directory: Path, limit: int = 300) -> int:
    count = 0
    try:
        with os.scandir(directory) as entries:
            for idx, entry in enumerate(entries):
                if idx >= limit:
                    break
                ext = os.path.splitext(entry.name)[1].casefold()
                if ext in SUPPORTED_EXTENSIONS and entry.is_file(follow_symlinks=False):
                    count += 1
    except OSError:
        pass
    return count


def _discover_quick_locations() -> list[QuickLocation]:
    locations: list[QuickLocation] = []
    seen: set[str] = set()

    def _add(label: str, candidate: Path, kind: str) -> None:
        try:
            if candidate.exists() and candidate.is_dir():
                resolved = str(candidate)
                key = resolved.casefold()
                if key not in seen:
                    seen.add(key)
                    locations.append(QuickLocation(label=label, path=resolved, kind=kind))
        except OSError:
            pass

    home = Path.home()
    _add("Kullanıcı Klasörü", home, "shortcut")
    for desk, lbl in (
        (home / "Desktop", "Masaüstü"),
        (home / "Masaüstü", "Masaüstü"),
        (home / "OneDrive" / "Masaüstü", "Masaüstü (OneDrive)"),
        (home / "OneDrive" / "Desktop", "Masaüstü (OneDrive)"),
    ):
        _add(lbl, desk, "shortcut")
    for docs, lbl in (
        (home / "Documents", "Belgeler"),
        (home / "Belgeler", "Belgeler"),
        (home / "OneDrive" / "Belgeler", "Belgeler (OneDrive)"),
        (home / "OneDrive" / "Documents", "Belgeler (OneDrive)"),
    ):
        _add(lbl, docs, "shortcut")
    for dl in (home / "Downloads", home / "İndirilenler"):
        _add("İndirilenler", dl, "shortcut")

    if os.name == "nt":
        try:
            import ctypes

            bitmask = ctypes.windll.kernel32.GetLogicalDrives()
            for i in range(26):
                if bitmask & (1 << i):
                    letter = chr(ord("A") + i)
                    _add(f"Yerel Disk ({letter}:)", Path(f"{letter}:\\"), "drive")
        except Exception:
            for code in range(ord("C"), ord("Z") + 1):
                _add(f"Yerel Disk ({chr(code)}:)", Path(f"{chr(code)}:\\"), "drive")
    else:
        _add("Kök Dizin (/)", Path("/"), "drive")

    return locations


def _browse_folders_sync(raw_path: str | None) -> BrowseFoldersResponse:
    quick = _discover_quick_locations()
    target: Path | None = None
    if raw_path and raw_path.strip():
        candidate = Path(raw_path.strip()).expanduser()
        try:
            if candidate.exists() and candidate.is_dir():
                target = candidate.resolve()
            elif candidate.parent.exists() and candidate.parent.is_dir():
                target = candidate.parent.resolve()
        except OSError:
            target = None

    if target is None:
        if quick:
            target = Path(quick[0].path)
        else:
            target = Path.home().resolve()

    parent_path: str | None = None
    if target.parent != target:
        parent_path = str(target.parent)

    folders: list[FolderEntry] = []
    try:
        with os.scandir(target) as it:
            dir_entries = []
            for entry in it:
                try:
                    if not entry.is_dir(follow_symlinks=False):
                        continue
                    if entry.name.startswith(".") or entry.name.startswith("$"):
                        continue
                    if entry.name.casefold() in {"_arsiv_kopyalar", "system volume information", "node_modules", "__pycache__"}:
                        continue
                    dir_entries.append(entry)
                except OSError:
                    continue
            dir_entries.sort(key=lambda e: e.name.casefold())
            for entry in dir_entries[:250]:
                entry_path = Path(entry.path)
                folders.append(
                    FolderEntry(
                        name=entry.name,
                        path=str(entry_path),
                        doc_count=_quick_doc_count(entry_path),
                    )
                )
    except OSError as exc:
        logger.warning("Cannot list directory {}: {}", target, exc)

    return BrowseFoldersResponse(
        current_path=str(target),
        parent_path=parent_path,
        folders=folders,
        current_doc_count=_quick_doc_count(target),
        quick_locations=quick,
    )


@app.get("/api/folders", response_model=BrowseFoldersResponse)
async def browse_folders(path: str | None = None) -> BrowseFoldersResponse:
    return await asyncio.to_thread(_browse_folders_sync, path)


@app.post("/api/pick-folder", response_model=PickFolderResponse)
def pick_folder() -> PickFolderResponse:
    try:
        selected = _pick_folder_native()
        return PickFolderResponse(path=str(Path(selected).resolve()) if selected else "")
    except Exception as exc:
        logger.exception("Native folder selection failed: {}", exc)
        raise HTTPException(status_code=500, detail=f"Klasör seçici açılamadı: {exc}") from exc


@app.post("/api/scan", response_model=list[ParseResponse])
async def scan(request: ScanRequest) -> list[ParseResponse]:
    root = _resolve_directory(request.root_folder)
    try:
        paths = await asyncio.to_thread(_collect_documents, root, request.recursive)
    except OSError as exc:
        logger.warning("Cannot enumerate scan root {}: {}", root, exc)
        raise HTTPException(status_code=403, detail=f"Folder cannot be enumerated: {root}") from exc
    parsed = await _parse_documents(paths, "scan_progress")
    await manager.broadcast({"type": "scan_complete", "count": len(parsed)})
    return parsed


@app.get("/api/parse", response_model=ParseResponse)
async def parse_one(path: str) -> ParseResponse:
    try:
        document, cached = await asyncio.to_thread(_parse_cached, Path(path).expanduser().resolve(strict=True))
        return ParseResponse(document=document, cached=cached)
    except (OSError, ValueError, PermissionError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


def _run_analysis(
    documents: list[DocumentAST],
    embedder: Embedder,
    root: Path | str | None = None,
    respect_existing: bool = True,
) -> tuple[AnalysisResponse, list[dict[str, object]]]:
    embeddings = embedder.embed_documents(documents)
    cluster_data = Clusterer().cluster(documents, embeddings, root=root, respect_existing=respect_existing)
    detector = GapDetector()
    # Corpus-centered vectors make distances comparable across embedding backends (gap detection only).
    centered = center_normalize(embeddings)
    centered_by_path = {document.file_path: centered[index] for index, document in enumerate(documents)}
    ordered_paths: list[str] = []
    edges: list[SequenceEdge] = []
    gaps: list[GapWarning] = []
    for cluster in cluster_data:
        cluster_paths = set(cluster["document_paths"])
        members = [document for document in documents if document.file_path in cluster_paths]
        sequenced = PrerequisiteSequencer().sequence(members)
        ordered_paths.extend(document.file_path for document in sequenced.ordered)
        edges.extend(sequenced.edges)
        gaps.extend(detector.detect_gaps(sequenced.ordered, centered_by_path))
    duplicates = detector.detect_duplicates(documents, embeddings)
    response = AnalysisResponse(
        clusters=[ClusterResult(**item) for item in cluster_data],
        ordered_paths=ordered_paths,
        edges=edges,
        gaps=gaps,
        duplicates=duplicates,
        embedding_provider=embedder.provider,
    )
    return response, cluster_data



_MIME_BY_EXT = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".md": "text/plain; charset=utf-8",
    ".markdown": "text/plain; charset=utf-8",
    ".txt": "text/plain; charset=utf-8",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}

# Extensions shell-open is allowed to launch. A malicious same-origin page must not
# turn /api/open-file into an arbitrary executable launcher (os.startfile runs .exe).
_OPENABLE_EXTENSIONS = frozenset(_MIME_BY_EXT) | {".html", ".htm"}


@app.get("/api/raw-file")
async def get_raw_file(path: str = Query(..., description="Absolute path to the document")) -> FileResponse:
    try:
        resolved = Path(path).expanduser().resolve(strict=True)
    except OSError:
        raise HTTPException(status_code=404, detail="Dosya bulunamadı")
    if not resolved.is_file():
        raise HTTPException(status_code=404, detail="Geçersiz dosya yolu")
    ext = resolved.suffix.lower()
    if ext not in _MIME_BY_EXT:
        raise HTTPException(status_code=415, detail="Desteklenmeyen dosya türü")
    return FileResponse(
        path=resolved,
        media_type=_MIME_BY_EXT[ext],
        content_disposition_type="inline",
    )


@app.post("/api/analyze", response_model=AnalysisResponse)
async def analyze(request: ScanRequest) -> AnalysisResponse:
    root = _resolve_directory(request.root_folder)
    try:
        paths = await asyncio.to_thread(_collect_documents, root, request.recursive)
    except OSError as exc:
        logger.warning("Cannot enumerate analysis root {}: {}", root, exc)
        raise HTTPException(status_code=403, detail=f"Folder cannot be enumerated: {root}") from exc
    parsed_documents = await _parse_documents(paths, "analysis_progress")
    documents = [entry.document for entry in parsed_documents]
    if not documents:
        raise HTTPException(status_code=422, detail="No readable supported documents were found")
    # CPU-bound (embeddings, clustering, O(n^2) pair scans) and possibly blocking HTTP (LLM tie-breaker):
    # run it in a worker thread, otherwise the event loop freezes and WebSocket progress/health stall.
    embedder = Embedder(repository)
    result, cluster_data = await asyncio.to_thread(_run_analysis, documents, embedder, root, True)
    await manager.broadcast({
        "type": "analysis_complete",
        "documents": len(documents),
        "clusters": len(cluster_data),
        "provider": embedder.provider,
    })
    return result


def _convert_sync(
    request: ConvertRequest,
    notify: Callable[[dict[str, object]], None] | None = None,
) -> tuple[list[str], list[str]]:
    output_folder = Path(request.output_folder).expanduser() if request.output_folder else None
    converted: list[str] = []
    transactions: list[str] = []
    total = len(request.source_paths)
    for index, source in enumerate(request.source_paths, start=1):
        source_path = Path(source).expanduser().resolve(strict=True)
        if notify is not None:
            notify({
                "type": "convert_progress",
                "completed": index - 1,
                "total": total,
                "path": source_path.name,
                "stage": f"{source_path.name} dönüştürülüyor ({index}/{total})...",
            })
        ast, _ = _parse_cached(source_path)
        source_hash = ast.sha256_hash or sha256_file(source_path)
        target_folder = output_folder.resolve() if output_folder else source_path.parent
        created_directories: list[str] = []
        parent = target_folder
        while not parent.exists():
            created_directories.append(str(parent))
            if parent.parent == parent:
                raise ValueError(f"Unable to find an existing parent for output directory: {target_folder}")
            parent = parent.parent
        target = converter.convert(source_path, request.target_format, output_folder, ast=ast)
        transaction = transaction_manager.record_generated_output(
            source_path,
            target,
            source_hash,
            list(reversed(created_directories)),
        )
        converted.append(str(target))
        transactions.append(transaction["batch_id"])
        if notify is not None:
            notify({
                "type": "convert_progress",
                "completed": index,
                "total": total,
                "path": source_path.name,
                "stage": f"{source_path.name} tamamlandı ({index}/{total})",
            })
    return converted, transactions


@app.post("/api/convert")
async def convert_documents(request: ConvertRequest) -> dict[str, list[str]]:
    loop = asyncio.get_running_loop()

    def notify(payload: dict[str, object]) -> None:
        asyncio.run_coroutine_threadsafe(manager.broadcast(payload), loop)

    try:
        converted, transactions = await asyncio.to_thread(_convert_sync, request, notify)
    except (OSError, ValueError, RuntimeError) as exc:
        logger.exception("Document conversion request failed")
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    await manager.broadcast({"type": "conversion_complete", "count": len(converted)})
    return {"converted_paths": converted, "transaction_ids": transactions}


def _compile_sync(
    request: CompileRequest,
    notify: Callable[[dict[str, object]], None] | None = None,
) -> dict[str, str]:
    source_paths = [Path(path).expanduser().resolve(strict=True) for path in request.source_paths]
    output_path = Path(request.output_path).expanduser().resolve()
    if output_path not in source_paths and output_path.exists():
        base_stem = output_path.stem
        suffix = output_path.suffix
        counter = 2
        while output_path.exists():
            output_path = output_path.with_name(f"{base_stem}_{counter}{suffix}")
            counter += 1
    created_directories: list[str] = []
    parent = output_path.parent
    while not parent.exists():
        created_directories.append(str(parent))
        if parent.parent == parent:
            raise ValueError(f"Unable to find an existing parent for output file: {output_path}")
        parent = parent.parent
    total = len(source_paths)
    total_steps = max(1, total * 2)
    asts: list[DocumentAST] = []
    source_hashes: dict[str, str] = {}
    for index, path in enumerate(source_paths, start=1):
        if notify is not None:
            notify({
                "type": "compile_progress",
                "completed": index - 1,
                "total": total_steps,
                "path": path.name,
                "stage": f"Belge içeriği hazırlanıyor: {path.name} ({index}/{total})",
            })
        ast, _ = _parse_cached(path)
        asts.append(ast)
        source_hashes[str(path)] = ast.sha256_hash or sha256_file(path)

    def on_compile_step(step: int, doc_total: int, doc_title: str) -> None:
        if notify is not None:
            notify({
                "type": "compile_progress",
                "completed": total + step - 1,
                "total": total_steps,
                "path": doc_title,
                "stage": f"Çalışma kitabına ekleniyor: {doc_title} ({step}/{doc_total})",
            })

    result = compiler.compile(source_paths, output_path, request.title, asts=asts, on_progress=on_compile_step)
    if notify is not None:
        notify({
            "type": "compile_progress",
            "completed": total_steps,
            "total": total_steps,
            "path": result.name,
            "stage": f"Çalışma kitabı kaydedildi: {result.name}",
        })
    transaction = transaction_manager.record_generated_output(
        source_paths[0],
        result,
        source_hashes[str(source_paths[0])],
        list(reversed(created_directories)),
        [str(path) for path in source_paths],
    )
    if notify is not None:
        # Completion event: the UI relies on this to clear its progress line,
        # otherwise the final stage message can stick with a spinning icon.
        notify({"type": "conversion_complete", "count": 1})
    return {"output_path": str(result), "transaction_id": transaction["batch_id"]}


@app.post("/api/compile")
async def compile_book(request: CompileRequest) -> dict[str, str]:
    loop = asyncio.get_running_loop()

    def notify(payload: dict[str, object]) -> None:
        asyncio.run_coroutine_threadsafe(manager.broadcast(payload), loop)

    try:
        return await asyncio.to_thread(_compile_sync, request, notify)
    except (OSError, ValueError, RuntimeError) as exc:
        logger.exception("Study book compilation failed")
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/api/transactions/plan", response_model=DryRunDiffTree)
async def create_plan(request: PlanRequest) -> DryRunDiffTree:
    try:
        return await asyncio.to_thread(
            transaction_manager.create_dry_run_plan,
            request.root_folder,
            request.operations,
            request.operation_type,
        )
    except (OSError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/api/transactions/execute")
async def execute_batch(request: ExecuteRequest) -> dict[str, Any]:
    try:
        result = await asyncio.to_thread(
            transaction_manager.execute_batch, request.batch_id, request.excluded_paths
        )
        await manager.broadcast({"type": "transaction", **result})
        return result
    except (LookupError, ValueError, OSError, RuntimeError) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.post("/api/transactions/rollback")
async def rollback_batch(request: RollbackRequest) -> dict[str, Any]:
    try:
        result = await asyncio.to_thread(transaction_manager.rollback_batch, request.batch_id)
        await manager.broadcast({"type": "transaction", **result})
        return result
    except (LookupError, ValueError, OSError, RuntimeError) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.get("/api/transactions")
async def transaction_history(limit: int = 100) -> list[dict[str, Any]]:
    if not 1 <= limit <= 500:
        raise HTTPException(status_code=400, detail="Limit must be between 1 and 500")
    return await asyncio.to_thread(repository.list_batches, limit)


@app.post("/api/windows/context-menu")
async def make_context_menu(request: ContextMenuRequest) -> dict[str, str]:
    if os.name != "nt":
        raise HTTPException(status_code=400, detail="Windows Explorer integration is only available on Windows")
    output = Path(request.output_path) if request.output_path else settings.data_dir / "Kotanizer_ContextMenu.reg"
    try:
        generated = generate_context_menu_reg(output, Path(sys.executable), Path(__file__).parents[1] / "run_desktop.py")
        return {"registry_file": str(generated)}
    except OSError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


def _reveal_in_explorer_windows(resolved: Path) -> None:
    import ctypes
    import subprocess

    try:
        ctypes.windll.user32.AllowSetForegroundWindow(-1)
    except Exception:
        pass
    try:
        ole32 = ctypes.windll.ole32
        shell32 = ctypes.windll.shell32
        ole32.CoInitialize(None)
        ILCreateFromPathW = shell32.ILCreateFromPathW
        ILCreateFromPathW.argtypes = [ctypes.c_wchar_p]
        ILCreateFromPathW.restype = ctypes.c_void_p
        SHOpenFolderAndSelectItems = shell32.SHOpenFolderAndSelectItems
        SHOpenFolderAndSelectItems.argtypes = [
            ctypes.c_void_p,
            ctypes.c_uint,
            ctypes.c_void_p,
            ctypes.c_ulong,
        ]
        SHOpenFolderAndSelectItems.restype = ctypes.c_long
        ILFree = shell32.ILFree
        ILFree.argtypes = [ctypes.c_void_p]
        pidl = ILCreateFromPathW(str(resolved))
        if pidl:
            try:
                hr = SHOpenFolderAndSelectItems(pidl, 0, None, 0)
                if hr == 0:
                    return
            finally:
                ILFree(pidl)
    except Exception as exc:
        logger.debug("SHOpenFolderAndSelectItems fallback triggered: {}", exc)

    # Argument list (never a shell string): file names may contain &, |, ^, quotes.
    subprocess.Popen(["explorer.exe", f"/select,{resolved}"])


@app.post("/api/open-file")
def open_file(request: OpenFileRequest) -> dict[str, str]:
    try:
        resolved = Path(request.path).expanduser().resolve(strict=True)
        if os.name == "nt":
            try:
                import ctypes

                ctypes.windll.user32.AllowSetForegroundWindow(-1)
            except Exception:
                pass
            if request.reveal_in_folder:
                _reveal_in_explorer_windows(resolved)
            else:
                if resolved.suffix.lower() not in _OPENABLE_EXTENSIONS:
                    raise HTTPException(
                        status_code=415,
                        detail=f"Bu dosya türü açılamaz: {resolved.suffix or '(uzantısız)'}",
                    )
                os.startfile(str(resolved))  # type: ignore[attr-defined]
        return {"status": "opened", "path": str(resolved)}
    except OSError as exc:
        raise HTTPException(status_code=404, detail=f"Dosya açılamadı: {exc}") from exc


@app.websocket("/ws/progress")
async def progress_socket(websocket: WebSocket) -> None:
    origin = websocket.headers.get("origin")
    permitted_origins = {
        f"http://127.0.0.1:{settings.port}",
        f"http://localhost:{settings.port}",
        "http://127.0.0.1:5173",
        "http://localhost:5173",
    }
    if origin is not None and origin not in permitted_origins:
        await websocket.close(code=1008, reason="Origin is not permitted")
        return
    await manager.connect(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        manager.disconnect(websocket)


def _resolve_frontend_dist() -> Path:
    candidates: list[Path] = []
    if getattr(sys, "frozen", False):
        if hasattr(sys, "_MEIPASS"):
            candidates.append(Path(sys._MEIPASS) / "frontend" / "dist")
            candidates.append(Path(sys._MEIPASS) / "dist")
        exe_dir = Path(sys.executable).parent
        candidates.append(exe_dir / "frontend" / "dist")
        candidates.append(exe_dir / "dist")
    candidates.append(Path(__file__).parents[2] / "frontend" / "dist")
    candidates.append(Path(__file__).parents[1] / "frontend" / "dist")
    candidates.append(Path(__file__).parent / "dist")
    for candidate in candidates:
        if candidate.is_dir() and (candidate / "index.html").is_file():
            return candidate
    return candidates[0]


frontend_dist = _resolve_frontend_dist()
if frontend_dist.is_dir() and (frontend_dist / "index.html").is_file():
    app.mount("/", StaticFiles(directory=frontend_dist, html=True), name="frontend")
else:
    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    async def frontend_not_built() -> str:
        return (
            "<!doctype html><html lang='tr'><meta charset='utf-8'><title>Kotanizer</title>"
            "<body style='font:16px Segoe UI,sans-serif;max-width:680px;margin:12vh auto;color:#162238'>"
            "<h1>Kotanizer API çalışıyor</h1><p>Masaüstü arayüzü henüz derlenmemiş.</p>"
            "<p><code>frontend</code> klasöründe <code>npm install</code> ve <code>npm run build</code> "
            "komutlarını çalıştırıp uygulamayı yeniden başlatın.</p></body></html>"
        )
